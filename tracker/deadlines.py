"""Finds the closing date in a job ad, and whether it's rolling recruitment."""

import re
from datetime import date, timedelta

MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9

MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
YEAR = r"(\d{4})"
WEEKDAY = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
DATE_FORMS = [
    ("dmy", rf"{WEEKDAY}{DAY}\s+(?:of\s+)?{MONTH}\.?,?\s+{YEAR}"),
    ("mdy", rf"{WEEKDAY}{MONTH}\.?\s+{DAY},?\s+{YEAR}"),
    ("iso", r"(\d{4})-(\d{2})-(\d{2})"),
    ("num", r"(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})"),
    ("dm", rf"{WEEKDAY}{DAY}\s+(?:of\s+)?{MONTH}\b"),
    ("md", rf"{WEEKDAY}{MONTH}\.?\s+{DAY}\b"),
]
DEADLINE_WORDS = re.compile(
    r"(?i)(closing date|deadline|applications? (?:will )?close|closes? on|close on|apply (?:by|before)|"
    r"submit (?:your application|applications?) by|application window closes|open until|accepting applications until|"
    r"no later than|closes?:)"
)
ROLLING = re.compile(
    r"(?i)(rolling (?:basis|recruitment|applications?|deadline)|on a rolling|reviewed? (?:applications )?as (?:they are |they're )?received|"
    r"(?:may|might|will|could) close (?:early|before)|close (?:the (?:role|vacancy|position) )?early|apply early|"
    r"early applications? (?:is|are) (?:strongly )?(?:encouraged|advised|recommended)|"
    r"reserve the right to close|once (?:we have|we've) (?:received )?(?:enough|sufficient)|as soon as possible to avoid)"
)


def _make(kind, g, ref):
    try:
        if kind == "dmy":
            return date(int(g[2]), MONTHS[g[1].lower()[:3]], int(g[0]))
        if kind == "mdy":
            return date(int(g[2]), MONTHS[g[0].lower()[:3]], int(g[1]))
        if kind == "iso":
            return date(int(g[0]), int(g[1]), int(g[2]))
        if kind == "num":
            y = int(g[2])
            y = y + 2000 if y < 100 else y
            return date(y, int(g[1]), int(g[0]))  # UK order: day/month/year
        if kind in ("dm", "md"):
            day, month = (g[0], g[1]) if kind == "dm" else (g[1], g[0])
            d = date(ref.year, MONTHS[month.lower()[:3]], int(day))
            # no year given: it's the next time that date comes round
            return d if d >= ref else date(ref.year + 1, d.month, d.day)
    except (ValueError, KeyError):
        return None
    return None


def first_date(text, ref):
    best = None
    for kind, pattern in DATE_FORMS:
        for m in re.finditer(pattern, text, re.I):
            d = _make(kind, m.groups(), ref)
            if d and (best is None or m.start() < best[0]):
                best = (m.start(), d)
        if best:
            # a full date wins over a partial one found later in the same snippet
            if kind in ("dmy", "mdy", "iso", "num"):
                return best[1]
    return best[1] if best else None


def find_deadline(text, ref=None):
    """The closing date the ad states, or None. ref is the date it was published (or today)."""
    ref = ref or date.today()
    if not text:
        return None
    found = []
    for m in DEADLINE_WORDS.finditer(text):
        snippet = text[m.end() : m.end() + 80]
        d = first_date(snippet, ref)
        # a closing date years away, or long before the ad was posted, is something else (a start date, a typo)
        if d and ref - timedelta(days=365) <= d <= date(ref.year + 2, 12, 31):
            found.append(d)
    return min(found) if found else None


NEAR_CLOSING = re.compile(r"(?i)clos|deadline|apply (?:by|before)|until|no later than|submit|due")


def said_as_deadline(d, text, ref=None):
    """True if the ad mentions date d right after closing words ("applications close on 9 Jan"), so a date the
    local AI picked out isn't really a start date or the programme's dates ("30 March - 17 September")."""
    ref = ref or date.today()
    for kind, pattern in DATE_FORMS:
        for m in re.finditer(pattern, text or "", re.I):
            if _make(kind, m.groups(), ref) == d and NEAR_CLOSING.search(text[max(0, m.start() - 60) : m.start()]):
                return True
    return False


def is_rolling(text):
    return bool(text and ROLLING.search(text))
