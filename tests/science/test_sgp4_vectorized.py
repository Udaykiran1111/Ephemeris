"""SGP4 wrapper consistency (promoted from tmp/test_sgp4_vectorized.py).

Deterministic: fixed TLEs and a fixed UTC instant; no DB, network or wall clock.
Checks that the repo's scalar and vectorized wrappers return exactly what the
installed sgp4 library returns. This is wrapper consistency, NOT an independent
accuracy oracle (see docs/internal/audit_2026-11/PHASE2B_SCIENTIFIC_VALIDATION.md section 4).
"""
import unittest
from datetime import datetime, timezone

from sgp4.api import Satrec, jday

from backend.propagation import propagate_position, propagate_positions_vectorized

# ISS example TLE published with the python-sgp4 package (2019-12-09 epoch),
# plus the TLE previously used by the tmp/ benchmark script.
TLES = [
    ("1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991",
     "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"),
    ("1 25544U 98067A   24001.50000000  .00016717  00000-0  30000-3 0  9993",
     "2 25544  51.6400 208.9163 0004000 290.0000 170.0000 15.49500000430005"),
]
AT = [datetime(2019, 12, 9, 20, 42, 0, tzinfo=timezone.utc),
      datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)]


def _direct(line1, line2, at):
    jd, fr = jday(at.year, at.month, at.day, at.hour, at.minute, at.second)
    err, r, v = Satrec.twoline2rv(line1, line2).sgp4(jd, fr)
    return err, r, v


class Sgp4WrapperConsistency(unittest.TestCase):
    def test_scalar_wrapper_matches_library(self):
        for (l1, l2), at in zip(TLES, AT):
            err, r, v = _direct(l1, l2, at)
            self.assertEqual(err, 0)
            out = propagate_position(l1, l2, at)
            self.assertEqual(tuple(out["position_km"]), tuple(r))
            self.assertEqual(tuple(out["velocity_km_s"]), tuple(v))

    def test_vectorized_wrapper_matches_library(self):
        for (l1, l2), at in zip(TLES, AT):
            _, r, v = _direct(l1, l2, at)
            recs = [{"entity_id": i, "norad_id": 25544, "name": "ISS", "line1": l1, "line2": l2}
                    for i in range(50)]
            out = propagate_positions_vectorized(recs, at)
            self.assertEqual(len(out), 50)
            for o in out:
                for got, want in zip((o["eci_x_km"], o["eci_y_km"], o["eci_z_km"]), r):
                    self.assertAlmostEqual(got, want, places=9)
                for got, want in zip((o["eci_vx_kms"], o["eci_vy_kms"], o["eci_vz_kms"]), v):
                    self.assertAlmostEqual(got, want, places=12)

    def test_states_are_physically_plausible_leo(self):
        for (l1, l2), at in zip(TLES, AT):
            _, r, v = _direct(l1, l2, at)
            radius = sum(c * c for c in r) ** 0.5
            speed = sum(c * c for c in v) ** 0.5
            self.assertTrue(6600 < radius < 6900, radius)
            self.assertTrue(7.4 < speed < 7.9, speed)


if __name__ == "__main__":
    unittest.main()
