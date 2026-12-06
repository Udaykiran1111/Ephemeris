"""
Ephemeris anomaly engine v2 — corrected to eliminate J2 false positives.

Why RAAN was removed from maneuver detection:
  The J2 gravitational harmonic causes RAAN (right ascension of ascending node)
  to precess continuously at ~6-7 deg/day at LEO inclinations. This is
  predictable orbital mechanics — NOT a maneuver. A 0.3 deg/day threshold
  triggers on every object in LEO every time two consecutive TLEs are compared.
  To use RAAN correctly you would need to subtract the predicted J2 drift first
  (which requires integrating the exact J2 formula over the epoch gap). That
  complexity is out of scope for v1 — so RAAN is dropped entirely.

Correct maneuver signals:
  1. INCLINATION rate (deg/day) — J2 does NOT change inclination. Any
     inclination change > 0.1 deg/day is virtually guaranteed to be propulsion.
     Threshold = 5× the maximum natural non-maneuver noise (~0.02 deg/day).

  2. PERIGEE DECAY rate (km/day) — unambiguous: if perigee drops faster than
     natural drag, the object either fired a retrograde burn or entered very
     dense atmosphere. Threshold = 5 km/day.

Per-entity cooldown:
  An entity gets at most ONE alert per rule per 7 days. This prevents flooding
  from Starlink constellation maintenance maneuvers (which are frequent but 
  already well-understood — only the first detection per window matters).
"""

import json
import re
from datetime import datetime, timezone
from uuid import uuid4
import asyncpg
from backend.alerting.severity import classify
from backend.maneuver_provenance import (
    MANEUVER_ALGORITHM_VERSION,
    build_maneuver_provenance,
    canonical_configuration,
    compose_maneuver_alert_detail,
)
from backend.data_scope import SHARED, scoped
from backend.catalog_stats import CONSTELLATION_PATTERN

# ─── Thresholds (named, physically justified) ──────────────────────────────
# INCLINATION MANEUVER: 0.1 deg/day
# J2 + solar radiation → max natural inclination drift ≈ 0.02 deg/day.
# 0.1 deg/day = 5× noise floor. Extremely unlikely without propulsion.
INCLINATION_RATE_DEG_PER_DAY_THRESHOLD = 0.1

# ORBIT DECAY: 5 km/day perigee drop
# Natural drag at 400km LEO → 0.05–0.5 km/day. 5 km/day = 10–100× natural.
DECAY_RATE_KM_PER_DAY_THRESHOLD = 5.0

# OUTLIER SANITY BOUNDS (Data-quality filtering):
# Isolated single-epoch perigee drops > 15 km (when perigee > 200 km) or calculated decay rates > 50 km/day
# are physically impossible for stable LEO satellites without atmospheric re-entry.
# These represent malformed/corrupted TLE parses from public feeds and must be excluded.
MAX_PHYSICAL_PERIGEE_DROP_KM_SINGLE_EPOCH = 15.0
MAX_DECAY_RATE_KM_PER_DAY = 50.0

# PHYSICAL VALIDITY (Step 8b-2): a perigee below 0 km (perigee radius inside the Earth)
# cannot describe an orbiting object; it means the element set itself is invalid
# (e.g. alert 403425, CLUSTER II-FM8, perigee -101.5 km). Such pairs never raise a
# decay alert.
MIN_PHYSICAL_PERIGEE_KM = 0.0


def perigees_physically_valid(*perigees_km: float | None) -> bool:
    """False when any given perigee is missing or below 0 km."""
    return all(p is not None and p >= MIN_PHYSICAL_PERIGEE_KM for p in perigees_km)

# CATALOG GAP: 3 days without new TLE for a recently-tracked object
CATALOG_GAP_DAYS_THRESHOLD = 3

# COOLDOWN: one alert per rule per entity per window (prevents alert floods)
MANEUVER_COOLDOWN_DAYS = 7
DECAY_COOLDOWN_DAYS = 7
MANEUVER_HISTORY_WINDOW_DAYS = 14
MANEUVER_MINIMUM_GAP_SECONDS = 3600


def _severity_args(rule: str, trigger: float, detail: dict) -> tuple[str, str, str]:
    sev = classify(rule, trigger, detail)
    return sev.level, sev.reason, sev.model


# DECAY PAIRING (2026-12-06, owner-approved fixes before the monitors are switched on):
# * the two compared element sets must be >= DECAY_MIN_GAP_HOURS apart: the newest set is compared with the newest
#   set at least 12 h older (not simply the previous one). Scratch run on the live copy: 289 of 328 decay alerts
#   compared sets < 12 h apart, where a 1-2 km change in fitted mean perigee (fit noise, station-keeping) already
#   reads as >= 5 km/day; over >= 12 h the same noise stays under the threshold.
# * station-keeping constellations are excluded (same name list as radius-v3 / the Constellations definition):
#   their perigee changes are controlled (raising, lowering, disposal), not anomalous decay.
# * objects already marked decayed (entities.decay_date set) are excluded.
# * only perigees below DECAY_MAX_PERIGEE_KM are checked: above ~1,000 km drag cannot lower a perigee by km/day;
#   changes there are luni-solar (HEO), station-keeping (GEO) or fit noise. Scratch run: 8 of the 18 decay alerts
#   left after the rules above had perigees of 1,384-36,060 km (GEO comsats, MMS, Centaur/Fregat stages).
DECAY_MIN_GAP_HOURS = 12.0
DECAY_MAX_PERIGEE_KM = 1000.0

ANOMALY_PAIRS_SQL = """
WITH ranked AS (
    SELECT
        entity_id,
        id,
        epoch,
        inclination_deg,
        perigee_km, line1, line2, omm, element_format, source, fetched_at,
        ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY epoch DESC) AS rn
    FROM __ELEMENTS__
    WHERE epoch > coalesce($1::timestamptz, now()) - interval '14 days'
      AND ($1::timestamptz IS NULL OR (epoch <= $1::timestamptz AND fetched_at <= $1::timestamptz))  -- replay only
),
latest  AS (SELECT * FROM ranked WHERE rn = 1),
second  AS (SELECT * FROM ranked WHERE rn = 2),
decay_prev AS (
    SELECT DISTINCT ON (r.entity_id) r.entity_id, r.id, r.epoch, r.perigee_km
    FROM ranked r JOIN latest l ON l.entity_id = r.entity_id
    WHERE r.epoch <= l.epoch - make_interval(secs => $2 * 3600.0)
    ORDER BY r.entity_id, r.epoch DESC
)
SELECT
    l.entity_id,
    e.norad_id,
    e.name               AS entity_name,
    e.decay_date         AS entity_decay_date,
    l.id                 AS curr_tle_history_id,
    s.id                 AS prev_tle_history_id,
    l.epoch              AS curr_epoch,
    s.epoch              AS prev_epoch,
    l.line1              AS curr_line1,
    l.line2              AS curr_line2,
    s.line1              AS prev_line1,
    s.line2              AS prev_line2,
    l.omm                AS curr_omm,
    s.omm                AS prev_omm,
    l.element_format     AS curr_element_format,
    s.element_format     AS prev_element_format,
    l.source             AS curr_source,
    s.source             AS prev_source,
    l.fetched_at         AS curr_fetched_at,
    s.fetched_at         AS prev_fetched_at,
    l.inclination_deg    AS curr_inc,
    s.inclination_deg    AS prev_inc,
    l.perigee_km         AS curr_perigee,
    s.perigee_km         AS prev_perigee,
    EXTRACT(EPOCH FROM (l.epoch - s.epoch)) / 86400.0  AS days_elapsed,
    d.id                 AS decay_prev_tle_history_id,
    d.epoch              AS decay_prev_epoch,
    d.perigee_km         AS decay_prev_perigee,
    EXTRACT(EPOCH FROM (l.epoch - d.epoch)) / 86400.0  AS decay_days_elapsed
FROM latest l
JOIN entities e ON e.id = l.entity_id
LEFT JOIN second s ON s.entity_id = l.entity_id
LEFT JOIN decay_prev d ON d.entity_id = l.entity_id
"""

COOLDOWN_SQL = """
SELECT 1 FROM alerts
WHERE entity_id = $1 AND rule = $2
  AND created_at > coalesce($4::timestamptz, now()) - ($3 || ' days')::interval
LIMIT 1
"""


def decay_exclusion(name: str | None, decay_date, as_of: datetime) -> str | None:
    """Why an object is not checked for anomalous decay, or None."""
    if decay_date is not None:
        dd = decay_date if isinstance(decay_date, datetime) else datetime(decay_date.year, decay_date.month,
                                                                         decay_date.day, tzinfo=timezone.utc)
        if dd <= as_of:
            return "decayed"
    if name and re.match(CONSTELLATION_PATTERN, name.upper()):
        return "constellation"
    return None


async def check_orbit_decay_and_maneuvers(conn: asyncpg.Connection, *, as_of: datetime | None = None,
                                          stats: dict | None = None) -> int:
    """
    Maneuver: for each entity compare its two MOST RECENT element sets (>= 1 h apart); constellations
    (station-keeping is routine there) and decayed objects are excluded, as for decay (2026-12-06).
    Decay: compare the most recent set with the most recent set >= DECAY_MIN_GAP_HOURS older; constellations,
    decayed objects and perigees >= DECAY_MAX_PERIGEE_KM are excluded. An alert is inserted only if the rate exceeds the threshold and the entity has
    no alert of the same rule in the last COOLDOWN_DAYS.

    as_of: None in production (now). A past time replays a cycle on a scratch copy (only sets fetched by then;
    alerts stamped with that time) to measure the steady-state rate. stats: counts per outcome when a dict is given.
    """
    st = stats if stats is not None else {}
    for k in ("pairs", "maneuver_written", "decay_written", "decay_excluded_constellation", "decay_excluded_decayed",
              "decay_no_set_12h_older", "decay_excluded_high_perigee", "decay_cooldown", "maneuver_cooldown",
              "maneuver_excluded_constellation", "maneuver_excluded_decayed"):
        st.setdefault(k, 0)
    when = as_of or datetime.now(timezone.utc)

    # One invocation-level identifier joins alert provenance without changing
    # alert selection, cooldown, or persistence behavior.
    maneuver_run_id = str(uuid4())
    processing_timestamp = when
    maneuver_configuration = canonical_configuration(
        threshold_deg_per_day=INCLINATION_RATE_DEG_PER_DAY_THRESHOLD,
        cooldown_days=MANEUVER_COOLDOWN_DAYS,
        history_window_days=MANEUVER_HISTORY_WINDOW_DAYS,
        minimum_gap_seconds_exclusive=MANEUVER_MINIMUM_GAP_SECONDS,
    )

    rows = await scoped(conn, SHARED).fetch(ANOMALY_PAIRS_SQL, as_of, DECAY_MIN_GAP_HOURS)
    st["pairs"] += len(rows)

    alerts_written = 0

    for row in rows:
        entity_id    = row["entity_id"]
        curr_epoch = row["curr_epoch"]
        curr_per   = float(row["curr_perigee"]) if row["curr_perigee"] is not None else None

        excluded = decay_exclusion(row["entity_name"], row["entity_decay_date"], when)

        # ── Inclination maneuver check: latest vs previous set, > 1 h apart; same exclusions as decay ──
        days_elapsed = float(row["days_elapsed"]) if row["days_elapsed"] is not None else None
        curr_inc   = float(row["curr_inc"])   if row["curr_inc"]   is not None else None
        prev_inc   = float(row["prev_inc"])   if row["prev_inc"]   is not None else None
        if (days_elapsed and days_elapsed * 86400.0 > MANEUVER_MINIMUM_GAP_SECONDS
                and curr_inc is not None and prev_inc is not None):
            inc_rate = abs(curr_inc - prev_inc) / days_elapsed
            if inc_rate >= INCLINATION_RATE_DEG_PER_DAY_THRESHOLD and excluded:
                st["maneuver_excluded_" + excluded] += 1          # would have fired; not checked
            elif inc_rate >= INCLINATION_RATE_DEG_PER_DAY_THRESHOLD:
                already = await conn.fetchval(COOLDOWN_SQL, entity_id, "maneuver_detected",
                                              str(MANEUVER_COOLDOWN_DAYS), as_of)
                if already:
                    st["maneuver_cooldown"] += 1
                else:
                    maneuver_provenance = build_maneuver_provenance(
                        entity_id=entity_id,
                        norad_id=row["norad_id"],
                        previous=row,
                        current=row,
                        elapsed_seconds=days_elapsed * 86400.0,
                        previous_inclination_deg=prev_inc,
                        current_inclination_deg=curr_inc,
                        rate_deg_per_day=inc_rate,
                        threshold_deg_per_day=INCLINATION_RATE_DEG_PER_DAY_THRESHOLD,
                        configuration=maneuver_configuration,
                        processing_timestamp=processing_timestamp,
                        run_id=maneuver_run_id,
                        algorithm_version=MANEUVER_ALGORITHM_VERSION,
                    )
                    await conn.execute(
                        """
                        INSERT INTO alerts
                          (entity_id, rule, trigger_value, threshold_value, detail,
                           severity, severity_reason, severity_model, created_at)
                        VALUES ($1, 'maneuver_detected', $2, $3, $4::jsonb, $5, $6, $7, coalesce($8::timestamptz, now()))
                        """,
                        entity_id,
                        inc_rate,
                        INCLINATION_RATE_DEG_PER_DAY_THRESHOLD,
                        json.dumps(compose_maneuver_alert_detail(
                            previous_inclination_deg=prev_inc,
                            current_inclination_deg=curr_inc,
                            rate_deg_per_day=inc_rate,
                            days_elapsed=days_elapsed,
                            current_epoch=curr_epoch,
                            provenance=maneuver_provenance,
                        )),
                        # severity args appended AFTER detail (detail stays positional arg 4)
                        *_severity_args("maneuver_detected", inc_rate, {}),
                        as_of,
                    )
                    alerts_written += 1
                    st["maneuver_written"] += 1

        # ── Orbit decay check: newest set vs the newest set >= 12 h older ─────────────────────────────
        if excluded:
            st["decay_excluded_" + excluded] += 1
            continue
        if row["decay_prev_epoch"] is None:
            st["decay_no_set_12h_older"] += 1
            continue
        decay_days = float(row["decay_days_elapsed"])
        prev_per = float(row["decay_prev_perigee"]) if row["decay_prev_perigee"] is not None else None
        if curr_per is not None and prev_per is not None and not perigees_physically_valid(prev_per, curr_per):
            print(f"[ANOMALY] decay check skipped for entity {entity_id}: physically impossible perigee "
                  f"(prev {prev_per:.1f} km, curr {curr_per:.1f} km) -- invalid element set")
        elif prev_per is not None and prev_per >= DECAY_MAX_PERIGEE_KM:
            st["decay_excluded_high_perigee"] += 1
        elif curr_per is not None and prev_per is not None:
            perigee_drop = prev_per - curr_per
            decay_rate = perigee_drop / decay_days

            # OUTLIER SANITY FILTER:
            # Distinguish bad TLE single-epoch corrupted rows from genuine high-decay reentry:
            # - Stable orbits (perigee > 200 km): A single-epoch perigee drop > 15 km in < 24h
            #   is physically impossible without propulsion, representing corrupted source TLE parsing.
            # - Terminal Re-entry (perigee <= 200 km): Drag accelerates exponentially. High decay rates
            #   (50–200+ km/day) are REAL and must NOT be filtered out.
            is_bad_tle_outlier = (
                curr_per > 200.0 and perigee_drop > MAX_PHYSICAL_PERIGEE_DROP_KM_SINGLE_EPOCH and decay_days < 1.0
            )

            if decay_rate >= DECAY_RATE_KM_PER_DAY_THRESHOLD and not is_bad_tle_outlier:
                already = await conn.fetchval(COOLDOWN_SQL, entity_id, "orbit_decay_anomaly",
                                              str(DECAY_COOLDOWN_DAYS), as_of)
                if already:
                    st["decay_cooldown"] += 1
                else:
                    await conn.execute(
                        """
                        INSERT INTO alerts
                          (entity_id, rule, trigger_value, threshold_value, detail,
                           severity, severity_reason, severity_model, created_at)
                        VALUES ($1, 'orbit_decay_anomaly', $2, $3, $4::jsonb, $5, $6, $7, coalesce($8::timestamptz, now()))
                        """,
                        entity_id,
                        decay_rate,
                        DECAY_RATE_KM_PER_DAY_THRESHOLD,
                        json.dumps({
                            "prev_perigee_km":     round(prev_per, 3),
                            "curr_perigee_km":     round(curr_per, 3),
                            "decay_rate_km_per_day": round(decay_rate, 3),
                            "days_elapsed":        round(decay_days, 3),
                            "curr_epoch":          curr_epoch.isoformat(),
                            "prev_epoch":          row["decay_prev_epoch"].isoformat(),
                            "prev_tle_history_id": row["decay_prev_tle_history_id"],
                            "curr_tle_history_id": row["curr_tle_history_id"],
                            "min_gap_hours":       DECAY_MIN_GAP_HOURS,
                        }),
                        *_severity_args("orbit_decay_anomaly", decay_rate, {"curr_perigee_km": curr_per}),
                        as_of,
                    )
                    alerts_written += 1
                    st["decay_written"] += 1

    return alerts_written


async def check_catalog_gaps(conn: asyncpg.Connection) -> int:
    """
    DEPRECATED (remediation Step 4): no longer scheduled. Per-object gap alerts
    flooded the alert list (38k+ rows); staleness is now one ingestion status
    (pipeline.status). Kept for reference; do not schedule.

    Flags entities that have gone quiet — no new TLE in CATALOG_GAP_DAYS_THRESHOLD days
    — but were actively tracked (at least one TLE in the last 60 days).

    Per-entity deduplication: one gap alert per entity per last_epoch value.
    """
    stale_entities = await scoped(conn, SHARED).fetch(
        """
        SELECT e.id AS entity_id, MAX(t.epoch) AS last_epoch
        FROM entities e
        JOIN __ELEMENTS__ t ON t.entity_id = e.id
        WHERE t.epoch > now() - interval '60 days'
        GROUP BY e.id
        HAVING MAX(t.epoch) < now() - ($1 || ' days')::interval
        """,
        str(CATALOG_GAP_DAYS_THRESHOLD),
    )

    alerts_written = 0
    for row in stale_entities:
        entity_id, last_epoch = row["entity_id"], row["last_epoch"]
        gap_days = float(
            await conn.fetchval(
                "SELECT EXTRACT(EPOCH FROM (now() - $1)) / 86400.0", last_epoch
            )
        )
        already = await conn.fetchval(
            """
            SELECT 1 FROM alerts
            WHERE entity_id = $1 AND rule = 'catalog_gap'
              AND (detail->>'last_epoch')::timestamptz = $2
            LIMIT 1
            """,
            entity_id, last_epoch,
        )
        if already:
            continue

        await conn.execute(
            """
            INSERT INTO alerts (entity_id, rule, trigger_value, threshold_value, detail)
            VALUES ($1, 'catalog_gap', $2, $3, $4::jsonb)
            """,
            entity_id,
            gap_days,
            float(CATALOG_GAP_DAYS_THRESHOLD),
            json.dumps({
                "last_epoch": last_epoch.isoformat(),
                "gap_days": round(gap_days, 1)
            }),
        )
        alerts_written += 1

    return alerts_written
