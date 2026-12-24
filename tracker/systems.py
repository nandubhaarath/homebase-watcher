"""One small reader per job system. Each reads the public feed the careers page itself loads.

Every reader returns a list of job dicts, or None when the feed hasn't changed since last time (304).
A job dict has: id, title, url, location, published (ISO date or None), text (description, may be empty),
deadline (ISO date the job system gives, or None).
"""

import html
import json
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

from .fetch import USER_AGENT, Blocked, Unsafe, check_public


class FeedError(Exception):
    """The feed answered, but not with what we expected (moved board, wrong id, bot check)."""


def _check(r, what):
    if r.not_modified:
        return False
    if r.status_code == 404:
        raise FeedError(f"{what}: not found (404), the board may have moved")
    if r.status_code >= 400:
        raise FeedError(f"{what}: HTTP {r.status_code}")
    if "challenges.cloudflare.com" in r.text[:5000] or "Just a moment..." in r.text[:2000]:
        raise FeedError(f"{what}: behind a bot check, not reading it")
    return True


def strip_html(text):
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>|</td>|</tr>|</th>|</table>|</section>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _iso(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat(timespec="seconds")
    return str(value)


async def greenhouse(f, firm):
    board = firm["board"]
    r = await f.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")
    if not _check(r, "greenhouse"):
        return None
    jobs = []
    for j in r.json().get("jobs", []):
        jobs.append(
            {
                "id": str(j["id"]),
                "title": j.get("title", ""),
                "url": j.get("absolute_url", ""),
                "location": (j.get("location") or {}).get("name", ""),
                # updated_at changes on every edit, so it's never used as the published time
                "published": j.get("first_published"),
                "deadline": (j.get("application_deadline") or "")[:10] or None,
                "job_type": _greenhouse_type(j.get("metadata")),
                "text": strip_html(html.unescape(j.get("content") or "")),
            }
        )
    return jobs


def _greenhouse_type(metadata):
    # boards can add an "Employment Type" field; some put "Summer Internship" there and leave the title plain
    for m in metadata or []:
        if re.search(r"(?i)employment type|job type|position type|contract type", m.get("name") or ""):
            value = m.get("value")
            return ", ".join(value) if isinstance(value, list) else str(value or "")
    return ""


async def lever(f, firm):
    site = firm["board"]
    host = "api.eu.lever.co" if firm.get("region") == "eu" else "api.lever.co"
    r = await f.get(f"https://{host}/v0/postings/{site}?mode=json")
    if not _check(r, "lever"):
        return None
    jobs = []
    for j in r.json():
        cats = j.get("categories") or {}
        locs = cats.get("allLocations") or [cats.get("location") or ""]
        jobs.append(
            {
                "id": j["id"],
                "title": j.get("text", ""),
                "url": j.get("hostedUrl", ""),
                "location": "; ".join(l for l in locs if l),
                "published": _iso(j.get("createdAt")),
                "deadline": None,
                "job_type": cats.get("commitment") or "",
                "text": (j.get("descriptionPlain") or "")
                + "\n"
                + "\n".join(strip_html(x.get("content", "")) for x in j.get("lists", [])),
            }
        )
    return jobs


async def ashby(f, firm):
    r = await f.get(f"https://api.ashbyhq.com/posting-api/job-board/{firm['board']}")
    if not _check(r, "ashby"):
        return None
    jobs = []
    for j in r.json().get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        jobs.append(
            {
                "id": j["id"],
                "title": (j.get("title") or "").strip(),
                "url": j.get("jobUrl", ""),
                "location": "; ".join(l for l in locs if l),
                "published": j.get("publishedAt"),
                "deadline": None,
                "job_type": j.get("employmentType") or "",
                "text": j.get("descriptionPlain") or "",
            }
        )
    return jobs


async def workable(f, firm):
    r = await f.get(f"https://apply.workable.com/api/v1/widget/accounts/{firm['board']}?details=true")
    if not _check(r, "workable"):
        return None
    jobs = []
    for j in r.json().get("jobs", []):
        locs = [", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in j.get("locations") or []]
        jobs.append(
            {
                "id": j["shortcode"],
                "title": j.get("title", ""),
                "url": j.get("url", ""),
                "location": "; ".join(locs) or ", ".join(x for x in (j.get("city"), j.get("country")) if x),
                "published": j.get("published_on") or j.get("created_at"),
                "deadline": None,
                "text": strip_html(j.get("description") or ""),
            }
        )
    return jobs


def _workday_base(firm):
    # board is "tenant/wdN/site", e.g. the url https://acme.wd3.myworkdayjobs.com/en-GB/Careers
    tenant, wd, site = firm["board"].split("/")
    return f"https://{tenant}.{wd}.myworkdayjobs.com", f"/wday/cxs/{tenant}/{site}", site


async def workday(f, firm, max_pages=8):
    host, api, site = _workday_base(firm)
    facets = firm.get("facets") or {}
    jobs, offset, total = [], 0, None
    while total is None or (offset < total and offset < max_pages * 20):
        r = await f.post(
            host + api + "/jobs",
            json={"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": firm.get("search", "")},
            headers={"Accept": "application/json"},
        )
        _check(r, "workday")
        data = r.json()
        total = data.get("total", 0) if total is None else total
        for j in data.get("jobPostings", []):
            path = j.get("externalPath", "")
            jobs.append(
                {
                    "id": path.rsplit("_", 1)[-1] or path,
                    "title": j.get("title", ""),
                    "url": f"{host}/en-GB/{site}{path}",
                    "location": j.get("locationsText", ""),
                    "published": None,
                    "posted_text": j.get("postedOn", ""),
                    "deadline": None,
                    "text": "",
                    "detail": host + api + path,
                }
            )
        offset += 20
        if not data.get("jobPostings"):
            break
    return jobs


async def workday_detail(f, job):
    # one extra request, only for new listings we keep, to get the description and real dates
    r = await f.get(job["detail"], headers={"Accept": "application/json"}, conditional=False)
    _check(r, "workday detail")
    info = r.json().get("jobPostingInfo", {})
    job["text"] = strip_html(info.get("jobDescription", ""))
    job["published"] = info.get("startDate") or job.get("published")
    if info.get("endDate"):
        job["deadline"] = info["endDate"][:10]
    if info.get("location"):
        job["location"] = info["location"] + (
            "; " + "; ".join(info["additionalLocations"]) if info.get("additionalLocations") else ""
        )
    return job


async def smartrecruiters(f, firm):
    # SmartRecruiters' API is closed to robots, but each company's public careers page lists its jobs
    r = await f.get(f"https://careers.smartrecruiters.com/{firm['board']}")
    if not _check(r, "smartrecruiters"):
        return None
    jobs = []
    for m in re.finditer(
        r'(?s)<a href="(https://jobs\.smartrecruiters\.com/[^/"]+/(\d+)[^"]*)"[^>]*>\s*'
        r"<h4[^>]*>(.*?)</h4>\s*<p[^>]*>(.*?)</p>",
        r.text,
    ):
        url, jid, title, desc = m.groups()
        where = re.search(r'<span class="spl-me-1">(.*?)</span>', desc)
        jobs.append(
            {
                "id": jid,
                "title": strip_html(title),
                "url": html.unescape(url),
                "location": strip_html(where.group(1)) if where else "",
                "published": None,
                "deadline": None,
                "text": "",
            }
        )
    return jobs


def _oracle_url(host, site, firm, offset):
    # an empty keyword="" makes Oracle return no jobs at all, so it's only sent when there's a search word
    keyword = f'keyword="{firm["search"]}",' if firm.get("search") else ""
    return (
        f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
        f"&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},"
        f"{keyword}limit=100,offset={offset},sortBy=POSTING_DATES_DESC"
        + (f",locationId={firm['location_id']}" if firm.get("location_id") else "")
    )


async def oracle(f, firm, max_pages=10):
    host, site = firm["board"].split("/")
    jobs, offset, total = [], 0, None
    while total is None or (offset < total and offset < max_pages * 100):
        # newest first, 100 a page; later pages skip the conditional check so they're never half-cached
        r = await f.get(_oracle_url(host, site, firm, offset), conditional=offset == 0)
        if not _check(r, "oracle"):
            return None
        items = r.json().get("items", [])
        page = [j for item in items for j in item.get("requisitionList", [])]
        if total is None:
            total = items[0].get("TotalJobsCount", 0) if items else 0
        for j in page:
            locs = [j.get("PrimaryLocation") or ""] + [s.get("Name", "") for s in j.get("secondaryLocations") or []]
            jobs.append(
                {
                    "id": str(j["Id"]),
                    "title": j.get("Title", ""),
                    "url": f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}",
                    "location": "; ".join(l for l in locs if l),
                    "published": j.get("PostedDate"),
                    "deadline": (j.get("PostingEndDate") or "")[:10] or None,
                    "text": (j.get("ShortDescriptionStr") or "") + "\n" + (j.get("ExternalResponsibilitiesStr") or ""),
                }
            )
        if not page:
            break
        offset += 100
    return jobs


async def successfactors(f, firm):
    # SuccessFactors career sites publish an RSS feed of the search results
    base = firm["board"].rstrip("/")
    try:
        r = await f.get(f"{base}/services/rss/job/?locale=en_GB&keywords={quote(firm.get('search', ''))}")
    except Blocked as e:
        if "robots" not in str(e):
            raise
        # some sites block the feed in robots.txt but allow the normal search page, which has the same jobs
        r = await f.get(f"{base}/search/?q={quote(firm.get('search', ''))}&sortColumn=referencedate&sortDirection=desc")
        if not _check(r, "successfactors search"):
            return None
        return _job_links(static_links(r.text, r.url), r.url)
    if not _check(r, "successfactors"):
        return None
    jobs = []
    for item in re.findall(r"(?s)<item>(.*?)</item>", r.text):
        link = _rss_tag(item, "link")
        published = _rss_tag(item, "pubDate")
        try:
            published = datetime.strptime(published, "%a, %d %b %Y %H:%M:%S %Z").date().isoformat()
        except ValueError:
            published = None
        jobs.append(
            {
                "id": link.rstrip("/").rsplit("/", 1)[-1],
                "title": _rss_tag(item, "title"),
                "url": link,
                "location": "",
                "published": published,
                "deadline": None,
                "text": strip_html(_rss_tag(item, "description")),
            }
        )
    return jobs


async def eightfold(f, firm):
    host, domain = firm["board"].split("/")
    r = await f.get(
        f"https://{host}/api/apply/v2/jobs?domain={domain}&query={quote(firm.get('search', ''))}"
        f"&location={quote(firm.get('location', 'United Kingdom'))}&start=0&num=100&sort_by=timestamp"
    )
    if not _check(r, "eightfold"):
        return None
    jobs = []
    for j in r.json().get("positions", []):
        jobs.append(
            {
                "id": str(j["id"]),
                "title": j.get("name", ""),
                "url": j.get("canonicalPositionUrl") or f"https://{host}/careers?pid={j['id']}",
                "location": "; ".join(j.get("locations") or [j.get("location") or ""]),
                "published": _iso(j["t_create"] * 1000) if j.get("t_create") else None,
                "deadline": None,
                "text": strip_html(j.get("job_description") or ""),
            }
        )
    return jobs


def _phenom_job(j, base):
    jid = str(j.get("jobId") or j.get("reqId"))
    return {
        "id": jid,
        "title": j.get("title", ""),
        "url": j.get("applyUrl") if not j.get("jobSeqNo") else f"{base}/job/{j['jobSeqNo']}",
        "location": "; ".join(j.get("multi_location") or [j.get("location") or ""]),
        "published": j.get("postedDate") or j.get("dateCreated"),
        "deadline": None,
        "job_type": j.get("type") or "",
        "text": j.get("descriptionTeaser") or "",
    }


def _page_value(text, name):
    m = re.search(r'"' + name + r'"\s*:\s*"([^"]*)"', text)
    return m.group(1) if m else ""


async def phenom(f, firm, page_size=50, max_pages=4):
    """Phenom career sites put the first 10 search results in the page as JSON (phApp.ddo) and load the rest
    from their own /widgets search. Searches each early-careers word, so internships aren't lost among the
    hundreds of experienced roles the plain first page shows."""
    base = firm["board"].rstrip("/")
    words = [firm["search"]] if firm.get("search") else EARLY_SEARCHES
    first = await f.get(f"{base}/search-results?keywords={quote(words[0])}")
    if not _check(first, "phenom"):
        return None
    m = re.search(r'"eagerLoadRefineSearch"\s*:\s*', first.text)
    if not m:
        raise FeedError("phenom: no search data in the page")
    site = {
        "lang": _page_value(first.text, "locale"),
        "country": _page_value(first.text, "country"),
        "refNum": _page_value(first.text, "refNum"),
        "siteType": _page_value(first.text, "siteType") or "external",
    }
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(base))
    jobs = {}
    for word in words:
        for page in range(max_pages):
            body = {
                **site,
                "deviceType": "desktop",
                "pageName": "search-results",
                "ddoKey": "refineSearch",
                "from": page * page_size,
                "size": page_size,
                "jobs": True,
                "counts": False,
                "keywords": word,
                "global": True,
                "selected_fields": {},
                "sortBy": "",
                "subsearch": "",
                "all_fields": [],
                "clearAll": False,
                "jdsource": "facets",
                "isSliderEnable": False,
                "pageId": "page1",
            }
            r = await f.post(f"{origin}/widgets", json=body)
            if r.status_code != 200:
                raise FeedError(f"phenom: search answered HTTP {r.status_code}")
            data = r.json().get("refineSearch") or {}
            found = (data.get("data") or {}).get("jobs") or []
            for j in found:
                job = _phenom_job(j, base)
                jobs[job["id"]] = job
            if not found or (page + 1) * page_size >= (data.get("totalHits") or 0):
                break
    return list(jobs.values())


def jsonld_jobs(page_text, page_url):
    """JobPosting structured data that many custom careers pages include for search engines."""
    jobs = []
    for block in re.findall(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page_text):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if not isinstance(item, dict) or item.get("@type") != "JobPosting":
                continue
            loc = item.get("jobLocation") or {}
            loc = loc[0] if isinstance(loc, list) and loc else loc
            addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
            where = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressCountry")) if isinstance(x, str))
            url = item.get("url") or page_url
            jobs.append(
                {
                    "id": str(
                        (item.get("identifier") or {}).get("value")
                        if isinstance(item.get("identifier"), dict)
                        else item.get("identifier") or url
                    ),
                    "title": item.get("title", ""),
                    "url": url,
                    "location": where,
                    "published": item.get("datePosted"),
                    "deadline": (item.get("validThrough") or "")[:10] or None,
                    "text": strip_html(item.get("description") or ""),
                }
            )
    return jobs


async def page(f, firm):
    """Custom careers sites with no feed: JSON-LD if the page has it, else a headless browser read."""
    r = await f.get(firm["board"])
    if not _check(r, "page"):
        return None
    jobs = jsonld_jobs(r.text, r.url)
    if jobs:
        return jobs
    return await browser_read(firm["board"])


_browser = None
_browser_lock = None
_pages = None
GENERIC_SEGMENTS = {
    "students",
    "student",
    "graduates",
    "graduate",
    "early-careers",
    "earlycareers",
    "search",
    "jobs",
    "job",
    "careers",
    "vacancies",
    "roles",
    "opportunities",
    "internships",
    "placements",
    "programmes",
    "programs",
    "apprenticeships",
    "results",
    "all",
    "teams",
    "locations",
}


async def _get_browser():
    global _browser, _browser_lock, _pages
    import asyncio

    if _browser_lock is None:
        _browser_lock = asyncio.Lock()
        from . import perf

        _pages = asyncio.Semaphore(perf.profile()["browser_pages"])
    async with _browser_lock:
        if _browser is None:
            from playwright.async_api import async_playwright

            pw = await async_playwright().start()
            # Edge comes with Windows, so there's no separate browser download that can go missing
            _browser = (pw, await pw.chromium.launch(channel="msedge"))
    return _browser[1]


_open_pages = 0
_last_used = 0.0
_public_hosts = {}  # host -> True/False, so each host a page loads from is looked up once
BROWSER_IDLE_SECONDS = 30  # Chromium is closed soon after the last page, not kept open between sweeps


async def _only_public(route):
    """Every request a page makes (scripts, frames, images) must go to a public web address: no file:,
    no localhost and nothing on my home network."""
    url = route.request.url
    parts = urlsplit(url)
    if parts.scheme in ("data", "blob"):
        return await route.continue_()
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return await route.abort()
    host = parts.hostname
    if host not in _public_hosts:
        try:
            await check_public(f"https://{host}/")
            _public_hosts[host] = True
        except Unsafe:
            _public_hosts[host] = False
    if _public_hosts[host]:
        await route.continue_()
    else:
        await route.abort()


@asynccontextmanager
async def _page():
    """A fresh page in its own browser context: downloads refused, no service workers, nothing kept between pages."""
    global _open_pages, _last_used
    browser = await _get_browser()
    async with _pages:
        _open_pages += 1
        context = await browser.new_context(user_agent=USER_AGENT, accept_downloads=False, service_workers="block")
        try:
            await context.route("**/*", _only_public)
            yield await context.new_page()
        finally:
            await context.close()
            _open_pages -= 1
            _last_used = time.monotonic()


async def close_browser_if_idle():
    """Chromium isn't left running between sweeps: closed once no page has been open for a few minutes."""
    if _browser and _open_pages == 0 and time.monotonic() - _last_used > BROWSER_IDLE_SECONDS:
        await close_browser()


async def close_browser():
    global _browser
    if _browser:
        pw, browser = _browser
        _browser = None
        await browser.close()
        await pw.stop()


def _rss_tag(item, name):
    m = re.search(rf"(?s)<{name}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{name}>", item)
    return html.unescape(m.group(1).strip()) if m else ""


def looks_like_job_link(href, page_url):
    parts = urlsplit(href)
    if parts.scheme not in ("http", "https"):
        return False
    segs = [s for s in parts.path.lower().split("/") if s]
    if not segs or parts.path.rstrip("/") == urlsplit(page_url).path.rstrip("/"):
        return False
    # a specific job, like /jobs/1234-software-intern or /vacancy/software-placement-2027, not a menu page
    for seg in segs[:-1]:
        if re.fullmatch(r"jobs?|vacanc(?:y|ies)|positions?|roles?|opportunit(?:y|ies)|job[-_]?details?|requisitions?", seg):
            last = segs[-1]
            return last not in GENERIC_SEGMENTS and (bool(re.search(r"\d", last)) or "-" in last)
    return bool(re.search(r"[?&](?:jobid|job_id|id|req|requisition|pid|gh_jid)=", parts.query, re.I))


async def browser_read(url):
    """Loads the page in headless Chromium and reads links that look like single job listings."""
    await check_public(url)
    async with _page() as page:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        await check_public(page.url)  # wherever a redirect ended up has to be public too
        # job widgets load after the page itself, give them a moment
        await page.wait_for_timeout(4000)
        body = await page.content()
        if "challenges.cloudflare.com" in body or re.search(r"(?i)captcha", body[:20000]):
            raise FeedError("page: behind a bot check, not reading it")
        links = await page.eval_on_selector_all("a[href]", "els => els.map(e => [e.innerText.trim(), e.href])")
    return _job_links(links, url)


def _job_links(links, url):
    jobs, seen = [], set()
    for text, href in links:
        # a job card's link often wraps the title, then the location and team on their own lines
        lines = [" ".join(line.split()) for line in (text or "").splitlines() if line.strip()]
        title = lines[0] if lines else ""
        if not title or len(title) > 140 or href in seen or not looks_like_job_link(href, url):
            continue
        seen.add(href)
        jobs.append(
            {
                "id": href,
                "title": title,
                "url": href,
                "location": "",
                "published": None,
                "deadline": None,
                "text": "\n".join(lines[1:]),
            }
        )
    return jobs


async def avature(f, firm):
    # Avature career sites are plain HTML: the search page links straight to each JobDetail page
    r = await f.get(firm["board"])
    if not _check(r, "avature"):
        return None
    return _job_links(static_links(r.text, r.url), r.url)


async def dayforce(f, firm):
    # Dayforce job boards are built in the browser, so read them the way a person would see them
    if not await f.allowed(firm["board"]):
        raise Blocked(f"robots.txt disallows {firm['board']}")
    return await browser_read(firm["board"])


async def rendered(url):
    """The page as a browser sees it after scripts run: final URL, HTML, and every link and iframe."""
    await check_public(url)
    from . import activity

    node = activity.VIA.get() if activity.VIA.get() in activity.NAMES else "careers"
    with activity.step(node, "opened a careers page in a browser"):
        return await _rendered(url)


async def _rendered(url):
    async with _page() as page:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        await check_public(page.url)
        await page.wait_for_timeout(4000)
        body = await page.content()
        links = await page.eval_on_selector_all("a[href]", "els => els.map(e => [e.innerText.trim(), e.href])")
        frames = [fr.url for fr in page.frames]
        return page.url, body, links, frames


def static_links(page_text, page_url):
    from urllib.parse import urljoin

    return [
        (strip_html(t), urljoin(page_url, html.unescape(h)))
        for h, t in re.findall(r'(?is)<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', page_text)
    ]


# words an early-careers listing's title nearly always has, for job systems we can only search
EARLY_SEARCHES = ("intern", "placement", "insight", "spring", "industrial")
# the text after each link is only looked at (not used up), so the next job's link is still found
RADANCY_JOB = re.compile(r'(?s)<a[^>]+href="(/job/[^"/]+/[^"/]+/\d+/(\d+))"[^>]*>(.*?)</a>(?=(.{0,800}))')


def radancy_jobs(page_text, base):
    jobs, seen = [], set()
    for path, jid, title, after in RADANCY_JOB.findall(page_text):
        if jid in seen:
            continue
        seen.add(jid)
        where = re.search(r'(?s)class="job-location[^"]*"[^>]*>(.*?)<', after)
        jobs.append(
            {
                "id": jid,
                "title": strip_html(title),
                "url": base + path,
                "location": strip_html(where.group(1)) if where else "",
                "published": None,
                "deadline": None,
                "text": "",
            }
        )
    return jobs


async def radancy(f, firm, max_pages=5):
    """Radancy (TalentBrew) career sites are server-rendered: each results page links /job/<place>/<title>/<org>/<id>.
    The site is searched for early-careers words when robots.txt allows search, else the board page is read."""
    parts = urlsplit(firm["board"])
    base = f"{parts.scheme}://{parts.netloc}"
    if await f.allowed(f"{base}/search-jobs/intern"):
        starts = [f"{base}/search-jobs/{word}" for word in ([firm["search"]] if firm.get("search") else EARLY_SEARCHES)]
    elif parts.path.strip("/"):
        starts = [firm["board"]]
    else:
        raise FeedError("radancy: robots.txt doesn't allow its search, and no listing page is set (board)")
    jobs, ids = [], set()
    for start in starts:
        for page in range(1, max_pages + 1):
            sep = "&" if "?" in start else "?"
            r = await f.get(start if page == 1 else f"{start}{sep}p={page}", conditional=False)
            _check(r, "radancy")
            found = [j for j in radancy_jobs(r.text, base) if j["id"] not in ids]
            jobs += found
            ids.update(j["id"] for j in found)
            pages = re.search(r'data-total-pages="(\d+)"', r.text)
            if not found or not pages or page >= int(pages.group(1)):
                break
    return jobs


READERS = {
    "radancy": radancy,
    "avature": avature,
    "dayforce": dayforce,
    "smartrecruiters": smartrecruiters,
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "workable": workable,
    "workday": workday,
    "oracle": oracle,
    "successfactors": successfactors,
    "eightfold": eightfold,
    "phenom": phenom,
    "page": page,
}

__all__ = ["READERS", "FeedError", "Blocked", "workday_detail", "strip_html", "jsonld_jobs"]
