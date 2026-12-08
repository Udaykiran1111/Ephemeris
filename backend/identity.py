"""Who is asking: a signed-in account (AUTH_MODE=login) or an anonymous browser (AUTH_MODE=open).

AUTH_MODE
  open   the public deployment (default when ENV=production): no accounts, no sign-in. Each browser gets a random
         128-bit id in an HttpOnly, SameSite=Lax cookie (Secure unless COOKIE_SECURE=false). The id is never stored:
         the database only sees its owner key "b:" + the first 32 hex digits of SHA-256(id). That key scopes saved
         screens and sweeps, personal cases and personal alert marks (visitor_alert_marks, migration 015).
         Bearer tokens are ignored, the login route answers 404, and the Space-Track owner scope is unreachable.
  login  local use (default otherwise): the existing JWT accounts; the owner login works only here.

The browser id carries no personal data. A visitor who clears cookies gets a new id and loses access to their
saved items; per-IP limits still apply (backend.ratelimit).
"""
from __future__ import annotations

import contextvars
import hashlib
import os
import re
import secrets
from typing import Mapping

COOKIE = "eph_bid"
COOKIE_MAX_AGE_S = 180 * 24 * 3600
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")          # secrets.token_urlsafe(16): 128 random bits

_current: contextvars.ContextVar[dict | None] = contextvars.ContextVar("ephemeris_visitor", default=None)


def auth_mode(environ: Mapping[str, str] | None = None) -> str:
    e = os.environ if environ is None else environ
    mode = (e.get("AUTH_MODE") or "").strip().lower()
    if mode in ("open", "login"):
        return mode
    return "open" if (e.get("ENV") or "").strip().lower() == "production" else "login"


def is_open(environ: Mapping[str, str] | None = None) -> bool:
    return auth_mode(environ) == "open"


def new_browser_id() -> str:
    return secrets.token_urlsafe(16)


def valid_browser_id(value: str | None) -> bool:
    return isinstance(value, str) and bool(_ID_RE.match(value))


def owner_key(browser_id: str) -> str:
    return "b:" + hashlib.sha256(browser_id.encode()).hexdigest()[:32]


def is_visitor_key(name: str | None) -> bool:
    return isinstance(name, str) and name.startswith("b:")


def current_visitor() -> dict | None:
    """{"owner": "b:…", "ip": "…"} for the request being served in open mode, else None."""
    return _current.get()


def current_owner() -> str | None:
    v = _current.get()
    return v["owner"] if v else None


def cookie_header(browser_id: str, environ: Mapping[str, str] | None = None) -> str:
    e = os.environ if environ is None else environ
    secure = (e.get("COOKIE_SECURE") or "true").strip().lower() not in ("0", "false", "no")
    return (f"{COOKIE}={browser_id}; Path=/; Max-Age={COOKIE_MAX_AGE_S}; HttpOnly; SameSite=Lax"
            + ("; Secure" if secure else ""))


def _cookie_from_scope(scope: dict) -> str | None:
    for k, v in scope.get("headers") or ():
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE:
                    return val
    return None


class VisitorMiddleware:
    """ASGI middleware (open mode only): read or assign the browser id, expose it for this request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not is_open():
            await self.app(scope, receive, send)
            return
        bid = _cookie_from_scope(scope)
        fresh = not valid_browser_id(bid)
        if fresh:
            bid = new_browser_id()
        client = scope.get("client")
        token = _current.set({"owner": owner_key(bid), "ip": client[0] if client else "unknown", "browser_id": bid})

        async def send_with_cookie(message):
            if fresh and message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.append((b"set-cookie", cookie_header(bid).encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)
        try:
            await self.app(scope, receive, send_with_cookie)
        finally:
            _current.reset(token)
