"""
SYNTHETIC ASCENT GENERATOR — NOT A REAL VEHICLE (Plan V2, Step B1).

Produces a Provided Trajectory V2 document (Earth-fixed ITRF states, seconds since
liftoff) from a deterministic *kinematic* profile. It exists only to exercise the V2
format, the frame conversion and (later) the window sweep. It is not physics:

  * the Earth-fixed path is a great circle from the site along a fixed azimuth;
  * altitude rises with a smootherstep (6x^5 - 15x^4 + 10x^3: velocity and acceleration
    continuous, so there is no jump at insertion) from the site height to
    `target_alt_km` by `insertion_s`, then stays constant (coast);
  * the downrange angular rate rises with the same smootherstep from 0 to a final rate
    chosen so that the inertial speed at insertion is roughly circular, then stays
    constant. A real orbit is not a great circle in the rotating frame.

Velocities are the exact time derivatives of the positions (analytic), so they are
consistent with the positions to rounding error. Every document is marked
`source.synthetic = true` and its producer says what it is. Nothing here is imported
by the backend.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone

from backend.plan.geodesy import geodetic_to_ecef_km
from backend.plan.trajectory_v2 import FORMAT_ID

PRODUCER = "Ephemeris synthetic ascent generator — not a real vehicle"
MU_KM3_S2 = 398600.4418
OMEGA_EARTH = 7.292115146706979e-5

# Default site: the example coordinates used in docs/internal/plan_v2_design.md (Cape Canaveral area).
DEFAULT_SITE = {"lat_deg": 28.5618, "lon_deg": -80.5772, "alt_m": 3.0}


def _norm(v):
    n = math.sqrt(sum(c * c for c in v))
    return [c / n for c in v]


def make_profile(*, site: dict | None = None, azimuth_deg: float = 90.0, target_alt_km: float = 550.0,
                 insertion_s: float = 540.0):
    """The analytic SYNTHETIC state function t -> (pos_ecef_km, vel_ecef_kms), and the site's ECEF position."""
    site = dict(site or DEFAULT_SITE)
    r0 = geodetic_to_ecef_km(site["lat_deg"], site["lon_deg"], site["alt_m"])
    r0_mag = math.sqrt(sum(c * c for c in r0))
    u0 = [c / r0_mag for c in r0]
    # Local east / north at the (geocentric) site direction; d = horizontal unit vector at the azimuth.
    east = _norm([-u0[1], u0[0], 0.0])
    north = [u0[1] * east[2] - u0[2] * east[1], u0[2] * east[0] - u0[0] * east[2], u0[0] * east[1] - u0[1] * east[0]]
    az = math.radians(azimuth_deg)
    d = [math.cos(az) * n + math.sin(az) * e for n, e in zip(north, east)]

    r_target = r0_mag + target_alt_km
    lat0 = math.asin(u0[2])
    v_circ = math.sqrt(MU_KM3_S2 / r_target)
    # Earth-fixed downrange speed ~ inertial circular speed minus the eastward rotation component.
    rate_final = (v_circ - OMEGA_EARTH * r_target * math.cos(lat0) * math.sin(az)) / r_target

    def profile(t: float):
        x = min(t / insertion_s, 1.0)
        smooth = 6 * x ** 5 - 15 * x ** 4 + 10 * x ** 3
        dsmooth = 30 * x * x * (x - 1.0) ** 2 / insertion_s if t < insertion_s else 0.0
        R = r0_mag + target_alt_km * smooth
        dR = target_alt_km * dsmooth
        if t < insertion_s:
            s = rate_final * insertion_s * (x ** 6 - 3 * x ** 5 + 2.5 * x ** 4)
            ds = rate_final * smooth
        else:
            s = rate_final * insertion_s * 0.5 + rate_final * (t - insertion_s)
            ds = rate_final
        cs, sn = math.cos(s), math.sin(s)
        u = [cs * a + sn * b for a, b in zip(u0, d)]
        du = [(-sn * a + cs * b) * ds for a, b in zip(u0, d)]
        pos = [R * c for c in u]
        vel = [dR * c + R * dc for c, dc in zip(u, du)]
        return pos, vel

    return profile, r0


def synthetic_ascent(
    *,
    site: dict | None = None,
    azimuth_deg: float = 90.0,
    target_alt_km: float = 550.0,
    insertion_s: float = 540.0,
    duration_s: float = 900.0,
    step_s: float = 1.0,
    window_start: datetime = datetime(2027, 1, 10, 14, 0, tzinfo=timezone.utc),
    window_hours: float = 2.0,
) -> dict:
    """Return a V2 document (a dict). SYNTHETIC: see the module docstring."""
    site = dict(site or DEFAULT_SITE)
    profile, r0 = make_profile(site=site, azimuth_deg=azimuth_deg, target_alt_km=target_alt_km,
                               insertion_s=insertion_s)
    points = []
    n = int(round(duration_s / step_s))
    for i in range(n + 1):
        t = round(i * step_s, 9)
        pos, vel = profile(t)
        if i == 0:
            pos = list(r0)                        # exactly on the site (smoothstep height starts at 0)
        points.append({"t_sec": t, "pos_ecef_km": [round(c, 9) for c in pos],
                       "vel_ecef_kms": [round(c, 12) for c in vel]})
    return {
        "format": FORMAT_ID,
        "reference_frame": "ITRF",
        "time_convention": "seconds_since_liftoff",
        "position_units": "km",
        "velocity_units": "km/s",
        "launch_site": {**site, "datum": "WGS84"},
        "valid_liftoff_window_utc": {
            "start": window_start.isoformat().replace("+00:00", "Z"),
            "end": (window_start + timedelta(hours=window_hours)).isoformat().replace("+00:00", "Z"),
        },
        "trajectory_kind": "fixed_azimuth",
        "source": {
            "producer": PRODUCER,
            "generated_at": "2026-11-26T00:00:00Z",
            "description": (f"SYNTHETIC kinematic ascent: azimuth {azimuth_deg:g} deg, {target_alt_km:g} km by "
                            f"T+{insertion_s:g} s, coast to T+{duration_s:g} s. Not physics, not a real vehicle."),
            "synthetic": True,
        },
        "points": points,
    }


def synthetic_ascent_bytes(**kwargs) -> bytes:
    return json.dumps(synthetic_ascent(**kwargs)).encode()
