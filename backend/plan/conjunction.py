"""
Ephemeris Plan Pillar - High-Performance Conjunction Screening Engine

For each timestep in the ascent trajectory timeline:
1. Broad-phase culls the catalog to objects whose orbital perigee can
   physically reach the trajectory's altitude ceiling (apogee/perigee filter),
   eliminating the majority of objects before any SGP4 propagation runs.
2. Propagates the surviving catalog to the trajectory timestamp via SGP4.
3. Computes TEME-frame miss distance and relative velocity for V1 provided
   trajectories (legacy response field names remain unchanged).
4. Categorizes risk level (none | low | medium | high) using a threshold that
   grows with TLE age (older TLEs carry more positional uncertainty).
5. Fuse Cross-Link Extension: checks 14-day precedent anomaly alerts for
   conflicting objects and escalates a Fuse case on medium/high risk matches
   against an object with unexplained recent behavior.
"""
import math
from datetime import datetime, timezone, timedelta
from typing import Any

import numpy as np
from sgp4.api import Satrec, jday
from backend.elements import epoch_datetime, satrec_from_record

from backend.propagation import propagate_positions_vectorized
from backend.plan.models import TrajectoryTimeline, ConjunctionReport, ConjunctionMatch
from backend.data_scope import SHARED, scoped

MU = 398600.4418   # km^3 / s^2
R_EARTH = 6378.137  # km

RISK_THRESHOLDS_KM = {
    "high": 5.0,
    "medium": 15.0,
    "low": 50.0,
}

# The existing quality heuristic treats TLEs older than 14 days as stale.  A
# provided-trajectory result now refuses to call a corridor clear when any
# altitude-relevant catalogue record is beyond that quality boundary.
MAX_SCREENABLE_TLE_AGE_DAYS = 14.0

# Confidence-scaled screening margin (see evaluate_launch_conjunctions).
# "validated" trajectories get no multiplier (1.0, implicit default) since
# we've actually verified those flight paths; "provided" trajectories get a
# small buffer since we haven't independently verified a customer's own
# ephemeris; "approximate" gets the largest buffer since Tier 3 guidance is
# documented as not reliably closing a precise orbit.
CONFIDENCE_SCREENING_MULTIPLIER = {
    "validated": 1.0,
    "provided": 1.5,
    "approximate": 3.0,
}


async def fetch_catalog_tles(conn: Any, scope: str = SHARED) -> list[dict]:
    """Fetches entities with active TLE data from PostgreSQL (using latest epoch in tle_history)."""
    if conn is None:
        return []
    rows = await scoped(conn, scope).fetch(
        """
        SELECT DISTINCT ON (e.id) e.id as entity_id, e.norad_id, e.name, e.object_type,
               th.line1, th.line2, th.element_format, th.omm
        FROM entities e
        JOIN __ELEMENTS__ th ON th.entity_id = e.id
        WHERE (th.line1 IS NOT NULL AND th.line2 IS NOT NULL) OR th.omm IS NOT NULL
        ORDER BY e.id, th.epoch DESC
        """
    )
    return [dict(r) for r in rows]


async def check_precedent_anomalies(conn: Any, entity_id: int, window_days: int = 14) -> int:
    """Queries count of precedent behavioral anomaly alerts for this entity within the past N days."""
    if conn is None:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    val = await conn.fetchval(
        """
        SELECT COUNT(*)
        FROM alerts
        WHERE entity_id = $1 AND created_at >= $2 AND rule IN ('maneuver_detected', 'orbit_decay_anomaly')
        """,
        entity_id, cutoff,
    )
    return val or 0


async def escalate_fuse_case(
    conn: Any,
    plan_name: str,
    norad_id: int,
    entity_name: str,
    miss_dist_km: float,
    precedent_count: int,
):
    """Escalates a high-risk launch conjunction with an anomalous satellite to a Fuse case."""
    title = f"[PLAN-FUSE] Launch Conflict: {plan_name} vs {entity_name} ({norad_id})"
    existing_case_id = await conn.fetchval(
        """
        SELECT id FROM cases
        WHERE title = $1 AND status IN ('open', 'under_review', 'escalated')
        LIMIT 1
        """,
        title,
    )
    if existing_case_id:
        return existing_case_id

    notes = (
        f"Launch corridor for plan '{plan_name}' conflicts with object {entity_name} (NORAD {norad_id}) "
        f"at a closest approach of {miss_dist_km:.2f} km. Object has {precedent_count} precedent anomaly alerts "
        f"in the preceding 14 days without published intent."
    )

    case_id = await conn.fetchval(
        """
        INSERT INTO cases (title, status, created_by, created_at, notes)
        VALUES ($1, 'escalated', 'ephemeris_plan_engine', NOW(), $2)
        RETURNING id
        """,
        title, notes,
    )
    return case_id


def get_sat_epoch_dt_from_rec(rec: dict) -> datetime | None:
    """Element-set epoch as a UTC datetime from a record carrying TLE lines or OMM JSON."""
    try:
        sat = satrec_from_record(rec)
        if rec.get("omm") is not None and not (rec.get("line1") and rec.get("line2")):
            return epoch_datetime(sat)
        year = 2000 + sat.epochyr if sat.epochyr < 57 else 1900 + sat.epochyr
        start_of_year = datetime(year, 1, 1, tzinfo=timezone.utc)
        return start_of_year + timedelta(days=sat.epochdays - 1.0)
    except Exception:
        return None


def compute_tle_scaled_screening_radius(age_days: float, base_radius_km: float = 25.0) -> tuple[float, float]:
    """
    Ephemeris Heuristic Screening Model - piecewise scaling factor for TLE age.
    Operational heuristic approximation (not derived from a specific published TLE accuracy study):
    - age <= 3 days: factor = 1.0 (fresh baseline)
    - 3 < age <= 7 days: factor = 1.0 + 0.15 * (age - 3) (linear drift)
    - 7 < age <= 14 days: factor = 1.6 + 0.25 * (age - 7) (accelerated divergence)
    - age > 14 days: factor = min(10.0, 3.35 + 0.50 * (age - 14)) (stale cap)
    """
    if age_days <= 3.0:
        factor = 1.0
    elif age_days <= 7.0:
        factor = 1.0 + 0.15 * (age_days - 3.0)
    elif age_days <= 14.0:
        factor = 1.6 + 0.25 * (age_days - 7.0)
    else:
        factor = min(10.0, 3.35 + 0.50 * (age_days - 14.0))
    return base_radius_km * factor, factor


def prefilter_catalog_by_altitude(catalog: list[dict], max_trajectory_alt_km: float, buffer_km: float = 100.0) -> list[dict]:
    """
    Broad-phase cull: keeps only objects whose orbital perigee altitude is at or
    below the trajectory's maximum altitude plus a safety buffer. An object
    whose perigee never dips that low can never physically intersect the
    ascent corridor, so it's dropped before any per-timestep SGP4 work.
    Objects that fail to parse are kept (fail-safe: never silently drop a
    catalog entry we couldn't evaluate).
    """
    threshold_alt = max_trajectory_alt_km + buffer_km
    filtered = []

    for sat in catalog:
        try:
            rec = satrec_from_record(sat)
            n_rad_sec = rec.no / 60.0  # Satrec.no is Brouwer mean motion in rad/min
            if n_rad_sec <= 0:
                continue
            sma = (MU / (n_rad_sec ** 2)) ** (1.0 / 3.0)
            perigee_km = sma * (1.0 - rec.ecco) - R_EARTH
            if perigee_km <= threshold_alt:
                filtered.append(sat)
        except Exception:
            filtered.append(sat)
    return filtered


async def evaluate_launch_conjunctions(
    conn: Any = None,
    timeline: TrajectoryTimeline = None,
    catalog: list[dict] | None = None,
    threshold_km: float = 50.0,
    sample_interval_sec: int = 15,
    radius_model: Any = None,
    max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS,
) -> ConjunctionReport:
    """
    Evaluates supplied trajectory samples against an SGP4/TEME catalogue.

    This is a sampled screen, not a continuous closest-approach solver.  The
    caller receives at most one encounter per NORAD object: its closest sampled
    approach inside the screening radius.  An absent catalogue or a catalogue
    that produces no propagatable states is explicitly not screenable.
    """
    if catalog is None:
        if conn is None:
            raise ValueError("Either conn or catalog must be provided")
        catalog = await fetch_catalog_tles(conn)

    if not timeline.points:
        return ConjunctionReport(
            plan_name=timeline.plan_name,
            candidate_launch_time=timeline.liftoff_time,
            total_objects_scanned=0,
            conjunctions_found=0,
            matches=[],
            screenable=False,
            data_quality_warnings=["The trajectory contains no screenable state vectors."],
            catalog_objects_available=len(catalog or []),
            sampled_trajectory_points=0,
        )

    if not catalog:
        return ConjunctionReport(
            plan_name=timeline.plan_name,
            candidate_launch_time=timeline.liftoff_time,
            total_objects_scanned=0,
            conjunctions_found=0,
            matches=[],
            screenable=False,
            data_quality_warnings=["No active catalogue TLE records were available; a clear corridor cannot be determined."],
            catalog_objects_available=0,
            sampled_trajectory_points=0,
        )

    # 1. Broad-Phase Apogee/Perigee Culling
    max_alt = max(p.alt_km for p in timeline.points)
    culled_catalog = prefilter_catalog_by_altitude(catalog, max_trajectory_alt_km=max_alt, buffer_km=100.0)
    # Looked up by norad_id when computing TLE age below - deliberately NOT
    # read from the propagated output. The real project's propagation.py
    # (propagate_positions_vectorized) does not pass line1/line2 through to
    # its output records (it returns entity_id/norad_id/name/object_type/
    # lat/lon/alt/eci fields only) - relying on the propagated record for
    # line1/line2 would raise a KeyError the first time this ran against
    # real data. The epoch only ever needs the ORIGINAL catalog entry, which
    # is available here regardless of what the propagation output includes.
    catalog_by_norad = {c["norad_id"]: c for c in culled_catalog}

    if timeline.confidence == "provided":
        # Do not discard customer-supplied points.  V1 has no interpolation,
        # so every supplied state is relevant to its sampled minimum.
        sampled_points = list(timeline.points)
    else:
        sampled_points = []
        last_sample_t: float | None = None
        for point in timeline.points:
            if last_sample_t is None or point.t_sec - last_sample_t >= max(sample_interval_sec, 1):
                sampled_points.append(point)
                last_sample_t = point.t_sec
        if sampled_points[-1] is not timeline.points[-1]:
            sampled_points.append(timeline.points[-1])

    # A clear verdict needs complete, timely coverage of every object that
    # survived the conservative altitude prefilter.  An enlarged distance
    # threshold is not a substitute for a TLE being too old to support a
    # no-close-approach conclusion.
    final_sample_dt = datetime.fromisoformat(sampled_points[-1].timestamp)
    stale_norads, future_epoch_norads, unreadable_epoch_norads = classify_catalog_epochs(
        culled_catalog, final_sample_dt, max_age_days)
    infos: dict[int, Any] = {}
    cannot_bound_norads: list[int] = []
    radius_cap_norads: list[int] = []
    if radius_model is not None:
        infos, cannot_bound_norads, radius_cap_norads = classify_radius_status(
            culled_catalog, final_sample_dt, radius_model, max_age_days)

    closest_by_norad: dict[int, ConjunctionMatch] = {}
    propagated_state_count = 0
    culled_norads = {record["norad_id"] for record in culled_catalog}
    unpropagated: set[int] = set()

    # Built ONCE per screen (2026-12-06; previously rebuilt at every sample: 82-85 s for 61 points). The numbers
    # are unchanged: the same Satrec objects (satrec_from_record), the same SatrecArray propagation at the same
    # jday() instant, and every accepted encounter is decided and measured by the original scalar code below. The
    # vectorised distance/radius test only picks candidates, with a margin that can only admit more of them.
    prop = _PreparedCatalog(culled_catalog, catalog_by_norad, radius_model, infos)

    for point in sampled_points:
        dt_epoch = datetime.fromisoformat(point.timestamp)
        traj_pos = np.array(point.pos_eci, dtype=float)
        traj_vel = np.array(point.vel_eci, dtype=float)

        ok, pos, vel = prop.propagate(dt_epoch)
        propagated_state_count += int(ok.sum())
        unpropagated |= culled_norads - prop.norads_where(ok)

        for i in prop.candidates(ok, pos, traj_pos, dt_epoch, threshold_km, timeline.confidence):
            rec = culled_catalog[prop.index[i]]
            norad_id = rec["norad_id"]
            sat_pos = np.array([float(pos[i, 0]), float(pos[i, 1]), float(pos[i, 2])], dtype=float)
            sat_vel = np.array([float(vel[i, 0]), float(vel[i, 1]), float(vel[i, 2])], dtype=float)

            dist_km = float(np.linalg.norm(traj_pos - sat_pos))

            tle_dt = prop.tle_dt[i]
            if tle_dt is None:
                # A propagated state should normally have a parseable TLE.
                # Skip the encounter and let coverage completeness below
                # prevent a false clear verdict.
                continue
            age_days = max(0.0, (dt_epoch - tle_dt).total_seconds() / 86400.0)
            if radius_model is not None:
                effective_threshold = radius_model.radius_km(infos[norad_id], age_days)
                screening_radius_km = effective_threshold
            else:
                effective_threshold, screening_radius_km = effective_screening_radius(
                    age_days, threshold_km, timeline.confidence)

            if dist_km <= effective_threshold:
                rel_vel = float(np.linalg.norm(traj_vel - sat_vel))
                risk = risk_level(dist_km)

                entity_id = rec["entity_id"]
                precedent_count = 0
                fuse_escalated = False

                if conn and entity_id:
                    precedent_count = await check_precedent_anomalies(conn, entity_id)
                    if risk in ("medium", "high") and precedent_count > 0:
                        await escalate_fuse_case(
                            conn,
                            timeline.plan_name,
                            norad_id,
                            rec.get("name", f"NORAD-{norad_id}"),
                            dist_km,
                            precedent_count,
                        )
                        fuse_escalated = True

                candidate = ConjunctionMatch(
                    norad_id=norad_id,
                    entity_name=rec["name"],
                    trajectory_timestamp=point.timestamp,
                    t_sec=point.t_sec,
                    miss_distance_km=round(dist_km, 3),
                    relative_velocity_km_s=round(rel_vel, 3),
                    risk_level=risk,
                    precedent_anomaly_count=precedent_count,
                    fuse_case_escalated=fuse_escalated,
                    tle_age_days=round(age_days, 1),
                    screening_radius_km=round(screening_radius_km, 1),
                )
                previous = closest_by_norad.get(norad_id)
                if previous is None or candidate.miss_distance_km < previous.miss_distance_km:
                    closest_by_norad[norad_id] = candidate

    matches = sorted(closest_by_norad.values(), key=lambda m: m.miss_distance_km)
    complete_propagation = propagated_state_count == len(culled_catalog) * len(sampled_points)
    return finalize_report(
        timeline=timeline, catalog_count=len(catalog), culled_catalog=culled_catalog,
        sampled_count=len(sampled_points), matches=matches, complete_propagation=complete_propagation,
        stale_norads=stale_norads, future_epoch_norads=future_epoch_norads,
        unreadable_epoch_norads=unreadable_epoch_norads, unpropagated=unpropagated,
        cannot_bound_norads=cannot_bound_norads, radius_cap_norads=radius_cap_norads,
    )


# Relative margin on the vectorised candidate test: it only ever admits MORE candidates than the exact scalar
# test (which then decides), so results cannot change; 1e-9 covers float rounding differences many times over.
_CANDIDATE_MARGIN = 1e-9


class _PreparedCatalog:
    """Per-screen state for evaluate_launch_conjunctions: Satrec objects, element epochs and radius classes,
    built once instead of at every sample. Same objects and propagation call as propagate_positions_vectorized."""

    def __init__(self, culled_catalog: list[dict], catalog_by_norad: dict, radius_model: Any, infos: dict):
        from sgp4.api import SatrecArray
        sats, index = [], []
        for idx, rec in enumerate(culled_catalog):
            try:
                sats.append(satrec_from_record(rec))
                index.append(idx)
            except Exception:
                continue
        self.index = index
        self.array = SatrecArray(sats) if sats else None
        self.norad = np.array([culled_catalog[i]["norad_id"] for i in index], dtype=np.int64)
        # epoch from the ORIGINAL catalogue entry for this NORAD id, exactly as before (catalog_by_norad)
        self.tle_dt = [get_sat_epoch_dt_from_rec(catalog_by_norad.get(culled_catalog[i]["norad_id"], culled_catalog[i]))
                       for i in index]
        self.tle_ts = np.array([np.nan if t is None else t.timestamp() for t in self.tle_dt], dtype=float)
        self.radius_model = radius_model
        if radius_model is not None and hasattr(radius_model, "radius_vec") and index:
            ins = [infos[n] for n in self.norad.tolist()]
            self.cls = np.array([x.cls for x in ins])
            self.reg = np.array([x.regime for x in ins])
            self.unb = np.array([x.unbounded is not None for x in ins])
        else:
            self.cls = None

    def propagate(self, at_time: datetime):
        n = len(self.index)
        if self.array is None:
            return np.zeros(0, dtype=bool), np.zeros((0, 3)), np.zeros((0, 3))
        jd, fr = jday(at_time.year, at_time.month, at_time.day,
                      at_time.hour, at_time.minute, at_time.second + at_time.microsecond / 1e6)
        err, pos, vel = self.array.sgp4(np.array([jd]), np.array([fr]))
        return err.reshape(n) == 0, pos.reshape(n, 3), vel.reshape(n, 3)

    def norads_where(self, ok: np.ndarray) -> set[int]:
        return set(self.norad[ok].tolist())

    def candidates(self, ok, pos, traj_pos, dt_epoch: datetime, threshold_km: float, confidence: str) -> list[int]:
        """Indexes that MAY be inside their radius (superset of the exact test), in catalogue order."""
        dist = np.sqrt(((pos - traj_pos) ** 2).sum(axis=1))
        ages = np.maximum(0.0, (dt_epoch.timestamp() - self.tle_ts) / 86400.0)
        if self.cls is not None:
            radius = self.radius_model.radius_vec(self.cls, self.reg, self.unb, np.nan_to_num(ages, nan=0.0))
        else:                                    # legacy rule: the largest radius effective_screening_radius gives
            radius = np.full(dist.shape, np.inf)
        keep = ok & ~np.isnan(self.tle_ts) & (dist <= radius * (1.0 + _CANDIDATE_MARGIN) + _CANDIDATE_MARGIN)
        return np.nonzero(keep)[0].tolist()


def classify_radius_status(culled_catalog: list[dict], final_sample_dt: datetime, radius_model: Any,
                           max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS) -> tuple[dict, list[int], list[int]]:
    """(info per NORAD, cannot-bound NORADs, radius-over-cap NORADs) at the final sample (radius-v3)."""
    infos: dict[int, Any] = {}
    cannot_bound: list[int] = []
    capped: list[int] = []
    for record in culled_catalog:
        info = radius_model.info(record)
        infos[record["norad_id"]] = info
        tle_epoch = get_sat_epoch_dt_from_rec(record)
        age = None if tle_epoch is None else (final_sample_dt - tle_epoch).total_seconds() / 86400.0
        if info.unbounded is not None:
            cannot_bound.append(record["norad_id"])
        elif age is not None and radius_model.final_status(info, age, max_age_days) == "radius_over_300_km":
            capped.append(record["norad_id"])
    return infos, cannot_bound, capped


# ─── Shared by evaluate_launch_conjunctions and the Plan V2 sweep engine (B5) ─────
# Factored out without changing behaviour, so both apply exactly the same rules.

def effective_screening_radius(age_days: float, threshold_km: float, confidence: str) -> tuple[float, float]:
    """(effective radius used for the inside/outside test, age-scaled radius reported on the match).

    Confidence-scaled margin: an "approximate" trajectory has documented positional uncertainty of its
    own, on top of the catalogue element-set age, so lower trajectory confidence widens the radius
    (the same principle as the age scaling, applied to our own path)."""
    screening_radius_km, _ = compute_tle_scaled_screening_radius(age_days, base_radius_km=25.0)
    effective_threshold = max(threshold_km, screening_radius_km)
    if confidence == "approximate":
        effective_threshold *= CONFIDENCE_SCREENING_MULTIPLIER.get("approximate", 1.0)
    elif confidence == "provided":
        effective_threshold *= CONFIDENCE_SCREENING_MULTIPLIER.get("provided", 1.0)
    return effective_threshold, screening_radius_km


def risk_level(dist_km: float) -> str:
    if dist_km < RISK_THRESHOLDS_KM["high"]:
        return "high"
    if dist_km < RISK_THRESHOLDS_KM["medium"]:
        return "medium"
    return "low"


def classify_catalog_epochs(culled_catalog: list[dict], final_sample_dt: datetime,
                            max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS) -> tuple[list[int], list[int], list[int]]:
    """(stale > 14 d, epoch after the final sample, unreadable epoch) NORAD ids, relative to the final sample.

    A clear verdict needs complete, timely coverage of every object that survived the conservative
    altitude prefilter; an enlarged distance threshold is not a substitute for an element set being too
    old to support a no-close-approach conclusion."""
    stale_norads: list[int] = []
    future_epoch_norads: list[int] = []
    unreadable_epoch_norads: list[int] = []
    for record in culled_catalog:
        tle_epoch = get_sat_epoch_dt_from_rec(record)
        if tle_epoch is None:
            unreadable_epoch_norads.append(record["norad_id"])
            continue
        age_days = (final_sample_dt - tle_epoch).total_seconds() / 86400.0
        if age_days < 0.0:
            future_epoch_norads.append(record["norad_id"])
        elif age_days > max_age_days:
            stale_norads.append(record["norad_id"])
    return stale_norads, future_epoch_norads, unreadable_epoch_norads


def finalize_report(*, timeline: TrajectoryTimeline, catalog_count: int, culled_catalog: list[dict],
                    sampled_count: int, matches: list[ConjunctionMatch], complete_propagation: bool,
                    stale_norads: list[int], future_epoch_norads: list[int], unreadable_epoch_norads: list[int],
                    unpropagated: set[int], cannot_bound_norads: list[int] | None = None,
                    radius_cap_norads: list[int] | None = None) -> ConjunctionReport:
    cannot_bound_norads, radius_cap_norads = cannot_bound_norads or [], radius_cap_norads or []
    screenable = not culled_catalog or (
        complete_propagation and not stale_norads and not future_epoch_norads and not unreadable_epoch_norads
        and not cannot_bound_norads and not radius_cap_norads
    )
    warnings: list[str] = []
    if culled_catalog and not complete_propagation:
        warnings.append("One or more altitude-relevant catalogue TLEs did not propagate at every trajectory sample; a clear corridor cannot be determined.")
    if stale_norads:
        preview = ", ".join(str(norad) for norad in stale_norads[:6])
        suffix = "" if len(stale_norads) <= 6 else ", …"
        warnings.append(
            f"{len(stale_norads)} altitude-relevant catalogue TLE(s) exceed the {MAX_SCREENABLE_TLE_AGE_DAYS:.0f}-day freshness boundary "
            f"(NORAD {preview}{suffix}); a clear corridor cannot be determined."
        )
    if future_epoch_norads:
        warnings.append(
            "One or more altitude-relevant catalogue TLE epochs are later than the screening window; a historical clear corridor cannot be determined from future element sets."
        )
    if unreadable_epoch_norads:
        warnings.append("One or more altitude-relevant catalogue TLE epochs could not be parsed; a clear corridor cannot be determined.")
    if not culled_catalog:
        warnings.append("No catalogue objects passed the altitude reachability prefilter for this trajectory; no nearby objects were propagated.")

    return ConjunctionReport(
        plan_name=timeline.plan_name,
        candidate_launch_time=timeline.liftoff_time,
        total_objects_scanned=len(culled_catalog),
        conjunctions_found=len(matches),
        matches=matches,
        screenable=screenable,
        data_quality_warnings=warnings,
        catalog_objects_available=catalog_count,
        sampled_trajectory_points=sampled_count,
        stale_norads=sorted(stale_norads),
        future_epoch_norads=sorted(future_epoch_norads),
        unreadable_epoch_norads=sorted(unreadable_epoch_norads),
        unpropagated_norads=sorted(unpropagated),
        cannot_bound_norads=sorted(cannot_bound_norads),
        radius_cap_norads=sorted(radius_cap_norads),
    )
