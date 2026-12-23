"""Reads filters.toml, which says which kinds of role are worth a message."""
import tomllib
from pathlib import Path

with open(Path(__file__).resolve().parent.parent / "filters.toml", "rb") as fh:
    _filters = tomllib.load(fh)


def setting(section, key, default=None):
    return _filters.get(section, {}).get(key, default)
