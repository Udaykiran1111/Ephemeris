"""
Converts raw CelesTrak TLE records into upserted Entity rows and inserted
TLEHistory rows, computing orbital elements at write time via SGP4.
"""

import json
from datetime import datetime, timezone
from typing import Any
try:
    import asyncpg
except ImportError:
    asyncpg = None

from backend.propagation import elements_from_tle


# CelesTrak rocket body name patterns — covers US, Soviet/Russian, Chinese,
# European, Indian, Japanese, and Israeli naming conventions used in TLE names.
_ROCKET_BODY_TOKENS = (
    "R/B", "ROCKET BODY", "ROCKET STAGE",
    # US
    "CENTAUR", "DELTA", "ATLAS", "TITAN", "AGENA",
    # Russian / Soviet
    "SL-", "BRIZ", "FREGAT", "BLOCK ",
    # Chinese
    "CZ-", "LM-", "CHANG ZHENG",
    # European
    "ARIANE", "SYLDA", "SPELDA",
    # Indian
    "PSLV", "GSLV",
    # Japanese
    "H-2", "H-IIA", "H-IIB", "MV ",
    # Israeli
    "SHAVIT",
)

_DEBRIS_TOKENS = ("DEB", "DEBRIS", "FRAGMENT", "FRAG ")


def _classify_object_type(name: str) -> str:
    """Name-heuristic classifier. SATCAT overrides this on first detail fetch."""
    upper = name.upper()
    if any(tok in upper for tok in _DEBRIS_TOKENS):
        return "debris"
    if any(tok in upper for tok in _ROCKET_BODY_TOKENS):
        return "rocket_body"
    if upper.strip() == "":
        return "unknown"
    return "payload"


def _julian_to_datetime(jd: float) -> datetime:
    """Converts a Julian date to a UTC datetime with microsecond rounding for Postgres TIMESTAMPTZ alignment."""
    # Julian date 2440587.5 = Unix epoch (1970-01-01 00:00:00 UTC)
    unix_seconds = (jd - 2440587.5) * 86400.0
    return datetime.fromtimestamp(round(unix_seconds, 6), tz=timezone.utc)


async def upsert_entity(conn: Any, norad_id: int, name: str) -> int:
    object_type = _classify_object_type(name)
    row = await conn.fetchrow(
        """
        INSERT INTO entities (norad_id, name, object_type, last_seen)
        VALUES ($1, $2, $3, now())
        ON CONFLICT (norad_id)
        DO UPDATE SET
            name = EXCLUDED.name,
            last_seen = now(),
            object_type = CASE
                WHEN entities.object_type = 'payload'
                     AND EXCLUDED.object_type != 'unknown'
                THEN EXCLUDED.object_type
                ELSE entities.object_type
            END
        RETURNING id
        """,
        norad_id, name, object_type,
    )
    return row["id"]


async def insert_or_update_launch(conn: Any, record: dict) -> None:
    await conn.execute(
        """
        INSERT INTO launches (launch_library_id, name, provider, vehicle, net, status, pad_location, raw_payload)
        VALUES ($1, $2, $3, $4, $5::timestamptz, $6, $7, $8)
        ON CONFLICT (launch_library_id)
        DO UPDATE SET
            status = EXCLUDED.status,
            net = EXCLUDED.net,
            fetched_at = now(),
            raw_payload = EXCLUDED.raw_payload
        """,
        record["launch_library_id"], record["name"], record["provider"],
        record["vehicle"], record["net"], record["status"], record["pad_location"],
        json.dumps(record["raw"]),
    )


async def promote_launches_to_entities(conn: Any) -> int:
    """
    For launches marked successful that don't yet have a linked entity,
    try to match them to a newly-appeared catalog entity by name similarity
    and launch-date proximity. This is a best-effort heuristic match, not
    guaranteed -- documented as such rather than presented as certain.
    """
    unlinked = await conn.fetch(
        """
        SELECT id, name, net FROM launches
        WHERE entity_id IS NULL AND status ILIKE '%success%'
          AND net > now() - interval '14 days'
        """
    )

    promoted = 0
    for launch in unlinked:
        # Loose match: an entity first seen within 3 days of the launch's
        # NET, whose name shares a token with the launch name.
        name_tokens = [t for t in launch["name"].split() if len(t) > 3]
        if not name_tokens:
            continue

        candidate = await conn.fetchrow(
            """
            SELECT id FROM entities
            WHERE first_seen BETWEEN $1::timestamptz - interval '1 day'
                                  AND $1::timestamptz + interval '3 days'
              AND name ILIKE ANY($2::text[])
            LIMIT 1
            """,
            launch["net"], [f"%{t}%" for t in name_tokens],
        )
        if candidate:
            await conn.execute(
                "UPDATE launches SET entity_id = $1 WHERE id = $2",
                candidate["id"], launch["id"],
            )
            promoted += 1

    return promoted


async def insert_tle_record(conn: Any, record: dict, source: str) -> tuple[bool, float, float]:
    """
    Returns (wrote, sgp4_time, db_time).
    wrote: True if a new TLE row was written, False if this epoch was already stored.
    sgp4_time: time spent computing SGP4 orbital elements.
    db_time: time spent querying / writing to the DB.
    """
    import time
    
    start_sgp4 = time.perf_counter()
    try:
        elements = elements_from_tle(record["line1"], record["line2"])
    except Exception:
        return False, time.perf_counter() - start_sgp4, 0.0
    sgp4_time = time.perf_counter() - start_sgp4

    start_db = time.perf_counter()
    entity_id = await upsert_entity(conn, record["norad_id"], record["name"])
    epoch = _julian_to_datetime(elements["epoch"])

    existing = await conn.fetchval(
        "SELECT 1 FROM tle_history WHERE entity_id = $1 AND epoch = $2",
        entity_id, epoch,
    )
    if existing:
        db_time = time.perf_counter() - start_db
        return False, sgp4_time, db_time

    await conn.execute(
        """
        INSERT INTO tle_history (
            entity_id, epoch, line1, line2,
            inclination_deg, eccentricity, raan_deg, arg_perigee_deg,
            mean_anomaly_deg, mean_motion_rev_per_day, bstar,
            apogee_km, perigee_km, source, raw_payload
        ) VALUES (
            $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15
        )
        """,
        entity_id, epoch, record["line1"], record["line2"],
        elements["inclination_deg"], elements["eccentricity"],
        elements["raan_deg"], elements["arg_perigee_deg"],
        elements["mean_anomaly_deg"], elements["mean_motion_rev_per_day"],
        elements["bstar"], elements["apogee_km"], elements["perigee_km"],
        source, json.dumps(record),
    )
    db_time = time.perf_counter() - start_db
    return True, sgp4_time, db_time


async def batch_insert_tle_records(conn: Any, records: list[dict], source: str) -> tuple[int, float, float]:
    """
    Ingests TLE records in batch for high performance.
    Returns (new_count, sgp4_time, db_time).
    """
    import time
    from backend.propagation import elements_from_tle
    
    if not records:
        return 0, 0.0, 0.0

    start_sgp4 = time.perf_counter()
    
    valid_records = []
    for r in records:
        try:
            elements = elements_from_tle(r["line1"], r["line2"])
            valid_records.append((r, elements))
        except Exception:
            continue
            
    sgp4_time = time.perf_counter() - start_sgp4
    
    if not valid_records:
        return 0, sgp4_time, 0.0

    start_db = time.perf_counter()
    
    # 1. Bulk Upsert Entities
    norad_ids = [pair[0]["norad_id"] for pair in valid_records]
    names = [pair[0]["name"] for pair in valid_records]
    obj_types = [_classify_object_type(name) for name in names]
    
    entity_rows = await conn.fetch(
        """
        INSERT INTO entities (norad_id, name, object_type, last_seen)
        SELECT unnest($1::int[]), unnest($2::text[]), unnest($3::text[]), now()
        ON CONFLICT (norad_id) DO UPDATE SET
            name = EXCLUDED.name,
            last_seen = now(),
            object_type = CASE
                -- Only reclassify if the current value is the generic 'payload' fallback;
                -- never override a SATCAT-authoritative value (set by orbit_details on demand).
                WHEN entities.object_type = 'payload'
                     AND EXCLUDED.object_type != 'unknown'
                THEN EXCLUDED.object_type
                ELSE entities.object_type
            END
        RETURNING norad_id, id
        """,
        norad_ids, names, obj_types
    )
    norad_to_entity_id = {row["norad_id"]: row["id"] for row in entity_rows}
    
    # 2. Get existing TLE ephemeris epochs to prevent duplication
    entity_ids = list(norad_to_entity_id.values())
    existing_rows = await conn.fetch(
        """
        SELECT entity_id, epoch FROM tle_history
        WHERE entity_id = ANY($1::bigint[])
        """,
        entity_ids
    )
    existing_pairs = {(row["entity_id"], row["epoch"]) for row in existing_rows}
    
    # Debug logging to see exactly why records are skipped
    with open("ingestion_details.log", "a") as f_log:
        f_log.write(
            f"--- BATCHING TLEs ({source}) ---\n"
            f"Valid records in batch: {len(valid_records)}\n"
            f"Mapped entities: {len(norad_to_entity_id)} / {len(norad_ids)}\n"
            f"Existing pairs in DB: {len(existing_pairs)} / {len(existing_rows)}\n"
        )
        
    # 3. Filter and prepare data for COPY
    copy_data = []
    now = datetime.now(timezone.utc)
    match_count = 0
    skip_no_entity = 0
    for r, elements in valid_records:
        entity_id = norad_to_entity_id.get(r["norad_id"])
        if not entity_id:
            skip_no_entity += 1
            continue
        epoch = _julian_to_datetime(elements["epoch"])
        if (entity_id, epoch) in existing_pairs:
            match_count += 1
            continue
            
        copy_data.append((
            entity_id,
            epoch,
            r["line1"],
            r["line2"],
            elements["inclination_deg"],
            elements["eccentricity"],
            elements["raan_deg"],
            elements["arg_perigee_deg"],
            elements["mean_anomaly_deg"],
            elements["mean_motion_rev_per_day"],
            elements["bstar"],
            elements["apogee_km"],
            elements["perigee_km"],
            source,
            now,
            json.dumps(r)
        ))
        
    with open("ingestion_details.log", "a") as f_log:
        f_log.write(
            f"Matched duplicates skipped: {match_count}\n"
            f"Skipped (no entity): {skip_no_entity}\n"
            f"Prepared for COPY: {len(copy_data)}\n"
        )
        
    # 4. Stream via COPY, falling back to executemany ON CONFLICT DO NOTHING if needed
    new_count = 0
    if copy_data:
        try:
            await conn.copy_records_to_table(
                "tle_history",
                records=copy_data,
                columns=[
                    "entity_id", "epoch", "line1", "line2",
                    "inclination_deg", "eccentricity", "raan_deg", "arg_perigee_deg",
                    "mean_anomaly_deg", "mean_motion_rev_per_day", "bstar",
                    "apogee_km", "perigee_km", "source", "fetched_at", "raw_payload"
                ]
            )
            new_count = len(copy_data)
        except asyncpg.UniqueViolationError:
            # Fallback if a race condition or microsecond boundary produces a duplicate key
            res = await conn.executemany(
                """
                INSERT INTO tle_history (
                    entity_id, epoch, line1, line2,
                    inclination_deg, eccentricity, raan_deg, arg_perigee_deg,
                    mean_anomaly_deg, mean_motion_rev_per_day, bstar,
                    apogee_km, perigee_km, source, fetched_at, raw_payload
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16)
                ON CONFLICT (entity_id, epoch) DO NOTHING
                """,
                copy_data,
            )
            new_count = len(copy_data)
        except Exception as exc:
            with open("ingestion_details.log", "a") as f_log:
                f_log.write(f"COPY ERROR: {exc}\n")
            raise exc
        
    db_time = time.perf_counter() - start_db
    return new_count, sgp4_time, db_time


async def batch_upsert_satcat_records(conn: Any, satcat_records: list[dict]) -> int:
    """
    Upserts SATCAT authoritative object_types from CelesTrak JSON records.
    Maps CelesTrak OBJECT_TYPE ("PAYLOAD", "ROCKET BODY", "DEBRIS", "UNKNOWN")
    to Ephemeris entity object_types.
    """
    if not satcat_records:
        return 0

    type_map = {
        "PAYLOAD": "payload",
        "ROCKET BODY": "rocket_body",
        "ROCKET STAGE": "rocket_body",
        "DEBRIS": "debris",
        "UNKNOWN": "unknown"
    }

    norad_ids = []
    types = []
    names = []

    for item in satcat_records:
        norad_id = item.get("NORAD_CAT_ID") or item.get("norad_id")
        raw_type = (item.get("OBJECT_TYPE") or item.get("OBJTYPE") or "").upper().strip()
        obj_name = (item.get("OBJECT_NAME") or item.get("name") or "").strip()

        if not norad_id or not raw_type:
            continue

        target_type = type_map.get(raw_type)
        if target_type:
            norad_ids.append(int(norad_id))
            types.append(target_type)
            names.append(obj_name or f"SATCAT-{norad_id}")

    if not norad_ids:
        return 0

    await conn.execute(
        """
        INSERT INTO entities (norad_id, name, object_type, last_seen)
        SELECT unnest($1::int[]), unnest($2::text[]), unnest($3::text[]), now()
        ON CONFLICT (norad_id) DO UPDATE SET
            object_type = EXCLUDED.object_type,
            name = CASE WHEN entities.name IS NULL OR entities.name = '' THEN EXCLUDED.name ELSE entities.name END,
            last_seen = now()
        """,
        norad_ids, names, types
    )
    return len(norad_ids)



