#!/usr/bin/env python3
"""
Ephemeris - database health check (READ-ONLY).

What it answers
  1. Is the object catalog complete and fresh enough to screen launch paths against?
  2. Is TLE ingestion alive, and are the stored TLEs well-formed and propagatable?
  3. Is there enough TLE history per object to measure each object's own prediction error?
  4. Are the maneuver / decay / conjunction alerts and Fuse cases healthy (noise, floods, orphans)?

Safety
  * Opens ONE read-only transaction; every check runs in its own savepoint with a 60 s statement timeout.
  * Prints counts and object names only. It never prints TLE lines, passwords, or the connection string.

Usage (from the repo root, same virtualenv as the backend)
    python db_health_check.py                       # uses DATABASE_URL, else backend.config.load_settings()
    python db_health_check.py --dsn postgresql://user@host/db
    python db_health_check.py --out report.md       # default: db_health_report.md

Send the generated db_health_report.md back. Nothing in it is secret.
"""
import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
try:
    import asyncpg
except ImportError:
    sys.exit("asyncpg is required (pip install asyncpg)")

try:
    from sgp4.api import Satrec, SatrecArray, jday
except ImportError:  # propagation probe is optional
    Satrec = None

KEY_OBJECTS = {25544: "ISS (ZARYA)", 20580: "HUBBLE", 48274: "CSS (TIANHE)", 25994: "TERRA", 27424: "AQUA"}
FLAGS: list[tuple[str, str]] = []   # (level, message)
SECTIONS: list[str] = []


def flag(level: str, msg: str) -> None:
    FLAGS.append((level, msg))


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(fmt(x) for x in v) + "]"
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    return str(v)


def table(rows, limit=25) -> str:
    if not rows:
        return "_no rows_\n"
    cols = list(rows[0].keys())
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in rows[:limit]:
        out.append("| " + " | ".join(fmt(r[c]) for c in cols) + " |")
    if len(rows) > limit:
        out.append(f"\n_({len(rows) - limit} more rows not shown)_")
    return "\n".join(out) + "\n"


async def run(conn, title, sql, *args, limit=25, note=""):
    """Run one query in a savepoint; append a markdown section. Returns rows (list of dict) or None on error."""
    try:
        async with conn.transaction():
            await conn.execute("SET LOCAL statement_timeout = '60s'")
            rows = [dict(r) for r in await conn.fetch(sql, *args)]
        SECTIONS.append(f"### {title}\n{note + chr(10) if note else ''}{table(rows, limit)}")
        return rows
    except Exception as exc:  # noqa: BLE001
        SECTIONS.append(f"### {title}\n**check failed:** `{type(exc).__name__}: {str(exc)[:200]}`\n")
        return None


async def get_dsn(arg):
    if arg:
        return arg
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    try:
        sys.path.insert(0, os.getcwd())
        from backend.config import load_settings
        return load_settings().database_url
    except Exception:  # noqa: BLE001
        sys.exit("No DSN: pass --dsn, set DATABASE_URL, or run from the repo root so backend.config can be imported")


def checksum_ok(line: str) -> bool:
    if len(line) < 69 or not line[68].isdigit():
        return False
    s = sum(int(c) if c.isdigit() else (1 if c == "-" else 0) for c in line[:68])
    return s % 10 == int(line[68])


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn")
    ap.add_argument("--out", default="db_health_report.md")
    ap.add_argument("--sample", type=int, default=30000, help="max objects for the TLE propagation probe")
    args = ap.parse_args()
    dsn = await get_dsn(args.dsn)
    conn = await asyncpg.connect(dsn, timeout=20)
    tr = conn.transaction(readonly=True)
    await tr.start()
    try:
        cols = {}
        for r in await conn.fetch("SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_schema='public'"):
            cols.setdefault(r["table_name"], {})[r["column_name"]] = r["data_type"]
        has = lambda t, c=None: t in cols and (c is None or c in cols[t])

        meta = await conn.fetchrow("SELECT version() v, current_database() d, pg_size_pretty(pg_database_size(current_database())) s, now() n")
        SECTIONS.append(f"### Environment\n- database `{meta['d']}` ({meta['s']}), {meta['v'].split(',')[0]}\n- checked at {meta['n']:%Y-%m-%d %H:%M UTC}\n")

        if not has("entities") or not has("tle_history"):
            flag("FAIL", "tables `entities` / `tle_history` not found in schema public")
        # ---------------------------------------------------------------- 1 schema
        await run(conn, "1. Tables (approx rows, size)",
                  "SELECT relname AS table_name, n_live_tup AS approx_rows, pg_size_pretty(pg_total_relation_size(relid)) AS size "
                  "FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC")
        await run(conn, "1b. Columns of the tables the Machine tab and anomaly engine use",
                  "SELECT table_name, string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position) AS columns "
                  "FROM information_schema.columns WHERE table_schema='public' "
                  "AND table_name IN ('entities','tle_history','alerts','cases','case_alerts','launches') GROUP BY table_name", limit=10)
        idx = await run(conn, "1c. Indexes and unique constraints",
                        "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname='public' "
                        "AND tablename IN ('entities','tle_history','alerts','cases','case_alerts') ORDER BY tablename, indexname", limit=40)
        if idx is not None and has("tle_history"):
            if not any("entity_id" in r["indexdef"] and "epoch" in r["indexdef"] and r["tablename"] == "tle_history" for r in idx):
                flag("WARN", "no index on tle_history(entity_id, epoch): the catalog query (DISTINCT ON ... ORDER BY epoch DESC) will get slow as history grows")
            if not any("UNIQUE" in r["indexdef"].upper() and r["tablename"] == "tle_history" for r in idx):
                flag("INFO", "no unique constraint on tle_history (entity_id, epoch): duplicates are possible (see 3c)")

        if has("entities") and has("tle_history"):
            # ---------------------------------------------------------------- 2 coverage
            r = await run(conn, "2a. Catalog coverage and freshness (your queries 1-3)",
                          """
                          WITH latest AS (SELECT entity_id, max(epoch) m FROM tle_history GROUP BY entity_id)
                          SELECT (SELECT count(*) FROM entities) AS entities,
                                 count(*) AS with_any_tle,
                                 count(*) FILTER (WHERE m > now()-interval '1 day')  AS fresh_1d,
                                 count(*) FILTER (WHERE m > now()-interval '3 days') AS fresh_3d,
                                 count(*) FILTER (WHERE m > now()-interval '7 days') AS fresh_7d,
                                 count(*) FILTER (WHERE m < now()-interval '30 days') AS older_30d,
                                 percentile_cont(ARRAY[0.5,0.9,0.99,1.0]) WITHIN GROUP (ORDER BY extract(epoch FROM now()-m)/86400) AS age_days_p50_p90_p99_max,
                                 extract(epoch FROM now()-max(m))/3600 AS newest_tle_age_hours
                          FROM latest
                          """,
                          note="Age = time since the newest TLE of each object. The Machine tab refuses a catalog whose newest TLE is older than 72 h and ignores objects older than 30 days.")
            if r:
                x = r[0]
                if x["with_any_tle"]:
                    share = x["fresh_3d"] / x["with_any_tle"]
                    if x["newest_tle_age_hours"] and x["newest_tle_age_hours"] > 6:
                        flag("FAIL" if x["newest_tle_age_hours"] > 72 else "WARN", f"newest TLE is {x['newest_tle_age_hours']:.1f} h old - ingestion may be stalled")
                    if share < 0.8:
                        flag("WARN", f"only {share:.0%} of objects with a TLE have one from the last 3 days")
                    if x["older_30d"]:
                        flag("INFO", f"{x['older_30d']} objects have only TLEs older than 30 days (the patched Machine tab will exclude them: decayed or no longer tracked)")
                else:
                    flag("FAIL", "no TLEs at all in tle_history")
                if x["entities"] and x["with_any_tle"] / max(x["entities"], 1) < 0.9:
                    flag("WARN", f"{x['entities'] - x['with_any_tle']} of {x['entities']} entities have no TLE (see 2b)")
            await run(conn, "2b. Entities by type: with / without a TLE, and fresh in 3 days",
                      """
                      SELECT coalesce(e.object_type,'(null)') AS object_type, count(*) AS entities,
                             count(*) FILTER (WHERE l.m IS NULL) AS no_tle,
                             count(*) FILTER (WHERE l.m > now()-interval '3 days') AS fresh_3d
                      FROM entities e LEFT JOIN (SELECT entity_id, max(epoch) m FROM tle_history GROUP BY 1) l ON l.entity_id = e.id
                      GROUP BY 1 ORDER BY 2 DESC
                      """)
            hist = [("<200 km", None, 200), ("200-400", 200, 400), ("400-600", 400, 600), ("600-1000", 600, 1000),
                    ("1000-2000", 1000, 2000), ("2000-35000", 2000, 35000), (">35000", 35000, None)]
            if has("tle_history", "perigee_km"):
                filt = ", ".join(
                    f"count(*) FILTER (WHERE perigee_km {'>= %s' % lo if lo is not None else '>= -1e9'} AND perigee_km {'< %s' % hi if hi is not None else '< 1e9'}) AS \"{n}\""
                    for n, lo, hi in hist)
                await run(conn, "2c. Latest-TLE perigee altitude distribution (which objects a launch corridor can meet)",
                          f"SELECT {filt} FROM (SELECT DISTINCT ON (entity_id) perigee_km FROM tle_history WHERE perigee_km IS NOT NULL ORDER BY entity_id, epoch DESC) t")
            # ---------------------------------------------------------------- 3 ingestion & integrity
            await run(conn, "3a. TLEs per day by epoch, last 21 days (gaps = ingestion outages)",
                      "SELECT date_trunc('day', epoch)::date AS day, count(*) AS tles, count(DISTINCT entity_id) AS objects "
                      "FROM tle_history WHERE epoch > now()-interval '21 days' GROUP BY 1 ORDER BY 1 DESC", limit=22)
            ing = [c for c in ("created_at", "ingested_at", "inserted_at", "fetched_at") if has("tle_history", c)]
            if ing:
                await run(conn, f"3a2. Rows ingested per day by `{ing[0]}` (real ingestion activity)",
                          f"SELECT date_trunc('day', {ing[0]})::date AS day, count(*) AS rows FROM tle_history "
                          f"WHERE {ing[0]} > now()-interval '14 days' GROUP BY 1 ORDER BY 1 DESC", limit=15)
            else:
                flag("INFO", "tle_history has no ingestion-time column; epoch is the only timestamp, so ingestion lag cannot be measured")
            integ = await run(conn, "3b. TLE text integrity",
                              """
                              SELECT count(*) AS rows,
                                     count(*) FILTER (WHERE line1 IS NULL OR line2 IS NULL) AS null_lines,
                                     count(*) FILTER (WHERE length(line1) <> 69 OR length(line2) <> 69) AS bad_length,
                                     count(*) FILTER (WHERE left(line1,2) <> '1 ' OR left(line2,2) <> '2 ') AS bad_prefix,
                                     count(*) FILTER (WHERE substring(line1 from 3 for 5) <> substring(line2 from 3 for 5)) AS line1_line2_id_mismatch
                              FROM tle_history
                              """)
            if integ and (integ[0]["null_lines"] or integ[0]["bad_length"] or integ[0]["bad_prefix"] or integ[0]["line1_line2_id_mismatch"]):
                flag("WARN", "malformed TLE rows exist (see 3b)")
            dup = await run(conn, "3c. Duplicates and identifier problems",
                            """
                            SELECT (SELECT count(*) FROM (SELECT 1 FROM tle_history GROUP BY entity_id, epoch HAVING count(*) > 1) d) AS duplicate_entity_epoch,
                                   (SELECT count(*) FROM entities WHERE norad_id IS NULL) AS entities_null_norad,
                                   (SELECT count(*) FROM entities WHERE norad_id > 99999) AS norad_above_99999,
                                   (SELECT count(*) - count(DISTINCT norad_id) FROM entities WHERE norad_id IS NOT NULL) AS duplicate_norad_entities,
                                   (SELECT count(*) FROM tle_history t JOIN entities e ON e.id = t.entity_id
                                     WHERE e.norad_id <= 99999 AND substring(t.line1 from 3 for 5) <> lpad(e.norad_id::text, 5, '0')) AS tle_vs_entity_norad_mismatch
                            """,
                            note="norad_above_99999 matters: classic 2-line TLEs cannot hold 6-digit catalog numbers. Those objects need the OMM/JSON feed.")
            if dup:
                d = dup[0]
                if d["duplicate_entity_epoch"]:
                    flag("WARN", f"{d['duplicate_entity_epoch']} duplicate (entity, epoch) TLE rows")
                if d["norad_above_99999"]:
                    flag("WARN", f"{d['norad_above_99999']} entities have NORAD ids above 99999 (cannot be stored as classic TLEs)")
                if d["tle_vs_entity_norad_mismatch"]:
                    flag("WARN", f"{d['tle_vs_entity_norad_mismatch']} TLEs whose embedded catalog number differs from the entity's norad_id")
            # ---------------------------------------------------------------- 4 history depth
            dep = await run(conn, "4a. TLE history depth per object (needed to measure each object's own prediction error)",
                            """
                            WITH c AS (SELECT entity_id, count(*) n, count(*) FILTER (WHERE epoch > now()-interval '30 days') n30,
                                              min(epoch) a, max(epoch) b FROM tle_history GROUP BY entity_id)
                            SELECT count(*) AS objects,
                                   count(*) FILTER (WHERE n >= 5)  AS ge5_tles,
                                   count(*) FILTER (WHERE n >= 10) AS ge10_tles,
                                   count(*) FILTER (WHERE n >= 30) AS ge30_tles,
                                   percentile_cont(ARRAY[0.1,0.5,0.9]) WITHIN GROUP (ORDER BY n30) AS tles_last30d_p10_p50_p90,
                                   min(a) AS oldest_epoch, max(b) AS newest_epoch
                            FROM c
                            """)
            if dep and dep[0]["objects"]:
                share = dep[0]["ge10_tles"] / dep[0]["objects"]
                if share < 0.5:
                    flag("WARN", f"only {share:.0%} of objects have 10+ TLEs in history: per-object error estimation will have thin data")
            await run(conn, "4b. Spacing between consecutive TLEs, last 30 days (hours)",
                      """
                      WITH x AS (SELECT epoch, lag(epoch) OVER (PARTITION BY entity_id ORDER BY epoch) p FROM tle_history WHERE epoch > now()-interval '30 days')
                      SELECT count(*) AS pairs, percentile_cont(ARRAY[0.1,0.5,0.9]) WITHIN GROUP (ORDER BY extract(epoch FROM epoch-p)/3600) AS spacing_h_p10_p50_p90
                      FROM x WHERE p IS NOT NULL
                      """)
            # ---------------------------------------------------------------- 5 derived columns
            dcols = [c for c in ("inclination_deg", "perigee_km", "apogee_km", "eccentricity", "mean_motion_rev_per_day") if has("tle_history", c)]
            if dcols:
                nulls = ", ".join(f"count(*) FILTER (WHERE {c} IS NULL) AS null_{c}" for c in dcols)
                extra = ""
                if "perigee_km" in dcols and "apogee_km" in dcols:
                    extra += ", count(*) FILTER (WHERE perigee_km > apogee_km + 0.5) AS perigee_above_apogee"
                if "mean_motion_rev_per_day" in dcols:
                    extra += ", count(*) FILTER (WHERE mean_motion_rev_per_day <= 0 OR mean_motion_rev_per_day > 20) AS mean_motion_out_of_range"
                await run(conn, "5. Derived orbital columns (used by the anomaly engine)", f"SELECT count(*) AS rows, {nulls}{extra} FROM tle_history")
            # ---------------------------------------------------------------- 6 key objects
            ids = list(KEY_OBJECTS)
            await run(conn, "6a. Spot-check of well-known objects",
                      """
                      SELECT e.norad_id, e.name, count(t.*) AS tles, max(t.epoch) AS newest_epoch,
                             round((extract(epoch FROM now()-max(t.epoch))/3600)::numeric, 1) AS age_h,
                             count(t.*) FILTER (WHERE t.epoch > now()-interval '30 days') AS tles_30d
                      FROM entities e LEFT JOIN tle_history t ON t.entity_id = e.id WHERE e.norad_id = ANY($1::int[]) GROUP BY 1,2 ORDER BY 1
                      """, ids)
            if has("tle_history", "perigee_km") and has("tle_history", "inclination_deg"):
                await run(conn, "6b. ISS: last 14 TLEs (reboosts show as perigee/apogee steps - the benchmark for maneuver detection)",
                          """
                          SELECT t.epoch, t.inclination_deg, t.perigee_km, t.apogee_km FROM tle_history t JOIN entities e ON e.id = t.entity_id
                          WHERE e.norad_id = 25544 ORDER BY t.epoch DESC LIMIT 14
                          """, limit=14)
        # ---------------------------------------------------------------- 7 alerts
        if has("alerts"):
            await run(conn, "7a. Alerts by rule",
                      """
                      SELECT rule, count(*) AS total,
                             count(*) FILTER (WHERE created_at > now()-interval '7 days')  AS last_7d,
                             count(*) FILTER (WHERE created_at > now()-interval '30 days') AS last_30d,
                             count(DISTINCT entity_id) AS objects, max(created_at) AS latest
                      FROM alerts GROUP BY rule ORDER BY total DESC
                      """, note="'latest' per rule shows whether each background loop (anomaly 12 h, conjunction 6 h) is alive.")
            await run(conn, "7b. Maneuver alerts per day, last 30 days (floods = noisy detector)",
                      "SELECT created_at::date AS day, count(*) AS maneuver_alerts, count(DISTINCT entity_id) AS objects "
                      "FROM alerts WHERE rule = 'maneuver_detected' AND created_at > now()-interval '30 days' GROUP BY 1 ORDER BY 1 DESC", limit=31)
            if has("entities"):
                await run(conn, "7c. Objects with the most maneuver alerts, last 30 days",
                          "SELECT e.norad_id, e.name, count(*) AS alerts FROM alerts a JOIN entities e ON e.id = a.entity_id "
                          "WHERE a.rule = 'maneuver_detected' AND a.created_at > now()-interval '30 days' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 15", limit=15)
            mv = await run(conn, "7d. Maneuver alert quality: size of the signal and the gap it was measured over",
                           """
                           SELECT count(*) AS alerts,
                                  percentile_cont(ARRAY[0.5,0.9,0.99]) WITHIN GROUP (ORDER BY trigger_value) AS inc_rate_deg_day_p50_p90_p99,
                                  count(*) FILTER (WHERE (detail::jsonb ->> 'days_elapsed')::numeric < 0.5) AS measured_over_lt_12h,
                                  count(*) FILTER (WHERE abs((detail::jsonb ->> 'curr_inc_deg')::numeric - (detail::jsonb ->> 'prev_inc_deg')::numeric) < 0.01) AS inc_change_below_0p01deg
                           FROM alerts WHERE rule = 'maneuver_detected'
                           """, note="Short gaps and tiny angle changes mean TLE noise, not maneuvers (defect D-28).")
            if mv and mv[0]["alerts"]:
                if mv[0]["measured_over_lt_12h"] and mv[0]["measured_over_lt_12h"] / mv[0]["alerts"] > 0.2:
                    flag("WARN", f"{mv[0]['measured_over_lt_12h']} of {mv[0]['alerts']} maneuver alerts were measured over < 12 h gaps (likely TLE noise)")
            await run(conn, "7e. Alert status",
                      "SELECT status, count(*) AS alerts FROM alerts GROUP BY 1 ORDER BY 2 DESC") if has("alerts", "status") else None
        else:
            flag("INFO", "no `alerts` table")
        # ---------------------------------------------------------------- 8 cases
        if has("cases"):
            await run(conn, "8a. Cases by creator and status",
                      "SELECT created_by, status, count(*) AS cases FROM cases GROUP BY 1,2 ORDER BY 3 DESC")
            if has("case_alerts"):
                oc = await run(conn, "8b. Cases with no linked alerts (what /public/delete-mock would delete) and Plan-Fuse cases",
                               """
                               SELECT count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM case_alerts ca WHERE ca.case_id = c.id)) AS cases_without_alerts,
                                      count(*) FILTER (WHERE title LIKE '[PLAN-FUSE]%') AS plan_fuse_cases,
                                      count(*) FILTER (WHERE title LIKE '[PLAN-FUSE]%' AND NOT EXISTS (SELECT 1 FROM case_alerts ca WHERE ca.case_id = c.id)) AS plan_fuse_without_alerts
                               FROM cases c
                               """)
                if oc and oc[0]["cases_without_alerts"]:
                    flag("WARN", f"{oc[0]['cases_without_alerts']} cases have no linked alerts - the unauthenticated POST /public/delete-mock would delete them")
        if has("launches"):
            await run(conn, "9. Launches table",
                      "SELECT count(*) AS launches, count(*) FILTER (WHERE net > now()) AS upcoming, max(net) AS latest_net FROM launches")

        # ---------------------------------------------------------------- 10 propagation probe (python)
        if has("entities") and has("tle_history") and Satrec is not None:
            rows = await conn.fetch(
                """SELECT DISTINCT ON (t.entity_id) e.norad_id, t.line1, t.line2, t.epoch
                   FROM tle_history t JOIN entities e ON e.id = t.entity_id
                   WHERE t.line1 IS NOT NULL AND t.line2 IS NOT NULL ORDER BY t.entity_id, t.epoch DESC LIMIT $1""", args.sample)
            if rows:
                bad_ck = sum(1 for r in rows if not (checksum_ok(r["line1"]) and checksum_ok(r["line2"])))
                sats, parse_fail = [], 0
                for r in rows:
                    try:
                        sats.append(Satrec.twoline2rv(r["line1"], r["line2"]))
                    except Exception:  # noqa: BLE001
                        parse_fail += 1
                out = []
                if sats:
                    arr = SatrecArray(sats)
                    import numpy as np
                    for label, dt_days in (("at epoch", 0.0), ("epoch + 3 d", 3.0), ("epoch + 7 d", 7.0), ("epoch + 14 d", 14.0)):
                        jd = np.array([s.jdsatepoch for s in sats]); fr = np.array([s.jdsatepochF for s in sats]) + dt_days
                        e = np.zeros(len(sats), dtype=int)
                        for i in range(0, len(sats), 5000):
                            sub = SatrecArray(sats[i:i + 5000])
                            ee, _, _ = sub.sgp4(jd[i:i + 5000], fr[i:i + 5000]) if False else (None, None, None)
                        errs = 0
                        for i, s in enumerate(sats):
                            code, _, _ = s.sgp4(float(jd[i]), float(fr[i]))
                            errs += code != 0
                        out.append({"propagated": label, "objects": len(sats), "sgp4_errors": int(errs), "error_share": f"{errs / len(sats):.2%}"})
                SECTIONS.append("### 10. TLE quality probe (latest TLE per object, sample of up to %d)\n- checksum failures: **%d** of %d\n- unparsable by sgp4: **%d**\n\n%s"
                                % (args.sample, bad_ck, len(rows), parse_fail, table(out)))
                if bad_ck:
                    flag("WARN", f"{bad_ck} latest TLEs fail the line checksum")
                if parse_fail:
                    flag("WARN", f"{parse_fail} latest TLEs cannot be parsed by sgp4")
                if out and out[0]["objects"] and out[0]["sgp4_errors"] / out[0]["objects"] > 0.01:
                    flag("WARN", f"{out[0]['error_share']} of latest TLEs produce an SGP4 error even at their own epoch")
        elif Satrec is None:
            SECTIONS.append("### 10. TLE quality probe\n_skipped: `pip install sgp4` to enable_\n")
    finally:
        await tr.rollback()
        await conn.close()

    head = ["# Ephemeris database health report", f"_generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}_", "", "## Flags"]
    order = {"FAIL": 0, "WARN": 1, "INFO": 2}
    if FLAGS:
        for lvl, msg in sorted(FLAGS, key=lambda f: order[f[0]]):
            head.append(f"- **{lvl}** - {msg}")
    else:
        head.append("- none")
    report = "\n".join(head) + "\n\n## Details\n\n" + "\n".join(SECTIONS)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(report)
    print(report)
    print(f"\n[saved to {args.out}]")


if __name__ == "__main__":
    asyncio.run(main())
