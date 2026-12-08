"""EME2000 (J2000) -> TEME for OEM input (2026-12-08, S5 phase 3). numpy only.

Owner decision D2: astropy is a development/test dependency and is never imported by the backend
(tests/test_plan_v2_frames.py enforces it). So the runtime uses the classical IAU-76 precession + IAU-80 nutation
chain (Vallado, "Fundamentals of Astrodynamics", teme2eci), and the tests check it against the validated
transform of the ISS accuracy tool (tools/accuracy/iss_vs_nasa.py: EME2000 taken as GCRS, then astropy
GCRS -> TEME): agreement within a few metres in LEO (tests/test_oem_real.py), far inside the 75 km minimum
screening radius.

    r_TEME = R3(eqeq) . R1(-eps) R3(-dpsi) R1(eps_mean) . R3(-z) R2(theta) R3(-zeta) . r_EME2000
    eqeq = dpsi cos(eps_mean)  (no kinematic terms: TEME as defined for SGP4)

Passive rotation matrices. Nutation: the 30 largest IAU-80 terms (the omitted ones are each <= 0.0015"; their
sum is a few metres at most at GEO). No celestial pole offsets (they are tens of mas).
Velocities are rotated with the same matrix: the TEME axes turn about 1e-11 rad/s against EME2000, so the neglected
term is below 1e-6 km/s. One rotation per screened slice (at its midpoint): over at most 5.6 h the axes move by
well under 0.01", under 1 m in LEO (tested).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np

ARCSEC = math.pi / (180.0 * 3600.0)
TT_MINUS_UTC_S = 69.184              # 32.184 s + 37 leap seconds (since 2017; the frames table carries the same)
FRAME_NOTE = ("IAU-76/80 precession-nutation, as in SGP4's TEME definition; checked against the astropy-based "
              "ISS accuracy tool to within a few metres in LEO")

# (l, l', F, D, Omega, dpsi_0, dpsi_T, deps_0, deps_T) in 0.0001 arcsec (IAU 1980, largest 30 terms)
_NUT80 = (
    (0, 0, 0, 0, 1, -171996, -174.2, 92025, 8.9),
    (0, 0, 2, -2, 2, -13187, -1.6, 5736, -3.1),
    (0, 0, 2, 0, 2, -2274, -0.2, 977, -0.5),
    (0, 0, 0, 0, 2, 2062, 0.2, -895, 0.5),
    (0, 1, 0, 0, 0, 1426, -3.4, 54, -0.1),
    (1, 0, 0, 0, 0, 712, 0.1, -7, 0.0),
    (0, 1, 2, -2, 2, -517, 1.2, 224, -0.6),
    (0, 0, 2, 0, 1, -386, -0.4, 200, 0.0),
    (1, 0, 2, 0, 2, -301, 0.0, 129, -0.1),
    (0, -1, 2, -2, 2, 217, -0.5, -95, 0.3),
    (1, 0, 0, -2, 0, -158, 0.0, -1, 0.0),
    (0, 0, 2, -2, 1, 129, 0.1, -70, 0.0),
    (-1, 0, 2, 0, 2, 123, 0.0, -53, 0.0),
    (1, 0, 0, 0, 1, 63, 0.1, -33, 0.0),
    (0, 0, 0, 2, 0, 63, 0.0, -2, 0.0),
    (-1, 0, 2, 2, 2, -59, 0.0, 26, 0.0),
    (-1, 0, 0, 0, 1, -58, -0.1, 32, 0.0),
    (1, 0, 2, 0, 1, -51, 0.0, 27, 0.0),
    (2, 0, 0, -2, 0, 48, 0.0, 1, 0.0),
    (-2, 0, 2, 0, 1, 46, 0.0, -24, 0.0),
    (0, 0, 2, 2, 2, -38, 0.0, 16, 0.0),
    (2, 0, 2, 0, 2, -31, 0.0, 13, 0.0),
    (2, 0, 0, 0, 0, 29, 0.0, -1, 0.0),
    (1, 0, 2, -2, 2, 29, 0.0, -12, 0.0),
    (0, 0, 2, 0, 0, 26, 0.0, -1, 0.0),
    (0, 0, 2, -2, 0, -22, 0.0, 0, 0.0),
    (-1, 0, 2, 0, 1, 21, 0.0, -10, 0.0),
    (0, 2, 0, 0, 0, 17, -0.1, 0, 0.0),
    (0, 2, 2, -2, 2, -16, 0.1, 7, 0.0),
    (-1, 0, 0, 2, 1, 16, 0.0, -8, 0.0),
)


def _r1(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]])


def _r2(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, -s], [0.0, 1.0, 0.0], [s, 0.0, c]])


def _r3(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])


def _centuries_tt(when: datetime) -> float:
    when = when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)
    j2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
    return ((when - j2000).total_seconds() + TT_MINUS_UTC_S - 64.184) / (86400.0 * 36525.0)
    # J2000.0 is 2000-01-01T12:00 TT = 11:58:55.816 UTC, i.e. TT-UTC was 64.184 s then.


def nutation80(T: float) -> tuple[float, float, float]:
    """(dpsi, deps, eps_mean) in radians at T Julian centuries TT since J2000."""
    def deg(a0, n_rev, a1, a2, a3):
        return math.radians((a0 + (n_rev * 360.0 + a1) * T + a2 * T * T + a3 * T ** 3) % 360.0)
    l = deg(134.96298139, 1325, 198.8673981, 0.0086972, 1.78e-5)
    lp = deg(357.52772333, 99, 359.0503400, -0.0001603, -3.3e-6)
    F = deg(93.27191028, 1342, 82.0175381, -0.0036825, 3.1e-6)
    D = deg(297.85036306, 1236, 307.1114800, -0.0019142, 5.3e-6)
    Om = deg(125.04452222, -5, -134.1362608, 0.0020708, 2.2e-6)
    dpsi = deps = 0.0
    for a, b, c, d, e, p0, p1, e0, e1 in _NUT80:
        arg = a * l + b * lp + c * F + d * D + e * Om
        dpsi += (p0 + p1 * T) * math.sin(arg)
        deps += (e0 + e1 * T) * math.cos(arg)
    eps_mean = (84381.448 - 46.8150 * T - 0.00059 * T * T + 0.001813 * T ** 3) * ARCSEC
    return dpsi * 1e-4 * ARCSEC, deps * 1e-4 * ARCSEC, eps_mean


def teme_from_eme2000_matrix(when: datetime) -> np.ndarray:
    """3x3 rotation R with r_TEME = R @ r_EME2000 at `when` (UTC)."""
    T = _centuries_tt(when)
    zeta = (2306.2181 * T + 0.30188 * T * T + 0.017998 * T ** 3) * ARCSEC
    theta = (2004.3109 * T - 0.42665 * T * T - 0.041833 * T ** 3) * ARCSEC
    z = (2306.2181 * T + 1.09468 * T * T + 0.018203 * T ** 3) * ARCSEC
    precession = _r3(-z) @ _r2(theta) @ _r3(-zeta)                  # J2000 -> mean of date
    dpsi, deps, eps_mean = nutation80(T)
    nutation = _r1(-(eps_mean + deps)) @ _r3(-dpsi) @ _r1(eps_mean)  # mean of date -> true of date
    return _r3(dpsi * math.cos(eps_mean)) @ nutation @ precession    # true of date -> TEME


def convert_states(r_km: np.ndarray, v_kms: np.ndarray, when: datetime) -> tuple[np.ndarray, np.ndarray]:
    """(N,3) EME2000 positions and velocities -> TEME, one rotation at `when`."""
    rot = teme_from_eme2000_matrix(when)
    return r_km @ rot.T, v_kms @ rot.T
