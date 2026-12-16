"""ITRF <-> TEME conversion and WGS 84 geodesy (Plan V2, Step B2). Offline: no DB, no network.

Each check is computed by tools/plan_v2/validate_frames.py (the same numbers go into
docs/internal/plan_v2_b2_frames_report.md) and asserted here against the tolerances in
docs/internal/plan_v2_design.md section 2.4. astropy is a dev-only reference (D2): its checks skip with a
visible reason when it is not installed, and run with downloads off and sockets refused."""
import pathlib
import re
import unittest
from datetime import datetime, timezone

import numpy as np

from backend.plan import frames
from tools.plan_v2 import validate_frames as vf

HAVE_ASTROPY = vf.astropy_or_none() is not None
NEEDS_ASTROPY = "astropy not installed (dev-only reference: pip install -r requirements-dev.txt)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


class VectorAndConvention(unittest.TestCase):
    def test_vallado_2006_vector(self):
        r = vf.check_vallado_vector()
        self.assertLessEqual(r["itrf_to_teme_position_m"], 1.0)
        self.assertLessEqual(r["itrf_to_teme_velocity_mm_s"], 1.0)
        self.assertLessEqual(r["teme_to_itrf_position_m"], 1.0)
        self.assertLessEqual(r["teme_to_itrf_velocity_mm_s"], 1.0)
        self.assertLessEqual(r["no_eop_difference_m"], r["no_eop_bound_m"])

    def test_gmst_is_sgp4_gstime(self):
        self.assertLessEqual(vf.check_gmst_equals_sgp4()["max_angle_rad"], 1e-10)

    def test_round_trip(self):
        r = vf.check_round_trip()
        self.assertLessEqual(r["position_m"], 0.001)
        self.assertLessEqual(r["velocity_mm_s"], 0.001)

    def test_pad_point(self):
        r = vf.check_pad_point()
        self.assertLessEqual(r["speed_error_mm_s"], 1.0)
        self.assertAlmostEqual(r["pad_speed_m_s"], 408.8, delta=0.5)
        self.assertLessEqual(r["finite_difference_velocity_mm_s"], 1.0)
        self.assertAlmostEqual(r["sidereal_day_s"], 86164.0905, delta=0.001)
        self.assertLessEqual(r["closure_after_sidereal_day_m"], 1.0)

    def test_synthetic_ascent_velocity_consistent(self):
        self.assertLessEqual(vf.check_moving_state_velocity()["max_difference_mm_s"], 1.0)

    def test_vectorised_equals_per_sample(self):
        times, r, v = vf.random_states(n=50)
        L = datetime(2027, 1, 10, 14, 0, tzinfo=timezone.utc)
        ts = np.arange(50.0) * 7.0
        rv, vv = frames.teme_from_itrf(L, ts, r, v)
        for i in range(50):
            r1, v1 = frames.teme_from_itrf(L, ts[i], r[i], v[i])
            self.assertLess(np.linalg.norm(r1[0] - rv[i]), 1e-9)
            self.assertLess(np.linalg.norm(v1[0] - vv[i]), 1e-12)


class NoEopBound(unittest.TestCase):
    def test_bound_holds(self):
        r = vf.check_no_eop_bound()
        self.assertLessEqual(r["max_ratio_to_bound"], 1.0)

    def test_statement_states_the_computed_bound(self):
        b = frames.no_eop_bound(7000.0)
        self.assertEqual(b["eop"], "none")
        self.assertAlmostEqual(b["position_bound_m"], 479.8, delta=0.2)
        self.assertIn("480 m", b["statement"])
        self.assertIn("without Earth-orientation data", b["statement"])
        self.assertNotIn("0.5 km anywhere", b["statement"])


@unittest.skipUnless(HAVE_ASTROPY, NEEDS_ASTROPY)
class AgainstAstropy(unittest.TestCase):
    def test_downloads_off(self):
        self.assertFalse(vf.astropy_or_none().conf.auto_download)

    def test_random_states(self):
        r = vf.check_against_astropy()
        self.assertEqual(r["samples"], 1000)
        self.assertLessEqual(r["itrf_to_teme_position_m"], 1.0)
        self.assertLessEqual(r["itrf_to_teme_velocity_mm_s"], 1.0)
        self.assertLessEqual(r["teme_to_itrf_position_m"], 1.0)
        self.assertLessEqual(r["teme_to_itrf_velocity_mm_s"], 1.0)

    def test_sgp4_iss(self):
        r = vf.check_sgp4_iss()
        self.assertLessEqual(r["position_m"], 1.0)
        self.assertLessEqual(r["velocity_mm_s"], 1.0)

    def test_vallado_vector_with_astropy_eop(self):
        self.assertLessEqual(vf.check_vallado_with_astropy()["astropy_vs_vector_position_m"], 1.0)

    def test_geodesy(self):
        r = vf.check_geodesy()
        self.assertLessEqual(r["vs_astropy_m"], 0.001)

    def test_leap_table_matches_bundled_iers(self):
        r = vf.check_leap_seconds()
        self.assertTrue(r["astropy_steps_match"])
        self.assertTrue(r["astropy_expiry_match"])

    def test_no_network_guard_refuses(self):
        import socket
        with vf.no_network():
            with self.assertRaises(OSError):
                socket.create_connection(("example.invalid", 80))


class Geodesy(unittest.TestCase):
    def test_round_trip(self):
        r = vf.check_geodesy()
        self.assertLessEqual(r["round_trip_m"], 0.001)
        self.assertLessEqual(r["max_height_error_m"], 0.001)


class LeapSeconds(unittest.TestCase):
    def test_span_over_a_leap_second_is_refused(self):
        with self.assertRaises(frames.LeapSecondError):
            frames.check_no_leap_second(datetime(2016, 12, 31, 23, 50, tzinfo=timezone.utc),
                                        datetime(2017, 1, 1, 0, 10, tzinfo=timezone.utc))

    def test_span_after_table_expiry_is_refused(self):
        with self.assertRaises(frames.LeapSecondError) as ctx:
            frames.check_no_leap_second(datetime(2027, 6, 27, 20, tzinfo=timezone.utc),
                                        datetime(2027, 6, 28, 1, tzinfo=timezone.utc))
        self.assertIn("expiry", str(ctx.exception))

    def test_normal_span_passes(self):
        frames.check_no_leap_second(datetime(2027, 1, 10, 14, tzinfo=timezone.utc),
                                    datetime(2027, 1, 10, 17, tzinfo=timezone.utc))


class RuntimeHasNoAstropy(unittest.TestCase):
    def test_backend_never_imports_astropy(self):
        pattern = re.compile(r"^\s*(import|from)\s+astropy", re.MULTILINE)
        for path in (ROOT / "backend").rglob("*.py"):
            self.assertIsNone(pattern.search(path.read_text(encoding="utf-8", errors="replace")), str(path))

    def test_astropy_only_in_dev_requirements(self):
        self.assertNotIn("astropy", (ROOT / "requirements.txt").read_text(encoding="utf-8").lower())
        self.assertIn("astropy", (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").lower())


if __name__ == "__main__":
    unittest.main()
