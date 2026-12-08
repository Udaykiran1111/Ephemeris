"""Server-side cache for public routes that call outside services (security audit S-06).

NASA APOD, the Spaceflight News API, Open-Meteo weather and the upcoming-launches list are fetched at most once
per PUBLIC_UPSTREAM_TTL_S (default 900 s = 15 min) per key, however many page views there are:

* a fresh entry is served from memory, with no outside request;
* an expired entry is refreshed by ONE request (concurrent callers wait for it: single flight);
* when the refresh fails, the last good value is served (state "stale-cache") and the next attempt waits
  FAILURE_BACKOFF_S, so a down upstream is not hit on every page view either;
* with no good value ever, the caller's "unavailable" answer is used.

ENABLE_PUBLIC_UPSTREAM=false (production switch) turns every outside call off: the routes answer "unavailable"
without any request. The upcoming-launches list reads the database, not an outside service, so it is cached
but never switched off.

State is in process memory and bounded (MAX_KEYS, oldest dropped first).
"""
from __future__ import annotations

import asyncio
import os
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

DEFAULT_TTL_S = 900.0
FAILURE_BACKOFF_S = 60.0
MAX_KEYS = 256

_entries: "OrderedDict[str, dict]" = OrderedDict()   # key -> {"data", "fetched_at", "good_until", "retry_at"}
_locks: dict[str, asyncio.Lock] = {}


def upstream_enabled(environ=None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get("ENABLE_PUBLIC_UPSTREAM", "true").strip().lower() not in ("0", "false", "no", "off"))


def ttl_seconds(environ=None) -> float:
    env = os.environ if environ is None else environ
    try:
        return max(1.0, float(env.get("PUBLIC_UPSTREAM_TTL_S", DEFAULT_TTL_S)))
    except ValueError:
        return DEFAULT_TTL_S


def clear() -> None:
    _entries.clear()
    _locks.clear()


def _store(key: str, entry: dict) -> None:
    _entries[key] = entry
    _entries.move_to_end(key)
    while len(_entries) > MAX_KEYS:
        old, _ = _entries.popitem(last=False)
        _locks.pop(old, None)


async def get(key: str, fetch: Callable[[], Awaitable[Any]], *, now: Callable[[], float] = time.monotonic,
              outside: bool = True) -> tuple[Any, str, str | None]:
    """(data, state, fetched_at). state: "fresh" (fetched now), "cached", "stale-cache" or "unavailable"
    (data None). `outside` marks a fetch that calls an outside service (subject to ENABLE_PUBLIC_UPSTREAM)."""
    if outside and not upstream_enabled():
        return None, "unavailable", None
    entry = _entries.get(key)
    if entry and now() < entry["good_until"]:
        return entry["data"], "cached", entry["fetched_at"]
    if entry and entry.get("retry_at") and now() < entry["retry_at"]:
        return _stale(entry)
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        entry = _entries.get(key)                        # another caller may have refreshed it meanwhile
        if entry and now() < entry["good_until"]:
            return entry["data"], "cached", entry["fetched_at"]
        if entry and entry.get("retry_at") and now() < entry["retry_at"]:
            return _stale(entry)
        try:
            data = await fetch()
        except Exception as exc:                         # upstream down, timeout, rate limit, bad payload
            print(f"[upstream] {key.split(':')[0]} failed: {type(exc).__name__}")
            failed = dict(entry) if entry else {"data": None, "fetched_at": None, "good_until": 0.0}
            failed["retry_at"] = now() + FAILURE_BACKOFF_S
            _store(key, failed)
            return _stale(failed)
        fetched_at = datetime.now(timezone.utc).isoformat()
        _store(key, {"data": data, "fetched_at": fetched_at, "good_until": now() + ttl_seconds(), "retry_at": None})
        return data, "fresh", fetched_at


def _stale(entry: dict) -> tuple[Any, str, str | None]:
    if entry.get("fetched_at") is None:
        return None, "unavailable", None
    return entry["data"], "stale-cache", entry["fetched_at"]


def fallback_headers(state: str, fetched_at: str | None) -> dict:
    """Headers for a non-fresh answer (the existing X-Ephemeris-Fallback contract; "cached" adds only the age)."""
    h: dict[str, str] = {}
    if state in ("stale-cache", "unavailable"):
        h["X-Ephemeris-Fallback"] = state
    if fetched_at and state != "fresh":
        h["X-Ephemeris-Fetched-At"] = fetched_at
    return h
