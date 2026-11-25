"""Common names for catalogue objects whose SATCAT name differs (Step 14). Owner limit: 15 entries.

Applied only when the WHOLE object name a question asks about (after "tell me about", "what is", ...)
equals an alias, after normalisation (lower case, punctuation to spaces). Never a substring match, so
"the Chinese space station" cannot fall through to the ISS. Each target was checked against the live
catalogue on 2026-11-25.
"""
from __future__ import annotations

import re

OBJECT_ALIASES: dict[str, int] = {
    "hubble": 20580,                          # HST
    "hubble space telescope": 20580,
    "space station": 25544,                   # ISS (ZARYA)
    "international space station": 25544,
    "tiangong": 48274,                        # CSS (TIANHE), core module of the current station
    "tiangong space station": 48274,
    "chinese space station": 48274,
    "webb": 50463,                            # JWST
    "james webb space telescope": 50463,
    "chandra": 25867,                         # CXO
    "chandra x ray observatory": 25867,
    "fermi": 33053,                           # FGRST (GLAST)
    "fermi gamma ray space telescope": 33053,
}
MAX_ALIASES = 15


def _key(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    if words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def alias_norad_id(name: str | None) -> int | None:
    """NORAD id for an exact alias, else None. Pure."""
    return OBJECT_ALIASES.get(_key(name or ""))
