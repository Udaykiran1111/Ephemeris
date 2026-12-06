"""tools/accuracy/iss_vs_nasa.py on synthetic data (offline): OEM parsing, the TEME <-> GCRS conversion, the
'set current at t' rule, RIC resolution and the binned summary."""
import math
import unittest
from datetime import datetime, timedelta, timezone

from tools.accuracy import iss_vs_nasa as acc

# Two real-format ISS TLEs about a day apart (synthetic test inputs; checksums valid for sgp4).
L1A = "1 25544U 98067A   26339.50000000  .00016717  00000-0  10270-3 0  9996"
L2A = "2 25544  51.6400 208.9163 0006317  69.9862  25.2906 15.49560532 12345"
L1B = "1 25544U 98067A   26340.50000000  .00016717  00000-0  10270-3 0  9997"
L2B = "2 25544  51.6400 203.9600 0006317  70.5000 290.0000 15.49580000 12360"
T0 = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


def truth_from(line1, line2, times):
    """Synthetic 'NASA' states: SGP4 of one set, converted TEME -> GCRS (= EME2000 within 0.8 m)."""
    sat = acc.satrec(acc.ElementSet(acc.tle_epoch(line1), line1, line2))
    out = []
    for t in times:
        r, v = acc.sgp4_teme(sat, t)
        r2, _ = acc.sgp4_teme(sat, t + timedelta(seconds=1))
        rg, rg2 = acc.teme_to_gcrs(r, t), acc.teme_to_gcrs(r2, t + timedelta(seconds=1))
        out.append(acc.State(t, rg, tuple(b - a for a, b in zip(rg, rg2))))
    return out


class Frames(unittest.TestCase):
    def test_conversion_is_applied_and_round_trips(self):
        sat = acc.satrec(acc.ElementSet(acc.tle_epoch(L1A), L1A, L2A))
        r, _ = acc.sgp4_teme(sat, T0)
        g = acc.teme_to_gcrs(r, T0)
        back = acc.gcrs_to_teme(g, T0)
        self.assertLess(math.dist(back, r), 1e-6)                 # < 1 mm round trip
        self.assertGreater(math.dist(g, r), 5)                    # the conversion is not the identity
        self.assertAlmostEqual(math.dist(g, (0, 0, 0)), math.dist(r, (0, 0, 0)), places=6)   # a rotation

    def test_rotation_matches_precession_since_j2000(self):
        """Independent check of the size of TEME -> GCRS at 2026-12-05.5 (26.93 years after J2000):
        the equinox moves by the general precession in longitude, 50.29"/yr -> 0.376 deg; the pole by the
        precession in declination, 20.04"/yr -> 0.150 deg. Nutation in obliquity adds at most 0.003 deg."""
        years = (T0 - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).days / 365.25

        def angle(v):
            g = acc.teme_to_gcrs(v, T0)
            return math.degrees(math.acos(sum(a * b for a, b in zip(v, g)) / 7000 ** 2))
        self.assertAlmostEqual(angle((7000, 0, 0)), 50.29 * years / 3600, delta=0.006)
        self.assertAlmostEqual(angle((0, 0, 7000)), 20.04 * years / 3600, delta=0.004)

    def test_eme2000_vs_gcrs_bias_is_below_a_metre(self):
        # Frame bias (IERS 2003): 17.1 / -6.8 / -14.6 mas; the largest displacement at ISS radius:
        mas = math.radians(1 / 3_600_000)
        self.assertLess(math.hypot(17.1, 6.8, 14.6) * mas * 6_800 * 1000, 0.8)


class Comparison(unittest.TestCase):
    def test_oem_round_trip_and_refusals(self):
        st = truth_from(L1A, L2A, [T0 + timedelta(minutes=m) for m in (0, 4)])
        meta, parsed = acc.parse_oem("COMMENT synthetic\n" + acc.write_oem(st))
        self.assertEqual(meta["REF_FRAME"], "EME2000")
        self.assertEqual(len(parsed), 2)
        self.assertLess(math.dist(parsed[1].r, st[1].r), 1e-5)
        for bad in ("REF_FRAME = EME2000", "TIME_SYSTEM = UTC"):
            with self.assertRaises(ValueError):
                acc.parse_oem(acc.write_oem(st).replace(bad, bad.split("=")[0] + "= ICRF"))

    def test_same_set_gives_zero_error_and_correct_age(self):
        times = [T0 + timedelta(minutes=10 * k) for k in range(0, 13)]       # 0..2 h after set A's epoch
        rows = acc.compare(truth_from(L1A, L2A, times), [acc.ElementSet(acc.tle_epoch(L1A), L1A, L2A)])
        self.assertEqual(len(rows), 13)
        self.assertLess(max(r["err_km"] for r in rows), 1e-3)                # < 1 m
        self.assertAlmostEqual(rows[-1]["age_h"], 2.0, places=6)

    def test_current_set_rule_and_ric(self):
        a = acc.ElementSet(acc.tle_epoch(L1A), L1A, L2A)
        b = acc.ElementSet(acc.tle_epoch(L1B), L1B, L2B)
        times = [T0 - timedelta(hours=1), T0 + timedelta(hours=6), T0 + timedelta(hours=25)]
        truth = truth_from(L1B, L2B, times)
        rows = acc.compare(truth, [b, a], step_min=0)
        self.assertEqual([r["set_epoch"][:13] for r in rows], [T0.isoformat()[:13], "2026-12-06T12"])   # none before A
        self.assertGreater(rows[0]["err_km"], 1)                              # set A vs truth from B
        self.assertLess(rows[1]["err_km"], 1e-3)                              # B is current at +25 h
        r = rows[0]
        self.assertAlmostEqual(math.sqrt(r["radial_km"] ** 2 + r["along_km"] ** 2 + r["cross_km"] ** 2), r["err_km"], 6)

    def test_ric_axes(self):
        self.assertEqual(acc.ric((1, 0, 0), (7000, 0, 0), (0, 7.5, 0)), (1, 0, 0))
        self.assertEqual(acc.ric((0, 2, 0), (7000, 0, 0), (0, 7.5, 0)), (0, 2, 0))
        self.assertEqual(acc.ric((0, 0, 3), (7000, 0, 0), (0, 7.5, 0)), (0, 0, 3))

    def test_summary_bins_and_radius_formula(self):
        rows = [{"age_h": h, "err_km": e, "radial_km": e, "along_km": 0.0, "cross_km": 0.0}
                for h, e in ((1, 1.0), (2, 3.0), (30, 40.0))]
        s = {x["age_h"]: x for x in acc.summarise(rows)}
        self.assertEqual(s["0-6"]["n"], 2)
        self.assertEqual(s["0-6"]["radius_v3_from_this_q99_km"], 75.0)
        self.assertAlmostEqual(s["24-48"]["radius_v3_from_this_q99_km"], 88.0)


if __name__ == "__main__":
    unittest.main()
