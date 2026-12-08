"""Sign-in. No open sign-up: accounts are created on the server (python -m backend.accounts).

Throttling (backend.ratelimit): failed logins per client IP (429 after LOGIN_IP_MAX_PER_15MIN in 15 min) and a
per-username lockout after LOGIN_MAX_FAILURES consecutive failures (LOGIN_LOCKOUT_MINUTES). A wrong password, an
unknown or a disabled username all get the same 401 text and the same bcrypt cost, so the response does not reveal
which usernames exist. Passwords are never logged.

bcrypt only accepts 72-byte passwords (bcrypt 5 raises ValueError above that). An over-long password or a username
over MAX_USERNAME characters is a failed attempt like any other: the same 401, counted against the IP and the
username, never a 500.
"""
import asyncio
import math
from datetime import datetime, timedelta, timezone

try:
    import bcrypt
except ImportError:
    bcrypt = None
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend import ratelimit
from backend.accounts import has_account_columns
from backend.audit import log_action
from backend.auth import create_token
from backend.db import get_pool

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = "Invalid username or password"
MAX_PASSWORD_BYTES = 72
MAX_USERNAME = 64
_dummy_hash: dict[str, bytes] = {}


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    role: str


def _check_password(password: str, hash_bytes: bytes) -> bool:
    pw = password.encode()
    if len(pw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(pw, hash_bytes)
    except ValueError:
        return False


def _dummy() -> bytes:
    if "h" not in _dummy_hash:
        _dummy_hash["h"] = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=12))
    return _dummy_hash["h"]


def _too_many(seconds: int, what: str) -> HTTPException:
    minutes = max(1, math.ceil(seconds / 60))
    return HTTPException(429, f"Too many failed logins {what}; try again in {minutes} min.",
                         headers={"Retry-After": str(max(1, int(seconds)))})


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, request: Request):
    from backend.identity import is_open
    if is_open():                                           # no accounts on the open public site
        raise HTTPException(404, "Sign-in is not used on this site.")
    ip = request.client.host if request.client else "unknown"
    wait = ratelimit.login_ip_blocked(ip)
    if wait:
        raise _too_many(wait, "from this address")
    username = body.username.strip()
    if len(username) > MAX_USERNAME:
        ratelimit.record_login_failure_ip(ip)
        raise HTTPException(401, INVALID)
    max_fail, lock_minutes = ratelimit.lockout_policy()

    pool = get_pool()
    async with pool.acquire() as conn:
        db_lockout = await has_account_columns(conn)
        cols = "username, password_hash, role" + (", disabled_at, failed_logins, locked_until" if db_lockout else "")
        row = await conn.fetchrow(f"SELECT {cols} FROM users WHERE username = $1", username)
        now = datetime.now(timezone.utc)
        if db_lockout and row and row["locked_until"] and row["locked_until"] > now:
            raise _too_many((row["locked_until"] - now).total_seconds(), "for this account")
        if not db_lockout or row is None:                      # unknown usernames lock in memory, the same way
            mem = ratelimit.memory_lockouts.locked_for(username)
            if mem:
                raise _too_many(mem, "for this account")

        usable = row is not None and not (db_lockout and row["disabled_at"] is not None)
        hash_bytes = row["password_hash"].encode() if usable else _dummy()
        loop = asyncio.get_running_loop()
        pw_ok = await loop.run_in_executor(None, _check_password, body.password, hash_bytes)
        ok = usable and pw_ok

        if not ok:
            ratelimit.record_login_failure_ip(ip)
            if db_lockout and row is not None:
                await conn.execute(
                    "UPDATE users SET failed_logins = CASE WHEN failed_logins + 1 >= $2 THEN 0 ELSE failed_logins + 1 END, "
                    "locked_until = CASE WHEN failed_logins + 1 >= $2 THEN now() + $3 ELSE locked_until END "
                    "WHERE username = $1", username, max_fail, timedelta(minutes=lock_minutes))
            else:
                ratelimit.memory_lockouts.failure(username)
            raise HTTPException(401, INVALID)

        if db_lockout and (row["failed_logins"] or row["locked_until"]):
            await conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE username = $1", username)
        ratelimit.memory_lockouts.success(username)

    token = create_token(row["username"], row["role"])
    await log_action(row["username"], "login", None, None, {})
    return LoginResponse(access_token=token, role=row["role"])
