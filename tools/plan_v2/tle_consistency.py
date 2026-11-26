"""
Plan V2, step B8: TLE/OMM consistency table (design section 4.2).

    venv\\Scripts\\python.exe -m tools.plan_v2.tle_consistency --out logs/planv2_b8_consistency.json

Method (standard "TLE consistency"): for each object, for each older element set, take the FIRST newer
set of the same object whose epoch gap falls in each age bin; propagate the older set (SGP4) to the
newer set's epoch and compare with the newer set at its own epoch. The difference is reported in
total and split radial / in-track / cross-track (frame of the newer state).

* Database: ONE `REPEATABLE READ, READ ONLY` transaction, always rolled back; **shared scope only**
  (the migration 010 view through data_scope.scoped_sql), streamed with a server-side cursor.
  Nothing is written. No network.
* Regime = perigee of the OLDER set: <400, 400-800, 800-2000, >2000 km.
* Classes reported separately: debris + rocket bodies (no propulsion); constellations that routinely
  station-keep and crewed stations (name patterns below); other payloads (may manoeuvre too).
* Percentiles are given pair-weighted and object-weighted (each object counts once per cell), so
  frequently updated objects (Starlink) do not dominate.

Limits (stated in the report): this measures CONSISTENCY between successive public element sets, not
truth; the newer set has its own error at epoch; manoeuvres between the two epochs inflate the tail.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
import time
from collections import defaultdict

import numpy as np

AGE_BINS = [(0.0, 0.25), (0.25, 1.0), (1.0, 3.0), (3.0, 7.0), (7.0, 14.0)]
BIN_LABELS = ["0-6 h", "6 h-1 d", "1-3 d", "3-7 d", "7-14 d"]
REGIMES = [(-1e9, 400.0, "<400 km"), (400.0, 800.0, "400-800 km"), (800.0, 2000.0, "800-2000 km"),
           (2000.0, 1e9, ">2000 km")]
STATION_KEEPING = re.compile(r"^(STARLINK|ONEWEB|KUIPER|HULIANWANG DIGUI|QIANFAN|ISS \(|CSS \()", re.IGNORECASE)
R_EARTH = 6378.135                         # WGS-72, as SGP4 uses

SQL = """
SELECT th.entity_id, th.epoch, th.line1, th.line2, th.element_format, th.omm,
       e.norad_id, e.name, e.object_type
FROM __ELEMENTS__ th JOIN entities e ON e.id = th.entity_id
WHERE (th.line1 IS NOT NULL AND th.line2 IS NOT NULL) OR th.omm IS NOT NULL
ORDER BY th.entity_id, th.epoch
"""


def object_class(name: str | None, object_type: str | None) -> str:
    if object_type in ("debris", "rocket_body"):
        return "debris_and_rocket_bodies"
    if object_type == "payload" and name and STATION_KEEPING.match(name):
        return "station_keeping_constellations_and_stations"
    if object_type == "payload":
        return "other_payloads"
    return "unknown_type"


def regime_of(perigee_km: float) -> int:
    for i, (lo, hi, _) in enumerate(REGIMES):
        if lo <= perigee_km < hi:
            return i
    return len(REGIMES) - 1


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cw = np.cumsum(w)
    return float(v[np.searchsorted(cw, q * cw[-1], side="left").clip(0, len(v) - 1)])


def process_object(rows: list, out: dict, counts: dict) -> None:
    from backend.elements import satrec_from_record
    sats = []
    for r in rows:
        rec = {"line1": r["line1"], "line2": r["line2"], "element_format": r["element_format"],
               "omm": json.loads(r["omm"]) if isinstance(r["omm"], str) else r["omm"], "norad_id": r["norad_id"]}
        try:
            s = satrec_from_record(rec)
        except Exception:
            counts["unbuildable_sets"] += 1
            continue
        sats.append((s.jdsatepoch + s.jdsatepochF, s))
    if len(sats) < 2:
        return
    cls = object_class(rows[0]["name"], rows[0]["object_type"])
    norad = rows[0]["norad_id"]
    epochs = np.array([e for e, _ in sats])
    for i, (ep_i, s_i) in enumerate(sats):
        a_km = s_i.a * R_EARTH
        perigee = a_km * (1.0 - s_i.ecco) - R_EARTH
        reg = regime_of(perigee)
        gaps = epochs[i + 1:] - ep_i
        for b, (lo, hi) in enumerate(AGE_BINS):
            idx = np.nonzero((gaps > lo) & (gaps <= hi))[0]
            if not len(idx):
                continue
            j = i + 1 + int(idx[0])
            s_j = sats[j][1]
            e1, r1, _ = s_i.sgp4(s_j.jdsatepoch, s_j.jdsatepochF)
            e2, r2, v2 = s_j.sgp4(s_j.jdsatepoch, s_j.jdsatepochF)
            if e1 != 0 or e2 != 0:
                counts["sgp4_errors"] += 1
                continue
            d = np.subtract(r1, r2)
            r2, v2 = np.array(r2), np.array(v2)
            u_r = r2 / np.linalg.norm(r2)
            h = np.cross(r2, v2)
            u_c = h / np.linalg.norm(h)
            u_i = np.cross(u_c, u_r)
            out["err"].append(float(np.linalg.norm(d)))
            out["radial"].append(abs(float(d @ u_r)))
            out["intrack"].append(abs(float(d @ u_i)))
            out["cross"].append(abs(float(d @ u_c)))
            out["gap"].append(float(gaps[idx[0]]))
            out["reg"].append(reg)
            out["bin"].append(b)
            out["cls"].append(cls)
            out["norad"].append(norad)


async def collect(limit_objects: int | None) -> dict:
    import asyncpg

    from backend import data_scope
    from backend.config import load_settings
    out = defaultdict(list)
    counts = defaultdict(int)
    conn = await asyncpg.connect(load_settings().database_url, timeout=20)
    meta = {}
    try:
        tx = conn.transaction(isolation="repeatable_read", readonly=True)
        await tx.start()
        try:
            await conn.execute("SET LOCAL statement_timeout = '1800s'")
            meta["read_only"] = await conn.fetchval("SHOW transaction_read_only")
            meta["isolation"] = await conn.fetchval("SHOW transaction_isolation")
            meta["scope_mode"] = (await data_scope.initialise(conn))["mode"]
            meta["view"] = data_scope.elements_view(data_scope.SHARED)
            meta["snapshot_utc"] = str(await conn.fetchval("SELECT now()"))
            sql = data_scope.scoped_sql(SQL, data_scope.SHARED)
            current, rows = None, []
            async for r in conn.cursor(sql, prefetch=20000):
                counts["sets_read"] += 1
                if r["entity_id"] != current:
                    if rows:
                        process_object(rows, out, counts)
                        counts["objects"] += 1
                        if limit_objects and counts["objects"] >= limit_objects:
                            rows = []
                            break
                    current, rows = r["entity_id"], []
                rows.append(r)
            if rows:
                process_object(rows, out, counts)
                counts["objects"] += 1
        finally:
            await tx.rollback()
    finally:
        await conn.close()
    meta["counts"] = dict(counts)
    return {"meta": meta, "pairs": {k: np.array(v) for k, v in out.items()}}


def table(p: dict, mask: np.ndarray) -> dict:
    cells = {}
    for ri, (_, _, rlabel) in enumerate(REGIMES):
        for bi, blabel in enumerate(BIN_LABELS):
            m = mask & (p["reg"] == ri) & (p["bin"] == bi)
            n = int(m.sum())
            if n == 0:
                continue
            err = p["err"][m]
            norads = p["norad"][m]
            _, inv, per_obj = np.unique(norads, return_inverse=True, return_counts=True)
            w = 1.0 / per_obj[inv]
            cells[f"{rlabel} | {blabel}"] = {
                "pairs": n, "objects": int(len(per_obj)),
                "median_gap_d": round(float(np.median(p["gap"][m])), 3),
                "q50_km": round(float(np.quantile(err, 0.50)), 3),
                "q95_km": round(float(np.quantile(err, 0.95)), 3),
                "q99_km": round(float(np.quantile(err, 0.99)), 3),
                "q99_object_weighted_km": round(weighted_quantile(err, w, 0.99), 3),
                "max_km": round(float(err.max()), 1),
                "q99_intrack_km": round(float(np.quantile(p["intrack"][m], 0.99)), 3),
                "q99_radial_km": round(float(np.quantile(p["radial"][m], 0.99)), 3),
                "q99_cross_km": round(float(np.quantile(p["cross"][m], 0.99)), 3),
                "share_over_75_km": round(float((err > 75.0).mean()), 5),
                "share_over_25_km": round(float((err > 25.0).mean()), 5),
            }
    return cells


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--limit-objects", type=int)
    args = ap.parse_args(argv)
    t0 = time.perf_counter()
    data = asyncio.run(collect(args.limit_objects))
    p = data["pairs"]
    for k in ("err", "radial", "intrack", "cross", "gap"):
        p[k] = p[k].astype(float)
    for k in ("reg", "bin", "norad"):
        p[k] = p[k].astype(int)
    p["cls"] = p["cls"].astype(str)
    every = np.ones(len(p["err"]), dtype=bool)
    result = {
        "meta": {**data["meta"], "pairs": int(len(p["err"])), "runtime_s": round(time.perf_counter() - t0, 1),
                 "age_bins_d": AGE_BINS, "regimes": [r[2] for r in REGIMES],
                 "station_keeping_pattern": STATION_KEEPING.pattern},
        "all_objects": table(p, every),
        "by_class": {c: table(p, p["cls"] == c) for c in sorted(set(p["cls"]))},
    }
    text = json.dumps(result, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(json.dumps(result["meta"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
