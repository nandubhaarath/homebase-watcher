"""firms.yaml: every employer the tracker watches, one line each, filled in by the detector."""

import copy
import os
import tempfile

import yaml

# the C parser is about ten times faster, when PyYAML was built with it
Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_cache = {}  # path -> (modified time, size, firms)

FIELDS = [
    "name",
    "careers",
    "sector",
    "priority",
    "added",
    "found_via",
    "system",
    "board",
    "region",
    "facets",
    "location_id",
    "search",
    "early_url",
    "detect_error",
    "checked",
]
# what kind of employer each firm is. Jarvis filters "the bank ones" with this
SECTORS = [
    "bank",
    "trading",
    "investment",
    "insurance",
    "market data",
    "fintech",
    "consulting",
    "defence and aerospace",
    "chips and hardware",
    "quantum",
    "AI",
    "security",
    "software",
    "games",
    "betting",
    "media",
    "shops and travel",
    "energy",
    "telecoms",
    "cars and transport",
    "engineering",
    "health and science",
    "public",
]
HEADER = """# Employers the opportunity tracker watches. One line per firm.
# To add one, give a name, careers page and sector (one of SECTORS in app/tracker/firms.py); the detector fills in system and board on the next sweep.
# priority firms are checked every 3 minutes (every 15 on GitHub Actions), the rest hourly.
"""


def load(path):
    """Read once and kept until the file changes. Returns a copy, so callers can change it freely."""
    if not os.path.exists(path):
        return []
    st = os.stat(path)
    hit = _cache.get(str(path))
    if not hit or hit[:2] != (st.st_mtime_ns, st.st_size):
        with open(path, encoding="utf-8") as fh:
            data = yaml.load(fh, Loader=Loader) or []
        hit = (st.st_mtime_ns, st.st_size, [f for f in data if isinstance(f, dict) and f.get("name")])
        _cache[str(path)] = hit
    return copy.deepcopy(hit[2])


def _line(firm):
    ordered = {k: firm[k] for k in FIELDS if firm.get(k) not in (None, "", False, {})}
    ordered.update({k: v for k, v in firm.items() if k not in FIELDS and v not in (None, "", False, {})})
    return "- " + yaml.safe_dump(ordered, default_flow_style=True, sort_keys=False, allow_unicode=True, width=10_000).strip()


def save(path, firms):
    text = HEADER + "\n".join(_line(f) for f in sorted(firms, key=lambda f: f["name"].lower())) + "\n"
    # write then rename, so a crash halfway never leaves a broken file
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def same_firm(a, b):
    norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())
    return norm(a) == norm(b)
