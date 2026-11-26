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


async def check_orbit_decay_and_maneuvers(conn: asyncpg.Connection) -> int:
    """
    For each entity: compare its two MOST RECENT TLEs (not all pairs in window).
    Compute rate-normalized inclination change (deg/day) and perigee decay (km/day).
    Only insert alert if:
      - Rate exceeds threshold, AND
      - Entity has no alert of the same rule in the last COOLDOWN_DAYS
    """

    # One invocation-level identifier joins alert provenance without changing
    # alert selection, cooldown, or persistence behavior.
    maneuver_run_id = str(uuid4())
    processing_timestamp = datetime.now(timezone.utc)
    maneuver_configuration = canonical_configuration(
        threshold_deg_per_day=INCLINATION_RATE_DEG_PER_DAY_THRESHOLD,
        cooldown_days=MANEUVER_COOLDOWN_DAYS,
        history_window_days=MANEUVER_HISTORY_WINDOW_DAYS,
        minimum_gap_seconds_exclusive=MANEUVER_MINIMUM_GAP_SECONDS,
    )

    # ── 1. Get most-recent consecutive TLE pairs per entity ──────────────────
    # Using DISTINCT ON entity_id × epoch rank to get only the pair of
    # (latest TLE, second-latest TLE) — avoids inflating alert count from
    # comparing every pair in a 14-day window.
    rows = await scoped(conn, SHARED).fetch(
        """
        WITH ranked AS (
            SELECT
                entity_id,
                id,
                epoch,
                inclination_deg,
                perigee_km, line1, line2, omm, element_format, source, fetched_at,
                ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY epoch DESC) AS rn
            FROM __ELEMENTS__
            WHERE epoch > now() - interval '14 days'
        ),
        latest  AS (SELECT * FROM ranked WHERE rn = 1),
        second  AS (SELECT * FROM ranked WHERE rn = 2)
        SELECT
            l.entity_id,
            e.norad_id,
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
            EXTRACT(EPOCH FROM (l.epoch - s.epoch)) / 86400.0  AS days_elapsed
        FROM latest l
        JOIN second s ON s.entity_id = l.entity_id
        JOIN entities e ON e.id = l.entity_id
        WHERE EXTRACT(EPOCH FROM (l.epoch - s.epoch)) > 3600  -- at least 1h gap
          AND l.inclination_deg IS NOT NULL
          AND s.inclination_deg IS NOT NULL
        """
    )

    alerts_written = 0

    for row in rows:
        entity_id    = row["entity_id"]
        # asyncpg returns EXTRACT(EPOCH FROM interval) as decimal.Decimal — cast to float
        days_elapsed = float(row["days_elapsed"]) if row["days_elapsed"] else None
        if not days_elapsed or days_elapsed <= 0:
            continue

        curr_inc   = float(row["curr_inc"])   if row["curr_inc"]   is not None else None
        prev_inc   = float(row["prev_inc"])   if row["prev_inc"]   is not None else None
        curr_per   = float(row["curr_perigee"]) if row["curr_perigee"] is not None else None
        prev_per   = float(row["prev_perigee"]) if row["prev_perigee"] is not None else None
        curr_epoch = row["curr_epoch"]


        # ── Inclination maneuver check ──────────────────────────────────────
        if curr_inc is not None and prev_inc is not None:
            inc_rate = abs(curr_inc - prev_inc) / days_elapsed
            if inc_rate >= INCLINATION_RATE_DEG_PER_DAY_THRESHOLD:
                already = await conn.fetchval(
                    """
                    SELECT 1 FROM alerts
                    WHERE entity_id = $1 AND rule = 'maneuver_detected'
                      AND created_at > now() - ($2 || ' days')::interval
                    LIMIT 1
                    """,
                    entity_id, str(MANEUVER_COOLDOWN_DAYS)
                )
                if not already:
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
                           severity, severity_reason, severity_model)
                        VALUES ($1, 'maneuver_detected', $2, $3, $4::jsonb, $5, $6, $7)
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
                    )
                    alerts_written += 1

        # ── Orbit decay check ────────────────────────────────────────────────
        if curr_per is not None and prev_per is not None and not perigees_physically_valid(prev_per, curr_per):
            print(f"[ANOMALY] decay check skipped for entity {entity_id}: physically impossible perigee "
                  f"(prev {prev_per:.1f} km, curr {curr_per:.1f} km) -- invalid element set")
        elif curr_per is not None and prev_per is not None:
            perigee_drop = prev_per - curr_per
            decay_rate = perigee_drop / days_elapsed

            # OUTLIER SANITY FILTER:
            # Distinguish bad TLE single-epoch corrupted rows from genuine high-decay reentry:
            # - Stable orbits (perigee > 200 km): A single-epoch perigee drop > 15 km in < 24h
            #   is physically impossible without propulsion, representing corrupted source TLE parsing.
            # - Terminal Re-entry (perigee <= 200 km): Drag accelerates exponentially. High decay rates
            #   (50–200+ km/day) are REAL and must NOT be filtered out.
            is_bad_tle_outlier = (
                curr_per > 200.0 and perigee_drop > MAX_PHYSICAL_PERIGEE_DROP_KM_SINGLE_EPOCH and days_elapsed < 1.0
            )

            if decay_rate >= DECAY_RATE_KM_PER_DAY_THRESHOLD and not is_bad_tle_outlier:
                already = await conn.fetchval(
                    """
                    SELECT 1 FROM alerts
                    WHERE entity_id = $1 AND rule = 'orbit_decay_anomaly'
                      AND created_at > now() - ($2 || ' days')::interval
                    LIMIT 1
                    """,
                    entity_id, str(DECAY_COOLDOWN_DAYS)
                )
                if not already:
                    await conn.execute(
                        """
                        INSERT INTO alerts
                          (entity_id, rule, trigger_value, threshold_value, detail,
                           severity, severity_reason, severity_model)
                        VALUES ($1, 'orbit_decay_anomaly', $2, $3, $4::jsonb, $5, $6, $7)
                        """,
                        entity_id,
                        decay_rate,
                        DECAY_RATE_KM_PER_DAY_THRESHOLD,
                        json.dumps({
                            "prev_perigee_km":     round(prev_per, 3),
                            "curr_perigee_km":     round(curr_per, 3),
                            "decay_rate_km_per_day": round(decay_rate, 3),
                            "days_elapsed":        round(days_elapsed, 3),
                            "curr_epoch":          curr_epoch.isoformat(),
                        }),
                        *_severity_args("orbit_decay_anomaly", decay_rate, {"curr_perigee_km": curr_per}),
                    )
                    alerts_written += 1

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
