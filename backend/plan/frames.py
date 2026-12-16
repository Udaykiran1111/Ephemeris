"""
ITRF <-> TEME frame conversion (Plan V2, Step B2).

Design: docs/internal/plan_v2_design.md section 2. The convention is SGP4's own TEME, as defined
in Vallado, Crawford, Hujsak & Kelso (2006), "Revisiting Spacetrack Report #3",
AIAA 2006-6753: TEME and the pseudo-Earth-fixed frame (PEF) differ only by a rotation
about z through GMST (IAU-82), and PEF differs from ITRF by polar motion.

    r_PEF  = PM(xp, yp) · r_ITRF                     v_PEF = PM · v_ITRF
    r_TEME = ST(θ) · r_PEF                           θ = GMST82(UT1)
    v_TEME = ST(θ) · (v_PEF + ω⊕ × r_PEF)            ω⊕ = 7.292115146706979e-5 · (1 − LOD/86400) rad/s

GMST82 is the same IAU-82 formula as sgp4.propagation.gstime (the function the SGP4
library uses), evaluated here from a two-part Julian date so no precision is lost to a
single float JD. A test checks it equals gstime.

Earth-orientation data (owner decision D1): none. Callers pass NO_EOP; the error bound
that implies (≤ 0.5 km in LEO) comes from `no_eop_bound()` and is stated in every result.
The EOP fields exist only so the published test vector can be reproduced with the
paper's own values.

Time scales: liftoff is UTC. `t_sec` is elapsed SI seconds, so UTC(L + t) = L + t only
when no leap second falls inside the span; `check_no_leap_second()` refuses such spans,
and refuses anything after the leap-second table's expiry (no runtime network check).

Validated in tests/test_plan_v2_frames.py and tools/plan_v2/validate_frames.py
(results in metres: docs/internal/plan_v2_b2_frames_report.md).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np
from sgp4.api import jday

OMEGA_EARTH = 7.292115146706979e-5           # rad/s, Vallado / IERS nominal
ARCSEC = math.pi / (180.0 * 3600.0)
TWO_PI = 2.0 * math.pi

# Bound used when no EOP is applied (D1). IERS keeps |UT1 − UTC| < 0.9 s; polar motion
# |(xp, yp)| has stayed below about 0.6″ (conservative).
DUT1_MAX_S = 0.9
POLAR_MOTION_MAX_ARCSEC = 0.6

# Dates on which TAI − UTC changed (00:00 UTC; the leap second is the last second of the day
# before). Same list as IERS Leap_Second.dat; a test compares it with astropy's bundled copy.
TAI_UTC_STEPS = (
    (1972, 1, 1), (1972, 7, 1), (1973, 1, 1), (1974, 1, 1), (1975, 1, 1), (1976, 1, 1), (1977, 1, 1),
    (1978, 1, 1), (1979, 1, 1), (1980, 1, 1), (1981, 7, 1), (1982, 7, 1), (1983, 7, 1), (1985, 7, 1),
    (1988, 1, 1), (1990, 1, 1), (1991, 1, 1), (1992, 7, 1), (1993, 7, 1), (1994, 7, 1), (1996, 1, 1),
    (1997, 7, 1), (1999, 1, 1), (2006, 1, 1), (2009, 1, 1), (2012, 7, 1), (2015, 7, 1), (2017, 1, 1),
)
# "File expires on 28 June 2027" (IERS Leap_Second.dat, as bundled with astropy-iers-data
# 0.2026.11.23). Until then IERS has announced no further leap second.
LEAP_TABLE_EXPIRES = date(2027, 6, 28)


class LeapSecondError(ValueError):
    """The span contains a leap second, or lies beyond the leap-second table's expiry."""


@dataclass(frozen=True)
class EOP:
    dut1_s: float = 0.0          # UT1 − UTC
    xp_arcsec: float = 0.0
    yp_arcsec: float = 0.0
    lod_s: float = 0.0           # excess length of day
    source: str = "none"


NO_EOP = EOP()


# ─── Time ────────────────────────────────────────────────────────────────────

def check_no_leap_second(start: datetime, end: datetime) -> None:
    """Refuse a UTC span [start, end] that contains a leap second or ends after the table expiry."""
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if end.date() >= LEAP_TABLE_EXPIRES:
        raise LeapSecondError(
            f"The span ends {end:%Y-%m-%d}, on or after the leap-second table's expiry ({LEAP_TABLE_EXPIRES}); "
            "update the table (IERS Bulletin C) before converting times that late.")
    for y, m, d in TAI_UTC_STEPS[1:]:
        step = datetime(y, m, d, tzinfo=timezone.utc)
        if start < step <= end:
            raise LeapSecondError(f"A leap second (end of {(step - timedelta(days=1)):%Y-%m-%d}) falls inside the span; "
                                  "elapsed seconds cannot be mapped to UTC across it.")


def julian_parts(liftoff_utc: datetime, t_sec, dut1_s: float = 0.0) -> tuple[float, np.ndarray]:
    """Two-part UT1 Julian date for liftoff + t_sec: (whole, fraction array). Fraction may exceed 1."""
    t = liftoff_utc.astimezone(timezone.utc)
    jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6)
    return jd, fr + (np.asarray(t_sec, dtype=float) + dut1_s) / 86400.0


def gmst82(jd_whole, jd_frac) -> np.ndarray:
    """IAU-82 GMST in radians from a two-part UT1 JD (same formula as sgp4.propagation.gstime).

    The formula's 876600·3600·T term equals 86400 s per day since J2000, and whole days are whole
    turns, so only the day fraction is kept. Mathematically identical to gstime; it avoids carrying a
    ~6e4 rad angle (rounding ~1e-11 rad) before the final modulo.
    """
    days_whole = np.asarray(jd_whole, dtype=float) - 2451545.0
    frac = np.asarray(jd_frac, dtype=float)
    tut1 = (days_whole + frac) / 36525.0
    day_fraction = np.mod(np.mod(days_whole, 1.0) + frac, 1.0)
    seconds = (67310.54841 + 86400.0 * day_fraction + 8640184.812866 * tut1
               + 0.093104 * tut1 ** 2 - 6.2e-6 * tut1 ** 3)
    return np.mod(seconds * (math.pi / 180.0) / 240.0, TWO_PI)


# ─── Rotations ───────────────────────────────────────────────────────────────

def polar_motion_matrix(xp_arcsec: float, yp_arcsec: float) -> np.ndarray:
    """PM with r_PEF = PM · r_ITRF (Vallado, IAU-76/FK5 convention)."""
    xp, yp = xp_arcsec * ARCSEC, yp_arcsec * ARCSEC
    cx, sx, cy, sy = math.cos(xp), math.sin(xp), math.cos(yp), math.sin(yp)
    return np.array([[cx, 0.0, -sx],
                     [sx * sy, cy, cx * sy],
                     [sx * cy, -sy, cx * cy]])


def _rot_z(theta: np.ndarray, vec: np.ndarray, sign: float) -> np.ndarray:
    """Apply ST(θ) (sign=+1: PEF → TEME) or its transpose (sign=−1) to (n, 3) vectors."""
    c, s = np.cos(theta), np.sin(theta) * sign
    out = np.empty_like(vec)
    out[:, 0] = c * vec[:, 0] - s * vec[:, 1]
    out[:, 1] = s * vec[:, 0] + c * vec[:, 1]
    out[:, 2] = vec[:, 2]
    return out


def _omega(eop: EOP) -> float:
    return OMEGA_EARTH * (1.0 - eop.lod_s / 86400.0)


def _as_n3(a) -> np.ndarray:
    a = np.asarray(a, dtype=float)
    return a.reshape(1, 3) if a.ndim == 1 else a


def teme_from_itrf(liftoff_utc: datetime, t_sec, r_itrf_km, v_itrf_kms, eop: EOP = NO_EOP):
    """Earth-fixed states at liftoff + t_sec (UTC) → TEME. Arrays (n,), (n,3), (n,3); returns (r, v)."""
    r, v = _as_n3(r_itrf_km), _as_n3(v_itrf_kms)
    jd, fr = julian_parts(liftoff_utc, np.broadcast_to(np.asarray(t_sec, dtype=float), (r.shape[0],)), eop.dut1_s)
    theta = gmst82(jd, fr)
    pm = polar_motion_matrix(eop.xp_arcsec, eop.yp_arcsec)
    r_pef, v_pef = r @ pm.T, v @ pm.T
    w = _omega(eop)
    v_pef_inertial = v_pef + np.column_stack((-w * r_pef[:, 1], w * r_pef[:, 0], np.zeros(len(r_pef))))
    return _rot_z(theta, r_pef, +1.0), _rot_z(theta, v_pef_inertial, +1.0)


def itrf_from_teme(liftoff_utc: datetime, t_sec, r_teme_km, v_teme_kms, eop: EOP = NO_EOP):
    """Inverse of teme_from_itrf."""
    r, v = _as_n3(r_teme_km), _as_n3(v_teme_kms)
    jd, fr = julian_parts(liftoff_utc, np.broadcast_to(np.asarray(t_sec, dtype=float), (r.shape[0],)), eop.dut1_s)
    theta = gmst82(jd, fr)
    r_pef, v_pef_inertial = _rot_z(theta, r, -1.0), _rot_z(theta, v, -1.0)
    w = _omega(eop)
    v_pef = v_pef_inertial - np.column_stack((-w * r_pef[:, 1], w * r_pef[:, 0], np.zeros(len(r_pef))))
    pm = polar_motion_matrix(eop.xp_arcsec, eop.yp_arcsec)
    return r_pef @ pm, v_pef @ pm                  # PMᵀ applied to row vectors


# ─── The D1 bound, stated in every result ───────────────────────────────────────

def no_eop_bound(max_radius_km: float) -> dict:
    """Worst-case effect of converting without EOP at distance `max_radius_km` from the Earth's centre."""
    rot_m = DUT1_MAX_S * OMEGA_EARTH * max_radius_km * 1000.0
    pm_m = POLAR_MOTION_MAX_ARCSEC * ARCSEC * max_radius_km * 1000.0
    bound_m = rot_m + pm_m
    # Not a flat "0.5 km in LEO": the bound grows with distance from the Earth's centre
    # (about 0.48 km at 7,000 km, 0.57 km at 2,000 km altitude). The computed figure is stated.
    return {
        "eop": "none",
        "position_bound_m": round(bound_m, 1),
        "max_radius_km": round(max_radius_km, 1),
        "statement": (f"Frame conversion without Earth-orientation data: position error at most {bound_m:,.0f} m "
                      f"(computed for the trajectory's largest distance from the Earth's centre, "
                      f"{max_radius_km:,.0f} km)."),
    }
