"""
Build backend/plan/data/radius_v3.json from the B8 consistency run (owner decision D5 = option A).

    venv\\Scripts\\python.exe -m tools.plan_v2.build_radius_table logs/planv2_b8_consistency.json

Rules written into the file header:
  * q99 per cell = max(pair-weighted q99, object-weighted q99), then made non-decreasing across
    age bins (cumulative maximum), so an older element set never gets a smaller radius;
  * a class cell with fewer than MIN_OBJECTS objects falls back to the other-payloads cell of the
    same regime and age bin (debris > 2,000 km has one object);
  * radius = max(75 km, 2 x q99 + 8 km); above 300 km the object is unresolved;
  * station-keeping constellations / crewed stations and perigee < 400 km: no radius (unresolved).
"""
from __future__ import annotations

import json
import sys

from tools.plan_v2.tle_consistency import AGE_BINS, BIN_LABELS, REGIMES, STATION_KEEPING

MIN_OBJECTS = 20
CLASSES = ("debris_and_rocket_bodies", "other_payloads")


def build(src: dict) -> dict:
    meta = src["meta"]
    table: dict = {}
    for cls in CLASSES:
        table[cls] = {}
        for _, _, rlabel in REGIMES[1:]:                       # < 400 km has no radius
            row, prev = [], 0.0
            for blabel in BIN_LABELS:
                key = f"{rlabel} | {blabel}"
                cell = src["by_class"].get(cls, {}).get(key)
                source = cls
                if cell is None or cell["objects"] < MIN_OBJECTS:
                    cell, source = src["by_class"]["other_payloads"].get(key), "other_payloads (fallback)"
                q = max(cell["q99_km"], cell["q99_object_weighted_km"])
                prev = max(prev, q)
                row.append({"age_bin": blabel, "q99_km": round(prev, 3), "q99_raw_km": round(q, 3),
                            "pairs": cell["pairs"], "objects": cell["objects"], "source": source})
            table[cls][rlabel] = row
    return {
        "version": "radius-v3",
        "created_utc": "2026-11-26",
        "decision": "Owner decision D5 = option A (2026-11-26): R = max(75 km, 2 x q99(class, regime, age bin) + 8 km); "
                    "never below 75 km.",
        "method": ("Element-set consistency (docs/internal/plan_v2_b8_radius_report.md): for each older public element set, the "
                   "first newer set of the same object in each age bin; the older set propagated by SGP4 to the newer "
                   "epoch and compared with the newer set at its epoch. Consistency, not truth: successive sets share "
                   "observations, the newer set has its own error, manoeuvres between epochs inflate the tail."),
        "source": {"file": "logs/planv2_b8_consistency.json", "snapshot_utc": meta["snapshot_utc"],
                   "transaction": f"{meta['isolation']}, read_only={meta['read_only']}", "view": meta["view"],
                   "element_sets": meta["counts"]["sets_read"], "objects": meta["counts"]["objects"],
                   "pairs": meta["pairs"]},
        "formula": {"floor_km": 75.0, "k": 2.0, "added_km": 8.0,
                    "added_km_reason": "7.5 km sampling (1-s steps, up to 15 km/s relative speed) + 0.5 km frame bound (no EOP)",
                    "cap_km": 300.0, "q99": "max(pair-weighted, object-weighted), cumulative maximum over age bins",
                    "fallback": f"class cells with fewer than {MIN_OBJECTS} objects use other_payloads"},
        "age_bins_days": [[lo, hi] for lo, hi in AGE_BINS],
        "age_bin_labels": BIN_LABELS,
        "regimes": [{"label": r[2], "perigee_km": [r[0] if r[0] > -1e8 else None, r[1] if r[1] < 1e8 else None]}
                    for r in REGIMES],
        "unbounded": {"station_keeping_name_pattern": STATION_KEEPING.pattern,
                      "perigee_below_km": 400.0,
                      "label": "manoeuvring or drag-affected: public element set cannot bound position"},
        "class_map": {"debris": "debris_and_rocket_bodies", "rocket_body": "debris_and_rocket_bodies",
                      "payload": "other_payloads", "unknown": "other_payloads"},
        "q99_km": table,
    }


def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    src = json.load(open(args[0] if args else "logs/planv2_b8_consistency.json", encoding="utf-8"))
    out = build(src)
    with open("backend/plan/data/radius_v3.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
        fh.write("\n")
    for cls, regs in out["q99_km"].items():
        for reg, row in regs.items():
            print(cls, reg, [(c["age_bin"], c["q99_km"], round(max(75.0, 2 * c["q99_km"] + 8.0), 1)) for c in row])
    return 0


if __name__ == "__main__":
    sys.exit(main())
