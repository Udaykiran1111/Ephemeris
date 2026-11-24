"""Independent cross-check of the screen's closest-approach calculation (Step 7). Offline.

Geometry with an analytically known answer: the trajectory is a synthetic satellite's own SGP4
state plus a relative offset  r(t) = s·(t − tc)·x̂ + d·ẑ  (x̂ ⟂ ẑ), velocity offset s·x̂. So
  separation(t) = sqrt(s²(t − tc)² + d²),  minimum d at t = tc,  relative speed = s exactly.
The screen's result is compared with (1) this formula and (2) an independent computation that
calls sgp4 directly and does the vector maths here, not through backend propagation.
"""
import asyncio
import math
import unittest
from datetime import datetime, timedelta, timezone

from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import screen_provided_trajectory

EPOCH = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": []}


def synthetic(norad=97001):
    jd, fr = jday(EPOCH.year, EPOCH.month, EPOCH.day, EPOCH.hour, EPOCH.minute, EPOCH.second)
    sat = Satrec()
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0,
                 0.9006, 0.0, 15.22 * 2 * math.pi / 1440.0, 0.3)
    l1, l2 = export_tle(sat)
    return sat, {"entity_id": norad, "norad_id": norad, "name": "SYNTH", "object_type": "debris",
                 "decay_date": None, "last_seen": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None}


def state(sat, t):
    w = EPOCH + timedelta(seconds=t)
    jd, fr = jday(w.year, w.month, w.day, w.hour, w.minute, w.second + w.microsecond / 1e6)
    err, r, v = sat.sgp4(jd, fr)
    assert err == 0
    return r, v


def build(sat, s, d, tc, times):
    pts = []
    for t in times:
        r, v = state(sat, t)
        pts.append({"t_sec": t, "pos_eci_km": [r[0] + s * (t - tc), r[1], r[2] + d],
                    "vel_eci_kms": [v[0] + s, v[1], v[2]]})
    return ProvidedTrajectory.model_validate({
        "reference_frame": "TEME", "reference_epoch_utc": "2026-11-24T12:00:00Z",
        "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
        "points": pts}), pts


def independent_min(sat, pts):
    best = None
    for p in pts:
        r, _ = state(sat, p["t_sec"])
        dist = math.dist(r, p["pos_eci_km"])
        if best is None or dist < best[0]:
            best = (dist, p["t_sec"])
    return best


def screen(traj, rec):
    return asyncio.run(screen_provided_trajectory(traj, [rec], OK, feeds={"groups": [], "since": None}))


class CrossCheck(unittest.TestCase):
    def test_minimum_on_a_sample_matches_the_analytic_value(self):
        sat, rec = synthetic()
        s, d, tc = 1.0, 20.0, 30.0
        traj, pts = build(sat, s, d, tc, [float(t) for t in range(0, 61, 5)])
        res = screen(traj, rec)
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        m = res["encounters"][0]
        self.assertAlmostEqual(m["miss_distance_km"], d, places=3)          # analytic: d
        self.assertEqual(m["t_sec"], tc)                                    # analytic: tc
        self.assertAlmostEqual(m["relative_velocity_km_s"], s, places=3)   # analytic: s
        ind_dist, ind_t = independent_min(sat, pts)                         # independent sgp4 + vector maths
        self.assertAlmostEqual(m["miss_distance_km"], ind_dist, places=3)
        self.assertEqual(ind_t, tc)

    def test_minimum_between_samples_is_reported_as_the_sampled_minimum(self):
        sat, rec = synthetic()
        s, d, tc = 2.0, 10.0, 32.5          # true minimum falls between the 30 s and 35 s samples
        traj, pts = build(sat, s, d, tc, [float(t) for t in range(0, 61, 5)])
        m = screen(traj, rec)["encounters"][0]
        expected = math.sqrt((s * 2.5) ** 2 + d ** 2)                       # analytic sampled minimum
        self.assertAlmostEqual(m["miss_distance_km"], expected, places=3)
        self.assertGreater(m["miss_distance_km"], d)                        # the true minimum is not reported
        self.assertAlmostEqual(m["miss_distance_km"], independent_min(sat, pts)[0], places=3)

    def test_outside_the_gate_is_not_an_encounter(self):
        sat, rec = synthetic()
        traj, _ = build(sat, 1.0, 200.0, 30.0, [float(t) for t in range(0, 61, 5)])
        res = screen(traj, rec)
        self.assertEqual(res["encounters"], [])
        self.assertEqual(res["outcome"], "CLEAR")


if __name__ == "__main__":
    unittest.main()
