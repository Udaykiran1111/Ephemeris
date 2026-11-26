"""
Conjunction risk and co-orbital proximity detection.

conjunction_risk        -- forward-propagates pairs of objects and flags
                           close approaches below a distance threshold.
co_orbital_proximity    -- a close approach that ALSO coincides with a
                           recent maneuver_detected alert on one of the two
                           objects -- the pattern used in real public
                           reporting on deliberate rendezvous/shadowing
                           (e.g. Kosmos 2542/2543, 2019-2020).

Note on scale: checking every pair of ~20,000+ tracked objects is
O(n^2) and not something to run naively against the full catalog. This
implementation deliberately checks conjunctions only among a bounded,
already-cataloged subset (active payloads + stations), which is both a
performance necessity and an honest scope limitation worth stating.

Results are "TLE-based screening, not operational": sampled 5-minute steps,
no covariance, no probability of collision. Same-assembly pairs (station
modules, docked vehicles) are excluded and counted (backend.alerting.assemblies).
Severity is stored at write time (backend.alerting.severity).
"""

from datetime import datetime, timezone, timedelta
import json
import asyncpg

from backend.alerting.assemblies import STATION_CORE_NORADS, same_assembly_reason
from backend.alerting.severity import SCREENING_LABEL, classify
from backend.elements import ElementSetError, international_designator, satrec_from_record
from backend.propagation import _propagate_satrec
from backend.data_scope import SHARED, scoped

CONJUNCTION_DISTANCE_KM_THRESHOLD = 5.0     # closest-approach distance considered risky
CONJUNCTION_LOOKAHEAD_HOURS = 24
CONJUNCTION_STEP_MINUTES = 5
CO_ORBITAL_MANEUVER_WINDOW_DAYS = 7          # a maneuver within this many days of a close approach

# Outcome counters of the most recent check_conjunctions() call (logs/tests).
last_run_stats: dict[str, int] = {}


def watchlist_query() -> tuple[str, list]:
    """Station modules by NORAD id + the 50 most recently seen non-decayed payloads.

    Replaces name matching: ILIKE '%ISS%' also matched 'ISS DEB' and 'ISS OBJECT ...'.
    """
    sql = (
        "(SELECT id FROM entities WHERE norad_id = ANY($1::int[])) "
        "UNION "
        "(SELECT id FROM entities WHERE object_type = 'payload' AND decay_date IS NULL "
        "ORDER BY last_seen DESC LIMIT 50)"
    )
    return sql, [sorted(STATION_CORE_NORADS)]


async def _latest_tle(conn: asyncpg.Connection, entity_id: int) -> dict | None:
    row = await scoped(conn, SHARED).fetchrow(
        "SELECT t.line1, t.line2, t.element_format, t.omm, t.epoch, e.norad_id "
        "FROM __ELEMENTS__ t JOIN entities e ON e.id = t.entity_id "
        "WHERE t.entity_id = $1 ORDER BY t.epoch DESC LIMIT 1",
        entity_id,
    )
    return dict(row) if row else None


def _closest_approach(rec_a: dict, rec_b: dict, hours: int, step_minutes: int) -> dict | None:
    """Steps forward in time, returns the minimum sampled distance (km) and when it occurs.

    Each record may carry TLE lines or OMM JSON; the Satrec is built once per object.
    """
    try:
        sat_a, sat_b = satrec_from_record(rec_a), satrec_from_record(rec_b)
    except (ElementSetError, ValueError):
        return None
    now = datetime.now(timezone.utc)
    steps = int((hours * 60) / step_minutes)

    min_distance = None
    min_time = None
    min_rel_speed = None
    separations: list[float] = []
    rel_speeds: list[float] = []

    for i in range(steps):
        t = now + timedelta(minutes=i * step_minutes)
        pos_a = _propagate_satrec(sat_a, t)
        pos_b = _propagate_satrec(sat_b, t)
        if pos_a is None or pos_b is None:
            continue

        ax, ay, az = pos_a["position_km"]
        bx, by, bz = pos_b["position_km"]
        distance = ((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2) ** 0.5
        va, vb = pos_a["velocity_km_s"], pos_b["velocity_km_s"]
        rel_speed = sum((p - q) ** 2 for p, q in zip(va, vb)) ** 0.5
        separations.append(distance)
        rel_speeds.append(rel_speed)

        if min_distance is None or distance < min_distance:
            min_distance = distance
            min_time = t
            min_rel_speed = rel_speed

    if min_distance is None:
        return None
    return {"distance_km": min_distance, "time": min_time, "rel_speed_kms": min_rel_speed,
            "separations_km": separations, "rel_speeds_kms": rel_speeds}


async def check_conjunctions(conn: asyncpg.Connection, entity_ids: list[int]) -> int:
    """
    Checks all pairs within the given entity_id list (intended to be a
    bounded watchlist -- stations + a curated set of payloads -- not the
    full catalog) for close approaches in the next CONJUNCTION_LOOKAHEAD_HOURS.
    """
    global last_run_stats
    alerts_written = 0
    stats = {"pairs": 0, "below_threshold": 0, "excluded_same_assembly": 0, "suppressed_duplicate": 0}
    last_run_stats = stats
    tles = {}
    for eid in entity_ids:
        tle = await _latest_tle(conn, eid)
        if tle:
            tles[eid] = tle

    ids = list(tles.keys())
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            entity_a, entity_b = ids[i], ids[j]
            stats["pairs"] += 1
            rec_a, rec_b = tles[entity_a], tles[entity_b]
            approach = _closest_approach(
                rec_a, rec_b,
                CONJUNCTION_LOOKAHEAD_HOURS, CONJUNCTION_STEP_MINUTES,
            )
            if approach is None or approach["distance_km"] > CONJUNCTION_DISTANCE_KM_THRESHOLD:
                continue
            stats["below_threshold"] += 1

            assembly = same_assembly_reason(rec_a.get("norad_id"), rec_b.get("norad_id"),
                                            approach["separations_km"], approach["rel_speeds_kms"])
            if assembly:
                stats["excluded_same_assembly"] += 1
                print(f"[CONJUNCTION] excluded same-assembly pair "
                      f"{rec_a.get('norad_id')}-{rec_b.get('norad_id')} ({assembly})")
                continue

            computed_at = datetime.now(timezone.utc)
            ages = [(computed_at - r["epoch"]).total_seconds() / 86400.0
                    for r in (rec_a, rec_b) if r.get("epoch") is not None]
            max_age = max(ages) if len(ages) == 2 else None
            launch_a, launch_b = international_designator(rec_a), international_designator(rec_b)
            sev_ctx = dict(max_element_age_days=max_age, launch_a=launch_a, launch_b=launch_b,
                           rel_speed_kms=approach["rel_speed_kms"])
            conj_sev = classify("conjunction_risk", approach["distance_km"], {}, **sev_ctx)

            already_flagged = await conn.fetchval(
                """
                SELECT 1 FROM alerts
                WHERE rule = 'conjunction_risk'
                  AND ((entity_id = $1 AND related_entity_id = $2) OR (entity_id = $2 AND related_entity_id = $1))
                  AND created_at > now() - interval '6 hours'
                """,
                entity_a, entity_b,
            )
            if already_flagged:
                stats["suppressed_duplicate"] += 1
                continue

            await conn.execute(
                """
                INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail,
                                    severity, severity_reason, severity_model)
                VALUES ($1, $2, 'conjunction_risk', $3, $4, $5::jsonb, $6, $7, $8)
                """,
                entity_a, entity_b, approach["distance_km"], CONJUNCTION_DISTANCE_KM_THRESHOLD,
                json.dumps({
                    "closest_approach_time": approach["time"].isoformat(),
                    "relative_speed_km_s": round(approach["rel_speed_kms"], 4),
                    "max_element_age_days": None if max_age is None else round(max_age, 3),
                    "international_designators": [launch_a, launch_b],
                    "sampling_step_minutes": CONJUNCTION_STEP_MINUTES,
                    "screening_basis": SCREENING_LABEL,
                }),
                conj_sev.level, conj_sev.reason, conj_sev.model,
            )
            alerts_written += 1

            # --- co_orbital_proximity: close approach + a recent maneuver on either object ---
            recent_maneuver = await conn.fetchrow(
                """
                SELECT entity_id, trigger_value, created_at FROM alerts
                WHERE rule = 'maneuver_detected'
                  AND entity_id IN ($1, $2)
                  AND created_at > now() - ($3 || ' days')::interval
                ORDER BY created_at DESC
                LIMIT 1
                """,
                entity_a, entity_b, str(CO_ORBITAL_MANEUVER_WINDOW_DAYS),
            )
            if recent_maneuver:
                prox_sev = classify("co_orbital_proximity", approach["distance_km"], {}, **sev_ctx)
                proximity_alert = await conn.fetchrow(
                    """
                    INSERT INTO alerts (entity_id, related_entity_id, rule, trigger_value, threshold_value, detail,
                                        severity, severity_reason, severity_model)
                    VALUES ($1, $2, 'co_orbital_proximity', $3, $4, $5::jsonb, $6, $7, $8)
                    RETURNING id
                    """,
                    recent_maneuver["entity_id"],
                    entity_b if recent_maneuver["entity_id"] == entity_a else entity_a,
                    approach["distance_km"], CONJUNCTION_DISTANCE_KM_THRESHOLD,
                    json.dumps({
                        "closest_approach_time": approach["time"].isoformat(),
                        "maneuvering_entity_id": recent_maneuver["entity_id"],
                        "maneuver_inclination_or_raan_delta_deg": recent_maneuver["trigger_value"],
                        "maneuver_detected_at": recent_maneuver["created_at"].isoformat(),
                        "note": (
                            "Close approach coincides with a recent maneuver on one object -- "
                            "consistent with deliberate rendezvous, not just coincidental proximity. "
                            "Requires analyst review to confirm; not asserted as fact."
                        ),
                        "screening_basis": SCREENING_LABEL,
                        "maneuver_signal": "experimental",
                    }),
                    prox_sev.level, prox_sev.reason, prox_sev.model,
                )
                alerts_written += 1

                # --- Auto-create case for co_orbital_proximity (with deduplication) ---
                try:
                    name_a = await conn.fetchval("SELECT name FROM entities WHERE id = $1", entity_a)
                    name_b = await conn.fetchval("SELECT name FROM entities WHERE id = $1", entity_b)

                    # Deduplication: check if an open case created by conjunction_engine already exists for this pair in the last 7 days
                    existing_case_id = await conn.fetchval(
                        """
                        SELECT c.id FROM cases c
                        JOIN case_alerts ca ON c.id = ca.case_id
                        JOIN alerts a ON ca.alert_id = a.id
                        WHERE c.status = 'open'
                          AND c.created_by = 'conjunction_engine'
                          AND a.entity_id IN ($1, $2) AND a.related_entity_id IN ($1, $2)
                          AND c.created_at > now() - interval '7 days'
                        LIMIT 1
                        """,
                        entity_a, entity_b,
                    )

                    if existing_case_id:
                        await conn.execute(
                            "INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                            existing_case_id, proximity_alert["id"],
                        )
                        print(
                            f"[CONJUNCTION] Deduplication: Appended proximity alert #{proximity_alert['id']} "
                            f"to existing open case #{existing_case_id}"
                        )
                    else:
                        async with conn.transaction():
                            case_title = f"[AUTO] Co-orbital proximity: {name_a or entity_a} <-> {name_b or entity_b}"
                            case_notes = (
                                f"Automated case created by conjunction engine.\n"
                                f"Closest approach: {approach['distance_km']:.2f} km at {approach['time'].isoformat()}\n"
                                f"Maneuvering entity: {name_a if recent_maneuver['entity_id'] == entity_a else name_b}\n"
                                f"Maneuver detected at: {recent_maneuver['created_at'].isoformat()}\n"
                                f"Maneuver trigger value (deg/day): {recent_maneuver['trigger_value']}\n\n"
                                f"This close approach coincides with a recent maneuver on one object, "
                                f"consistent with deliberate rendezvous or shadowing behavior. "
                                f"Requires analyst review to confirm; not asserted as fact."
                            )
                            case_row = await conn.fetchrow(
                                """
                                INSERT INTO cases (title, created_by, notes)
                                VALUES ($1, 'conjunction_engine', $2)
                                RETURNING id
                                """,
                                case_title, case_notes,
                            )
                            # Link conjunction_risk alert (last inserted for this pair)
                            conj_alert_id = await conn.fetchval(
                                """
                                SELECT id FROM alerts
                                WHERE rule = 'conjunction_risk'
                                  AND ((entity_id = $1 AND related_entity_id = $2) OR (entity_id = $2 AND related_entity_id = $1))
                                ORDER BY created_at DESC LIMIT 1
                                """,
                                entity_a, entity_b,
                            )
                            if conj_alert_id:
                                await conn.execute(
                                    "INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                                    case_row["id"], conj_alert_id,
                                )
                            # Link co_orbital_proximity alert
                            await conn.execute(
                                "INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                                case_row["id"], proximity_alert["id"],
                            )

                        # Log output safely outside the transaction block
                        try:
                            print(
                                f"[CONJUNCTION] Auto-created case #{case_row['id']}: {case_title} "
                                f"(linked {2 if conj_alert_id else 1} alerts)"
                            )
                        except Exception:
                            safe_title = case_title.encode("ascii", "replace").decode("ascii")
                            print(f"[CONJUNCTION] Auto-created case #{case_row['id']}: {safe_title}")
                except Exception as case_err:
                    print(f"[CONJUNCTION] Auto-case creation failed: {case_err}")

    return alerts_written

