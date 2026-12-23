"""Runs the whole watcher against a recorded Greenhouse feed, with stand-ins for the network only."""
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import run  # noqa: E402
from tracker import fetch, firms  # noqa: E402

FEED = json.loads((ROOT / "tests" / "fixtures" / "greenhouse.json").read_text(encoding="utf-8"))
FIRM = {"name": "Example Firm", "system": "greenhouse", "board": "example", "priority": True}


def job(number, title="Software Engineer Placement 2027"):
    # a real job from the recorded feed, with a different number and title
    return {**FEED["jobs"][0], "id": number, "title": title, "location": {"name": "London"},
            "absolute_url": f"https://example.com/jobs/{number}"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = {"jobs": [job(1)], "sent": [], "telegram_ok": True}

    def answer(request):
        if request.url.host == "api.telegram.org":
            if not w["telegram_ok"]:
                return httpx.Response(502)
            w["sent"].append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json={"jobs": w["jobs"]})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(answer)}))

    async def public(url):
        return None
    monkeypatch.setattr(fetch, "check_public", public)
    monkeypatch.setattr(firms, "load", lambda path: [dict(FIRM)])
    monkeypatch.setattr(run, "STATE", tmp_path / "state")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.delenv("LAPTOP_SEEN", raising=False)
    monkeypatch.delenv("GRAD_YEAR", raising=False)

    def go():
        # make every firm due again, as if an hour had passed
        checked = run.load("firms.json", {})
        for state in checked.values():
            state["at"] = 0
        run.save("firms.json", checked)
        asyncio.run(run.main())
    w["run"] = go
    return w


def test_the_first_look_sends_nothing_then_only_new_listings_are_sent_once(world):
    world["run"]()
    assert world["sent"] == []
    world["jobs"].append(job(2))
    world["run"]()
    world["run"]()
    message, = world["sent"]
    assert "Example Firm – Software Engineer Placement 2027 – Placement" in message["text"]
    assert message["reply_markup"]["inline_keyboard"][0][0]["url"] == "https://example.com/jobs/2"
    # the laptop reads this file; it holds the day and nothing more exact, because it's public
    assert run.load("alerted.json", None) == {"greenhouse:example:2": time.strftime("%Y-%m-%d")}


def test_nothing_is_sent_while_the_laptop_is_on(world, monkeypatch, capsys):
    world["run"]()
    world["jobs"].append(job(2))
    monkeypatch.setenv("LAPTOP_SEEN", str(int(time.time()) - 60))
    world["run"]()
    # the laptop dealt with that one, so it isn't sent later either
    monkeypatch.setenv("LAPTOP_SEEN", "off")
    world["run"]()
    assert world["sent"] == []
    world["jobs"].append(job(3))
    world["run"]()
    assert len(world["sent"]) == 1
    printed = capsys.readouterr().out.lower()
    assert "laptop" not in printed and "sent" not in printed and "example firm" not in printed


def test_a_listing_telegram_refused_is_sent_next_time(world, capsys):
    world["run"]()
    world["jobs"].append(job(2))
    world["telegram_ok"] = False
    world["run"]()
    assert run.load("alerted.json", None) == {}
    world["telegram_ok"] = True
    world["run"]()
    world["run"]()
    assert len(world["sent"]) == 1
    assert "test-token" not in capsys.readouterr().out


def test_roles_the_app_hides_are_not_sent(world):
    world["run"]()
    world["jobs"] += [job(2, "Marketing Internship 2027"), job(3, "Senior Software Engineer"),
                      job(4, "Hardware Design Placement 2027"), job(5, "Cyber Security Internship 2027")]
    world["run"]()
    assert world["sent"] == []


def test_many_at_once_make_one_message(world):
    world["run"]()
    world["jobs"] += [job(n, f"Software Engineer Placement 2027 team {n}") for n in range(2, 9)]
    world["run"]()
    message, = world["sent"]
    assert message["text"].count("https://example.com/jobs/") == 7
    assert len(run.load("alerted.json", None)) == 7


def test_the_graduation_year_secret_is_used(world, monkeypatch):
    world["run"]()
    ad = {**job(2), "content": "You will write software in Python. You must graduate in 2027."}
    world["jobs"].append(ad)
    monkeypatch.setenv("GRAD_YEAR", "2031")
    world["run"]()
    assert world["sent"] == []
