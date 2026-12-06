"""
SGP4 propagation utilities, shared by backend (for live position queries)
and ingestion (for deriving orbital elements at parse time).

Uses the `sgp4` Python library -- the actual industry-standard algorithm,
not a custom approximation.
"""

from datetime import datetime, timezone
try:
    from sgp4.api import Satrec, jday
except ImportError:
    Satrec = None
    jday = None

EARTH_RADIUS_KM_VAL = 6378.137
MU_EARTH = 398600.4418  # km^3/s^2, standard gravitational parameter


def elements_from_tle(line1: str, line2: str) -> dict:
    """Parse a TLE into human-readable orbital elements (no propagation needed)."""
    from backend.elements import elements_from_satrec
    return elements_from_satrec(Satrec.twoline2rv(line1, line2))


def elements_from_record(rec) -> dict:
    """Mean elements from a tle_history row carrying TLE lines or OMM JSON."""
    from backend.elements import elements_from_satrec, satrec_from_record
    return elements_from_satrec(satrec_from_record(rec))


def _propagate_satrec(sat, at_time: datetime | None) -> dict | None:
    at_time = at_time or datetime.now(timezone.utc)
    jd, fr = jday(
        at_time.year, at_time.month, at_time.day,
        at_time.hour, at_time.minute, at_time.second + at_time.microsecond / 1e6,
    )
    error_code, position, velocity = sat.sgp4(jd, fr)
    if error_code != 0:
        return None
    return {
        "position_km": position,   # (x, y, z) TEME (legacy name: "ECI")
        "velocity_km_s": velocity,
        "jd": jd,
        "fr": fr,
    }


def propagate_record(rec, at_time: datetime | None = None) -> dict | None:
    """Propagate a tle_history-style row (TLE lines or OMM JSON). None on any failure."""
    from backend.elements import ElementSetError, satrec_from_record
    try:
        sat = satrec_from_record(rec)
    except (ElementSetError, ValueError):
        return None
    return _propagate_satrec(sat, at_time)


def propagate_position(line1: str, line2: str, at_time: datetime | None = None) -> dict | None:
    """
    Returns ECI position (km) and velocity (km/s) for a TLE at a given time
    (defaults to now, UTC). Returns None if propagation fails for this epoch.
    """
    return _propagate_satrec(Satrec.twoline2rv(line1, line2), at_time)


def eci_to_geodetic(position_km: tuple, jd: float, fr: float) -> dict:
    """
    Converts an ECI position to latitude/longitude/altitude, accounting for
    Earth's rotation via GMST -- the same calculation used to align the
    rotating-Earth frontend rendering with true satellite ground tracks.
    """
    import math

    x, y, z = position_km
    gmst = _gmst_from_jd(jd, fr)

    lon = math.degrees(math.atan2(y, x)) - math.degrees(gmst)
    lon = ((lon + 180) % 360) - 180

    r = math.sqrt(x * x + y * y)
    lat = math.degrees(math.atan2(z, r))
    altitude_km = math.sqrt(x * x + y * y + z * z) - EARTH_RADIUS_KM_VAL

    return {"latitude": lat, "longitude": lon, "altitude_km": altitude_km}


def _gmst_from_jd(jd: float, fr: float) -> float:
    """Greenwich Mean Sidereal Time in radians, from Julian date + fraction."""
    import math

    t = ((jd + fr) - 2451545.0) / 36525.0
    gmst_deg = (
        280.46061837
        + 360.98564736629 * ((jd + fr) - 2451545.0)
        + 0.000387933 * t * t
        - (t ** 3) / 38710000.0
    )
    return math.radians(gmst_deg % 360.0)


def _epoch_text(epoch) -> str | None:
    if not isinstance(epoch, datetime):
        return None
    return epoch.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def propagate_positions_vectorized(tle_records: list[dict], at_time: datetime | None = None) -> list[dict]:
    """
    Vectorized SGP4 propagation & TEME-to-geodetic approximation for N records.
    Uses sgp4.api.SatrecArray and NumPy array math to achieve sub-second execution
    over 20,000+ satellites.
    """
    import numpy as np
    try:
        from sgp4.api import SatrecArray
    except ImportError:
        SatrecArray = None

    if not tle_records or SatrecArray is None:
        return []

    at_time = at_time or datetime.now(timezone.utc)
    jd, fr = jday(
        at_time.year, at_time.month, at_time.day,
        at_time.hour, at_time.minute, at_time.second + at_time.microsecond / 1e6,
    )

    # 1. Build Satrec objects from TLE lines or OMM JSON
    from backend.elements import satrec_from_record
    sats = []
    valid_indices = []
    for idx, rec in enumerate(tle_records):
        try:
            sat = satrec_from_record(rec)
            sats.append(sat)
            valid_indices.append(idx)
        except Exception:
            continue

    if not sats:
        return []

    # 2. Vectorized SGP4 propagation via SatrecArray
    sat_arr = SatrecArray(sats)
    jd_single = np.array([jd])
    fr_single = np.array([fr])
    error_codes, positions, velocities = sat_arr.sgp4(jd_single, fr_single)

    # positions and velocities shape: (N, 1, 3)
    pos_flat = positions.reshape(len(sats), 3)
    vel_flat = velocities.reshape(len(sats), 3)

    # 3. Vectorized TEME-to-geodetic approximation using NumPy.  The legacy
    # output key names below retain ``eci`` for API compatibility, but SGP4's
    # native position/velocity output is TEME, not a generic ECI/GCRF state.
    x = pos_flat[:, 0]
    y = pos_flat[:, 1]
    z = pos_flat[:, 2]

    vx = vel_flat[:, 0]
    vy = vel_flat[:, 1]
    vz = vel_flat[:, 2]

    # GMST angle calculation
    t_sec = ((jd + fr) - 2451545.0) / 36525.0
    gmst_deg = (
        280.46061837
        + 360.98564736629 * ((jd + fr) - 2451545.0)
        + 0.000387933 * t_sec * t_sec
        - (t_sec ** 3) / 38710000.0
    )
    gmst_rad = np.radians(gmst_deg % 360.0)

    lon = np.degrees(np.arctan2(y, x)) - np.degrees(gmst_rad)
    lon = ((lon + 180.0) % 360.0) - 180.0

    r = np.sqrt(x * x + y * y)
    lat = np.degrees(np.arctan2(z, r))
    alt = np.sqrt(x * x + y * y + z * z) - EARTH_RADIUS_KM_VAL

    # 4. Filter out propagation errors and build output dictionaries
    results = []
    for i, orig_idx in enumerate(valid_indices):
        ec = error_codes[i][0] if error_codes.ndim > 1 else error_codes[i]
        if ec != 0:
            continue
        rec = tle_records[orig_idx]
        results.append({
            "entity_id": rec["entity_id"],
            "norad_id": rec["norad_id"],
            "name": rec["name"],
            "object_type": rec.get("object_type", "UNKNOWN"),
            "latitude": float(lat[i]),
            "longitude": float(lon[i]),
            "altitude_km": float(alt[i]),
            "eci_x_km": float(x[i]),
            "eci_y_km": float(y[i]),
            "eci_z_km": float(z[i]),
            "eci_vx_kms": float(vx[i]),
            "eci_vy_kms": float(vy[i]),
            "eci_vz_kms": float(vz[i]),
            "computed_at": at_time,
            "description": rec.get("description"),
            # Epoch of the element set used (to the second, UTC); the Global tab's freshness chips filter on it.
            "element_epoch": _epoch_text(rec.get("element_epoch")),
        })

    return results

