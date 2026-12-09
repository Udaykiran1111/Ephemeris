"""Real OEM support (S5 phase 3): EME2000 -> TEME, screening window and interpolation rule, self-exclusion,
past-dated files, clear rejections, and the real NASA files / derived variants when present (git-ignored:
testpack/real_local/; those tests skip cleanly when the files are absent). Offline."""
import asyncio
import math
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sgp4.api import jday

from backend.plan import eme2000, oem
from backend.plan.provided_screen import screen_provided_trajectory, self_exclusion
from tests.test_provided_screen import EPOCH, OK, synthetic_sat

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "testpack/real_local"
ISS_FILE = REAL / "ISS.OEM_J2K_EPH.txt"
MU = 398600.4418


def kepler_states(n, step, r=6780.0, e=0.0, t0=datetime(2026, 12, 8, tzinfo=timezone.utc)):
    """Two-body states (perifocal -> inclined 51.6 deg), exact, for interpolation tests."""
    a = r / (1 - e) if e else r
    nmot = math.sqrt(MU / a ** 3)
    inc = math.radians(51.6)
    out = []
    for k in range(n):
        t = k * step
        M = nmot * t
        E = M
        for _ in range(30):
            E = E - (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
        x, y = a * (math.cos(E) - e), a * math.sqrt(1 - e * e) * math.sin(E)
        rr = a * (1 - e * math.cos(E))
        vx, vy = -math.sqrt(MU * a) / rr * math.sin(E), math.sqrt(MU * a) / rr * math.sqrt(1 - e * e) * math.cos(E)
        pos = [x, y * math.cos(inc), y * math.sin(inc)]
        vel = [vx, vy * math.cos(inc), vy * math.sin(inc)]
        out.append((t0 + timedelta(seconds=t), pos + vel))
    return out


def oem_bytes(states, frame="EME2000", object_id="2026-999A", extra_meta=(), comments=()):
    t0, t1 = states[0][0], states[-1][0]
    f = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]   # noqa: E731
    lines = ["CCSDS_OEM_VERS = 2.0", "CREATION_DATE = 2026-12-08T00:00:00", "ORIGINATOR = TEST", "", "META_START",
             "OBJECT_NAME = TESTSAT", f"OBJECT_ID = {object_id}", "CENTER_NAME = EARTH", f"REF_FRAME = {frame}",
             "TIME_SYSTEM = UTC", f"START_TIME = {f(t0)}", f"STOP_TIME = {f(t1)}", *extra_meta, "META_STOP", "",
             *comments]
    lines += [f(t) + " " + " ".join(f"{v:.9f}" for v in x) for t, x in states]
    return ("\n".join(lines) + "\n").encode()


class Eme2000(unittest.TestCase):
    def test_rotation_is_orthonormal_and_slow(self):
        t = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
        R = eme2000.teme_from_eme2000_matrix(t)
        self.assertLess(np.abs(R @ R.T - np.eye(3)).max(), 1e-12)
        self.assertAlmostEqual(np.linalg.det(R), 1.0, places=12)
        drift = (eme2000.teme_from_eme2000_matrix(t + timedelta(hours=2.8)) - R) @ np.array([6800.0, 0, 0])
        self.assertLess(np.linalg.norm(drift) * 1000, 1.0)                     # < 1 m over half a max window

    def test_matches_the_astropy_iss_tool(self):
        try:
            from tools.accuracy.iss_vs_nasa import gcrs_to_teme
        except ImportError:
            self.skipTest("astropy (dev dependency) not installed")
        import warnings
        for when in (datetime(2026, 12, 7, 15, 57, tzinfo=timezone.utc), datetime(2026, 4, 2, 3, tzinfo=timezone.utc)):
            R = eme2000.teme_from_eme2000_matrix(when)
            for r, tol_m in (((5938.17, 695.42, -3241.19), 5.0), ((0.0, 0.0, 6800.0), 5.0), ((42164.0, 0.0, 0.0), 20.0)):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    ref = np.array(gcrs_to_teme(r, when))
                self.assertLess(np.linalg.norm(R @ np.array(r) - ref) * 1000, tol_m, (when, r))

    def test_known_case_vallado_teme_example(self):
        """Vallado et al. 2006 (Revisiting Spacetrack Report #3), TEME -> J2000 example at
        2004-04-06 07:51:28.386 UTC. Published with EOP pole corrections and 106 nutation terms; we use neither,
        so agreement within 5 m (measured: 1.0 m) checks that the signs and order of the rotations are right."""
        when = datetime(2004, 4, 6, 7, 51, 28, 386009, tzinfo=timezone.utc)
        r_teme = np.array([5094.18016210, 6127.64465950, 6380.34453270])
        r_j2000 = np.array([5102.50895790, 6123.01140070, 6378.13692820])
        got = eme2000.teme_from_eme2000_matrix(when) @ r_j2000
        self.assertLess(np.linalg.norm(got - r_teme) * 1000, 5.0)


class WindowAndInterpolation(unittest.TestCase):
    def test_hermite_error_within_stated_bound(self):
        for e, step in ((0.0, 240.0), (0.0, 297.0), (0.05, 240.0)):
            coarse = kepler_states(31, step, e=e)
            fine = {t: x for t, x in kepler_states(int(30 * step / 10) + 1, 10.0, e=e)}
            res = oem.parse_oem(oem_bytes(coarse, frame="TEME"), coarse[0][0], coarse[0][0] + timedelta(hours=1.5))
            self.assertTrue(res.ok, res.errors)
            sl = res.summary["slice"]
            worst = max(np.linalg.norm(np.array(p.pos_eci_km) - np.array(fine[coarse[0][0] + timedelta(seconds=p.t_sec)][:3]))
                        for p in res.trajectory.points)
            self.assertLessEqual(worst, sl["interpolation_error_bound_km"], (e, step))
            self.assertLess(sl["interpolation_error_bound_km"], oem.MAX_INTERP_ERROR_KM)

    def test_default_two_hours_explicit_window_and_cap(self):
        st = kepler_states(200, 240.0)                                         # 13.3 h of 4-min states
        res = oem.parse_oem(oem_bytes(st))
        sl = res.summary["slice"]
        self.assertEqual((sl["duration_s"], sl["default"], sl["states"]), (7200.0, True, 721))
        self.assertIn("default: the first 2 hours", res.notes[0])
        self.assertIn("EME2000 converted to TEME", " ".join(res.notes))
        res = oem.parse_oem(oem_bytes(st), "2026-12-08T03:00:00Z", "2026-12-08T03:30:00Z")
        self.assertEqual((res.summary["slice"]["start_utc"], res.trajectory.reference_epoch_utc.hour),
                         ("2026-12-08T03:00:00.000Z", 3))
        self.assertIn("chosen window", res.notes[0])
        too_long = oem.parse_oem(oem_bytes(st), "2026-12-08T00:00:00Z", "2026-12-08T06:00:00Z")
        self.assertIn("one screen covers at most 5 h 33 min 10 s", " ".join(too_long.errors))
        at_cap = oem.parse_oem(oem_bytes(st), "2026-12-08T00:00:00Z", "2026-12-08T05:33:10Z")
        self.assertTrue(at_cap.ok, at_cap.errors)
        self.assertEqual(len(at_cap.trajectory.points), 2000)
        outside = oem.parse_oem(oem_bytes(st), "2026-12-07T23:00:00Z", "2026-12-08T00:30:00Z")
        self.assertIn("must lie inside the file's usable span", " ".join(outside.errors))
        bad = oem.parse_oem(oem_bytes(st), "yesterday", None)
        self.assertIn("is not a time", " ".join(bad.errors))

    def test_useable_times_respected(self):
        st = kepler_states(200, 240.0)
        raw = oem_bytes(st, extra_meta=("USEABLE_START_TIME = 2026-12-08T01:00:00.000",
                                        "USEABLE_STOP_TIME = 2026-12-08T02:00:00.000"))
        res = oem.parse_oem(raw)
        self.assertEqual((res.summary["slice"]["start_utc"], res.summary["slice"]["end_utc"]),
                         ("2026-12-08T01:00:00.000Z", "2026-12-08T02:00:00.000Z"))
        self.assertIn("outside USEABLE_START_TIME", " ".join(res.notes))

    def test_gap_too_wide_to_interpolate_is_refused(self):
        st = kepler_states(10, 1200.0)                                         # 20-min states in LEO
        self.assertIn("too far apart to interpolate", " ".join(oem.parse_oem(oem_bytes(st)).errors))

    def test_window_beyond_100000_km_is_refused(self):
        st = kepler_states(40, 240.0, r=150000.0)
        self.assertIn("a screen covers only states within 100,000 km", " ".join(oem.parse_oem(oem_bytes(st)).errors))


class Rejections(unittest.TestCase):
    def test_xml_html_metres(self):
        self.assertIn("KVN only", " ".join(oem.parse_oem(b'<?xml version="1.0"?>\n<oem id="CCSDS_OEM_VERS">').errors))
        self.assertIn("HTML web page", " ".join(oem.parse_oem(b"\r\n<html lang='en'><head>").errors))
        st = [(t, [v * 1000 for v in x]) for t, x in kepler_states(5, 10.0)]
        self.assertIn("look like metres", oem.parse_oem(oem_bytes(st)).errors[0])

    def test_lowercase_keywords_accepted_with_note(self):
        raw = oem_bytes(kepler_states(5, 10.0)).decode().replace("REF_FRAME", "ref_frame").replace("META_START", "meta_start")
        res = oem.parse_oem(raw.encode())
        self.assertTrue(res.ok, res.errors)
        self.assertIn("2 keyword(s) in lower case", " ".join(res.notes))

    def test_comment_norad_is_kept(self):
        res = oem.parse_oem(oem_bytes(kepler_states(5, 10.0), comments=("COMMENT NORAD_CAT_ID = 25544",)))
        self.assertEqual(res.metadata["COMMENT_NORAD_ID"], 25544)


class SelfExclusion(unittest.TestCase):
    CAT = [{"norad_id": 25544, "name": "ISS (ZARYA)", "omm": {"OBJECT_ID": "1998-067A"}},
           {"norad_id": 25575, "name": "ISS (UNITY)", "omm": {"OBJECT_ID": "1998-069A"}},
           {"norad_id": 49044, "name": "ISS (NAUKA)", "omm": {"OBJECT_ID": "2021-066A"}},
           {"norad_id": 43000, "name": "OTHER", "omm": {"OBJECT_ID": "2017-073A"}}]

    def test_designator_forms(self):
        for given in ("1998-067-A", "1998-067A", "1998067a", " 1998-067A "):
            self.assertEqual(oem.normalize_designator(given), "1998-067A")
        for given in ("24", "ISS", "", None, "98067A"):
            self.assertIsNone(oem.normalize_designator(given))

    def test_station_and_its_assembly_excluded_and_stated(self):
        keep, info = self_exclusion(self.CAT, "1998-067-A")
        self.assertEqual([r["norad_id"] for r in keep], [43000])
        self.assertTrue(info["statement"].startswith("Excluded: ISS (ZARYA) (NORAD 25544) is the screened object"))
        self.assertIn("same ISS assembly (registry)", info["statement"])

    def test_comment_norad_and_no_match(self):
        keep, info = self_exclusion(self.CAT, "24", 43000)
        self.assertEqual(sorted(r["norad_id"] for r in keep), [25544, 25575, 49044])
        self.assertIn("NORAD 43000 named in an OEM COMMENT", info["statement"])
        keep, info = self_exclusion(self.CAT, "24")
        self.assertEqual((len(keep), info), (4, None))


def _sat_rec(norad, mo=0.5, n_scale=1.0, name=None):
    """Like synthetic_sat, with a chosen mean anomaly (rad) and mean-motion scale."""
    from sgp4.api import WGS72, Satrec
    from sgp4.exporter import export_tle
    jd, fr = jday(EPOCH.year, EPOCH.month, EPOCH.day, EPOCH.hour, EPOCH.minute, EPOCH.second)
    sat = Satrec()
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0, 0.9006, mo,
                 15.22 * 2 * math.pi / 1440.0 * n_scale, 0.5)
    l1, l2 = export_tle(sat)
    return {"entity_id": norad, "norad_id": norad, "name": name or f"SYNTH-{norad}", "object_type": "payload",
            "decay_date": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None}


class CoMovingExclusion(unittest.TestCase):
    """B1: docked vehicles (within 1 km and 1 m/s of the matched object for the whole slice) are excluded."""

    def slice_(self, seconds=3600, step=10):
        from tests.test_provided_screen import trajectory_near
        sat, _ = synthetic_sat()
        return trajectory_near(sat, offset_km=0.0, seconds=seconds, step=step)

    def test_docked_excluded_and_named_others_kept(self):
        station = _sat_rec(99100, name="STATION")
        docked = _sat_rec(99101, mo=0.5 + 0.4 / 6878.0, name="PROGRESS-TEST")     # ~0.4 km ahead, same orbit
        same = _sat_rec(99102, name="DRAGON-TEST")                                  # identical elements
        drifting = _sat_rec(99103, n_scale=1.0005, name="DEPLOYED-CUBESAT")         # starts together, separates
        far = _sat_rec(99104, mo=1.5, name="FAR")
        cat = [station, docked, same, drifting, far]
        keep, info = self_exclusion(cat, None, 99100, trajectory=self.slice_())
        self.assertEqual(sorted(r["norad_id"] for r in keep), [99103, 99104])
        self.assertIn("Excluded, co-moving with STATION: ", info["statement"])
        self.assertIn("PROGRESS-TEST (99101)", info["statement"])
        self.assertIn("DRAGON-TEST (99102)", info["statement"])
        self.assertNotIn("CUBESAT", info["statement"])
        self.assertEqual({o["reason"] for o in info["objects"] if o["norad_id"] in (99101, 99102)},
                         {"co-moving with STATION"})

    def test_without_trajectory_or_match_nothing_extra(self):
        cat = [_sat_rec(99100, name="STATION"), _sat_rec(99102, name="DRAGON-TEST")]
        keep, info = self_exclusion(cat, None, 99100)
        self.assertEqual([r["norad_id"] for r in keep], [99102])
        self.assertNotIn("co-moving", info["statement"])
        keep, info = self_exclusion(cat, None, 12345, trajectory=self.slice_())
        self.assertEqual((len(keep), info), (2, None))


class PastDated(unittest.TestCase):
    def test_past_dated_oem_fails_freshness_honestly(self):
        sat, rec = synthetic_sat()
        start = EPOCH - timedelta(days=30)
        states = []
        for k in range(13):
            when = start + timedelta(seconds=10 * k)
            jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
            _, r, v = sat.sgp4(jd, fr)
            states.append((when, [r[0] + 5.0, r[1], r[2], *v]))
        res = oem.parse_oem(oem_bytes(states, frame="TEME"))
        self.assertTrue(res.ok, res.errors)
        out = asyncio.run(screen_provided_trajectory(res.trajectory, [rec], OK))
        self.assertEqual(out["outcome"], "CANNOT_SCREEN")
        self.assertEqual(out["unresolved_by_category"], {"epoch_after_screen": 1})
        self.assertIn("epoch after the screen", out["unresolved_banner"])
        self.assertIn("Element-set epoch is after the screen time", out["unresolved"][0]["reason"])


@unittest.skipUnless(ISS_FILE.exists(), "real NASA files are not in testpack/real_local/ (git-ignored)")
class RealFiles(unittest.TestCase):
    def test_iss_file(self):
        res = oem.parse_oem(ISS_FILE.read_bytes())
        self.assertTrue(res.ok, res.errors)
        f, sl = res.summary["file"], res.summary["slice"]
        self.assertEqual((f["reference_frame"], f["time_system"], f["center_name"]), ("EME2000", "UTC", "EARTH"))
        self.assertEqual((sl["states"], sl["duration_s"]), (721, 7200.0))
        self.assertLess(sl["interpolation_error_bound_km"], 0.5)
        self.assertEqual(oem.normalize_designator(res.metadata["OBJECT_ID"]), "1998-067A")

    def test_artemis_files(self):
        for p in sorted(REAL.glob("*.asc")):
            res = oem.parse_oem(p.read_bytes())
            text = " ".join(res.errors)
            if "html" in p.read_bytes()[:300].decode("latin-1").lower():
                self.assertIn("HTML web page", text, p.name)
            elif res.ok:
                self.assertEqual(res.summary["file"]["reference_frame"], "EME2000", p.name)
            else:
                self.assertIn("a screen covers only states within 100,000 km", text, p.name)

    def test_derived_matrix_validator_level(self):
        derived = REAL / "derived"
        if not derived.exists():
            self.skipTest("run tools/qa/make_oem_variants.py first")
        from tools.qa.make_oem_variants import EXPECTED
        from tools.qa.run_oem_matrix import judge
        for name, expected in EXPECTED.items():
            raw = (derived / name).read_bytes()
            if len(raw) > oem.MAX_FILE_BYTES:
                row = {"ok": False, "errors": [f"the limit is {oem.MAX_FILE_BYTES:,} bytes"], "notes": []}
            else:
                r = oem.parse_oem(raw)
                s = r.summary or {}
                row = {"ok": r.ok, "errors": r.errors, "notes": r.notes, "slice": s.get("slice"),
                       "usable_start_utc": (s.get("file") or {}).get("usable_start_utc"), "outcome": "screened later"}
            self.assertTrue(judge(expected.split("; screen")[0], row), (name, row["errors"][:2]))


if __name__ == "__main__":
    unittest.main()
