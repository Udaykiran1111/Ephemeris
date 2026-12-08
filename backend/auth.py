"""
JWT auth with RBAC roles: analyst, supervisor, admin. Same pattern as
the prior project -- minimal, self-contained, no external OAuth provider.
"""

import time
import jwt
from fastapi import Depends, HTTPException, Header
from backend.config import resolve_jwt_secret

ROLES = ("analyst", "supervisor", "admin")
ROLE_RANK = {r: i for i, r in enumerate(ROLES)}


def create_token(username: str, role: str, expires_in_hours: int = 12) -> str:
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    secret = resolve_jwt_secret()  # refuses unset/placeholder secrets
    payload = {
        "sub": username,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + expires_in_hours * 3600,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


_CHALLENGE = {"WWW-Authenticate": "Bearer"}


MAX_TOKEN_CHARS = 4096          # ours are ~200 characters; refuse anything far larger before parsing it


def decode_token(token: str) -> dict:
    """Verify an HS256 token. Any failure, including a malformed header that makes the JWT library raise
    something other than PyJWTError (audit S-02: a deeply nested header gave a 500), is one uniform 401; the
    library's message is not echoed. exp, sub and role must be present (a token without exp never expires)."""
    secret = resolve_jwt_secret()
    if not isinstance(token, str) or len(token) > MAX_TOKEN_CHARS:
        raise HTTPException(401, "Invalid or expired token.", headers=_CHALLENGE)
    try:
        return jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["exp", "sub", "role"]})
    except Exception:
        raise HTTPException(401, "Invalid or expired token.", headers=_CHALLENGE)


async def get_current_user(authorization: str | None = Header(None)) -> dict:
    from backend import identity
    if identity.is_open():
        # AUTH_MODE=open: no accounts. Tokens are ignored; the anonymous browser is the user (analyst rank only:
        # never supervisor or admin, never the Space-Track owner scope).
        owner = identity.current_owner()
        if owner is None:
            raise HTTPException(401, "No browser id on this request", headers=_CHALLENGE)
        return {"username": owner, "role": "analyst", "visitor": True}
    # Header(None) + an explicit check: a missing header is an authentication failure (401),
    # not a request-validation error (422).
    if not authorization:
        raise HTTPException(401, "Missing Authorization header (expected 'Bearer <token>')", headers=_CHALLENGE)
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Expected 'Bearer <token>' Authorization header", headers=_CHALLENGE)
    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_token(token)
    if "sub" not in payload or payload.get("role") not in ROLE_RANK:
        raise HTTPException(401, "Token is missing a subject or a known role", headers=_CHALLENGE)
    if await _disabled(payload["sub"]):
        raise HTTPException(401, "This account is disabled", headers=_CHALLENGE)
    return {"username": payload["sub"], "role": payload["role"]}


async def _disabled(username: str) -> bool:
    """Production only: a disabled account's tokens stop working (list refreshed every 30 s, migration 014)."""
    from backend.production import is_production
    if not is_production():
        return False
    from backend.accounts import disabled_usernames
    from backend.db import get_pool
    async with get_pool().acquire() as conn:
        return username in await disabled_usernames(conn)


def require_role(min_role: str):
    async def _check(user: dict = Depends(get_current_user)) -> dict:
        if ROLE_RANK[user["role"]] < ROLE_RANK[min_role]:
            raise HTTPException(403, f"Requires role '{min_role}' or higher")
        return user
    return _check
