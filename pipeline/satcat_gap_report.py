"""Step 14: explain, from a saved SATCAT file, why objects have no element set in Ephemeris. Offline, read-only.

    python -m pipeline.satcat_gap_report --satcat data/raw/satcat/satcat_<ts>.csv \
        --ids logs/breakdown_before_satcat.json [--out docs/x.md]

Buckets (first match wins):
  decayed_per_satcat     SATCAT now has a DECAY_DATE
  not_in_satcat          NORAD id absent from the file
  docked                 ORBIT_TYPE DOC: attached to another object (no separate element set)
  not_earth_orbit        ORBIT_CENTER not EA, or ORBIT_TYPE LAN / IMP
  lost                   DATA_STATUS_CODE NCE (no current elements)
  no_initial_elements    DATA_STATUS_CODE NIE
  no_elements_available  DATA_STATUS_CODE NEA (typically not publicly released)
  public_elements        none of the above: SATCAT lists it in Earth orbit with no data-status flag,
                         i.e. CelesTrak publishes elements for it; Ephemeris does not fetch that group
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

ORDER = ("decayed_per_satcat", "not_in_satcat", "docked", "not_earth_orbit", "lost", "no_initial_elements",
         "no_elements_available", "public_elements")
MEANING = {
    "decayed_per_satcat": "SATCAT now gives a decay date (our copy had none)",
    "not_in_satcat": "not in the SATCAT file",
    "docked": "docked to another object (ORBIT_TYPE DOC); no separate element set",
    "not_earth_orbit": "not in Earth orbit: orbits the Sun, Moon or another body, or landed/impacted there",
    "lost": "lost: DATA_STATUS_CODE NCE (no current elements)",
    "no_initial_elements": "DATA_STATUS_CODE NIE (no initial elements)",
    "no_elements_available": "DATA_STATUS_CODE NEA (no elements available; typically not publicly released)",
    "public_elements": "in Earth orbit with no data-status flag: CelesTrak publishes elements; we do not fetch them",
}


def classify(row: dict | None) -> str:
    """Bucket for one SATCAT row (None = not in the file). Pure; unit-tested."""
    if row is None:
        return "not_in_satcat"
    g = lambda k: (row.get(k) or "").strip()
    if g("DECAY_DATE"):
        return "decayed_per_satcat"
    if g("ORBIT_TYPE") == "DOC":
        return "docked"
    if (g("ORBIT_CENTER") and g("ORBIT_CENTER") != "EA") or g("ORBIT_TYPE") in ("LAN", "IMP"):
        return "not_earth_orbit"
    return {"NCE": "lost", "NIE": "no_initial_elements", "NEA": "no_elements_available"}.get(g("DATA_STATUS_CODE"),
                                                                                         "public_elements")


def load_rows(path: Path) -> dict[int, dict]:
    text = path.read_text(encoding="utf-8").lstrip("﻿")
    return {int(r["NORAD_CAT_ID"]): r for r in csv.DictReader(io.StringIO(text)) if (r.get("NORAD_CAT_ID") or "").isdigit()}


def report(ids: list[int], rows: dict[int, dict]) -> dict:
    counts: Counter = Counter()
    by_type: dict[str, Counter] = defaultdict(Counter)
    examples: dict[str, list] = defaultdict(list)
    for nid in sorted(ids):
        row = rows.get(nid)
        b = classify(row)
        counts[b] += 1
        by_type[b][(row or {}).get("OBJECT_TYPE", "?")] += 1
        if len(examples[b]) < 5:
            examples[b].append({"norad_id": nid, "name": (row or {}).get("OBJECT_NAME"), "type": (row or {}).get("OBJECT_TYPE"),
                                "status": (row or {}).get("DATA_STATUS_CODE"), "center": (row or {}).get("ORBIT_CENTER"),
                                "orbit_type": (row or {}).get("ORBIT_TYPE"), "decay": (row or {}).get("DECAY_DATE"),
                                "perigee_km": (row or {}).get("PERIGEE"), "apogee_km": (row or {}).get("APOGEE")})
    return {"total": len(ids), "counts": counts, "by_type": by_type, "examples": examples}


def render(res: dict, source: str) -> str:
    lines = [f"Objects analysed: **{res['total']:,}** (the in-orbit, no-element-set objects we had classified as "
             f"\"outside the groups we fetch\"). SATCAT source: `{source}`.", "",
             "| Bucket | Count | SATCAT object types | Meaning |", "|---|---:|---|---|"]
    for b in ORDER:
        if res["counts"][b]:
            types = ", ".join(f"{t} {n:,}" for t, n in res["by_type"][b].most_common())
            lines.append(f"| {b} | {res['counts'][b]:,} | {types} | {MEANING[b]} |")
    for b in ORDER:
        if res["counts"][b]:
            lines += ["", f"Examples — {b}:", ""]
            for e in res["examples"][b]:
                lines.append(f"- {e['norad_id']} {e['name']} ({e['type']}; status '{e['status'] or ''}', centre {e['center']}, "
                             f"orbit {e['orbit_type']}, perigee/apogee {e['perigee_km']}/{e['apogee_km']} km"
                             + (f", decayed {e['decay']}" if e["decay"] else "") + ")")
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--satcat", required=True)
    ap.add_argument("--ids", required=True, help="JSON from catalog_breakdown --json (members)")
    ap.add_argument("--bucket", default="no_elements:outside_ingested_feeds")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    ids = json.loads(Path(args.ids).read_text(encoding="utf-8"))["members"][args.bucket]
    text = render(report(ids, load_rows(Path(args.satcat))), Path(args.satcat).name)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
