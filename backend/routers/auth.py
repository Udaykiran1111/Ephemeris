import time
import asyncio
try:
    import bcrypt
except ImportError:
    bcrypt = None
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.db import get_pool
from backend.auth import create_token
from backend.audit import log_action

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    role: str


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest):
    t0 = time.perf_counter()

    # Step 1: DB lookup
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT username, password_hash, role FROM users WHERE username = $1",
            body.username,
        )
    t1 = time.perf_counter()
    print(f"[LOGIN TIMING] DB lookup: {(t1-t0)*1000:.1f}ms  user_found={row is not None}")

    if not row:
        raise HTTPException(401, "Invalid username or password")

    # Step 2: bcrypt.checkpw — synchronous, runs in thread executor to avoid blocking event loop
    loop = asyncio.get_event_loop()
    pw_bytes = body.password.encode()
    hash_bytes = row["password_hash"].encode()
    pw_ok = await loop.run_in_executor(None, bcrypt.checkpw, pw_bytes, hash_bytes)
    t2 = time.perf_counter()
    print(f"[LOGIN TIMING] bcrypt.checkpw: {(t2-t1)*1000:.1f}ms  ok={pw_ok}")

    if not pw_ok:
        raise HTTPException(401, "Invalid username or password")

    # Step 3: JWT signing
    token = create_token(row["username"], row["role"])
    t3 = time.perf_counter()
    print(f"[LOGIN TIMING] JWT create_token: {(t3-t2)*1000:.1f}ms")

    # Step 4: audit log
    await log_action(row["username"], "login", None, None, {})
    t4 = time.perf_counter()
    print(f"[LOGIN TIMING] log_action: {(t4-t3)*1000:.1f}ms")

    print(f"[LOGIN TIMING] TOTAL: {(t4-t0)*1000:.1f}ms for user='{body.username}'")
    return LoginResponse(access_token=token, role=row["role"])
