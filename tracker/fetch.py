"""Polite async HTTP for the tracker: a limit per site, robots.txt, conditional requests and backoff.

Only uses httpx and the standard library, so the same file runs in the GitHub Actions watcher.
"""
import asyncio
import ipaddress
import logging
import re
import socket
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from . import net

log = logging.getLogger("homebase.tracker.fetch")

USER_AGENT = "homebase-tracker/0.1 (personal job watcher; one request per site at a time)"
# job systems that rate-limit across all their customers' sites, so every site on them shares one
# queue, one request at a time, with this many seconds between requests
SLOW_GROUPS = {"myworkdayjobs.com": 4.0, "oraclecloud.com": 2.0, "workable.com": 2.0, "successfactors": 2.0,
               "avature.net": 2.0}
ROBOTS_HOURS = 24
# a bot check won't clear in a few minutes, so a site showing one is left alone for an hour
BOT_CHECK_WAIT = 3600
BOT_CHECK = re.compile(r"(?i)security check|enable javascript and cookies|captcha|challenges\.cloudflare\.com|"
                       r"are you a robot|just a moment\.\.\.")


def looks_like_bot_check(text):
    return bool(BOT_CHECK.search((text or "")[:20000]))


class Blocked(Exception):
    """robots.txt says no, or the site told us to back off."""


class Disallowed(Blocked):
    """robots.txt says no. Unlike a rate limit, this won't change by waiting."""


class Unsafe(Blocked):
    """The URL isn't a public https site (a private, loopback or link-local address): never fetched (SSRF check)."""


class TooBig(Blocked):
    """The answer was bigger than any job feed should be, so it was cut off and not read."""


# the biggest real feeds (a large firm's whole job list as JSON) are a few MB
MAX_BYTES = 8_000_000


async def _read_capped(response):
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > MAX_BYTES:
            raise TooBig(f"{response.url.host} sent more than {MAX_BYTES // 1_000_000} MB, not reading it")
    return bytes(body)


async def check_public(url):
    """Raises Unsafe unless url is https and its host only resolves to public internet addresses.

    Used for every request the tracker makes (redirects included) and before the browser opens a page, so a
    firm, discovery result or pasted link can never make the app read something on my laptop or home network."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise Unsafe(f"only https links are fetched, not {parts.scheme or 'this'}: {url[:100]}")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(parts.hostname, parts.port or 443,
                                                             type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise Unsafe(f"{parts.hostname} doesn't resolve ({e.strerror})") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise Unsafe(f"{parts.hostname} points to a private or local address ({ip}), not fetching it")


async def _guard(request):
    await check_public(str(request.url))


class Result:
    def __init__(self, url, status, text="", headers=None, not_modified=False, ms=0):
        self.url = url
        self.status_code = status
        self.text = text
        self.headers = headers or {}
        self.not_modified = not_modified
        self.ms = ms

    def json(self):
        import json
        return json.loads(self.text)


# Job APIs that hand out a key for exactly this use, where the site's robots.txt (written for crawlers)
# still says Disallow. Reed's covers /api/ for every crawler. I decided on 17 Dec 2026 that the tracker
# may use Reed's keyed API anyway; every other page on reed.co.uk still follows robots.txt.
KEYED_APIS = ("https://www.reed.co.uk/api/1.0/",)


class Fetcher:
    def __init__(self, validators=None, max_total=24, timeout=20):
        # validators: {url: {"etag": ..., "last_modified": ...}} kept by the caller between runs
        self.validators = validators if validators is not None else {}
        self.client = net.client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT},
                                 http2=False, event_hooks={"request": [_guard]})
        self.total = asyncio.Semaphore(max_total)
        self.host_locks = {}
        self.host_last = {}
        self.backoff_until = {}
        self.robots = {}
        self.requests = 0
        self.not_modified = 0

    async def close(self):
        await self.client.aclose()

    def _host(self, url):
        return urlsplit(url).netloc.lower()

    def _group(self, host):
        # the queue a host belongs to: the whole job system for the slow ones, else the site itself
        for g in SLOW_GROUPS:
            if g in host:
                return g
        return host

    def _host_lock(self, host):
        g = self._group(host)
        if g not in self.host_locks:
            self.host_locks[g] = asyncio.Semaphore(1 if g in SLOW_GROUPS else 2)
        return self.host_locks[g]

    async def allowed(self, url):
        parts = urlsplit(url)
        host = parts.netloc.lower()
        cached = self.robots.get(host)
        if not cached or cached[1] < time.time() - ROBOTS_HOURS * 3600:
            rp = RobotFileParser()
            try:
                async with self.client.stream("GET", f"{parts.scheme}://{host}/robots.txt") as r:
                    robots_text = (await _read_capped(r)).decode(r.encoding or "utf-8", errors="replace")
                self.requests += 1
                # RFC 9309: a 4xx robots.txt means no rules, a 5xx or no answer means stay away for now
                if r.status_code in (429, 503):
                    # robots.txt itself is rate-limited or behind a bot check: the site is busy, which is not
                    # the same as "no rules", so nothing is cached and nothing else is fetched for now
                    raise Blocked(self._back_off(self._group(host), host, r, robots_text))
                if 400 <= r.status_code < 500:
                    rp.parse([])
                elif r.status_code >= 500:
                    rp.parse(["User-agent: *", "Disallow: /"])
                else:
                    rp.parse(robots_text.splitlines())
            except httpx.HTTPError as e:
                log.info("robots.txt for %s failed (%s), skipping the site this time", host, type(e).__name__)
                rp.parse(["User-agent: *", "Disallow: /"])
            cached = (rp, time.time())
            self.robots[host] = cached
        return cached[0].can_fetch(USER_AGENT, url)

    async def request(self, method, url, conditional=True, **kwargs):
        host = self._host(url)
        group = self._group(host)
        if self.backoff_until.get(group, 0) > time.time():
            raise Blocked(f"{group} asked us to slow down, waiting until it says we can")
        if not url.startswith(KEYED_APIS) and not await self.allowed(url):
            raise Disallowed(f"robots.txt disallows {url}")
        headers = dict(kwargs.pop("headers", {}) or {})
        cache_key = method + " " + url
        old = self.validators.get(cache_key) if conditional and method == "GET" else None
        if old:
            if old.get("etag"):
                headers["If-None-Match"] = old["etag"]
            if old.get("last_modified"):
                headers["If-Modified-Since"] = old["last_modified"]
        async with self.total, self._host_lock(host):
            if group in SLOW_GROUPS:
                gap = SLOW_GROUPS[group] - (time.time() - self.host_last.get(group, 0))
                if gap > 0:
                    await asyncio.sleep(gap)
                if self.backoff_until.get(group, 0) > time.time():
                    raise Blocked(f"{group} asked us to slow down, waiting until it says we can")
            start = time.perf_counter()
            async with self.client.stream(method, url, headers=headers, **kwargs) as r:
                content = await _read_capped(r)
            self.host_last[group] = time.time()
            self.requests += 1
        ms = int((time.perf_counter() - start) * 1000)
        text = content.decode(r.encoding or "utf-8", errors="replace")
        if r.status_code in (429, 503):
            raise Blocked(self._back_off(group, host, r, text))
        if r.status_code == 304:
            self.not_modified += 1
            return Result(str(r.url), 304, headers=r.headers, not_modified=True, ms=ms)
        if conditional and method == "GET" and r.status_code == 200:
            etag, modified = r.headers.get("etag"), r.headers.get("last-modified")
            if etag or modified:
                self.validators[cache_key] = {"etag": etag, "last_modified": modified}
        return Result(str(r.url), r.status_code, text, r.headers, ms=ms)

    def _back_off(self, group, host, r, text=None):
        wait = _retry_after(r.headers.get("retry-after"))
        if looks_like_bot_check(r.text if text is None else text):
            wait = max(wait, BOT_CHECK_WAIT)
            self.backoff_until[group] = time.time() + wait
            return f"{host} is showing a bot check (HTTP {r.status_code}), not getting past it, backing off {wait}s"
        self.backoff_until[group] = time.time() + wait
        return f"{host} returned {r.status_code}, backing off {wait}s"

    async def get(self, url, **kwargs):
        return await self.request("GET", url, **kwargs)

    async def post(self, url, **kwargs):
        return await self.request("POST", url, conditional=False, **kwargs)


class Fresh:
    """The same fetcher (same per-site queues, robots.txt and backoff), but never asks "has it changed?", so a
    one-off check always gets the full feed back rather than a 304."""

    def __init__(self, fetcher):
        self.fetcher = fetcher

    async def get(self, url, **kwargs):
        return await self.fetcher.get(url, **{**kwargs, "conditional": False})

    async def post(self, url, **kwargs):
        return await self.fetcher.post(url, **kwargs)

    async def allowed(self, url):
        return await self.fetcher.allowed(url)


def _retry_after(value):
    try:
        return max(60, min(int(value), 3600))
    except (TypeError, ValueError):
        return 300
