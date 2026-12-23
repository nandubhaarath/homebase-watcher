"""Checks one firm's job system and turns its jobs into tracker listings. Shared by the app and the Actions watcher."""
import logging
import re
import time
from datetime import date, datetime
from urllib.parse import urlsplit

from . import classify, deadlines, fields, systems
from .fetch import Blocked
from .systems import FeedError

log = logging.getLogger("homebase.tracker.sweep")

# feeds where we ask the job system for UK jobs only, so the location text can be trusted as UK
UK_FILTERED = {"workday": "facets", "oracle": "location_id", "eightfold": "board"}
PAGE_CAPS = {"workday": 160, "oracle": 1000}
# readers that search the site for early-careers words rather than reading every job: a listing missing from
# them may just not match this time, so they never close listings by absence (the link check does that)
SEARCH_FEEDS = {"phenom", "radancy"}
CLOSED_PAGE = re.compile(
    r"(?i)no longer accepting applications|(?:job|position|role|vacancy|posting|opportunity) (?:is|has been) "
    r"(?:now )?(?:closed|expired|filled|removed)|(?:job|position|role|vacancy|posting|opportunity) is no longer "
    r"available|applications? (?:are|is|have) (?:now )?closed|(?:job|position|page) (?:was )?not found|"
    r"position has been filled|this job (?:has )?expired")


def link_looks_dead(status, final_url, text):
    """A dead apply link: 404/410, a redirect to an error page (some boards send closed jobs to "?error=true"),
    or a page saying the job is closed."""
    if status in (404, 410):
        return True
    query = urlsplit(str(final_url or "")).query
    if re.search(r"(?:^|&)error=", query):
        return True
    return status == 200 and bool(CLOSED_PAGE.search(text[:20000]))
# sources that only return UK jobs: Adzuna's gb search, Reed (a UK site), and alert emails set to the UK
UK_SOURCES = {"adzuna", "reed", "alert_email"}


def listing_key(firm, job):
    return f"{firm['system']}:{firm.get('board', '')}:{job['id']}"


def _date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def full_title(job):
    """The title, plus the job system's own employment type when only that says it's an internship
    (a board can list "Software Engineer" with the type "Summer Internship")."""
    title, job_type = job["title"].strip(), (job.get("job_type") or "").strip()
    if job_type and classify.EARLY.search(job_type) and not classify.EARLY.search(title):
        return f"{title} ({job_type})"
    return title


def to_listing(firm, job, today=None, grad_year=None):
    job = {**job, "title": full_title(job)}
    text = job.get("text") or ""
    published = _date(job.get("published"))
    ref = published or today or date.today()
    found = deadlines.find_deadline(text, ref)
    deadline = job.get("deadline") or (found.isoformat() if found else None)
    kind = classify.kind_of(job["title"], text)
    eligible, why = classify.eligibility(kind, job["title"], text, grad_year)
    return {"key": listing_key(firm, job), "system": firm["system"], "firm": firm["name"], "company": firm["name"],
            "title": job["title"].strip(), "url": job["url"], "location": job.get("location") or "",
            "published": job.get("published"), "deadline": deadline, "rolling": deadlines.is_rolling(text),
            "kind": kind, "area": classify.area_of(job["title"], text), "eligible": eligible, "eligibility": why,
            "text": text[:12000], "programme_key": classify.programme_key(firm["name"], job["title"]),
            "priority": bool(firm.get("priority"))}


def why_dropped(firm, job):
    """None if the tracker keeps this job, else the reason in plain words (shown when I report a miss)."""
    uk_known = firm["system"] in UK_FILTERED and firm.get(UK_FILTERED[firm["system"]])
    title, location, text = full_title(job), job.get("location") or "", job.get("text") or ""
    if classify.NOT_EARLY.search(title):
        return f"the title reads as a senior role, apprenticeship or graduate scheme (\"{classify.NOT_EARLY.search(title).group(0)}\")"
    if not classify.is_early(title, text):
        return "the title doesn't say it's an internship, placement, spring week or insight programme"
    not_wanted = fields.why_not_wanted(title, text)
    if not_wanted:
        return not_wanted
    if uk_known or (not location and not text):
        # titles only (plain careers pages): the UK check happens after the ad itself is read
        return None
    if not classify.in_uk(location, text):
        return f"it was filtered out as not in the UK (location: {location or 'not given'})"
    return None


def keep(firm, job):
    return why_dropped(firm, job) is None


def still_wanted(listing):
    """Run after enrich: drops listings that turned out to be outside the UK once the ad was read."""
    if listing["system"] in UK_FILTERED or listing["system"] in UK_SOURCES or listing["location"]:
        return True
    return classify.in_uk(listing["location"], listing["text"])


async def check_firm(f, firm):
    """{ok, error, listings, seen_ids, total, not_modified, complete, ms} for one firm."""
    start = time.perf_counter()
    out = {"firm": firm["name"], "system": firm.get("system"), "ok": False, "error": None, "listings": [],
           "total": 0, "not_modified": False, "complete": True, "ms": 0}
    reader = systems.READERS.get(firm.get("system"))
    if not reader:
        out["error"] = firm.get("detect_error") or f"no reader for {firm.get('system')}"
        return out
    try:
        jobs = await reader(f, firm)
    except (FeedError, Blocked) as e:
        out["error"] = str(e)
    except Exception as e:
        log.warning("check %s failed: %s", firm["name"], e, exc_info=True)
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    else:
        out["ok"] = True
        if jobs is None:
            out["not_modified"] = True
        else:
            out["total"] = len(jobs)
            cap = PAGE_CAPS.get(firm["system"])
            # if the feed was cut off at its page limit, a missing listing might just be on a later page
            out["complete"] = not (cap and len(jobs) >= cap) and firm["system"] not in SEARCH_FEEDS
            out["listings"] = [j for j in jobs if keep(firm, j)]
            # every job's key, kept or not, so a tracked listing only counts as gone when it really is
            out["keys"] = [listing_key(firm, j) for j in jobs]
            out["jobs"] = jobs
    out["ms"] = int((time.perf_counter() - start) * 1000)
    return out


SHORT_TEXT = 400


async def enrich(f, firm, job):
    """Fills in the description for feeds that only list titles or a short teaser, so deadlines and
    eligibility can be read. Marks the job closed_on_page if its own page says it's gone."""
    if len(job.get("text") or "") >= SHORT_TEXT:
        return job
    try:
        if firm["system"] == "workday":
            await systems.workday_detail(f, job)
            return job
        r = await f.get(job["url"], conditional=False)
        text = systems.strip_html(r.text) if r.status_code == 200 else ""
        ld = systems.jsonld_jobs(r.text, r.url) if r.status_code == 200 else []
        if link_looks_dead(r.status_code, r.url, text):
            # checked on the page itself: some closed pages still carry the job's old structured data
            job["closed_on_page"] = True
            return job
        if ld and len(ld[0]["text"] or "") >= SHORT_TEXT:
            job["published"] = job.get("published") or ld[0]["published"]
            job["deadline"] = job.get("deadline") or ld[0]["deadline"]
            text = ld[0]["text"]
        elif r.status_code == 200 and len(text) < SHORT_TEXT:
            # the ad is built by JavaScript: read it the way a browser shows it
            final, body, _, _ = await systems.rendered(job["url"])
            text = systems.strip_html(body)
            r.url = final
        if link_looks_dead(r.status_code, r.url, text):
            job["closed_on_page"] = True
        elif text and text not in (job.get("text") or ""):
            # keep what the feed said too: a job card's location line may be all the page doesn't repeat
            job["text"] = ((job.get("text") or "") + "\n" + text).strip()[:12000]
    except (FeedError, Blocked) as e:
        log.info("couldn't read details for %s (%s)", job.get("url"), e)
    except Exception as e:
        # the browser can fail on one page (timeouts, HTTP/2 errors): keep the job with what the feed gave
        log.warning("couldn't read details for %s (%s: %s)", job.get("url"), type(e).__name__, e)
    return job
    try:
        if firm["system"] == "workday":
            await systems.workday_detail(f, job)
        else:
            r = await f.get(job["url"], conditional=False)
            if r.status_code == 200:
                ld = systems.jsonld_jobs(r.text, r.url)
                if ld:
                    job["text"] = ld[0]["text"]
                    job["published"] = job.get("published") or ld[0]["published"]
                    job["deadline"] = job.get("deadline") or ld[0]["deadline"]
                else:
                    job["text"] = systems.strip_html(r.text)[:12000]
    except (FeedError, Blocked) as e:
        log.info("couldn't read details for %s (%s)", job.get("url"), e)
    return job
