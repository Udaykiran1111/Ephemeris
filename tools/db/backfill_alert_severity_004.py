"""Backfill / re-rate alert severity and suppression (migration 004 onward).

    python tools/db/backfill_alert_severity_004.py --dsn <url>                      # dry run (read-only)
    python tools/db/backfill_alert_severity_004.py --dsn <url> --apply              # rows with severity IS NULL
    python tools/db/backfill_alert_severity_004.py --dsn <url> --apply --rerate     # also rows rated by an older model
    ... add --allow-live to write to the live 'ephemeris' database (after approval)

Uses backend.alerting.severity.classify, the same code that rates new alerts.
Only severity, severity_reason, severity_model and suppressed_reason are
written; status, trigger values, detail and lifecycle fields are never touched.

"As of alert time" means the element sets the monitor could actually have
used: epoch <= created_at AND fetched_at <= created_at. (v1 of this tool used
epoch only, which counted element sets ingested later; corrected 2026-11-24.)
For conjunction-rule alerts the relative speed at closest approach is
re-derived from those element sets (1 s steps, +/-15 min around the recorded
closest_approach_time). A reproducibility note (stored vs recomputed miss) is
printed for review and never written.
"""
import argparse
import asyncio
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import asyncpg  # noqa: E402

from backend.alerting.assemblies import registry_assembly  # noqa: E402
from backend.alerting.severity import CONJUNCTION_RULES, SEVERITY_MODEL_VERSION, classify  # noqa: E402
from backend.elements import ElementSetError, international_designator, satrec_from_record  # noqa: E402
from backend.propagation import _propagate_satrec  # noqa: E402

SELECT_SQL = """
SELECT a.id, a.rule, a.trigger_value, a.detail, a.created_at, a.status,
       {suppressed_col},
       a.entity_id, a.related_entity_id,
       e.norad_id AS norad_a, r.norad_id AS norad_b
FROM alerts a
JOIN entities e ON e.id = a.entity_id
LEFT JOIN entities r ON r.id = a.related_entity_id
{where}
ORDER BY a.id
"""

# Suppression reasons this tool computes itself; anything else is preserved.
DERIVED_SUPPRESSION_PREFIXES = ("same_assembly:", "superseded_by_ingestion_status")

AS_OF_SQL = """
SELECT t.id, t.line1, t.line2, t.element_format, t.omm, t.epoch
FROM tle_history_usable t
WHERE t.entity_id = $1 AND t.epoch <= $2 AND t.fetched_at <= $2
ORDER BY t.epoch DESC LIMIT 1
"""


def _detail(r) -> dict:
    d = r["detail"]
    if isinstance(d, str):
        d = json.loads(d)
    return d or {}


def refine(rec_a, rec_b, tca: datetime) -> tuple[float, float] | None:
    """(min distance km, relative speed km/s at that minimum) near the recorded TCA."""
    try:
        sa, sb = satrec_from_record(rec_a), satrec_from_record(rec_b)
    except (ElementSetError, ValueError):
        return None
    best = None
    for s in range(-900, 901):
        t = tca + timedelta(seconds=s)
        pa, pb = _propagate_satrec(sa, t), _propagate_satrec(sb, t)
        if pa is None or pb is None:
            continue
        d = sum((x - y) ** 2 for x, y in zip(pa["position_km"], pb["position_km"])) ** 0.5
        if best is None or d < best[0]:
            v = sum((x - y) ** 2 for x, y in zip(pa["velocity_km_s"], pb["velocity_km_s"])) ** 0.5
            best = (d, v)
    return best


async def conjunction_context(conn, r) -> dict:
    ctx = {"max_element_age_days": None, "launch_a": None, "launch_b": None,
           "rel_speed_kms": None, "recomputed_km": None}
    ra = await conn.fetchrow(AS_OF_SQL, r["entity_id"], r["created_at"])
    rb = await conn.fetchrow(AS_OF_SQL, r["related_entity_id"], r["created_at"]) if r["related_entity_id"] else None
    if ra:
        ctx["launch_a"] = international_designator(dict(ra))
    if rb:
        ctx["launch_b"] = international_designator(dict(rb))
    if ra and rb:
        ctx["max_element_age_days"] = max((r["created_at"] - x["epoch"]).total_seconds() / 86400.0 for x in (ra, rb))
        tca_s = _detail(r).get("closest_approach_time")
        if tca_s:
            got = refine(dict(ra), dict(rb), datetime.fromisoformat(tca_s))
            if got:
                ctx["recomputed_km"], ctx["rel_speed_kms"] = got
    return ctx


async def plan_row(conn, r) -> tuple[tuple, dict]:
    ctx = {}
    suppressed = None
    if r["rule"] in CONJUNCTION_RULES:
        name = registry_assembly(r["norad_a"], r["norad_b"])
        if name:
            suppressed = f"same_assembly:registry:{name}"
        ctx = await conjunction_context(conn, r)   # also for suppressed rows, so the stored reason is accurate
    elif r["rule"] == "catalog_gap":
        suppressed = "superseded_by_ingestion_status"
    # Suppressions this tool does not derive (e.g. 'synthetic_test_data', set by a
    # reviewed data action) are always preserved; re-rating must never un-suppress.
    existing = r["existing_suppressed"]
    if existing and not existing.startswith(DERIVED_SUPPRESSION_PREFIXES):
        suppressed = existing
    sev = classify(r["rule"], r["trigger_value"], _detail(r),
                   max_element_age_days=ctx.get("max_element_age_days"),
                   launch_a=ctx.get("launch_a"), launch_b=ctx.get("launch_b"),
                   rel_speed_kms=ctx.get("rel_speed_kms"))
    return (r["id"], sev.level, sev.reason, sev.model, suppressed), ctx


async def main(dsn: str, apply: bool, allow_live: bool, rerate: bool) -> None:
    db = urlparse(dsn).path.lstrip("/")
    if apply and db == "ephemeris" and not allow_live:
        raise SystemExit("refusing to --apply on live 'ephemeris' without --allow-live")
    conn = await asyncpg.connect(dsn)
    try:
        if not apply:
            tx = conn.transaction(readonly=True)
            await tx.start()
        has_col = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'alerts' AND column_name = 'severity')")
        if apply and not has_col:
            raise SystemExit("migration 004 is not applied here; refusing --apply")
        if not has_col:
            where, args = "", ()
            print("note: migration 004 not applied; dry run treats every alert as un-rated")
        elif rerate:
            where, args = "WHERE a.severity IS NULL OR a.severity_model IS DISTINCT FROM $1", (SEVERITY_MODEL_VERSION,)
        else:
            where, args = "WHERE a.severity IS NULL", ()
        suppressed_col = "a.suppressed_reason AS existing_suppressed" if has_col else "NULL::text AS existing_suppressed"
        rows = await conn.fetch(SELECT_SQL.format(where=where, suppressed_col=suppressed_col), *args)
        prev = {}
        if has_col and rows:
            prev = {x["id"]: x["severity"] for x in await conn.fetch(
                "SELECT id, severity FROM alerts WHERE id = ANY($1::bigint[])", [r["id"] for r in rows])}

        plan, ctxs = [], []
        for r in rows:
            p, c = await plan_row(conn, r)
            plan.append(p)
            ctxs.append(c)

        by, visible, changed = Counter(), Counter(), Counter()
        for p, r in zip(plan, rows):
            by[(r["rule"], p[1], p[4] or "-")] += 1
            if p[4] is None and p[1] in ("critical", "high"):
                visible[(r["rule"], p[1])] += 1
            if prev.get(r["id"]) and prev[r["id"]] != p[1]:
                changed[(r["rule"], prev[r["id"]], p[1])] += 1
        mode = "APPLY" if apply else "DRY-RUN (read-only)"
        print(f"database={db} mode={mode} model={SEVERITY_MODEL_VERSION} rerate={rerate} rows={len(rows)}")
        print("rule | severity | suppressed_reason | count")
        for (rule, level, sup), n in sorted(by.items()):
            print(f"  {rule} | {level} | {sup} | {n}")
        print("severity changes vs stored (rule | from -> to | count):")
        for (rule, a, b), n in sorted(changed.items()):
            print(f"  {rule} | {a} -> {b} | {n}")
        if not changed:
            print("  (none)")
        print("default view after this run (critical/high, unsuppressed):")
        for (rule, level), n in sorted(visible.items()):
            print(f"  {rule} | {level} | {n}")
        print(f"  total visible among processed rows: {sum(visible.values())} of {len(rows)}")
        print("unsuppressed conjunction-rule alerts (review):")
        for p, r, c in zip(plan, rows, ctxs):
            if r["rule"] in CONJUNCTION_RULES and p[4] is None:
                rec = c.get("recomputed_km")
                rs = c.get("rel_speed_kms")
                age = c.get("max_element_age_days")
                print(f"  id={p[0]} {r['rule']} {r['norad_a']}-{r['norad_b']} stored={r['trigger_value']:.3f} km "
                      f"recomputed={'n/a' if rec is None else f'{rec:.3f} km'} "
                      f"rel={'n/a' if rs is None else f'{rs * 1000:.1f} m/s'} "
                      f"age={'n/a' if age is None else f'{age:.2f} d'} "
                      f"launch={c.get('launch_a')}/{c.get('launch_b')} -> {p[1]}: {p[2]}")
        if apply:
            async with conn.transaction():
                await conn.executemany(
                    "UPDATE alerts SET severity=$2, severity_reason=$3, severity_model=$4, suppressed_reason=$5 "
                    "WHERE id=$1", plan)
            left = await conn.fetchval(
                "SELECT count(*) FROM alerts WHERE severity IS NULL OR severity_model IS DISTINCT FROM $1",
                SEVERITY_MODEL_VERSION)
            print(f"applied; alerts not on {SEVERITY_MODEL_VERSION}: {left}")
        else:
            await tx.rollback()
    finally:
        await conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--allow-live", action="store_true")
    ap.add_argument("--rerate", action="store_true", help="also re-rate rows rated by an older severity model")
    a = ap.parse_args()
    asyncio.run(main(a.dsn, a.apply, a.allow_live, a.rerate))
