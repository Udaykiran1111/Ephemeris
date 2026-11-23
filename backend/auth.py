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


def decode_token(token: str) -> dict:
    secret = resolve_jwt_secret()
    try:
        return jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"Invalid or expired token: {exc}")


async def get_current_user(authorization: str = Header(...)) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Expected 'Bearer <token>' Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_token(token)
    return {"username": payload["sub"], "role": payload["role"]}


def require_role(min_role: str):
    async def _check(user: dict = Depends(get_current_user)) -> dict:
        if ROLE_RANK[user["role"]] < ROLE_RANK[min_role]:
            raise HTTPException(403, f"Requires role '{min_role}' or higher")
        return user
    return _check
