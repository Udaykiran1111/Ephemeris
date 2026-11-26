"""
Single-liftoff screen for a Provided Trajectory V2 (Plan V2, Step B3).

Design: docs/plan_v2_design.md sections 2, 3.3 and 5. For one liftoff time L inside the
supplier's declared window:

  1. refuse if L is outside `valid_liftoff_window_utc`, if [L, L + duration] contains a
     leap second or passes the leap-table expiry, or if L + duration is more than 7 days after
     the newest successful required-group fetch (D4);
  2. resample the Earth-fixed states onto a 1-s grid by cubic Hermite interpolation
     (positions and velocities are both supplied; owner decision D3), after a self-check:
     drop every other supplied state, interpolate at the dropped times from the rest, and
     refuse the file if any position differs by more than SELF_CHECK_LIMIT_M;
  3. convert ITRF -> TEME at L (backend.plan.frames, no EOP: D1) into a Provided Trajectory V1;
  4. screen it with the **unchanged V1 path** (provided_screen.screen_provided_trajectory):
     same verdict order, 14-day rule, unresolved objects, "Not screened: N" sentence;
  5. relabel only what differs for V2: launch time not locked, the conversion bound, the
     interpolation, the planning-pre-check label and the conjunction-assessment warning.

No database writes; nothing is persisted (migration 011 is step B6).
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from backend.plan import frames
from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import screen_provided_trajectory
from backend.plan.trajectory_v2 import ProvidedTrajectoryV2

SCREEN_STEP_S = 1.0
SELF_CHECK_LIMIT_M = 100.0
MAX_LEAD_DAYS = 7.0
PLANNING_LABEL = "Planning pre-check — TLE-based screening, not operational"
SYNTHETIC_BANNER = "SYNTHETIC TRAJECTORY — not a real vehicle"
# docs/step14_spacetrack_plan.md section 4, unchanged.
CONJUNCTION_ASSESSMENT_WARNING = (
    "Not for conjunction assessment. Ephemeris screens against public general-perturbations element sets "
    "(TLE/OMM). Their accuracy is not sufficient for conjunction assessment or collision-avoidance decisions. "
    "Spacecraft operators should contact the 18th Space Defense Squadron (18 SDS) through Space-Track.org for "
    "conjunction assessment. Not for safety-of-life use."
)
FIXED_AZIMUTH_ASSUMPTION = (
    "Assumes the vehicle flies the same ground path at every liftoff time in the supplier's declared window "
    "(fixed-azimuth ascent). Ephemeris cannot check this."
)


class V2ScreenRefused(ValueError):
    """The V2 trajectory cannot be screened at this liftoff time; the message says why."""


# ─── Cubic Hermite interpolation ────────────────────────────────────────────────

def hermite(t_knots: np.ndarray, r: np.ndarray, v: np.ndarray, t_query: np.ndarray):
    """Cubic Hermite interpolation of positions (with derivative) at t_query, within [t0, tN]."""
    t_knots, t_query = np.asarray(t_knots, float), np.asarray(t_query, float)
    if t_query.min() < t_knots[0] - 1e-9 or t_query.max() > t_knots[-1] + 1e-9:
        raise ValueError("interpolation outside the supplied time span")
    i = np.clip(np.searchsorted(t_knots, t_query, side="right") - 1, 0, len(t_knots) - 2)
    t0, t1 = t_knots[i], t_knots[i + 1]
    h = (t1 - t0)[:, None]
    s = ((t_query - t0) / (t1 - t0))[:, None]
    p0, p1, m0, m1 = r[i], r[i + 1], v[i] * h, v[i + 1] * h
    s2, s3 = s * s, s * s * s
    pos = (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * m0 + (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * m1
    vel = ((6 * s2 - 6 * s) * p0 + (3 * s2 - 4 * s + 1) * m0 + (-6 * s2 + 6 * s) * p1 + (3 * s2 - 2 * s) * m1) / h
    return pos, vel


def self_check(t: np.ndarray, r: np.ndarray, v: np.ndarray) -> dict:
    """Drop every other supplied state, interpolate at the dropped times from the rest, compare.

    The check interpolates across gaps twice as long as the real ones, so it is stricter than the
    interpolation actually used (about 16x for smooth arcs, 4x across an acceleration jump)."""
    keep = np.zeros(len(t), dtype=bool)
    keep[::2] = True
    keep[-1] = True
    dropped = np.where(~keep)[0]
    if len(dropped) == 0:
        return {"checked_states": 0, "max_position_error_m": None, "max_velocity_error_mm_s": None,
                "worst_t_sec": None, "limit_m": SELF_CHECK_LIMIT_M, "passed": False,
                "note": "fewer than 3 supplied states; the interpolation cannot be checked"}
    pos, vel = hermite(t[keep], r[keep], v[keep], t[dropped])
    perr = np.linalg.norm(pos - r[dropped], axis=1) * 1000.0
    verr = np.linalg.norm(vel - v[dropped], axis=1) * 1e6
    worst = int(np.argmax(perr))
    return {
        "checked_states": int(len(dropped)),
        "max_position_error_m": round(float(perr.max()), 3),
        "max_velocity_error_mm_s": round(float(verr.max()), 3),
        "worst_t_sec": float(t[dropped][worst]),
        "limit_m": SELF_CHECK_LIMIT_M,
        "passed": bool(perr.max() <= SELF_CHECK_LIMIT_M),
    }


def resample(traj: ProvidedTrajectoryV2) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """1-s grid (plus every supplied time, exactly) in ITRF, after the self-check."""
    t = np.array([p.t_sec for p in traj.points], float)
    r = np.array([p.pos_ecef_km for p in traj.points], float)
    v = np.array([p.vel_ecef_kms for p in traj.points], float)
    check = self_check(t, r, v)
    if not check["passed"]:
        if check["checked_states"] == 0:
            raise V2ScreenRefused("The interpolation self-check needs at least 3 supplied states.")
        raise V2ScreenRefused(
            f"Interpolation self-check failed: interpolating across every other supplied state misses the "
            f"supplied position by {check['max_position_error_m']:,.1f} m at T+{check['worst_t_sec']:g} s "
            f"(limit {SELF_CHECK_LIMIT_M:g} m). Supply states closer together around that time "
            "(for example, around staging or engine cut-off).")
    grid = np.arange(0.0, math.floor(t[-1]) + SCREEN_STEP_S / 2, SCREEN_STEP_S)
    grid = np.union1d(grid, t)                              # every supplied time exactly
    pos, vel = hermite(t, r, v, grid)
    supplied = np.isin(grid, t)
    idx = np.searchsorted(t, grid[supplied])
    pos[supplied], vel[supplied] = r[idx], v[idx]           # supplied states are kept bit-for-bit
    gaps = np.diff(t)
    info = {
        "points_supplied": int(len(t)),
        "supplied_max_gap_s": float(gaps.max()),
        "screened_points": int(len(grid)),
        "screen_step_s": SCREEN_STEP_S,
        "duration_s": float(t[-1]),
        "interpolation": ("cubic Hermite in ITRF from the supplied positions and velocities, onto a 1-s grid; "
                          "supplied states kept exactly"),
        "self_check": check,
    }
    return grid, pos, vel, info


# ─── Conversion at one liftoff time ────────────────────────────────────────────

def _utc(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def check_liftoff(traj: ProvidedTrajectoryV2, liftoff: datetime, ingestion: dict | None = None) -> None:
    if liftoff.tzinfo is None or liftoff.utcoffset() is None or liftoff.utcoffset().total_seconds() != 0:
        raise V2ScreenRefused("liftoff_utc must be a UTC time ('Z' or +00:00).")
    win = traj.valid_liftoff_window_utc
    if not win.start <= liftoff <= win.end:
        raise V2ScreenRefused(
            f"Liftoff {liftoff:%Y-%m-%d %H:%M:%S} UTC is outside the supplier's declared window "
            f"({win.start:%Y-%m-%d %H:%M:%S} – {win.end:%Y-%m-%d %H:%M:%S} UTC).")
    end = liftoff + timedelta(seconds=traj.points[-1].t_sec)
    try:
        frames.check_no_leap_second(liftoff, end)
    except frames.LeapSecondError as exc:
        raise V2ScreenRefused(str(exc)) from exc
    if ingestion is not None:
        newest = _utc(ingestion.get("last_success_at"))
        if newest is None:
            raise V2ScreenRefused("Cannot check the 7-day lead limit: no successful fetch of the required "
                                  "element-set groups is recorded.")
        if end > newest + timedelta(days=MAX_LEAD_DAYS):
            raise V2ScreenRefused(
                f"The trajectory ends {end:%Y-%m-%d %H:%M} UTC, more than {MAX_LEAD_DAYS:g} days after the newest "
                f"successful catalogue fetch ({newest:%Y-%m-%d %H:%M} UTC). Re-run closer to the launch.")


def to_v1_at_liftoff(traj: ProvidedTrajectoryV2, liftoff: datetime) -> tuple[ProvidedTrajectory, dict, dict]:
    """(V1 TEME trajectory at liftoff, sampling info, frame-conversion statement). Window/leap checks first."""
    check_liftoff(traj, liftoff)
    grid, r, v, info = resample(traj)
    r_teme, v_teme = frames.teme_from_itrf(liftoff, grid, r, v, frames.NO_EOP)
    v1 = ProvidedTrajectory.model_validate({
        "reference_frame": "TEME",
        "reference_epoch_utc": liftoff,
        "time_convention": "seconds_since_reference_epoch",
        "position_units": "km",
        "velocity_units": "km/s",
        "points": [{"t_sec": float(t), "pos_eci_km": [float(c) for c in rr], "vel_eci_kms": [float(c) for c in vv]}
                   for t, rr, vv in zip(grid, r_teme, v_teme)],
    })
    conversion = {"frame": "ITRF → TEME (SGP4 convention: GMST82 and polar motion)",
                  **frames.no_eop_bound(float(np.linalg.norm(r, axis=1).max()))}
    return v1, info, conversion


async def screen_v2_at_liftoff(
    traj: ProvidedTrajectoryV2,
    liftoff: datetime,
    catalog: list[dict],
    ingestion: dict,
    name: str = "provided-trajectory-v2",
    feeds: dict | None = None,
    no_elements: int | None = None,
) -> dict:
    """Screen a V2 trajectory at one liftoff time through the unchanged V1 path."""
    liftoff = liftoff.astimezone(timezone.utc) if liftoff.tzinfo else liftoff
    check_liftoff(traj, liftoff, ingestion)
    v1, sampling, conversion = to_v1_at_liftoff(traj, liftoff)
    result = await screen_provided_trajectory(v1, catalog, ingestion, name=name, feeds=feeds,
                                              no_elements=no_elements)
    return decorate_v2(result, traj, liftoff, sampling, conversion)


def check_window(traj: ProvidedTrajectoryV2, start: datetime, end: datetime, ingestion: dict | None = None) -> None:
    """A sweep window [start, end] (end may equal start): both ends inside the declared window, within the
    deployment's window limit, no leap second up to end + duration, 7-day lead limit."""
    from backend.plan.trajectory_v2 import WINDOW_HOURS_ENV, max_window_hours
    for name, value in (("window_start_utc", start), ("window_end_utc", end)):
        if value.tzinfo is None or value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise V2ScreenRefused(f"{name} must be a UTC time ('Z' or +00:00).")
    if end < start:
        raise V2ScreenRefused("window_end_utc must not be before window_start_utc.")
    check_liftoff(traj, start)
    check_liftoff(traj, end, ingestion)
    try:
        frames.check_no_leap_second(start, end + timedelta(seconds=traj.points[-1].t_sec))
    except frames.LeapSecondError as exc:
        raise V2ScreenRefused(str(exc)) from exc
    hours = (end - start).total_seconds() / 3600.0
    if hours > max_window_hours() + 1e-9:
        raise V2ScreenRefused(f"The sweep window is {hours:g} h; this deployment's limit is {max_window_hours():g} h "
                              f"({WINDOW_HOURS_ENV}).")


def decorate_v2(result: dict, traj: ProvidedTrajectoryV2, liftoff: datetime, sampling: dict, conversion: dict) -> dict:
    """Relabel a V1-shaped result for a V2 trajectory screened at one liftoff time."""
    result.pop("launch_time_lock_reason", None)
    gap = sampling["supplied_max_gap_s"]
    if result.get("outcome") == "CLEAR":
        screened_gap = (result.get("sampling") or {}).get("max_gap_s", SCREEN_STEP_S)
        result["statement"] = result["statement"].replace(
            f"supplied states at most {screened_gap:g} s apart",
            f"screened at steps of at most {screened_gap:g} s, Hermite-interpolated from supplied states at most "
            f"{gap:g} s apart")
    win = traj.valid_liftoff_window_utc
    result.update(
        format="v2",
        label=PLANNING_LABEL,
        warning=CONJUNCTION_ASSESSMENT_WARNING,
        launch_time_locked=False,
        liftoff_utc=liftoff.isoformat().replace("+00:00", "Z"),
        valid_liftoff_window_utc={"start": win.start.isoformat().replace("+00:00", "Z"),
                                  "end": win.end.isoformat().replace("+00:00", "Z")},
        trajectory_kind=traj.trajectory_kind,
        fixed_azimuth_assumption=FIXED_AZIMUTH_ASSUMPTION,
        launch_site=traj.launch_site.model_dump(),
        synthetic=traj.source.synthetic,
        synthetic_banner=SYNTHETIC_BANNER if traj.source.synthetic else None,
        sampling=sampling,
        frame_conversion=conversion,
    )
    return result
