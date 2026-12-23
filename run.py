"""Laptop-off watcher: checks employers' job systems from GitHub Actions and sends new listings by Telegram.

What it remembers is kept on the "state" branch (the workflow copies it into ./state):
  seen.json        every listing seen so far, so only new ones are sent
  alerted.json     listings this watcher sent, which the laptop app reads so it never sends them again
  unsent.json      listings Telegram didn't accept, tried again next time
  firms.json       when each firm was last checked
  validators.json  what each site said its feed's version is, so an unchanged feed isn't downloaded again

While the laptop app is running it keeps the time in the LAPTOP_SEEN secret. If that's recent, this only records
what it sees and sends nothing, because the laptop is already doing it.
"""
import asyncio
import json
import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

from tracker import classify, firms, sweep, systems
from tracker.config import setting
from tracker.fetch import Fetcher

STATE = Path("state")
PRIORITY_EVERY = 15 * 60
NORMAL_EVERY = 60 * 60
LAPTOP_FRESH = 15 * 60    # the same as in the laptop app
TIME_LIMIT = 9 * 60       # firms not reached by then are first in line next time
KEEP_ALERTED_DAYS = 120
ONE_BY_ONE = 3            # more new listings than this go in one message
LIST_LENGTH = 15


async def no_browser(url):
    raise systems.FeedError("this page needs a browser, which the watcher doesn't have")

systems.rendered = no_browser


def load(name, default):
    path = STATE / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(name, data):
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(data, indent=0, sort_keys=True), encoding="utf-8")


def laptop_awake():
    seen = os.environ.get("LAPTOP_SEEN", "")
    return seen.isdigit() and time.time() - int(seen) < LAPTOP_FRESH


def graduation_year():
    # a secret, because it's about me. Without it, "must graduate in 2028" style rules aren't checked
    year = os.environ.get("GRAD_YEAR", "")
    return int(year) if year.isdigit() else None


def due(firm, checked, now):
    every = PRIORITY_EVERY if firm.get("priority") else NORMAL_EVERY
    # GitHub starts runs a few minutes early or late, so "nearly due" counts
    return now - checked.get(firm["name"], {}).get("at", 0) >= every - 5 * 60


def worth_sending(listing):
    fit = classify.keyword_fit(listing["kind"], listing["area"], listing["eligible"], listing["priority"])
    return (listing["eligible"] != "no" and fit >= setting("tracker", "alert_min_fit", 60)
            and str(listing["url"]).startswith(("https://", "http://")))


def line(listing):
    closes = f"closes {listing['deadline']}" if listing["deadline"] else \
        ("rolling, apply early" if listing["rolling"] else "closing date not confirmed")
    kind = classify.KIND_NAMES.get(listing["kind"], listing["kind"])
    return " – ".join([listing["company"][:60], listing["title"][:150], kind, closes])


async def telegram(client, text, url=None):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("the Telegram secrets aren't set, so nothing can be sent")
        return False
    body = {"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}
    if url:
        body["reply_markup"] = {"inline_keyboard": [[{"text": "Open", "url": url}]]}
    try:
        r = await client.post(f"https://api.telegram.org/bot{token}/sendMessage", json=body)
    except httpx.HTTPError as e:
        # only the kind of error: the address has the bot token in it, and these logs are public
        print(f"couldn't reach Telegram ({type(e).__name__})")
        return False
    if r.status_code != 200:
        print(f"Telegram answered HTTP {r.status_code}")
    return r.status_code == 200


async def send_all(client, listings):
    """Sends the listings and returns the ones Telegram accepted."""
    if len(listings) <= ONE_BY_ONE:
        return [x for x in listings
                if await telegram(client, f"New while your laptop is off:\n{line(x)}", x["url"])]
    sent = []
    for start in range(0, len(listings), LIST_LENGTH):
        part = listings[start:start + LIST_LENGTH]
        if await telegram(client, "New while your laptop is off:\n\n" + "\n\n".join(f"{line(x)}\n{x['url']}" for x in part)):
            sent += part
    return sent


async def check(f, firm):
    """What the firm's job system says now, with the full ad read for each listing not seen before."""
    res = await sweep.check_firm(f, firm)
    if res["ok"]:
        for job in res["listings"]:
            job["key"] = sweep.listing_key(firm, job)
            if job["key"] not in f.seen and f.known_firm(firm):
                await sweep.enrich(f, firm, job)
    return res


def new_listings(firm, res, seen, alerted):
    out = []
    for job in res["listings"]:
        if job["key"] in seen or job["key"] in alerted or job.get("closed_on_page"):
            continue
        if not sweep.still_wanted({"system": firm["system"], "location": job.get("location") or "",
                                   "text": job.get("text") or ""}):
            continue
        listing = sweep.to_listing(firm, job, grad_year=graduation_year())
        if worth_sending(listing):
            out.append({k: listing[k] for k in ("key", "company", "title", "url", "kind", "deadline", "rolling")})
    return out


async def main():
    now = time.time()
    seen, checked = set(load("seen.json", [])), load("firms.json", {})
    alerted, unsent = load("alerted.json", {}), load("unsent.json", [])
    todo = [firm for firm in firms.load("firms.yaml") if due(firm, checked, now)]
    todo.sort(key=lambda firm: (not firm.get("priority"), checked.get(firm["name"], {}).get("at", 0)))

    f = Fetcher(validators=load("validators.json", {}))
    f.seen = seen
    f.known_firm = lambda firm: checked.get(firm["name"], {}).get("seeded")
    tasks = {asyncio.create_task(check(f, firm)): firm for firm in todo}
    done, late = await asyncio.wait(tasks, timeout=TIME_LIMIT) if tasks else (set(), set())
    for task in late:
        task.cancel()
    await asyncio.gather(*late, return_exceptions=True)
    await f.close()

    failed, to_send = Counter(), list(unsent)
    for task in done:
        firm, res = tasks[task], task.result()
        state = checked.setdefault(firm["name"], {})
        state["at"] = int(now)
        if not res["ok"]:
            failed[firm["system"]] += 1
            continue
        if res["not_modified"]:
            continue
        # the first look at a firm only learns what's already open
        if state.get("seeded"):
            to_send += new_listings(firm, res, seen, alerted)
        state["seeded"] = True
        seen.update(job["key"] for job in res["listings"])

    to_send = [x for x in {x["key"]: x for x in to_send}.values() if x["key"] not in alerted]
    if laptop_awake():
        to_send = []  # the laptop finds these itself
    async with httpx.AsyncClient(timeout=15) as client:
        sent = await send_all(client, to_send)
    # just the day: this file is public, and exact times would show when my laptop is off
    alerted.update({x["key"]: date.today().isoformat() for x in sent})
    cutoff = date.fromtimestamp(now - KEEP_ALERTED_DAYS * 86400).isoformat()

    save("seen.json", sorted(seen))
    save("alerted.json", {k: day for k, day in alerted.items() if day >= cutoff})
    save("unsent.json", [x for x in to_send if x["key"] not in alerted])
    save("firms.json", checked)
    save("validators.json", f.validators)
    # these logs are public too, so they don't say whether the laptop is on or what was sent
    print(f"checked {len(done)} of {len(todo)} firms in {time.time() - now:.0f}s with {f.requests} requests "
          f"({f.not_modified} unchanged), failed: {dict(failed) or 'none'}")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
