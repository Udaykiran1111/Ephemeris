"""Stages 2-3 (validate, normalize): OMM records -> entities + tle_history rows.

Validation rejects; it never repairs. Each accepted record must initialise SGP4
and propagate at its own epoch, so nothing unpropagatable is stored.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.elements import (
    REPUBLISH_TOLERANCE_S, ElementSetError, elements_from_satrec, epoch_datetime, is_republished, satrec_from_omm,
    set_identity,
)


@dataclass
class ValidatedRecord:
    norad_id: int
    name: str
    epoch: datetime
    omm: dict
    elements: dict


@dataclass
class ValidationReport:
    valid: list[ValidatedRecord] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)   # {"norad_id", "reason"}
    duplicates_in_feed: int = 0
    duplicates_republished: int = 0      # same set no. + rev within 2 ms of a record kept earlier in this feed

    @property
    def newest_epoch(self) -> datetime | None:
        return max((r.epoch for r in self.valid), default=None)


def validate_records(records: list[dict], *, now: datetime | None = None,
                     max_future_hours: float = 24.0) -> ValidationReport:
    now = now or datetime.now(timezone.utc)
    report = ValidationReport()
    seen: dict[tuple[int, datetime], bool] = {}
    kept: dict[int, list[tuple[datetime, tuple[int, int] | None]]] = {}
    for rec in records:
        norad = rec.get("NORAD_CAT_ID")
        try:
            sat = satrec_from_omm(rec)
        except (ElementSetError, ValueError, KeyError) as exc:
            report.rejected.append({"norad_id": norad, "reason": str(exc)[:200]})
            continue
        err, _, _ = sat.sgp4(sat.jdsatepoch, sat.jdsatepochF)
        if err != 0:
            report.rejected.append({"norad_id": norad, "reason": f"sgp4_error_at_epoch:{err}"})
            continue
        epoch = epoch_datetime(sat)
        if (epoch - now).total_seconds() > max_future_hours * 3600:
            report.rejected.append({"norad_id": norad, "reason": "epoch_too_far_in_future"})
            continue
        key = (int(norad), epoch)
        if key in seen:
            report.duplicates_in_feed += 1
            continue
        ident = set_identity(rec)
        if any(is_republished(epoch, ident, e, i) for e, i in kept.get(int(norad), ())):
            report.duplicates_republished += 1
            continue
        seen[key] = True
        kept.setdefault(int(norad), []).append((epoch, ident))
        report.valid.append(ValidatedRecord(
            norad_id=int(norad),
            name=str(rec.get("OBJECT_NAME") or "").strip() or f"NORAD {norad}",
            epoch=epoch,
            omm=dict(rec),
            elements=elements_from_satrec(sat),
        ))
    return report


# Migration 012: raw_payload is nullable and new OMM rows store NULL there (it was a byte-identical copy of omm).
# Checked per write, so the same code runs before 012 (NOT NULL: keep writing the copy) and after it.
RAW_PAYLOAD_NULLABLE_SQL = ("SELECT is_nullable = 'YES' FROM information_schema.columns "
                            "WHERE table_name = 'tle_history' AND column_name = 'raw_payload'")


async def raw_payload_for_omm(conn: Any) -> str:
    """SQL expression for raw_payload in an OMM insert: NULL after 012, else the copy of omm ($3)."""
    return "NULL" if await conn.fetchval(RAW_PAYLOAD_NULLABLE_SQL) else "$3::jsonb"


# Republished copies already stored: same entity, SAME SOURCE (a CelesTrak row is never skipped because of an
# owner-only Space-Track row), OMM, epoch within 2 ms. Identity is compared in Python (backend.elements).
STORED_NEAR_SQL = """
SELECT k.i, t.epoch, t.omm->>'ELEMENT_SET_NO' AS set_no, t.omm->>'REV_AT_EPOCH' AS rev
FROM unnest($1::bigint[], $2::timestamptz[]) WITH ORDINALITY AS k(entity_id, epoch, i)
JOIN tle_history t ON t.entity_id = k.entity_id
 AND t.epoch BETWEEN k.epoch - make_interval(secs => $3) AND k.epoch + make_interval(secs => $3)
 AND t.epoch <> k.epoch
 AND t.source = $4 AND t.element_format = 'OMM'
"""


async def republished_indexes(conn: Any, keys: list[tuple[int, datetime, tuple[int, int] | None]],
                              source: str) -> set[int]:
    """Indexes (0-based) of keys whose element set is already stored as a republished copy."""
    candidates = [(n, k) for n, k in enumerate(keys) if k[2] is not None]
    if not candidates:
        return set()
    rows = await conn.fetch(STORED_NEAR_SQL, [k[0] for _, k in candidates], [k[1] for _, k in candidates],
                            REPUBLISH_TOLERANCE_S, source)
    hit: set[int] = set()
    for r in rows:
        n, (_, epoch, ident) = candidates[r["i"] - 1]
        if is_republished(epoch, ident, r["epoch"], set_identity({"ELEMENT_SET_NO": r["set_no"], "REV_AT_EPOCH": r["rev"]})):
            hit.add(n)
    return hit


CONFIRM_COLUMN_SQL = ("SELECT count(*) FROM information_schema.columns WHERE table_name = 'tle_history' "
                      "AND column_name = 'celestrak_confirmed_at'")
CONFIRM_SQL = """
UPDATE tle_history t SET celestrak_confirmed_at = now()
FROM unnest($1::bigint[], $2::timestamptz[]) AS k(entity_id, epoch)
WHERE t.entity_id = k.entity_id AND t.epoch = k.epoch
  AND t.source = 'space-track' AND t.celestrak_confirmed_at IS NULL
"""


async def write_validated(conn: Any, valid: list[ValidatedRecord], *, source: str = "celestrak",
                          stats: dict | None = None) -> int:
    """Upsert entities, then insert OMM rows; (entity_id, epoch) duplicates are skipped, and so are republished
    copies of a stored set (same source, same ELEMENT_SET_NO and REV_AT_EPOCH, epoch within 2 ms): counted in
    stats["duplicates_republished"] when a dict is given.

    Entity classification rule is identical to ingestion.normalize (name
    heuristic never overrides a non-'payload' / SATCAT-authoritative value).
    Returns the number of tle_history rows actually inserted.
    """
    if not valid:
        return 0
    from ingestion.normalize import _classify_object_type

    skipped: list[tuple[int, datetime]] = []
    raw_expr = await raw_payload_for_omm(conn)
    async with conn.transaction():
        entity_rows = await conn.fetch(
            """
            INSERT INTO entities (norad_id, name, object_type, last_seen)
            SELECT unnest($1::int[]), unnest($2::text[]), unnest($3::text[]), now()
            ON CONFLICT (norad_id) DO UPDATE SET
                name = EXCLUDED.name,
                last_seen = now(),
                object_type = CASE
                    WHEN entities.object_type = 'payload' AND EXCLUDED.object_type != 'unknown'
                    THEN EXCLUDED.object_type
                    ELSE entities.object_type
                END
            RETURNING norad_id, id
            """,
            [r.norad_id for r in valid], [r.name for r in valid],
            [_classify_object_type(r.name) for r in valid],
        )
        ids = {row["norad_id"]: row["id"] for row in entity_rows}
        republished = await republished_indexes(
            conn, [(ids[r.norad_id], r.epoch, set_identity(r.omm)) for r in valid], source)
        if stats is not None:
            stats["duplicates_republished"] = len(republished)
        inserted = 0
        for n, r in enumerate(valid):
            if n in republished:
                continue
            e = r.elements
            status = await conn.execute(
                """
                INSERT INTO tle_history (
                    entity_id, epoch, line1, line2, element_format, omm,
                    inclination_deg, eccentricity, raan_deg, arg_perigee_deg, mean_anomaly_deg,
                    mean_motion_rev_per_day, bstar, apogee_km, perigee_km, source, raw_payload)
                VALUES ($1, $2, NULL, NULL, 'OMM', $3::jsonb,
                        $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, """ + raw_expr + """)
                ON CONFLICT (entity_id, epoch) DO NOTHING
                """,
                ids[r.norad_id], r.epoch, json.dumps(r.omm),
                e["inclination_deg"], e["eccentricity"], e["raan_deg"], e["arg_perigee_deg"],
                e["mean_anomaly_deg"], e["mean_motion_rev_per_day"], e["bstar"],
                e["apogee_km"], e["perigee_km"], source,
            )
            if status.endswith(" 1"):
                inserted += 1
            elif source == "celestrak":
                skipped.append((ids[r.norad_id], r.epoch))
        # Step 16: an identical element set already stored from Space-Track is now also independently
        # obtained from CelesTrak -> stamp celestrak_confirmed_at (the only update allowed: one nullable
        # timestamp, never the elements or source). Only after migration 010 added the column.
        if skipped and await conn.fetchval(CONFIRM_COLUMN_SQL):
            await conn.execute(CONFIRM_SQL, [k[0] for k in skipped], [k[1] for k in skipped])
    return inserted
