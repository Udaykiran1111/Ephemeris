"""Daily caps on external LLM (Gemini) requests: one for the whole site, one per user (UTC day).

  ASSISTANT_DAILY_CAP        LLM requests per UTC day for the site (default 200; 0 = never call the LLM)
  ASSISTANT_USER_DAILY_CAP   LLM requests per UTC day per user (default 25)

One question can take several model requests (tool rounds, at most 6); every request counts. Before each request
the runner reserves one unit for the site and for the user; when either cap is reached the question is answered by
the offline curated-record path instead, and the response says so (`assistant_quota`). The API key stays in the
environment (GEMINI_API_KEY) and never appears in a response, a log line or this state.

State: a small JSON file in EPHEMERIS_STATE_DIR (the `state` volume on the VM), so a restart does not reset the
day's counters; in memory when the directory is unset or not writable. One API process (see deploy/api.Dockerfile).
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

STATE_FILE = "assistant_quota.json"
_lock = threading.Lock()
_mem: dict = {}


class QuotaExhausted(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def caps(environ=None) -> tuple[int, int]:
    e = os.environ if environ is None else environ

    def num(name, default):
        try:
            return max(0, int(e.get(name, default)))
        except (TypeError, ValueError):
            return default
    return num("ASSISTANT_DAILY_CAP", 200), num("ASSISTANT_USER_DAILY_CAP", 25)


def _today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _path() -> Path | None:
    d = os.environ.get("EPHEMERIS_STATE_DIR")
    return Path(d) / STATE_FILE if d else None


def _load(day: str) -> dict:
    p = _path()
    data = None
    if p is not None:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
    if data is None:
        data = dict(_mem)
    if data.get("day") != day:
        data = {"day": day, "site": 0, "users": {}}
    return data


def _save(data: dict) -> None:
    _mem.clear()
    _mem.update(data)
    p = _path()
    if p is None:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass                                       # memory still holds the counts


def snapshot(user: str | None, now: datetime | None = None, environ=None) -> dict:
    site_cap, user_cap = caps(environ)
    with _lock:
        data = _load(_today(now))
    return {"day_utc": data["day"], "site_used": data["site"], "site_cap": site_cap,
            "user_used": data["users"].get(user or "anonymous", 0), "user_cap": user_cap}


def reserve(user: str | None, now: datetime | None = None, environ=None) -> None:
    """Count one LLM request, or raise QuotaExhausted (nothing counted) when a cap is reached."""
    site_cap, user_cap = caps(environ)
    key = user or "anonymous"
    with _lock:
        data = _load(_today(now))
        if data["site"] >= site_cap:
            raise QuotaExhausted("site_daily_cap")
        if data["users"].get(key, 0) >= user_cap:
            raise QuotaExhausted("user_daily_cap")
        data["site"] += 1
        data["users"][key] = data["users"].get(key, 0) + 1
        _save(data)


def reset_for_tests() -> None:
    with _lock:
        _mem.clear()
