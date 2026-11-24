"""Provided-trajectory screen (Step 8c): freshness gate, locked launch time, verdict wording. Offline."""
import asyncio
import unittest
from datetime import date, datetime, timedelta, timezone

from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import (CLEAR_STATEMENT, LAUNCH_TIME_LOCK_REASON, exclude_decayed,
                                          screen_provided_trajectory)

EPOCH = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": [], "last_success_at": "2026-11-24T06:36:55Z"}
STALE = {"state": "STALE", "label": "Ingestion stale", "reasons": ["No successful ingestion recorded for required group 'active'."]}


def synthetic_sat(norad=99001):
    """A 500 km, 51.6 deg circular orbit with its element-set epoch at EPOCH."""
    jd, fr = jday(EPOCH.year, EPOCH.month, EPOCH.day, EPOCH.hour, EPOCH.minute, EPOCH.second)
    sat = Satrec()
    n_rad_min = 15.22 * 2 * 3.141592653589793 / 1440.0
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0,
                 0.9006, 0.0, n_rad_min, 0.5)
    l1, l2 = export_tle(sat)
    return sat, {"entity_id": norad, "norad_id": norad, "name": f"SYNTH-{norad}", "object_type": "payload",
                 "decay_date": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None}


def trajectory_near(sat, offset_km, seconds=60, step=10):
    pts = []
    for t in range(0, seconds + 1, step):
        when = EPOCH + timedelta(seconds=t)
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
        err, r, v = sat.sgp4(jd, fr)
        assert err == 0
        pts.append({"t_sec": t, "pos_eci_km": [r[0] + offset_km, r[1], r[2]], "vel_eci_kms": list(v)})
    return ProvidedTrajectory.model_validate({
        "reference_frame": "TEME", "reference_epoch_utc": EPOCH.isoformat().replace("+00:00", "Z"),
        "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
        "points": pts,
    })


def run(traj, catalog, ingestion=OK):
    return asyncio.run(screen_provided_trajectory(traj, catalog, ingestion, name="test"))


class ProvidedScreen(unittest.TestCase):
    def test_close_approach_found_and_launch_time_locked(self):
        sat, rec = synthetic_sat()
        res = run(trajectory_near(sat, offset_km=2.0), [rec])
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        self.assertAlmostEqual(res["encounters"][0]["miss_distance_km"], 2.0, delta=0.05)
        self.assertEqual(res["launch_time_utc"], "2026-11-24T12:00:00Z")
        self.assertTrue(res["launch_time_locked"])
        self.assertEqual(res["launch_time_lock_reason"], LAUNCH_TIME_LOCK_REASON)
        self.assertEqual(res["freshness"]["current_le_3d"], 1)
        self.assertEqual(res["freshness"]["ingestion_label"], "Ingestion current")
        self.assertFalse(any("Candidate launch times shift" in w for w in res["warnings"]))

    def test_clear_uses_the_agreed_wording(self):
        sat, rec = synthetic_sat()
        res = run(trajectory_near(sat, offset_km=2000.0), [rec])
        self.assertEqual(res["outcome"], "CLEAR")
        self.assertTrue(res["statement"].startswith(CLEAR_STATEMENT))
        self.assertIn("10 s apart", res["statement"])
        for word in ("safe", "cleared"):
            self.assertNotIn(word, res["statement"].lower())

    def test_stale_ingestion_stops_before_screening(self):
        sat, rec = synthetic_sat()
        res = run(trajectory_near(sat, offset_km=2.0), [rec], ingestion=STALE)
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertEqual(res["encounters"], [])
        self.assertIn("required group 'active'", res["reasons"][0])
        self.assertEqual(res["freshness"]["ingestion_state"], "STALE")

    def test_decayed_objects_are_excluded(self):
        sat, near = synthetic_sat(99001)
        _, far = synthetic_sat(99002)
        near = {**near, "decay_date": date(2026, 11, 1)}
        far_traj = trajectory_near(sat, offset_km=2.0)
        res = run(far_traj, [near, far])   # far is the same orbit -> would be a close approach too
        self.assertEqual(res["freshness"]["decayed_before_epoch_excluded"], 1)
        self.assertEqual([e["norad_id"] for e in res["encounters"]], [99002])
        kept, dropped = exclude_decayed([near, far], EPOCH)
        self.assertEqual((len(kept), dropped), (1, 1))

    def test_empty_catalogue_is_cannot_screen_not_clear(self):
        sat, _ = synthetic_sat()
        res = run(trajectory_near(sat, offset_km=2000.0), [])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")


if __name__ == "__main__":
    unittest.main()
