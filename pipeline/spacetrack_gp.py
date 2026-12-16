"""Space-Track GP merge into tle_history (Step 15). OFFLINE-BUILT: never run against live data yet.

Merge rules (docs/internal/step14_spacetrack_plan.md section 2.3):
  1. Newest epoch wins: nothing to do here; the usable "latest" is the newest-epoch row whatever its source.
  2. Same object + same epoch already stored  -> keep the existing row (never overwrite, never delete);
     count duplicate_same_epoch; if the mean elements differ beyond rounding, also count
     same_epoch_mismatch (data-quality signal, never resolved automatically).
  3. New epoch for a known, not-decayed object -> insert with source='space-track'.
  4. NORAD id not in entities                 -> no entity is created; count not_in_entities.
  5. Object marked decayed in entities         -> skipped; count decayed_in_entities.
Validation is the existing pipeline.normalize_omm.validate_records (rejects, never repairs).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pipeline.normalize_omm import ValidatedRecord

SOURCE = "space-track"
EXAMPLES = 5
NOT_IN_ENTITIES_SAMPLE = 20
# "Beyond rounding": OMM JSON carries ~8 significant digits; these are far above that noise.
TOLERANCE = {
    "inclination_deg": 1e-4, "raan_deg": 1e-4, "arg_perigee_deg": 1e-3, "mean_anomaly_deg": 1e-3,
    "eccentricity": 1e-7, "mean_motion_rev_per_day": 1e-7,
}


@dataclass(frozen=True)
class KnownEntity:
    entity_id: int
    decayed: bool


@dataclass
class MergePlan:
    inserts: list[tuple[int, ValidatedRecord]] = field(default_factory=list)   # (entity_id, record)
    counts: dict[str, int] = field(default_factory=lambda: {
        "new_epoch": 0, "duplicate_same_epoch": 0, "same_epoch_mismatch": 0,
        "not_in_entities": 0, "decayed_in_entities": 0})
    mismatch_examples: list[dict] = field(default_factory=list)
    not_in_entities_sample: list[int] = field(default_factory=list)

    def detail(self) -> dict:
        return {"merge": dict(self.counts), "mismatch_examples": self.mismatch_examples,
                "not_in_entities_sample": self.not_in_entities_sample}


def elements_differ(a: dict, b: dict) -> list[str]:
    """Names of mean elements that differ beyond TOLERANCE (missing values are not a difference). Pure."""
    out = []
    for k, tol in TOLERANCE.items():
        x, y = a.get(k), b.get(k)
        if x is None or y is None:
            continue
        d = abs(float(x) - float(y))
        if k in ("raan_deg", "arg_perigee_deg", "mean_anomaly_deg"):
            d = min(d, 360.0 - d)
        if d > tol:
            out.append(k)
    return out


def plan_merge(valid: list[ValidatedRecord], known: dict[int, KnownEntity],
               existing: dict[tuple[int, datetime], dict]) -> MergePlan:
    """Pure. `known`: norad_id -> KnownEntity; `existing`: (entity_id, epoch) -> stored elements."""
    plan = MergePlan()
    for rec in valid:
        ent = known.get(rec.norad_id)
        if ent is None:
            plan.counts["not_in_entities"] += 1
            if len(plan.not_in_entities_sample) < NOT_IN_ENTITIES_SAMPLE:
                plan.not_in_entities_sample.append(rec.norad_id)
            continue
        if ent.decayed:
            plan.counts["decayed_in_entities"] += 1
            continue
        stored = existing.get((ent.entity_id, rec.epoch))
        if stored is None:
            plan.counts["new_epoch"] += 1
            plan.inserts.append((ent.entity_id, rec))
            continue
        plan.counts["duplicate_same_epoch"] += 1
        diff = elements_differ(rec.elements, stored)
        if diff:
            plan.counts["same_epoch_mismatch"] += 1
            if len(plan.mismatch_examples) < EXAMPLES:
                plan.mismatch_examples.append({"norad_id": rec.norad_id, "epoch": rec.epoch.isoformat(),
                                               "stored_source": stored.get("source"), "fields": diff})
    return plan


# ---------------------------------------------------------------- DB side (tested with a fake connection)

KNOWN_SQL = "SELECT norad_id, id, decay_date IS NOT NULL AS decayed FROM entities WHERE norad_id = ANY($1::int[])"
EXISTING_SQL = """
SELECT t.entity_id, t.epoch, t.source, t.inclination_deg, t.eccentricity, t.raan_deg, t.arg_perigee_deg,
       t.mean_anomaly_deg, t.mean_motion_rev_per_day
FROM tle_history t
JOIN unnest($1::bigint[], $2::timestamptz[]) AS k(entity_id, epoch)
  ON t.entity_id = k.entity_id AND t.epoch = k.epoch
"""
INSERT_SQL = """
INSERT INTO tle_history (
    entity_id, epoch, line1, line2, element_format, omm,
    inclination_deg, eccentricity, raan_deg, arg_perigee_deg, mean_anomaly_deg,
    mean_motion_rev_per_day, bstar, apogee_km, perigee_km, source, raw_payload)
VALUES ($1, $2, NULL, NULL, 'OMM', $3::jsonb, $4, $5, $6, $7, $8, $9, $10, $11, $12, 'space-track', {raw})
ON CONFLICT (entity_id, epoch) DO NOTHING
"""


BOUNDARY_VIEWS_SQL = ("SELECT count(*) FROM pg_views WHERE schemaname = 'public' "
                      "AND viewname IN ('tle_history_shared', 'tle_history_owner')")


async def load_merge_inputs(conn: Any, valid: list[ValidatedRecord]):
    known = {r["norad_id"]: KnownEntity(r["id"], r["decayed"])
             for r in await conn.fetch(KNOWN_SQL, sorted({v.norad_id for v in valid}))}
    keys = [(known[v.norad_id].entity_id, v.epoch) for v in valid if v.norad_id in known]
    existing = {}
    if keys:
        for r in await conn.fetch(EXISTING_SQL, [k[0] for k in keys], [k[1] for k in keys]):
            existing[(r["entity_id"], r["epoch"])] = dict(r)
    return known, existing


async def write_merge(conn: Any, plan: MergePlan) -> int:
    """Insert plan.inserts only. Never updates or deletes; never creates entities. Returns rows inserted
    (a row that appeared concurrently is skipped by ON CONFLICT and counted as a duplicate)."""
    if not plan.inserts:
        return 0
    if await conn.fetchval(BOUNDARY_VIEWS_SQL) != 2:
        raise RuntimeError("Space-Track rows may only be written after migration 010 (private-data views)")
    from pipeline.normalize_omm import raw_payload_for_omm      # migration 012: NULL raw_payload once nullable
    insert_sql = INSERT_SQL.format(raw=await raw_payload_for_omm(conn))
    inserted = 0
    async with conn.transaction():
        for entity_id, r in plan.inserts:
            e = r.elements
            status = await conn.execute(
                insert_sql, entity_id, r.epoch, json.dumps(r.omm),
                e["inclination_deg"], e["eccentricity"], e["raan_deg"], e["arg_perigee_deg"],
                e["mean_anomaly_deg"], e["mean_motion_rev_per_day"], e["bstar"], e["apogee_km"], e["perigee_km"])
            if status.endswith(" 1"):
                inserted += 1
            else:
                plan.counts["new_epoch"] -= 1
                plan.counts["duplicate_same_epoch"] += 1
    return inserted
