"""
Independent validation of backend.plan.frames and backend.plan.geodesy (Plan V2, Step B2).

    venv\\Scripts\\python.exe -m tools.plan_v2.validate_frames            # prints JSON, all in metres
    venv\\Scripts\\python.exe -m tools.plan_v2.validate_frames --out logs/planv2_b2_frames.json

Every check returns its largest difference in metres (velocities in mm/s). The tests
(tests/test_plan_v2_frames.py) call the same functions and assert the tolerances, so the
report and the tests cannot drift apart.

Offline only. astropy is a dev-only reference (owner decision D2): it is imported with
`iers.conf.auto_download = False` and every socket connection is refused while it runs, so it
can only use its bundled IERS tables. Synthetic inputs are generated from a fixed seed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import socket
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

from backend.plan import frames
from backend.plan.geodesy import ecef_to_geodetic, geodetic_to_ecef_km

SEED = 20261126
N_RANDOM = 1000

# Vallado, Crawford, Hujsak & Kelso (2006), AIAA 2006-6753, Appendix C (ITRF <-> TEME example),
# transcribed from astropy's copy in astropy/coordinates/tests/test_intermediate_transformations.py
# (test_teme_itrf). The paper itself was not opened (no network in this step).
VALLADO_TIME = datetime(2004, 4, 6, 7, 51, 28, 386009, tzinfo=timezone.utc)
VALLADO_R_ITRF = (-1033.4793830, 7901.2952740, 6380.3565958)
VALLADO_V_ITRF = (-3.225636520, -2.872451450, 5.531924446)
VALLADO_R_TEME = (5094.18016210, 6127.64465050, 6380.34453270)
VALLADO_V_TEME = (-4.746131487, 0.785818041, 5.531931288)
# Alternative y component (6127.64465950 km) as recalled from the paper / Vallado's book; reported
# alongside so the 9 mm discrepancy between the two transcriptions is visible.
VALLADO_R_TEME_Y_ALT = 6127.64465950
# Earth-orientation values of the example (Vallado, Fundamentals of Astrodynamics, Example 3-15,
# 2004-04-06): recalled, not transcribed from a document opened here. The vector match below is
# the evidence that they are right; a wrong value would show up as metres of difference.
VALLADO_EOP = frames.EOP(dut1_s=-0.4399619, xp_arcsec=-0.140682, yp_arcsec=0.333309, lod_s=0.0015563,
                         source="Vallado 2006 example")

ISS_L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
ISS_L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"


def _m(km) -> float:
    return float(km) * 1000.0


def _max_norm(a, b) -> float:
    return float(np.max(np.linalg.norm(np.asarray(a) - np.asarray(b), axis=-1)))


# ─── astropy, offline ────────────────────────────────────────────────────────

@contextlib.contextmanager
def no_network():
    """Refuse every outgoing connection while astropy runs."""
    def refuse(*_a, **_k):
        raise OSError("network disabled during frame validation")
    saved = (socket.socket.connect, socket.create_connection)
    socket.socket.connect = refuse
    socket.create_connection = refuse
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection = saved


def astropy_or_none():
    try:
        from astropy.utils import iers
    except ImportError:
        return None
    iers.conf.auto_download = False
    iers.conf.auto_max_age = None
    return iers


def _astropy_eop(times):
    """dut1 [s], xp, yp [arcsec] from the table astropy itself uses (bundled; no download)."""
    import astropy.units as u
    from astropy.time import Time
    from astropy.utils import iers
    tab = iers.earth_orientation_table.get()
    t = Time(times, scale="utc")
    dut1 = tab.ut1_utc(t).to_value(u.s)
    xp, yp = tab.pm_xy(t)
    return np.atleast_1d(dut1), np.atleast_1d(xp.to_value(u.arcsec)), np.atleast_1d(yp.to_value(u.arcsec)), type(tab).__name__


def _astropy_itrs_to_teme(times, r_km, v_kms):
    import astropy.units as u
    from astropy.coordinates import ITRS, TEME, CartesianDifferential, CartesianRepresentation
    from astropy.time import Time
    t = Time(times, scale="utc")
    rep = CartesianRepresentation(r_km.T * u.km, differentials=CartesianDifferential(v_kms.T * u.km / u.s))
    teme = ITRS(rep, obstime=t).transform_to(TEME(obstime=t))
    return (teme.cartesian.without_differentials().xyz.to_value(u.km).T,
            teme.cartesian.differentials["s"].d_xyz.to_value(u.km / u.s).T)


def _astropy_teme_to_itrs(times, r_km, v_kms):
    import astropy.units as u
    from astropy.coordinates import ITRS, TEME, CartesianDifferential, CartesianRepresentation
    from astropy.time import Time
    t = Time(times, scale="utc")
    rep = CartesianRepresentation(r_km.T * u.km, differentials=CartesianDifferential(v_kms.T * u.km / u.s))
    itrs = TEME(rep, obstime=t).transform_to(ITRS(obstime=t))
    return (itrs.cartesian.without_differentials().xyz.to_value(u.km).T,
            itrs.cartesian.differentials["s"].d_xyz.to_value(u.km / u.s).T)


# ─── Random inputs (fixed seed) ──────────────────────────────────────────────

def random_states(n=N_RANDOM, seed=SEED, alt_km=(0.0, 3000.0), years=(2020, 2025)):
    rng = np.random.default_rng(seed)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    r = d * (6378.137 + rng.uniform(*alt_km, size=(n, 1)))
    v = rng.normal(size=(n, 3))
    v *= (rng.uniform(0.0, 8.0, size=(n, 1)) / np.linalg.norm(v, axis=1, keepdims=True))
    start = datetime(years[0], 1, 1, tzinfo=timezone.utc)
    span = (datetime(years[1], 12, 31, tzinfo=timezone.utc) - start).total_seconds()
    times = [start + timedelta(seconds=float(s)) for s in rng.uniform(0.0, span, size=n)]
    return times, r, v


def _convert_each(times, r, v, eops, fn):
    out_r, out_v = np.empty_like(r), np.empty_like(v)
    for i, t in enumerate(times):
        rr, vv = fn(t, 0.0, r[i], v[i], eops[i] if isinstance(eops, list) else eops)
        out_r[i], out_v[i] = rr[0], vv[0]
    return out_r, out_v


# ─── Checks ──────────────────────────────────────────────────────────────────

def check_vallado_vector() -> dict:
    t = VALLADO_TIME
    r, v = frames.teme_from_itrf(t, 0.0, VALLADO_R_ITRF, VALLADO_V_ITRF, VALLADO_EOP)
    rb, vb = frames.itrf_from_teme(t, 0.0, VALLADO_R_TEME, VALLADO_V_TEME, VALLADO_EOP)
    alt = (VALLADO_R_TEME[0], VALLADO_R_TEME_Y_ALT, VALLADO_R_TEME[2])
    r0, _ = frames.teme_from_itrf(t, 0.0, VALLADO_R_ITRF, VALLADO_V_ITRF, frames.NO_EOP)
    return {
        "itrf_to_teme_position_m": _m(_max_norm(r, [VALLADO_R_TEME])),
        "itrf_to_teme_velocity_mm_s": _m(_max_norm(v, [VALLADO_V_TEME])) * 1000.0,
        "teme_to_itrf_position_m": _m(_max_norm(rb, [VALLADO_R_ITRF])),
        "teme_to_itrf_velocity_mm_s": _m(_max_norm(vb, [VALLADO_V_ITRF])) * 1000.0,
        "itrf_to_teme_position_m_vs_alt_y": _m(_max_norm(r, [alt])),
        "y_component_difference_m": _m(r[0][1] - VALLADO_R_TEME[1]),
        "no_eop_difference_m": _m(_max_norm(r0, r)),
        "no_eop_bound_m": frames.no_eop_bound(float(np.linalg.norm(VALLADO_R_ITRF)))["position_bound_m"],
    }


def check_gmst_equals_sgp4() -> dict:
    from sgp4.propagation import gstime
    rng = np.random.default_rng(SEED)
    jd = 2451545.0 + rng.uniform(-3650.0, 3650.0, size=2000)
    whole = np.floor(jd)
    ours = frames.gmst82(whole, jd - whole)
    theirs = np.array([gstime(x) for x in jd])
    d = np.abs((ours - theirs + math.pi) % (2 * math.pi) - math.pi)
    return {"max_angle_rad": float(d.max()), "max_at_7000_km_m": float(d.max()) * 7000.0 * 1000.0}


def check_round_trip() -> dict:
    times, r, v = random_states()
    rt, vt = _convert_each(times, r, v, frames.NO_EOP, frames.teme_from_itrf)
    rb, vb = _convert_each(times, rt, vt, frames.NO_EOP, frames.itrf_from_teme)
    eop = frames.EOP(dut1_s=-0.3, xp_arcsec=0.2, yp_arcsec=0.4, lod_s=0.001)
    rt2, vt2 = _convert_each(times, r, v, eop, frames.teme_from_itrf)
    rb2, vb2 = _convert_each(times, rt2, vt2, eop, frames.itrf_from_teme)
    return {"position_m": max(_m(_max_norm(rb, r)), _m(_max_norm(rb2, r))),
            "velocity_mm_s": max(_m(_max_norm(vb, v)), _m(_max_norm(vb2, v))) * 1000.0, "samples": 2 * len(times)}


def check_pad_point() -> dict:
    """A point fixed on the pad: TEME speed = ω·ρ; finite-difference velocity agrees; closes after a sidereal day."""
    site = geodetic_to_ecef_km(28.5618, -80.5772, 3.0)
    rho = math.hypot(site[0], site[1])
    L = datetime(2027, 1, 10, 14, 0, tzinfo=timezone.utc)
    ts = np.arange(0.0, 86400.0, 60.0)
    r = np.tile(site, (len(ts), 1))
    v = np.zeros_like(r)
    rt, vt = frames.teme_from_itrf(L, ts, r, v)
    speed_err = np.abs(np.linalg.norm(vt, axis=1) - frames.OMEGA_EARTH * rho)
    h = 0.5
    rp, _ = frames.teme_from_itrf(L, ts + h, r, v)
    rm, _ = frames.teme_from_itrf(L, ts - h, r, v)
    fd = (rp - rm) / (2 * h)
    # Sidereal day in UT1 seconds from the analytic GMST82 rate at this epoch.
    jd, fr = frames.julian_parts(L, np.array([0.0]))
    tut1 = ((jd - 2451545.0) + float(fr[0])) / 36525.0
    dsec_dtut1 = (876600.0 * 3600.0 + 8640184.812866) + 2 * 0.093104 * tut1 - 3 * 6.2e-6 * tut1 ** 2
    rate = dsec_dtut1 / (36525.0 * 86400.0) * (math.pi / 180.0) / 240.0
    sidereal_day = 2 * math.pi / rate
    r_day, _ = frames.teme_from_itrf(L, np.array([0.0, sidereal_day]), np.tile(site, (2, 1)), np.zeros((2, 3)))
    return {
        "speed_error_mm_s": float(speed_err.max()) * 1e6,
        "pad_speed_m_s": frames.OMEGA_EARTH * rho * 1000.0,
        "finite_difference_velocity_mm_s": float(np.max(np.linalg.norm(fd - vt, axis=1))) * 1e6,
        "sidereal_day_s": sidereal_day,
        "closure_after_sidereal_day_m": _m(np.linalg.norm(r_day[1] - r_day[0])),
    }


def check_moving_state_velocity() -> dict:
    """SYNTHETIC ascent: converted TEME velocity = time derivative of converted TEME position.

    Central difference with h = 0.01 s on the generator's analytic state function, so truncation
    (about h^2/6 times the third derivative) is negligible and what remains is the conversion's own
    consistency (the omega x r term against the GMST rotation rate)."""
    from tests.fixtures.synthetic_ascent import make_profile
    profile, _ = make_profile()
    L = datetime(2027, 1, 10, 14, 0, tzinfo=timezone.utc)
    t = np.arange(1.0, 900.0, 1.0)
    h = 0.01

    def at(ts):
        states = [profile(float(x)) for x in ts]
        return frames.teme_from_itrf(L, ts, np.array([s[0] for s in states]), np.array([s[1] for s in states]))

    rp, _ = at(t + h)
    rm, _ = at(t - h)
    _, vt = at(t)
    fd = (rp - rm) / (2 * h)
    return {"max_difference_mm_s": float(np.max(np.linalg.norm(fd - vt, axis=1))) * 1e6,
            "samples": int(len(t)), "step_s": h, "input": "SYNTHETIC kinematic ascent"}


def check_no_eop_bound() -> dict:
    """|no-EOP − with-EOP| against the stated bound, for random states with realistic EOP values."""
    times, r, v = random_states()
    rng = np.random.default_rng(SEED + 1)
    eops = [frames.EOP(dut1_s=float(rng.uniform(-0.9, 0.9)), xp_arcsec=float(rng.uniform(-0.4, 0.4)),
                       yp_arcsec=float(rng.uniform(-0.4, 0.4))) for _ in times]
    r_e, v_e = _convert_each(times, r, v, eops, frames.teme_from_itrf)
    r_0, v_0 = _convert_each(times, r, v, frames.NO_EOP, frames.teme_from_itrf)
    diff_m = np.linalg.norm(r_e - r_0, axis=1) * 1000.0
    bound_m = np.array([frames.no_eop_bound(float(np.linalg.norm(x)))["position_bound_m"] for x in r])
    alt = np.linalg.norm(r, axis=1) - 6378.137
    below_900 = alt <= 900.0
    return {"max_difference_m": float(diff_m.max()), "max_ratio_to_bound": float((diff_m / bound_m).max()),
            "max_difference_below_900_km_alt_m": float(diff_m[below_900].max()),
            "max_difference_0_to_3000_km_alt_m": float(diff_m.max()),
            "max_velocity_difference_mm_s": _m(_max_norm(v_e, v_0)) * 1000.0,
            "bound_at_7000_km_m": frames.no_eop_bound(7000.0)["position_bound_m"],
            "bound_at_2000_km_alt_m": frames.no_eop_bound(6378.137 + 2000.0)["position_bound_m"],
            "samples": len(times), "dut1_s_range_used": [-0.9, 0.9], "polar_arcsec_range_used": [-0.4, 0.4]}


def check_against_astropy() -> dict | None:
    if astropy_or_none() is None:
        return None
    times, r, v = random_states()
    with no_network():
        dut1, xp, yp, table = _astropy_eop(times)
        eops = [frames.EOP(dut1_s=float(a), xp_arcsec=float(b), yp_arcsec=float(c)) for a, b, c in zip(dut1, xp, yp)]
        ours_r, ours_v = _convert_each(times, r, v, eops, frames.teme_from_itrf)
        ap_r, ap_v = _astropy_itrs_to_teme(times, r, v)
        back_r, back_v = _convert_each(times, ap_r, ap_v, eops, frames.itrf_from_teme)
        ap_back_r, ap_back_v = _astropy_teme_to_itrs(times, ours_r, ours_v)
    return {
        "eop_table": table,
        "itrf_to_teme_position_m": _m(_max_norm(ours_r, ap_r)),
        "itrf_to_teme_velocity_mm_s": _m(_max_norm(ours_v, ap_v)) * 1000.0,
        "teme_to_itrf_position_m": _m(max(_max_norm(back_r, r), _max_norm(ap_back_r, r))),
        "teme_to_itrf_velocity_mm_s": _m(max(_max_norm(back_v, v), _max_norm(ap_back_v, v))) * 1000.0,
        "samples": len(times),
        "dut1_range_s": [float(dut1.min()), float(dut1.max())],
    }


def check_vallado_with_astropy() -> dict | None:
    """astropy on the Vallado vector with its own IERS values (a second view of the same example)."""
    if astropy_or_none() is None:
        return None
    with no_network():
        ap_r, ap_v = _astropy_itrs_to_teme([VALLADO_TIME], np.array([VALLADO_R_ITRF]), np.array([VALLADO_V_ITRF]))
        dut1, xp, yp, _ = _astropy_eop([VALLADO_TIME])
    return {"astropy_vs_vector_position_m": _m(_max_norm(ap_r, [VALLADO_R_TEME])),
            "astropy_vs_vector_velocity_mm_s": _m(_max_norm(ap_v, [VALLADO_V_TEME])) * 1000.0,
            "astropy_dut1_s": float(dut1[0]), "astropy_xp_arcsec": float(xp[0]), "astropy_yp_arcsec": float(yp[0])}


def check_sgp4_iss() -> dict | None:
    """ISS (2019 fixture TLE) propagated by SGP4 in TEME; our TEME→ITRF vs astropy's, same EOP."""
    if astropy_or_none() is None:
        return None
    from sgp4.api import Satrec, jday
    sat = Satrec.twoline2rv(ISS_L1, ISS_L2)
    epoch = datetime(2019, 12, 9, 16, 38, tzinfo=timezone.utc)
    times = [epoch + timedelta(minutes=10 * k) for k in range(36)]
    r, v = [], []
    for t in times:
        jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second)
        e, rr, vv = sat.sgp4(jd, fr)
        assert e == 0
        r.append(rr)
        v.append(vv)
    r, v = np.array(r), np.array(v)
    with no_network():
        dut1, xp, yp, _ = _astropy_eop(times)
        eops = [frames.EOP(dut1_s=float(a), xp_arcsec=float(b), yp_arcsec=float(c)) for a, b, c in zip(dut1, xp, yp)]
        ours_r, ours_v = _convert_each(times, r, v, eops, frames.itrf_from_teme)
        ap_r, ap_v = _astropy_teme_to_itrs(times, r, v)
    return {"position_m": _m(_max_norm(ours_r, ap_r)), "velocity_mm_s": _m(_max_norm(ours_v, ap_v)) * 1000.0,
            "samples": len(times)}


def check_geodesy() -> dict:
    rng = np.random.default_rng(SEED + 2)
    lat = rng.uniform(-90.0, 90.0, N_RANDOM)
    lon = rng.uniform(-180.0, 180.0, N_RANDOM)
    h_m = rng.uniform(-500.0, 3_000_000.0, N_RANDOM)
    ours = np.array([geodetic_to_ecef_km(a, b, c) for a, b, c in zip(lat, lon, h_m)])
    back = np.array([ecef_to_geodetic(*x) for x in ours])
    rt_m = 0.0
    for (la, lo, hh), (la2, lo2, hh2) in zip(zip(lat, lon, h_m), back):
        d = geodetic_to_ecef_km(la2, lo2, hh2 * 1000.0)
        rt_m = max(rt_m, math.dist(d, geodetic_to_ecef_km(la, lo, hh)) * 1000.0)
    out = {"round_trip_m": rt_m, "max_height_error_m": float(np.max(np.abs(back[:, 2] * 1000.0 - h_m)))}
    if astropy_or_none() is not None:
        import astropy.units as u
        from astropy.coordinates import EarthLocation
        with no_network():
            loc = EarthLocation.from_geodetic(lon * u.deg, lat * u.deg, h_m * u.m, ellipsoid="WGS84")
        ap = np.column_stack([loc.x.to_value(u.km), loc.y.to_value(u.km), loc.z.to_value(u.km)])
        out["vs_astropy_m"] = _m(_max_norm(ours, ap))
    return out


def check_leap_seconds() -> dict:
    import os
    out = {"table_expires": frames.LEAP_TABLE_EXPIRES.isoformat(), "steps": len(frames.TAI_UTC_STEPS)}
    try:
        import astropy_iers_data
    except ImportError:
        return out
    path = os.path.join(os.path.dirname(astropy_iers_data.__file__), "data", "Leap_Second.dat")
    rows, expires = [], None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "File expires on" in line:
                expires = datetime.strptime(line.split("on", 1)[1].strip(), "%d %B %Y").date()
            elif not line.startswith("#") and line.split():
                _mjd, d, m, y, _ = line.split()
                rows.append((int(y), int(m), int(d)))
    out.update(astropy_steps_match=tuple(rows) == frames.TAI_UTC_STEPS,
               astropy_expiry_match=expires == frames.LEAP_TABLE_EXPIRES,
               astropy_iers_data=getattr(astropy_iers_data, "__version__", "?"))
    return out


def run_all() -> dict:
    return {
        "vallado_vector": check_vallado_vector(),
        "vallado_vector_astropy": check_vallado_with_astropy(),
        "gmst_equals_sgp4_gstime": check_gmst_equals_sgp4(),
        "astropy_random_states": check_against_astropy(),
        "round_trip": check_round_trip(),
        "pad_point": check_pad_point(),
        "synthetic_ascent_velocity": check_moving_state_velocity(),
        "sgp4_iss_teme_to_itrf": check_sgp4_iss(),
        "no_eop_bound": check_no_eop_bound(),
        "geodesy": check_geodesy(),
        "leap_seconds": check_leap_seconds(),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    result = run_all()
    text = json.dumps(result, indent=2, default=str)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
