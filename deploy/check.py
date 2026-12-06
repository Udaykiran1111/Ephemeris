"""Pre-launch / post-update check, run inside the api image:  dc exec api python -m deploy.check

Prints PASS/FAIL for: production environment checks (secrets, demo seeding, origin), the public deployment check
(CelesTrak only, no owner scope, no machine routes), the production database checks (no demo accounts, 014
applied), and pending migrations. Exit 1 on any failure. Read-only.
"""
from __future__ import annotations

import asyncio
import os
import sys


async def run() -> int:
    import asyncpg
    from backend import data_scope, production
    from deploy import migrate

    results: list[tuple[str, list[str]]] = [("production environment", production.env_refusals())]
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        results.append(("public deployment check", await data_scope.deployment_check(conn)))
        results.append(("production database checks", await production.db_refusals(conn)))
        st = await migrate.status(conn)
        results.append(("migrations up to date", [f"pending: {', '.join(st['pending'])}"] if st["pending"] else []))
    finally:
        await conn.close()
    bad = 0
    for name, reasons in results:
        print(f"{'PASS' if not reasons else 'FAIL'}  {name}" + ("".join(f"\n      - {r}" for r in reasons)))
        bad += bool(reasons)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
