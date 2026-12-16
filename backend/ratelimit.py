"""Request rate limits and login throttling, in memory (the API runs ONE process by design; see deploy/api.Dockerfile).

Enforced when ENV=production or RATE_LIMITS_ENABLED=true:
  * per client IP:   RATE_LIMIT_IP_PER_MIN requests per rolling minute (default 600)
  * per signed-in user (token subject): RATE_LIMIT_USER_PER_MIN (default 300)
  * per client IP and route group (S-07): CPU-heavy or outside-service routes have their own, much smaller budget,
    checked before the general one (ROUTE_BUDGETS below; each can be changed with its env variable)
  /health is exempt. Over a limit: 429 with Retry-After. The client IP is the one Caddy forwards (uvicorn
  --proxy-headers); the API port is never published, so the header cannot be forged from outside.

Login (always on, also on the laptop):
  * per IP: at most LOGIN_IP_MAX_PER_15MIN failed logins per rolling 15 min, then 429 until the window frees;
  * per username: LOGIN_MAX_FAILURES consecutive failures lock the account for LOGIN_LOCKOUT_MINUTES (stored in
    users.failed_logins / locked_until after migration 014, in memory before it). Same 401 text either way, so the
    response does not reveal whether a username exists.
Plan sweeps and V1 screens have their own per-user limits (backend.plan.sweep_jobs, backend.plan.screen_limits).
"""
from __future__ import annotations

import math
import os
import re
import threading
import time
from collections import deque
from typing import Mapping


def _int_env(name: str, default: int, environ: Mapping[str, str] | None = None) -> int:
    try:
        return int((os.environ if environ is None else environ).get(name, default))
    except (TypeError, ValueError):
        return default


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    e = os.environ if environ is None else environ
    return ((e.get("ENV") or "").strip().lower() == "production"
            or (e.get("RATE_LIMITS_ENABLED") or "").strip().lower() in ("1", "true", "yes"))


class SlidingWindow:
    """Counts events per key in a rolling window. hit() returns 0 when allowed, else seconds until allowed."""

    def __init__(self) -> None:
        self._events: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _trim(self, q: deque, now: float, window: float) -> None:
        while q and q[0] <= now - window:
            q.popleft()

    def hit(self, key: str, limit: int, window: float, now: float | None = None, record: bool = True) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._events.setdefault(key, deque())
            self._trim(q, now, window)
            if len(q) >= limit:
                return max(1, math.ceil(q[0] + window - now))
            if record:
                q.append(now)
            if len(self._events) > 50_000:                       # bound memory: drop idle keys
                for k in [k for k, v in self._events.items() if not v][:10_000]:
                    self._events.pop(k, None)
            return 0

    def count(self, key: str, window: float, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._events.get(key)
            if not q:
                return 0
            self._trim(q, now, window)
            return len(q)

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)


requests_window = SlidingWindow()
login_failures_by_ip = SlidingWindow()
EXEMPT_PATHS = ("/health",)


def token_subject(authorization: str | None) -> str | None:
    """The bearer token's subject if the signature verifies, else None (never raises)."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        import jwt
        from backend.config import resolve_jwt_secret
        payload = jwt.decode(authorization.removeprefix("Bearer ").strip(), resolve_jwt_secret(), algorithms=["HS256"])
        return payload.get("sub")
    except Exception:
        return None


# S-07 route budgets, per client IP per rolling minute. Costs measured on the laptop (docs/internal/step_ops_scratch_report.md
# section 2 and the S-07 timing run; an Ampere A1 core is assumed about 1.5x slower):
#   positions bulk ~0.7-1.2 s on a cache miss (compact 0.05-0.8 s): 60/min, the time scrubber's designed maximum
#     of one request per second (most scrubber requests hit the 60-s bucket cache);
#   orbit details ~2.7-3.1 s each: 12/min (the ISS widget polls every 20 s = 3/min per open tab);
#   look angles ~0.3 s: 30/min;  PDF reports ~0.5 s: 10/min;
#   routes backed by outside services or their cache (APOD, news, weather, launches): 30/min.
ROUTE_BUDGETS: tuple[tuple[str, "re.Pattern[str]", str, int], ...] = (
    ("positions", re.compile(r"^/entities/positions/(bulk|compact)/?$"), "RATE_LIMIT_POSITIONS_PER_MIN", 60),
    ("orbit", re.compile(r"^/entities/(norad/)?\d+/orbit_details/?$"), "RATE_LIMIT_ORBIT_DETAILS_PER_MIN", 12),
    ("lookangle", re.compile(r"^/lookangle/"), "RATE_LIMIT_LOOKANGLE_PER_MIN", 30),
    ("pdf", re.compile(r"^/(reports/|plan/pdf/)"), "RATE_LIMIT_PDF_PER_MIN", 10),
    ("upstream", re.compile(r"^/(public/(apod|space-news)|mission/weather|launches/upcoming)/?$"),
     "RATE_LIMIT_UPSTREAM_PER_MIN", 30),
    # uploads, validations and screen/sweep starts (bodies up to 5 MiB; stored uploads are permanent): 20/min
    ("upload", re.compile(r"^/plan/(trajectories|oem/validate|v2/validate|provided-trajectory/screen|screens|"
                          r"v2/screen|v2/sweeps)/?$"), "RATE_LIMIT_UPLOAD_PER_MIN", 20),
)


def route_budget(path: str, environ=None) -> tuple[str, int] | None:
    for name, pattern, env_name, default in ROUTE_BUDGETS:
        if pattern.match(path):
            return name, _int_env(env_name, default, environ)
    return None


def check_request(path: str, ip: str, authorization: str | None, environ=None, now: float | None = None,
                  browser: str | None = None) -> int:
    """0 when the request may proceed, else Retry-After seconds. `browser` (AUTH_MODE=open): the anonymous
    browser's owner key, limited like a signed-in user (RATE_LIMIT_USER_PER_MIN); tokens are then ignored."""
    if not enabled(environ) or path in EXEMPT_PATHS:
        return 0
    budget = route_budget(path, environ)
    if budget:
        wait = requests_window.hit(f"route:{budget[0]}:{ip}", budget[1], 60.0, now)
        if wait:
            return wait
    wait = requests_window.hit("ip:" + ip, _int_env("RATE_LIMIT_IP_PER_MIN", 600, environ), 60.0, now)
    if wait:
        return wait
    sub = browser if browser else token_subject(authorization)
    if sub:
        return requests_window.hit("user:" + sub, _int_env("RATE_LIMIT_USER_PER_MIN", 300, environ), 60.0, now)
    return 0


# ------------------------------------------------------------------ login throttling
LOGIN_IP_WINDOW_S = 15 * 60


def login_ip_blocked(ip: str, environ=None, now: float | None = None) -> int:
    limit = _int_env("LOGIN_IP_MAX_PER_15MIN", 30, environ)
    return login_failures_by_ip.hit("login:" + ip, limit, LOGIN_IP_WINDOW_S, now, record=False)


def record_login_failure_ip(ip: str, now: float | None = None) -> None:
    login_failures_by_ip.hit("login:" + ip, 10 ** 9, LOGIN_IP_WINDOW_S, now)


def lockout_policy(environ=None) -> tuple[int, int]:
    return _int_env("LOGIN_MAX_FAILURES", 5, environ), _int_env("LOGIN_LOCKOUT_MINUTES", 15, environ)


class MemoryLockouts:
    """Per-username lockout for databases without migration 014 (the laptop)."""

    def __init__(self) -> None:
        self._state: dict[str, tuple[int, float]] = {}          # username -> (failures, locked_until monotonic)
        self._lock = threading.Lock()

    def locked_for(self, username: str, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            _, until = self._state.get(username, (0, 0.0))
            return max(0, math.ceil(until - now))

    def failure(self, username: str, environ=None, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        max_fail, minutes = lockout_policy(environ)
        with self._lock:
            n, until = self._state.get(username, (0, 0.0))
            n += 1
            if n >= max_fail:
                self._state[username] = (0, now + minutes * 60)
            else:
                self._state[username] = (n, until)

    def success(self, username: str) -> None:
        with self._lock:
            self._state.pop(username, None)


memory_lockouts = MemoryLockouts()
