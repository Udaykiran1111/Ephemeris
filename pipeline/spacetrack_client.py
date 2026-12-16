"""Space-Track.org GP client (Step 15). OFFLINE-BUILT: no live request has been made with it.

Rules enforced here (owner-supplied User Agreement and API Use Guidelines, docs/internal/step14_spacetrack_plan.md):

* GP queries only at UTC minutes 10-20 or 40-50, and at most once per hour (`check_timing`);
  outside that the call is refused before any connection is opened.
* One data query per call: login (POST form body) -> one GET -> logout. No retry.
* Credentials come from the environment (SPACETRACK_USER, SPACETRACK_PASSWORD) only at login, travel
  only in the POST form body, and never appear in a URL, log line, ledger row, report or exception text
  (`redact`, `RedactingFilter`). Missing credentials fail closed.
* Kill switch SPACETRACK_ENABLED (default false): when not exactly "true" nothing is sent.
* Outcome classes: login failure / 401 / 403 / 429 / rate-limit text -> HALT (never retried, so a bad
  password cannot lock the account); 5xx / network / TLS error -> stop this tick only.

The `http_client` is injected (httpx.AsyncClient); tests use httpx.MockTransport and never reach the network.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from urllib.parse import quote, quote_plus

BASE_URL = "https://www.space-track.org"
LOGIN_PATH = "/ajaxauth/login"
LOGOUT_PATH = "/ajaxauth/logout"
# Documented full-catalogue GP query (API Use Guidelines): current, not decayed, epoch within 10 days.
GP_FULL_PATH = "/basicspacedata/query/class/gp/decay_date/null-val/epoch/%3Enow-10/format/json"
USER_AGENT = "Ephemeris/0.3 (orbital-awareness research prototype; python-httpx)"
REQUEST_TIMEOUT_SEC = 120
ENV_ENABLED = "SPACETRACK_ENABLED"
ENV_USER = "SPACETRACK_USER"
ENV_PASSWORD = "SPACETRACK_PASSWORD"
ALLOWED_MINUTES = (range(10, 21), range(40, 51))       # UTC minute windows, inclusive 10-20 and 40-50
MIN_GP_INTERVAL = timedelta(hours=1)
MESSAGE_LIMIT = 300
HALT_STATUSES = (401, 403, 429)
_RATE_TEXT = re.compile(r"rate limit|too many requests|violat", re.I)


def gp_single_path(norad_id: int) -> str:
    """Tiny test query (one object). Same class and format as the full query."""
    return f"/basicspacedata/query/class/gp/NORAD_CAT_ID/{int(norad_id)}/format/json"


# ---------------------------------------------------------------- credentials and redaction

class CredentialsMissing(RuntimeError):
    pass


@dataclass(frozen=True)
class Credentials:
    user: str = field(repr=False)
    password: str = field(repr=False)

    def __repr__(self) -> str:                       # never shows the values
        return "Credentials(user=***, password=***)"

    __str__ = __repr__

    def secrets(self) -> tuple[str, ...]:
        out: set[str] = set()
        for v in (self.user, self.password):
            if v:
                out |= {v, quote(v, safe=""), quote_plus(v), json.dumps(v)[1:-1]}
        return tuple(sorted(out, key=len, reverse=True))   # longest first: no partial leftovers


def load_credentials(environ: Mapping[str, str] | None = None) -> Credentials:
    env = os.environ if environ is None else environ
    user, password = (env.get(ENV_USER) or "").strip(), (env.get(ENV_PASSWORD) or "").strip()
    if not user or not password:
        missing = [n for n, v in ((ENV_USER, user), (ENV_PASSWORD, password)) if not v]
        raise CredentialsMissing(f"Space-Track credentials not set: {', '.join(missing)}")   # names only
    return Credentials(user, password)


def redact(text: Any, creds: Credentials | None, limit: int = MESSAGE_LIMIT) -> str:
    """Replace every form of both credential values with *** and cut to `limit` characters.
    Redaction happens before truncation so a value split by the cut can never survive."""
    s = "" if text is None else str(text)
    if creds is not None:
        for secret in creds.secrets():
            if len(secret) >= 1:
                s = s.replace(secret, "***")
    return s[:limit]


class RedactingFilter(logging.Filter):
    """Attach to the httpx / pipeline loggers while a Space-Track call runs."""

    def __init__(self, creds: Credentials):
        super().__init__()
        self._creds = creds

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage(), self._creds, limit=10_000)
        record.args = None
        return True


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(ENV_ENABLED) or "").strip().lower() == "true"


# ---------------------------------------------------------------- timing guard

class TimingRefused(RuntimeError):
    pass


def in_window(now: datetime) -> bool:
    m = now.astimezone(timezone.utc).minute
    return any(m in w for w in ALLOWED_MINUTES)


def check_timing(now: datetime, last_gp_query_at: datetime | None) -> None:
    """Raise TimingRefused unless `now` is inside a UTC window and >= 1 h after the last GP query
    (any outcome counts as a query once a connection was attempted). Pure."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if not in_window(now):
        raise TimingRefused(f"UTC minute {now.astimezone(timezone.utc).minute:02d} is outside 10-20 / 40-50")
    if last_gp_query_at is not None and now - last_gp_query_at < MIN_GP_INTERVAL:
        nxt = last_gp_query_at + MIN_GP_INTERVAL
        raise TimingRefused(f"last GP query {last_gp_query_at:%H:%M} UTC; next allowed after {nxt:%H:%M} UTC")


# ---------------------------------------------------------------- one call

@dataclass
class STResult:
    status: str                      # success | empty | login_failed | http_error | parse_error | failed | refused | disabled
    halt: bool = False               # True: scheduler must halt (403/429/401/login failure/rate-limit text)
    http_status: int | None = None
    url: str | None = None           # data-query URL (never contains credentials)
    records: list[dict] = field(default_factory=list)
    message: str | None = None       # already redacted
    calls: list[dict] = field(default_factory=list)   # [{"step","status"}], no bodies
    bytes: int = 0


def _classify(resp_status: int, body: str, creds: Credentials, url: str) -> STResult:
    if resp_status in HALT_STATUSES or _RATE_TEXT.search(body or ""):
        return STResult("http_error", True, resp_status, url, message=redact(body.strip(), creds) or None)
    if resp_status != 200:
        return STResult("http_error", False, resp_status, url, message=redact(body.strip(), creds) or None)
    text = (body or "").strip()
    if not text:
        return STResult("empty", False, resp_status, url, message="empty body")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return STResult("parse_error", False, resp_status, url, message=redact(text, creds))
    if isinstance(data, dict) and "error" in {k.lower() for k in data}:
        return STResult("http_error", bool(_RATE_TEXT.search(text)), resp_status, url, message=redact(text, creds))
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        return STResult("parse_error", False, resp_status, url, message="JSON root is not a list of objects")
    if not data:
        return STResult("empty", False, resp_status, url, message="zero records")
    return STResult("success", False, resp_status, url, records=data)


def _login_failed(status: int, body: str) -> bool:
    if status != 200:
        return True
    text = (body or "").strip()
    if not text or text in ('""', "''"):
        return False                                 # Space-Track answers a good login with an empty string
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return True
    return isinstance(data, dict) and str(data.get("Login", "")).lower() == "failed"


async def fetch_gp(http_client: Any, *, path: str = GP_FULL_PATH, now: datetime | None = None,
                   last_gp_query_at: datetime | None = None, environ: Mapping[str, str] | None = None) -> STResult:
    """Login -> one GET `path` -> logout. Every refusal happens before a connection is opened."""
    now = now or datetime.now(timezone.utc)
    url = BASE_URL + path
    if not enabled(environ):
        return STResult("disabled", message=f"kill switch: {ENV_ENABLED} is not 'true'")
    try:
        check_timing(now, last_gp_query_at)
    except TimingRefused as exc:
        return STResult("refused", message=f"timing guard: {exc}")
    try:
        creds = load_credentials(environ)
    except CredentialsMissing as exc:
        return STResult("failed", True, message=str(exc))

    filt = RedactingFilter(creds)
    loggers = [logging.getLogger(n) for n in ("httpx", "httpcore", "pipeline")]
    for lg in loggers:
        lg.addFilter(filt)
    headers = {"User-Agent": USER_AGENT}
    calls: list[dict] = []
    logged_in = False
    try:
        try:
            r = await http_client.post(BASE_URL + LOGIN_PATH, data={"identity": creds.user, "password": creds.password},
                                       headers=headers, timeout=REQUEST_TIMEOUT_SEC)
        except Exception as exc:
            calls.append({"step": "login", "status": None})
            return STResult("http_error", False, None, url, message=redact(f"login: {type(exc).__name__}: {exc}", creds),
                            calls=calls)
        calls.append({"step": "login", "status": r.status_code})
        if r.status_code >= 500:
            return STResult("http_error", False, r.status_code, url, message="login: server error", calls=calls)
        if _login_failed(r.status_code, r.text):
            return STResult("login_failed", True, r.status_code, url, message="login failed", calls=calls)
        logged_in = True
        try:
            q = await http_client.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SEC)
        except Exception as exc:
            calls.append({"step": "query", "status": None})
            return STResult("http_error", False, None, url, message=redact(f"{type(exc).__name__}: {exc}", creds),
                            calls=calls)
        calls.append({"step": "query", "status": q.status_code})
        res = _classify(q.status_code, q.text, creds, url)
        res.calls, res.bytes = calls, len(q.content or b"")
        return res
    finally:
        if logged_in:
            try:
                lo = await http_client.get(BASE_URL + LOGOUT_PATH, headers=headers, timeout=30)
                calls.append({"step": "logout", "status": lo.status_code})
            except Exception:
                calls.append({"step": "logout", "status": None})
        for lg in loggers:
            lg.removeFilter(filt)
