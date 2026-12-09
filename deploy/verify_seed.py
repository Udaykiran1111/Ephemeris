"""Verify a restored seed (deploy/verify_seed.sh restores it into a scratch database first).

    python -m deploy.verify_seed --database-url URL --manifest deploy/seed/ephemeris_seed_X.dump.manifest.json

Brings the database to the newest migration (013, 014 on top of the seed's 012), then asserts:
  * zero non-CelesTrak element sets and ingestion-ledger rows (nothing Space-Track-derived);
  * no synthetic alerts; no users (no `alice`), cases, audit rows, subscriptions or plan rows;
  * the public deployment check and the production start checks pass; the data scope resolves to the views;
  * ingestion scheduler and alert monitors start switched off; legacy tables and unused extensions are gone;
  * row counts equal the manifest written by make_seed.sh.
Prints one line per check and exits 1 on any failure.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys


async def verify(url: str, manifest: dict) -> list[tuple[str, bool, str]]:
    import asyncpg
    from backend import data_scope, production
    from deploy import migrate

    conn = await asyncpg.connect(url)
    out: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        out.append((name, bool(ok), detail))

    try:
        start = await migrate.status(conn)
        check("seed is at 012 before migrating", start["applied"][-1:] == ["012"] or "012" in start["applied"],
              "applied " + ",".join(start["applied"]))
        applied = await migrate.up(conn, log=lambda *_: None)
        final = await migrate.status(conn)
        check("migrations brought to newest", not final["pending"], f"applied now: {','.join(applied) or '-'}")

        v = conn.fetchval
        check("element sets: CelesTrak only", await v("SELECT count(*) FROM tle_history WHERE source <> 'celestrak'") == 0)
        check("ingestion ledger: CelesTrak only", await v("SELECT count(*) FROM ingestion_runs WHERE source <> 'celestrak'") == 0)
        check("no synthetic alerts", await v("SELECT count(*) FROM alerts WHERE suppressed_reason = 'synthetic_test_data'") == 0)
        for t in ("users", "cases", "case_alerts", "audit_log", "launch_subscriptions",
                  "plan_trajectories", "plan_screen_results", "plan_sweep_runs"):
            n = await v(f"SELECT count(*) FROM {t}")
            check(f"{t} empty", n == 0, f"{n} rows")
        check("no account ids on alerts", await v(
            "SELECT count(*) FROM alerts WHERE acknowledged_by IS NOT NULL OR closed_by IS NOT NULL") == 0)
        check("scheduler not marked by an account", await v(
            "SELECT count(*) FROM ingestion_scheduler WHERE updated_by IS DISTINCT FROM 'seed (make_seed.sh)'") == 0)
        check("no demo account", await v("SELECT count(*) FROM users WHERE username = ANY($1::text[])",
                                         list(production.DEMO_USERNAMES)) == 0)
        for t in ("entities_v2", "launch_plans", "launch_conjunctions"):
            check(f"legacy table {t} absent", not await v("SELECT to_regclass($1) IS NOT NULL", "public." + t))
        check("unused PostGIS extensions absent", await v(
            "SELECT count(*) FROM pg_extension WHERE extname IN ('postgis_tiger_geocoder','postgis_topology','fuzzystrmatch')") == 0)
        check("scheduler starts off", await v("SELECT enabled FROM ingestion_scheduler WHERE id = 1") is False)
        check("monitors start off", await v("SELECT enabled FROM monitor_control WHERE id = 1") is False)

        pub = {"EPHEMERIS_DEPLOYMENT": "public"}
        reasons = await data_scope.deployment_check(conn, pub)
        check("public deployment check passes", reasons == [], "; ".join(reasons))
        reasons = await production.db_refusals(conn, {"ENV": "production"})
        check("production start checks pass", reasons == [], "; ".join(reasons))
        mode = await data_scope.initialise(conn)
        check("data scope resolves to the views", mode["mode"] == "views" and mode["space_track_rows"] == 0, str(mode))

        for table, want in manifest.get("counts", {}).items():
            if table == "schema_migrations":
                continue
            n = await v(f"SELECT count(*) FROM {table}")
            check(f"{table} count = manifest", n == want, f"{n} vs {want}")
    finally:
        await conn.close()
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--manifest", required=True)
    args = ap.parse_args(argv)
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = json.load(fh)
    results = asyncio.run(verify(args.database_url, manifest))
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    failed = [r for r in results if not r[1]]
    print(f"[verify_seed] {len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
