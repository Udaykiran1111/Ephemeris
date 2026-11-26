"""
WGS 84 geodetic <-> Earth-fixed Cartesian (Plan V2, Step B1).

Used to check that a Provided Trajectory V2 starts at its declared launch site and to
report altitudes. Pure NumPy-free Python; validated against astropy's EarthLocation in
tests/test_plan_v2_frames.py (B2).
"""
from __future__ import annotations

import math

WGS84_A_KM = 6378.137                      # semi-major axis
WGS84_F = 1.0 / 298.257223563              # flattening
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)       # first eccentricity squared
WGS84_B_KM = WGS84_A_KM * (1.0 - WGS84_F)


def geodetic_to_ecef_km(lat_deg: float, lon_deg: float, alt_m: float) -> tuple[float, float, float]:
    """Geodetic latitude/longitude (degrees) and ellipsoidal height (metres) to ITRF/ECEF km."""
    lat, lon, h = math.radians(lat_deg), math.radians(lon_deg), alt_m / 1000.0
    s, c = math.sin(lat), math.cos(lat)
    n = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * s * s)
    return ((n + h) * c * math.cos(lon), (n + h) * c * math.sin(lon), (n * (1.0 - WGS84_E2) + h) * s)


def ecef_to_geodetic(x_km: float, y_km: float, z_km: float) -> tuple[float, float, float]:
    """ITRF/ECEF km to (lat_deg, lon_deg, ellipsoidal height in km). Iterative; converges to < 1 mm."""
    lon = math.atan2(y_km, x_km)
    p = math.hypot(x_km, y_km)
    if p < 1e-9:                                   # on the polar axis
        return (90.0 if z_km >= 0 else -90.0, 0.0, abs(z_km) - WGS84_B_KM)
    lat = math.atan2(z_km, p * (1.0 - WGS84_E2))
    h = 0.0
    for _ in range(10):
        s = math.sin(lat)
        n = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * s * s)
        h_new = p / math.cos(lat) - n
        lat_new = math.atan2(z_km, p * (1.0 - WGS84_E2 * n / (n + h_new)))
        done = abs(lat_new - lat) < 1e-13 and abs(h_new - h) < 1e-9
        lat, h = lat_new, h_new
        if done:
            break
    return math.degrees(lat), math.degrees(lon), h
