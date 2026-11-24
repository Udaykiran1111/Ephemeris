"""Step 8c-4: 'screened with N unresolved objects'. Verdict order, stale approaches, banner, wording. Offline.

Synthetic satellites are propagated with real sgp4; a 'stale' object is the same kind of
orbit with its element-set epoch 20 days before the screen (14-day rule unchanged).
"""
import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone

from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import CLEAR_STATEMENT, screen_provided_trajectory

EPOCH = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": []}
FEEDS = {"groups": ["active", "fengyun-1c-debris"], "since": EPOCH - timedelta(days=1)}


def sat_rec(norad, *, age_days=0.0, raan_deg=0.0, last_seen=None):
    """Circular ~500 km orbit; element-set epoch `age_days` before EPOCH."""
    when = EPOCH - timedelta(days=age_days)
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
    sat = Satrec()
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0,
                 0.9006, 0.0, 15.22 * 2 * 3.141592653589793 / 1440.0, raan_deg * 3.141592653589793 / 180)
    l1, l2 = export_tle(sat)
    return sat, {"entity_id": norad, "norad_id": norad, "name": f"SYNTH-{norad}", "object_type": "debris",
                 "decay_date": None, "last_seen": last_seen, "line1": l1, "line2": l2,
                 "element_format": "TLE", "omm": None}


def trajectory_near(sat, offset_km, seconds=60, step=10):
    pts = []
    for t in range(0, seconds + 1, step):
        w = EPOCH + timedelta(seconds=t)
        jd, fr = jday(w.year, w.month, w.day, w.hour, w.minute, w.second)
        err, r, v = sat.sgp4(jd, fr)
        assert err == 0
        pts.append({"t_sec": t, "pos_eci_km": [r[0] + offset_km, r[1], r[2]], "vel_eci_kms": list(v)})
    return ProvidedTrajectory.model_validate({
        "reference_frame": "TEME", "reference_epoch_utc": "2026-11-24T12:00:00Z",
        "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
        "points": pts})


def run(traj, catalog):
    return asyncio.run(screen_provided_trajectory(traj, catalog, OK, name="t", feeds=FEEDS))


def all_text(res):
    return json.dumps({k: res.get(k) for k in ("statement", "reasons", "unresolved_banner", "unresolved", "warnings")}).lower()


class VerdictOrder(unittest.TestCase):
    def test_resolved_close_approach_wins_even_with_unresolved_objects(self):
        fresh_sat, fresh = sat_rec(91001)
        _, stale = sat_rec(91002, age_days=20, raan_deg=90)          # far away, but unresolved
        res = run(trajectory_near(fresh_sat, 2.0), [fresh, stale])
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        self.assertEqual([e["norad_id"] for e in res["encounters"]], [91001])
        self.assertTrue(res["unresolved_banner"].startswith("Cannot be CLEAR: 1 object(s)"))

    def test_stale_approach_alone_never_gives_close_approach(self):
        stale_sat, stale = sat_rec(92001, age_days=20)
        _, fresh_far = sat_rec(92002, raan_deg=90)
        res = run(trajectory_near(stale_sat, 2.0), [stale, fresh_far])   # passes right by the stale object
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertEqual(res["encounters"], [])
        self.assertEqual([e["norad_id"] for e in res["low_confidence_encounters"]], [92001])
        self.assertEqual(res["unresolved"][0]["norad_id"], 92001)
        self.assertIn("older than 14 days", res["unresolved"][0]["reason"])

    def test_unresolved_object_blocks_clear(self):
        sat, fresh = sat_rec(93001)
        _, stale = sat_rec(93002, age_days=20, raan_deg=90)
        res = run(trajectory_near(sat, 2000.0), [fresh, stale])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertIn("cannot be CLEAR", res["statement"])
        self.assertEqual(res["unresolved_total"], 1)

    def test_clear_only_without_unresolved_objects(self):
        sat, fresh = sat_rec(94001)
        res = run(trajectory_near(sat, 2000.0), [fresh])
        self.assertEqual(res["outcome"], "CLEAR")
        self.assertTrue(res["statement"].startswith(CLEAR_STATEMENT))
        self.assertIsNone(res["unresolved_banner"])
        self.assertEqual(res["unresolved"], [])

    def test_banner_counts_feed_members_with_nothing_newer(self):
        sat, fresh = sat_rec(95001)
        _, in_feed = sat_rec(95002, age_days=20, raan_deg=90, last_seen=EPOCH - timedelta(hours=2))
        _, absent = sat_rec(95003, age_days=30, raan_deg=180, last_seen=EPOCH - timedelta(days=40))
        res = run(trajectory_near(sat, 2000.0), [fresh, in_feed, absent])
        self.assertIn("Cannot be CLEAR: 2 object(s) have element sets older than 14 days; for 1 of them",
                      res["unresolved_banner"])
        rows = {u["norad_id"]: u for u in res["unresolved"]}
        self.assertTrue(rows[95002]["in_fetched_feed"])
        self.assertIn("publishes nothing newer", rows[95002]["reason"])
        self.assertFalse(rows[95003]["in_fetched_feed"])
        self.assertIn("not in any CelesTrak group Ephemeris fetches (active, fengyun-1c-debris)", rows[95003]["reason"])
        self.assertEqual(rows[95003]["age_days"], 30.0)


class Wording(unittest.TestCase):
    def test_no_safety_language_in_any_outcome(self):
        sat, fresh = sat_rec(96001)
        stale_sat, stale = sat_rec(96002, age_days=20, raan_deg=90)
        cases = [run(trajectory_near(sat, 2.0), [fresh, stale]),            # CLOSE_APPROACH + unresolved
                 run(trajectory_near(stale_sat, 2.0), [stale]),              # CANNOT_SCREEN, stale-only approach
                 run(trajectory_near(sat, 2000.0), [fresh])]                 # CLEAR
        self.assertEqual([c["outcome"] for c in cases], ["CLOSE_APPROACH", "CANNOT_SCREEN", "CLEAR"])
        for c in cases:
            text = all_text(c)
            self.assertNotIn("safe", text)
            self.assertNotIn("cleared", text)


if __name__ == "__main__":
    unittest.main()
