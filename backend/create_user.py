"""
Create an Ephemeris user.

Usage:
    python -m backend.create_user alice supersecretpw analyst
    python -m backend.create_user bob adminpassword admin
"""

import sys
import asyncio
import bcrypt
import asyncpg

from backend.config import load_settings


async def main(username: str, password: str, role: str):
    if role not in ("analyst", "supervisor", "admin"):
        print(f"Invalid role '{role}' -- must be analyst, supervisor, or admin")
        sys.exit(1)

    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        await conn.execute(
            """
            INSERT INTO users (username, password_hash, role)
            VALUES ($1, $2, $3)
            ON CONFLICT (username) DO UPDATE SET password_hash = $2, role = $3
            """,
            username, password_hash, role,
        )
        print(f"User '{username}' created/updated with role '{role}'")
    finally:
        await conn.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python -m backend.create_user <username> <password> <role>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
