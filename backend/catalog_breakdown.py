"""Read-only catalogue breakdown (Step 13, job 1).

Every entity falls into exactly one bucket:

  decayed                      SATCAT decay date set
  in_orbit_usable              no decay date; newest usable (non-quarantined) element set propagates
                               with SGP4 to the report time without error. Split by element-set age
                               (<= 3 d "current", same as /catalog/counts; 3-14 d; > 14 d).
  in_orbit_not_usable          no decay date and no element set that SGP4 can propagate now:
      sgp4_error_<n>           has an element set, SGP4 returns error n at the report time
      element_set_invalid      has an element set that cannot be turned into a propagator
      no_elements:<reason>     never had an element set; reason, first match wins (REASON_ORDER)

Evidence for "no_elements" reasons:
  - our own columns (norad_id, name, object_type, ops_status_code, country, launch_date);
  - the CelesTrak SATCAT columns DATA_STATUS_CODE / ORBIT_CENTER / ORBIT_TYPE, which Ephemeris does not
    store. Only an October 2026 cached copy covering NORAD 1-13,350 exists (data/cache/satcat_bulk_cache.csv);
    it is used for those objects only and labelled as such.

Usage (read-only transaction; no network):  python -m backend.catalog_breakdown [--out docs/x.md]
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from backend.data_scope import SHARED, scoped

ROOT = Path(__file__).resolve().parents[1]
SATCAT_CACHE = ROOT / "data" / "cache" / "satcat_bulk_cache.csv"
CURRENT_DAYS = 3.0
SCREEN_DAYS = 14.0
RECENT_LAUNCH_DAYS = 60
TLE_NORAD_LIMIT = 99999          # 5-digit field of the TLE format; larger numbers exist only as OMM

SGP4_ERRORS = {
    1: "mean elements out of range (e >= 1 or e < 0, or a < 0.95 Earth radii)",
    2: "mean motion below zero",
    3: "perturbed eccentricity out of range",
    4: "semi-latus rectum below zero",
    5: "epoch elements are sub-orbital (deprecated code)",
    6: "satellite has decayed (radius below Earth)",
}

REASON_ORDER = (
    "not_earth_orbit",          # SATCAT ORBIT_CENTER != EA, or ORBIT_TYPE LAN/IMP without a decay date
    "satcat_no_elements",       # SATCAT DATA_STATUS_CODE NEA / NIE / NCE
    "norad_above_tle_limit",    # NORAD > 99,999: only distributed as OMM, and not in the groups we fetch
    "recent_launch",            # launched within RECENT_LAUNCH_DAYS of the report
    "us_classified_pattern",    # name "USA <n>", owner US: the US does not publish these orbits (heuristic)
    "outside_ingested_feeds",   # everything else (see note in the report)
)

REASON_TEXT = {
    "not_earth_orbit": "SATCAT says it is not in Earth orbit (orbits the Sun, Moon or another body, or landed/impacted there) but it has no decay date",
    "satcat_no_elements": "SATCAT data status says no public elements (NEA no elements available, NIE no initial elements, NCE no current elements = lost)",
    "norad_above_tle_limit": "catalogue number above 99,999 (beyond the 5-digit TLE field; published only as OMM, and not in any group we fetch)",
    "recent_launch": f"launched within the last {RECENT_LAUNCH_DAYS} days; public elements are often not yet released",
    "us_classified_pattern": "US 'USA <n>' payload: orbits of these are not published (name/owner heuristic)",
    "outside_ingested_feeds": "not in any CelesTrak group Ephemeris has fetched (only 'active' plus a few supplementary groups; the full catalogue is never fetched)",
}

USA_NAME = re.compile(r"^USA[ -]?\d+", re.I)


def load_satcat_cache(path: Path = SATCAT_CACHE) -> dict[int, dict]:
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            nid = (row.get("NORAD_CAT_ID") or "").strip()
            if nid.isdigit():
                out[int(nid)] = row
    return out


def no_element_reason(ent: dict, satcat: dict | None, today: date) -> tuple[str, str]:
    """(reason key, evidence) for an in-orbit entity with no element set. Pure; unit-tested."""
    if satcat:
        centre = (satcat.get("ORBIT_CENTER") or "").strip()
        otype = (satcat.get("ORBIT_TYPE") or "").strip()
        if (centre and centre != "EA") or otype in ("LAN", "IMP"):
            return "not_earth_orbit", f"SATCAT cache: ORBIT_CENTER={centre or '-'}, ORBIT_TYPE={otype or '-'}"
        status = (satcat.get("DATA_STATUS_CODE") or "").strip()
        if status in ("NEA", "NIE", "NCE"):
            return "satcat_no_elements", f"SATCAT cache: DATA_STATUS_CODE={status}"
    if (ent.get("norad_id") or 0) > TLE_NORAD_LIMIT:
        return "norad_above_tle_limit", f"NORAD {ent['norad_id']}"
    ld = ent.get("launch_date")
    if ld and (today - ld).days <= RECENT_LAUNCH_DAYS:
        return "recent_launch", f"launched {ld.isoformat()}"
    if USA_NAME.match(ent.get("name") or "") and (ent.get("country") or "") == "US":
        return "us_classified_pattern", f"name {ent['name']}, owner US"
    return "outside_ingested_feeds", f"{ent.get('object_type')}, ops status '{ent.get('ops_status_code') or ''}'"


def age_bucket(age_days: float) -> str:
    if age_days <= CURRENT_DAYS:
        return "current (<= 3 d)"
    if age_days <= SCREEN_DAYS:
        return "3-14 d"
    return "> 14 d"


def sgp4_status(rec: dict, when: datetime) -> tuple[str, float | None]:
    """('ok' | 'sgp4_error_<n>' | 'element_set_invalid', altitude km)."""
    from sgp4.api import jday
    from backend.elements import satrec_from_record
    try:
        sat = satrec_from_record(rec)
    except Exception:
        return "element_set_invalid", None
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
    err, r, _v = sat.sgp4(jd, fr)
    if err:
        return f"sgp4_error_{err}", None
    return "ok", (sum(c * c for c in r) ** 0.5) - 6378.137


ENTITY_SQL = """
SELECT e.id, e.norad_id, e.name, e.object_type, e.ops_status_code, e.country, e.launch_date, e.decay_date,
       EXISTS (SELECT 1 FROM tle_history t WHERE t.entity_id = e.id AND t.source <> 'space-track') AS any_elements  -- data-scope: count-only, shared
FROM entities e
"""
LATEST_SQL = """
SELECT DISTINCT ON (t.entity_id) t.entity_id, t.epoch, t.line1, t.line2, t.omm, t.element_format
FROM __ELEMENTS__ t JOIN entities e ON e.id = t.entity_id
WHERE e.decay_date IS NULL
ORDER BY t.entity_id, t.epoch DESC
"""


async def collect(conn: Any, when: datetime, satcat: dict[int, dict]) -> dict:
    ents = [dict(r) for r in await conn.fetch(ENTITY_SQL)]
    latest = {r["entity_id"]: dict(r) for r in await scoped(conn, SHARED).fetch(LATEST_SQL)}
    today = when.date()
    top: Counter = Counter()
    sub: dict[str, Counter] = defaultdict(Counter)
    examples: dict[str, list] = defaultdict(list)
    members: dict[str, list[int]] = defaultdict(list)

    def add(group: str, key: str, ent: dict, note: str) -> None:
        top[group] += 1
        sub[group][key] += 1
        if group == "in_orbit_not_usable":
            members[key].append(ent["norad_id"])
        bucket = f"{group}/{key}"
        if len(examples[bucket]) < 5:
            examples[bucket].append({"norad_id": ent["norad_id"], "name": ent["name"], "type": ent["object_type"],
                                     "launch": ent["launch_date"].isoformat() if ent["launch_date"] else None,
                                     "note": note})

    for ent in sorted(ents, key=lambda e: (e["norad_id"] or 0)):
        if ent["decay_date"] is not None:
            add("decayed", "with element sets" if ent["any_elements"] else "no element sets", ent,
                f"decay date {ent['decay_date'].isoformat()}")
            continue
        rec = latest.get(ent["id"])
        if rec is None:
            if ent["any_elements"]:
                add("in_orbit_not_usable", "all element sets quarantined", ent, "every element set quarantined")
            else:
                key, ev = no_element_reason(ent, satcat.get(ent["norad_id"]), today)
                add("in_orbit_not_usable", f"no_elements:{key}", ent, ev)
            continue
        status, alt = sgp4_status(rec, when)
        age = (when - rec["epoch"]).total_seconds() / 86400
        if status == "ok":
            add("in_orbit_usable", age_bucket(age), ent, f"epoch {rec['epoch']:%Y-%m-%d}, age {age:.1f} d, alt {alt:,.0f} km")
        else:
            add("in_orbit_not_usable", status, ent, f"epoch {rec['epoch']:%Y-%m-%d}, age {age:.1f} d")
    return {"as_of": when, "total": len(ents), "top": top, "sub": sub, "examples": examples,
            "satcat_cache_rows": len(satcat), "members": members}


def render(res: dict) -> str:
    when = res["as_of"]
    lines = [f"# Catalogue breakdown ({when:%Y-%m-%d %H:%M} UTC, read-only)", "",
             f"Total entities: **{res['total']:,}**. Buckets are exclusive and sum to the total. "
             "\"Usable\" = newest non-quarantined element set propagates with SGP4 to the report time without error.",
             "", "| Bucket | Count | Share |", "|---|---:|---:|"]
    for g in ("decayed", "in_orbit_usable", "in_orbit_not_usable"):
        lines.append(f"| {g} | {res['top'][g]:,} | {100 * res['top'][g] / res['total']:.1f}% |")
    for g in ("decayed", "in_orbit_usable", "in_orbit_not_usable"):
        lines += ["", f"## {g} ({res['top'][g]:,})", "", "| Sub-bucket | Count | Meaning |", "|---|---:|---|"]
        for key, n in res["sub"][g].most_common():
            meaning = ""
            if key.startswith("no_elements:"):
                meaning = REASON_TEXT[key.split(":", 1)[1]]
            elif key.startswith("sgp4_error_"):
                meaning = "SGP4 error: " + SGP4_ERRORS.get(int(key.rsplit("_", 1)[1]), "unknown")
            lines.append(f"| {key} | {n:,} | {meaning} |")
        for key, _n in res["sub"][g].most_common():
            lines += ["", f"Examples — {g} / {key}:", ""]
            for ex in res["examples"][f"{g}/{key}"]:
                lines.append(f"- {ex['norad_id']} {ex['name']} ({ex['type']}, launched {ex['launch'] or '?'}) — {ex['note']}")
    return "\n".join(lines) + "\n"


async def main(argv: Iterable[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--json")
    ap.add_argument("--satcat", help="SATCAT CSV for DATA_STATUS_CODE/ORBIT_CENTER/ORBIT_TYPE (default: October cache)")
    args = ap.parse_args(list(argv) if argv is not None else None)
    import asyncpg
    dsn = os.environ.get("DATABASE_URL", "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg", "postgresql"), ssl=False)
    try:
        async with conn.transaction(readonly=True):
            res = await collect(conn, datetime.now(timezone.utc),
                                load_satcat_cache(Path(args.satcat)) if args.satcat else load_satcat_cache())
    finally:
        await conn.close()
    text = render(res)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps({"total": res["total"], "top": res["top"],
                                               "sub": {k: dict(v) for k, v in res["sub"].items()},
                                               "members": res["members"]}, indent=2), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    asyncio.run(main())
