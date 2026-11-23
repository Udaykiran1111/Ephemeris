"""
Region look-angle tool: given a ground observer's lat/lon and an elevation
threshold, determine which tracked objects are currently above the horizon.

This is the same calculation commercial tools like N2YO perform, computed
independently from raw TLE + SGP4 rather than depending on a third-party
API for it.
"""

import math
from datetime import datetime, timezone

EARTH_RADIUS_KM = 6378.137


def eci_to_topocentric(
    sat_eci_km: tuple, observer_lat_deg: float, observer_lon_deg: float,
    observer_alt_km: float, gmst_rad: float,
) -> dict:
    """
    Converts a satellite's ECI position into topocentric elevation/azimuth
    as seen from a ground observer.
    """
    lat = math.radians(observer_lat_deg)
    lon = math.radians(observer_lon_deg) + gmst_rad  # observer's ECI longitude at this instant

    obs_r = EARTH_RADIUS_KM + observer_alt_km
    obs_x = obs_r * math.cos(lat) * math.cos(lon)
    obs_y = obs_r * math.cos(lat) * math.sin(lon)
    obs_z = obs_r * math.sin(lat)

    dx = sat_eci_km[0] - obs_x
    dy = sat_eci_km[1] - obs_y
    dz = sat_eci_km[2] - obs_z

    # Rotate the range vector into the observer's local ENU (East-North-Up) frame
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lon, cos_lon = math.sin(lon), math.cos(lon)

    south = sin_lat * cos_lon * dx + sin_lat * sin_lon * dy - cos_lat * dz
    east = -sin_lon * dx + cos_lon * dy
    up = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz

    range_km = math.sqrt(dx * dx + dy * dy + dz * dz)
    sin_elevation = max(-1.0, min(1.0, up / range_km)) if range_km > 0 else 0.0
    elevation_deg = math.degrees(math.asin(sin_elevation))
    azimuth_deg = (math.degrees(math.atan2(east, -south)) + 360) % 360

    return {"elevation_deg": elevation_deg, "azimuth_deg": azimuth_deg, "range_km": range_km}
