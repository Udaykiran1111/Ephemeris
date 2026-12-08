"""Plan chart data (S5 phase 4): additive track and heatmap fields."""
import math
import unittest
from datetime import datetime, timezone

import numpy as np

from backend.plan import chart_data


class Track(unittest.TestCase):
    def test_itrf_point_on_the_equator(self):
        rows = chart_data.track_from_itrf([0.0, 10.0], [[6778.137, 0, 0], [6778.137, 0, 0]], [[0, 0, 0], [0, 0, 0]])
        self.assertEqual((rows[0]["lat"], rows[0]["lon"], rows[0]["alt_km"]), (0.0, 0.0, 400.0))
        self.assertAlmostEqual(rows[0]["speed_kms"], chart_data.OMEGA * 6778.137, places=3)   # Earth rotation only

    def test_teme_track_is_capped_and_bounded_by_inclination(self):
        n = 1000
        t = np.arange(n) * 6.0
        w = math.sqrt(398600.4418 / 6928.137 ** 3)
        inc = math.radians(51.6)
        r = np.column_stack((6928.137 * np.cos(w * t), 6928.137 * np.sin(w * t) * math.cos(inc),
                             6928.137 * np.sin(w * t) * math.sin(inc)))
        v = np.gradient(r, t, axis=0)
        rows = chart_data.track_from_teme(datetime(2026, 12, 8, tzinfo=timezone.utc), t, r, v)
        self.assertLessEqual(len(rows), chart_data.TRACK_POINTS)
        self.assertEqual((rows[0]["t"], rows[-1]["t"]), (0.0, float(t[-1])))
        self.assertLessEqual(max(abs(x["lat"]) for x in rows), 51.9)
        self.assertTrue(all(540 < x["alt_km"] < 580 for x in rows))
        self.assertTrue(all(-180 <= x["lon"] <= 180 for x in rows))


class Heatmap(unittest.TestCase):
    def test_minimum_per_cell_split_by_confidence(self):
        grid = np.arange(0, 600, 10.0)                            # T+ 0..590 s
        h = chart_data.heatmap(k=[0, 1, 1, 500], j=[0, 0, 1, 59], d=[30.0, 12.0, 50.0, 4.0],
                               unresolved=[False, False, True, False], liftoff_seconds=600, t_grid=grid)
        self.assertEqual((h["liftoff_bin_s"], h["t_bin_s"], h["rows"], h["cols"]), (5, 10.0, 120, 60))
        self.assertIn([0, 0, 12.0, 0], h["cells"])                 # min of 30 and 12 in the same cell
        self.assertIn([0, 1, 50.0, 1], h["cells"])                 # unresolved kept apart
        self.assertIn([100, 59, 4.0, 0], h["cells"])
        self.assertEqual(len(h["cells"]), 3)

    def test_empty(self):
        self.assertEqual(chart_data.heatmap([], [], [], [], 10, np.array([0.0, 5.0]))["cells"], [])


class Wired(unittest.TestCase):
    def test_v1_result_and_v2_summary_carry_the_fields(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        self.assertIn('"track": _chart_track(trajectory, epoch)', (root / "backend/plan/provided_screen.py").read_text(encoding="utf-8"))
        sweep = (root / "backend/plan/sweep.py").read_text(encoding="utf-8")
        self.assertIn('"track": chart_data.track_from_itrf', sweep)
        self.assertIn('"heatmap": chart_data.heatmap', sweep)

    def test_v1_screen_returns_a_track(self):
        import asyncio
        from tests.test_provided_screen import OK, synthetic_sat, trajectory_near
        from backend.plan.provided_screen import screen_provided_trajectory
        sat, rec = synthetic_sat()
        out = asyncio.run(screen_provided_trajectory(trajectory_near(sat, 500.0), [rec], OK))
        self.assertEqual(len(out["track"]), 7)
        self.assertEqual(set(out["track"][0]), {"t", "lat", "lon", "alt_km", "speed_kms"})


if __name__ == "__main__":
    unittest.main()
