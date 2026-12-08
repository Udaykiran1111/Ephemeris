"""Production hardening for the public VM (ENV=production). Laptop development is unchanged.

Startup refuses (backend.main lifespan) when ENV=production and any of these holds:
  * SEED_DEMO_DATA is true, or EPHEMERIS_ALLOW_DEV_JWT_SECRET is set;
  * JWT_SECRET is missing, a placeholder, or weaker than 32 random bytes (see jwt_secret_problem);
  * EPHEMERIS_DEPLOYMENT is not "public" (so the Space-Track / owner-scope deployment check always runs);
  * PUBLIC_ORIGIN (https://$DOMAIN, set by the compose file) is missing;
  * a known demo account (alice, bob, _timing_test) exists, or migration 014 (account columns) is missing.
Also in production: /docs, /redoc and /openapi.json are not served; CORS allows only PUBLIC_ORIGIN; disabled
accounts' tokens stop working; request rate limits apply (backend.ratelimit).
"""
from __future__ import annotations

import base64
import binascii
import os
import re
from typing import Any, Mapping

DEMO_USERNAMES = ("alice", "bob", "_timing_test")
MIN_SECRET_BYTES = 32


def env(environ: Mapping[str, str] | None = None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def is_production(environ: Mapping[str, str] | None = None) -> bool:
    return (env(environ).get("ENV") or "").strip().lower() == "production"


def _truthy(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "on")


def jwt_secret_problem(secret: str | None) -> str | None:
    """None when the secret carries at least 32 random bytes, else why not. Accepted forms: 64+ hex characters,
    or base64/urlsafe-base64 decoding to 32+ bytes (`openssl rand -base64 48`), or any 43+ character string with
    at least 20 distinct characters. Placeholders and repeated patterns are refused."""
    s = (secret or "").strip()
    if not s:
        return "JWT_SECRET is not set"
    from backend.config import _PLACEHOLDER_SECRETS
    if s.lower() in _PLACEHOLDER_SECRETS or "change" in s.lower() or "example" in s.lower():
        return "JWT_SECRET is a placeholder"
    if len(set(s)) < 12:
        return "JWT_SECRET has too few distinct characters to be random"
    if re.fullmatch(r"[0-9a-fA-F]+", s):
        return None if len(s) >= 2 * MIN_SECRET_BYTES else f"JWT_SECRET (hex) is shorter than {2 * MIN_SECRET_BYTES} characters"
    for decode in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            raw = decode(s + "=" * (-len(s) % 4))
        except (binascii.Error, ValueError):
            continue
        if len(raw) >= MIN_SECRET_BYTES:
            return None
    if len(s) >= 43 and len(set(s)) >= 20:
        return None
    return f"JWT_SECRET is weaker than {MIN_SECRET_BYTES} random bytes (use: openssl rand -base64 48)"


def env_refusals(environ: Mapping[str, str] | None = None) -> list[str]:
    """Settings-only reasons a production start must be refused (empty = OK or not production)."""
    e = env(environ)
    if not is_production(e):
        return []
    out = []
    if _truthy(e.get("SEED_DEMO_DATA")):
        out.append("SEED_DEMO_DATA is true (demo seeding is never allowed in production)")
    if _truthy(e.get("EPHEMERIS_ALLOW_DEV_JWT_SECRET")):
        out.append("EPHEMERIS_ALLOW_DEV_JWT_SECRET is set")
    problem = jwt_secret_problem(e.get("JWT_SECRET"))
    if problem:
        out.append(problem)
    if (e.get("EPHEMERIS_DEPLOYMENT") or "").strip().lower() != "public":
        out.append("EPHEMERIS_DEPLOYMENT must be 'public' in production")
    if not (e.get("PUBLIC_ORIGIN") or "").startswith("https://"):
        out.append("PUBLIC_ORIGIN (https://$DOMAIN) is not set")
    from backend.identity import auth_mode
    if auth_mode(e) == "open" and (e.get("COOKIE_SECURE") or "true").strip().lower() in ("0", "false", "no"):
        out.append("COOKIE_SECURE=false: the browser-id cookie must be Secure in production")
    return out


async def db_refusals(conn: Any, environ: Mapping[str, str] | None = None) -> list[str]:
    if not is_production(environ):
        return []
    out = []
    demo = await conn.fetch("SELECT username FROM users WHERE username = ANY($1::text[])", list(DEMO_USERNAMES))
    if demo:
        out.append("demo account(s) present: " + ", ".join(sorted(r["username"] for r in demo)))
    has_014 = await conn.fetchval("SELECT count(*) FROM information_schema.columns "
                                  "WHERE table_name = 'users' AND column_name = 'disabled_at'")
    if not has_014:
        out.append("migration 014 (account columns) is not applied: run python -m deploy.migrate up")
    from backend.identity import auth_mode
    if auth_mode(environ) == "open" and not await conn.fetchval(
            "SELECT to_regclass('public.visitor_alert_marks') IS NOT NULL"):
        out.append("AUTH_MODE=open needs migration 015 (visitor_alert_marks): run python -m deploy.migrate up")
    return out


def allowed_origins(environ: Mapping[str, str] | None = None) -> list[str]:
    e = env(environ)
    if is_production(e):
        origin = (e.get("PUBLIC_ORIGIN") or "").rstrip("/")
        return [origin] if origin else []
    return ["*"]


def docs_kwargs(environ: Mapping[str, str] | None = None) -> dict:
    """FastAPI(...) arguments: no interactive docs or schema in production."""
    if is_production(environ):
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {}
