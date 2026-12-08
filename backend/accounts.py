"""Analyst accounts: no open sign-up; the operator creates and disables accounts on the server.

    python -m backend.accounts create  <username> [--role analyst|supervisor|admin]   (password prompted twice)
    python -m backend.accounts create  <username> --password-stdin                     (one line on stdin)
    python -m backend.accounts reset-password <username>
    python -m backend.accounts disable <username>      tokens stop working within ~30 s, login refused
    python -m backend.accounts enable  <username>
    python -m backend.accounts unlock  <username>      clear a login lockout
    python -m backend.accounts list

On the VM: docker compose ... run --rm api python -m backend.accounts create <name>
Passwords never appear in argv, in logs or in git: they are read with getpass (or stdin) and stored as bcrypt
hashes. A password must be at least 12 characters and not contain the username. Demo usernames (alice, bob,
_timing_test) are refused. disable/enable/unlock need migration 014.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
import time
from typing import Any

from backend.production import DEMO_USERNAMES

ROLES = ("analyst", "supervisor", "admin")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
MIN_PASSWORD = 12
MAX_PASSWORD_BYTES = 72

_cols_cache: dict[str, bool] = {}


class AccountError(ValueError):
    pass


def validate_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise AccountError("username: 3-40 characters, lower-case letters, digits, '.', '_' or '-'")
    if u in DEMO_USERNAMES:
        raise AccountError(f"'{u}' is a demo username and is not allowed")
    return u


def validate_password(password: str, username: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"password must be at least {MIN_PASSWORD} characters")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise AccountError(f"password must be at most {MAX_PASSWORD_BYTES} bytes (bcrypt limit)")
    if username.lower() in password.lower():
        raise AccountError("password must not contain the username")
    if len(set(password)) < 6:
        raise AccountError("password has too few distinct characters")


def hash_password(password: str) -> str:
    import bcrypt
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


async def has_account_columns(conn: Any) -> bool:
    """True after migration 014 (cached per process)."""
    if "v" not in _cols_cache:
        _cols_cache["v"] = bool(await conn.fetchval(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'users' AND column_name = 'disabled_at'"))
    return _cols_cache["v"]


# ---------------------------------------------------------------- disabled-token check (production)
_disabled: dict[str, Any] = {"at": 0.0, "names": frozenset()}
DISABLED_REFRESH_S = 30.0


async def disabled_usernames(conn: Any, now: float | None = None) -> frozenset:
    now = time.monotonic() if now is None else now
    if now - _disabled["at"] >= DISABLED_REFRESH_S:
        if await has_account_columns(conn):
            rows = await conn.fetch("SELECT username FROM users WHERE disabled_at IS NOT NULL")
            _disabled["names"] = frozenset(r["username"] for r in rows)
        _disabled["at"] = now
    return _disabled["names"]


# ---------------------------------------------------------------- CLI operations
async def create(conn: Any, username: str, password: str, role: str, created_by: str = "cli") -> str:
    u = validate_username(username)
    if role not in ROLES:
        raise AccountError(f"role must be one of {', '.join(ROLES)}")
    validate_password(password, u)
    if await conn.fetchval("SELECT 1 FROM users WHERE username = $1", u):
        raise AccountError(f"'{u}' already exists (use reset-password)")
    if await has_account_columns(conn):
        await conn.execute("INSERT INTO users (username, password_hash, role, created_by, password_changed_at) "
                           "VALUES ($1, $2, $3, $4, now())", u, hash_password(password), role, created_by)
    else:
        await conn.execute("INSERT INTO users (username, password_hash, role) VALUES ($1, $2, $3)",
                           u, hash_password(password), role)
    return u


async def reset_password(conn: Any, username: str, password: str) -> None:
    u = username.strip().lower()
    validate_password(password, u)
    extra = ", password_changed_at = now(), failed_logins = 0, locked_until = NULL" if await has_account_columns(conn) else ""
    r = await conn.execute(f"UPDATE users SET password_hash = $2{extra} WHERE username = $1", u, hash_password(password))
    if r.endswith(" 0"):
        raise AccountError(f"no such user '{u}'")


async def set_disabled(conn: Any, username: str, disabled: bool) -> None:
    if not await has_account_columns(conn):
        raise AccountError("migration 014 is not applied (python -m deploy.migrate up)")
    r = await conn.execute("UPDATE users SET disabled_at = " + ("now()" if disabled else "NULL") + " WHERE username = $1",
                           username.strip().lower())
    if r.endswith(" 0"):
        raise AccountError(f"no such user '{username}'")


async def unlock(conn: Any, username: str) -> None:
    if not await has_account_columns(conn):
        raise AccountError("migration 014 is not applied (python -m deploy.migrate up)")
    r = await conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE username = $1",
                           username.strip().lower())
    if r.endswith(" 0"):
        raise AccountError(f"no such user '{username}'")


async def list_users(conn: Any) -> list[dict]:
    cols = "username, role, created_at"
    if await has_account_columns(conn):
        cols += ", disabled_at, failed_logins, locked_until"
    return [dict(r) for r in await conn.fetch(f"SELECT {cols} FROM users ORDER BY username")]


def read_password(stdin: bool) -> str:
    if stdin:
        return sys.stdin.readline().rstrip("\r\n")
    p1 = getpass.getpass("New password: ")
    p2 = getpass.getpass("Repeat it: ")
    if p1 != p2:
        raise AccountError("the two passwords differ")
    return p1


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Ephemeris analyst accounts (no passwords on the command line).")
    ap.add_argument("command", choices=["create", "reset-password", "disable", "enable", "unlock", "list"])
    ap.add_argument("username", nargs="?")
    ap.add_argument("--role", default="analyst", choices=ROLES)
    ap.add_argument("--password-stdin", action="store_true", help="read the password as one line from stdin")
    args = ap.parse_args(argv)
    if args.command != "list" and not args.username:
        ap.error("username is required")
    import asyncpg
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        if args.command == "create":
            u = await create(conn, args.username, read_password(args.password_stdin), args.role,
                             created_by=os.environ.get("USER") or "cli")
            print(f"created '{u}' ({args.role})")
        elif args.command == "reset-password":
            await reset_password(conn, args.username, read_password(args.password_stdin))
            print("password changed")
        elif args.command in ("disable", "enable"):
            await set_disabled(conn, args.username, args.command == "disable")
            print(f"{args.command}d '{args.username}'")
        elif args.command == "unlock":
            await unlock(conn, args.username)
            print(f"unlocked '{args.username}'")
        else:
            for r in await list_users(conn):
                print("  ".join(f"{k}={v}" for k, v in r.items()))
        return 0
    except AccountError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
