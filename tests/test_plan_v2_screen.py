"""Single-liftoff V2 screen (Plan V2, Step B3): Hermite 1-s resampling with self-check, ITRF->TEME at
liftoff, and the unchanged V1 screen. Offline: no DB, no network. Inputs are the SYNTHETIC ascent
(tests/fixtures/synthetic_ascent.py, not a real vehicle) and synthetic catalogue objects."""
import asyncio
import copy
import json
import math
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import jwt
import numpy as np
from fastapi.testclient import TestClient
from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan import frames
from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import no_elements_sentence, screen_provided_trajectory
from backend.plan import screen_v2 as s2
from backend.plan.trajectory_v2 import V2Result, validate_v2_document
from tests.fixtures.synthetic_ascent import make_profile, synthetic_ascent
from tools.plan_v2 import validate_frames as vf

MU = 398600.4418
L = datetime(2027, 1, 10, 14, 30, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": [], "last_success_at": "2027-01-09T06:00:00Z"}
DOC_15S = synthetic_ascent(duration_s=900.0, step_s=15.0)


def v2(doc=None):
    res = validate_v2_document(copy.deepcopy(doc or DOC_15S), V2Result())
    assert res.ok, res.errors
    return res.trajectory


def run(coro):
    return asyncio.run(coro)


# ─── Synthetic catalogue objects built from the converted trajectory ─────────────────

def rv2coe(r, v):
    r, v = np.asarray(r, float), np.asarray(v, float)
    rm, vm = np.linalg.norm(r), np.linalg.norm(v)
    h = np.cross(r, v)
    n = np.cross([0.0, 0.0, 1.0], h)
    e_vec = ((vm * vm - MU / rm) * r - np.dot(r, v) * v) / MU
    e = np.linalg.norm(e_vec)
    a = 1.0 / (2.0 / rm - vm * vm / MU)
    inc = math.acos(h[2] / np.linalg.norm(h))
    raan = math.atan2(n[1], n[0]) % (2 * math.pi)
    argp = math.atan2(np.dot(np.cross(n, e_vec), h) / np.linalg.norm(h), np.dot(n, e_vec)) % (2 * math.pi)
    nu = math.atan2(np.dot(np.cross(e_vec, r), h) / np.linalg.norm(h), np.dot(e_vec, r)) % (2 * math.pi)
    E = 2 * math.atan2(math.sqrt(1 - e) * math.sin(nu / 2), math.sqrt(1 + e) * math.cos(nu / 2))
    M = (E - e * math.sin(E)) % (2 * math.pi)
    return a, e, inc, raan, argp, M


def sat_record(norad, r, v, epoch, raan_shift_deg=0.0):
    """A catalogue record whose SGP4 element set (epoch `epoch`) starts from TEME state (r, v)."""
    a, e, inc, raan, argp, M = rv2coe(r, v)
    jd, fr = jday(epoch.year, epoch.month, epoch.day, epoch.hour, epoch.minute, epoch.second)
    sat = Satrec()
    n_rad_min = math.sqrt(MU / a ** 3) * 60.0
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, max(e, 1e-6), argp, inc, M, n_rad_min,
                 (raan + math.radians(raan_shift_deg)) % (2 * math.pi))
    l1, l2 = export_tle(sat)
    return {"entity_id": norad, "norad_id": norad, "name": f"SYNTH-{norad}", "object_type": "debris",
            "decay_date": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None,
            "element_source": "celestrak"}


def converted_state(t_sec):
    v1, _, _ = s2.to_v1_at_liftoff(v2(), L)
    p = next(p for p in v1.points if p.t_sec == t_sec)
    return p.pos_eci_km, p.vel_eci_kms


def near_object():
    r, v = converted_state(800.0)
    return sat_record(91001, r, v, L + timedelta(seconds=800))


def far_object():
    r, v = converted_state(800.0)
    return sat_record(91002, r, v, L + timedelta(seconds=800), raan_shift_deg=90.0)


def stale_object():
    r, v = converted_state(800.0)
    return sat_record(91003, r, v, L - timedelta(days=20), raan_shift_deg=120.0)


# ─── Interpolation ─────────────────────────────────────────────────────────────

class Hermite(unittest.TestCase):
    def test_reproduces_a_cubic_exactly(self):
        f = lambda t: np.array([2 * t ** 3 - t ** 2 + 5, -t ** 3 + 4 * t, 0.5 * t ** 2])
        df = lambda t: np.array([6 * t ** 2 - 2 * t, -3 * t ** 2 + 4, t])
        knots = np.array([0.0, 7.0, 15.0, 21.5])
        q = np.linspace(0, 21.5, 87)
        pos, vel = s2.hermite(knots, np.array([f(t) for t in knots]), np.array([df(t) for t in knots]), q)
        self.assertLess(np.abs(pos - np.array([f(t) for t in q])).max(), 1e-9)
        self.assertLess(np.abs(vel - np.array([df(t) for t in q])).max(), 1e-9)

    def test_refuses_extrapolation(self):
        with self.assertRaises(ValueError):
            s2.hermite(np.array([0.0, 1.0]), np.zeros((2, 3)), np.zeros((2, 3)), np.array([1.5]))

    def test_grid_is_1_s_and_keeps_supplied_states_exactly(self):
        doc = synthetic_ascent(duration_s=60.0, step_s=7.5)
        grid, r, v, info = s2.resample(v2(doc))
        for t in (0.0, 7.5, 22.5, 60.0):
            i = int(np.where(grid == t)[0][0])
            p = next(p for p in doc["points"] if p["t_sec"] == t)
            self.assertEqual(list(r[i]), p["pos_ecef_km"])
            self.assertEqual(list(v[i]), p["vel_ecef_kms"])
        self.assertLessEqual(np.diff(grid).max(), 1.0)
        self.assertEqual(info["screened_points"], len(grid))
        self.assertEqual(info["supplied_max_gap_s"], 7.5)

    def test_true_error_on_the_synthetic_ascent_is_small(self):
        prof, _ = make_profile()
        grid, r, _, _ = s2.resample(v2())
        truth = np.array([prof(float(t))[0] for t in grid])
        self.assertLess(np.linalg.norm(r - truth, axis=1).max() * 1000.0, 1.0)     # metres


class SelfCheck(unittest.TestCase):
    def _states(self, fn, step, dur=900.0):
        t = np.arange(0.0, dur + 1e-9, step)
        s = [fn(float(x)) for x in t]
        return t, np.array([a for a, _ in s]), np.array([b for _, b in s])

    def test_smooth_inputs_pass(self):
        prof, _ = make_profile()
        c = s2.self_check(*self._states(prof, 15.0))
        self.assertTrue(c["passed"])
        self.assertLess(c["max_position_error_m"], 10.0)                     # measured 8.08 m

        def kepler(t):
            r = 6928.137
            n = math.sqrt(MU / r ** 3)
            return [r * math.cos(n * t), r * math.sin(n * t), 0.0], [-r * n * math.sin(n * t), r * n * math.cos(n * t), 0.0]
        self.assertLess(s2.self_check(*self._states(kepler, 15.0))["max_position_error_m"], 0.1)

    def _kink(self, da_ms2, tk=307.3):
        prof, _ = make_profile()

        def f(t):
            p, v = prof(t)
            p, v = list(p), list(v)
            if t > tk:
                dt = t - tk
                p[0] -= 0.5 * da_ms2 / 1000.0 * dt * dt
                v[0] -= da_ms2 / 1000.0 * dt
            return p, v
        return f

    def test_acceleration_jump_between_15_s_samples_is_refused(self):
        t, r, v = self._states(self._kink(30.0), 15.0)
        c = s2.self_check(t, r, v)
        self.assertFalse(c["passed"])
        self.assertGreater(c["max_position_error_m"], 100.0)                 # measured 418 m
        self.assertAlmostEqual(c["worst_t_sec"], 315.0, delta=15.0)

    def test_same_jump_with_5_s_samples_passes(self):
        self.assertTrue(s2.self_check(*self._states(self._kink(30.0), 5.0))["passed"])     # measured 46.6 m

    def test_refusal_message_names_the_time(self):
        doc = synthetic_ascent(duration_s=405.0, step_s=15.0)      # short: the jump lasts only ~100 s
        f = self._kink(30.0)
        for p in doc["points"]:
            pos, vel = f(p["t_sec"])
            p["pos_ecef_km"], p["vel_ecef_kms"] = pos, vel
        with self.assertRaises(s2.V2ScreenRefused) as ctx:
            s2.resample(v2(doc))
        self.assertIn("self-check failed", str(ctx.exception))
        self.assertIn("T+", str(ctx.exception))

    def test_two_states_cannot_be_checked(self):
        doc = synthetic_ascent(duration_s=10.0, step_s=10.0)
        with self.assertRaises(s2.V2ScreenRefused):
            s2.resample(v2(doc))


# ─── Liftoff checks and conversion ──────────────────────────────────────────────────

class Liftoff(unittest.TestCase):
    def test_outside_window_refused(self):
        with self.assertRaises(s2.V2ScreenRefused) as ctx:
            s2.check_liftoff(v2(), datetime(2027, 1, 10, 16, 0, 1, tzinfo=timezone.utc))
        self.assertIn("outside the supplier's declared window", str(ctx.exception))

    def test_window_edges_accepted(self):
        s2.check_liftoff(v2(), datetime(2027, 1, 10, 14, 0, tzinfo=timezone.utc))
        s2.check_liftoff(v2(), datetime(2027, 1, 10, 16, 0, tzinfo=timezone.utc))

    def test_naive_or_non_utc_refused(self):
        with self.assertRaises(s2.V2ScreenRefused):
            s2.check_liftoff(v2(), datetime(2027, 1, 10, 14, 30))
        with self.assertRaises(s2.V2ScreenRefused):
            s2.check_liftoff(v2(), datetime(2027, 1, 10, 20, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))))

    def test_leap_table_expiry_refused(self):
        doc = synthetic_ascent(duration_s=900.0, step_s=15.0,
                               window_start=datetime(2027, 6, 27, 23, 0, tzinfo=timezone.utc), window_hours=1.0)
        with self.assertRaises(s2.V2ScreenRefused) as ctx:
            s2.check_liftoff(v2(doc), datetime(2027, 6, 27, 23, 50, tzinfo=timezone.utc))
        self.assertIn("leap-second table", str(ctx.exception))

    def test_lead_limit(self):
        old = {**OK, "last_success_at": "2027-01-02T00:00:00Z"}
        with self.assertRaises(s2.V2ScreenRefused) as ctx:
            s2.check_liftoff(v2(), L, old)
        self.assertIn("7 days", str(ctx.exception))
        with self.assertRaises(s2.V2ScreenRefused):
            s2.check_liftoff(v2(), L, {**OK, "last_success_at": None})
        s2.check_liftoff(v2(), L, OK)

    def test_v1_conversion(self):
        v1, info, conv = s2.to_v1_at_liftoff(v2(), L)
        self.assertEqual(v1.reference_frame, "TEME")
        self.assertEqual(v1.reference_epoch_utc, L)
        self.assertEqual(len(v1.points), 901)
        self.assertEqual(info["screened_points"], 901)
        site = DOC_15S["points"][0]["pos_ecef_km"]
        r0, v0 = frames.teme_from_itrf(L, 0.0, site, [0.0, 0.0, 0.0])
        self.assertLess(np.linalg.norm(np.array(v1.points[0].pos_eci_km) - r0[0]), 1e-12)
        self.assertAlmostEqual(np.linalg.norm(v1.points[0].vel_eci_kms), 0.4088, delta=0.001)   # pad moves with Earth
        self.assertEqual(conv["eop"], "none")
        self.assertIn("without Earth-orientation data", conv["statement"])

    def test_different_liftoff_rotates_the_trajectory(self):
        a, _, _ = s2.to_v1_at_liftoff(v2(), L)
        b, _, _ = s2.to_v1_at_liftoff(v2(), L + timedelta(minutes=10))
        # same Earth-fixed path, Earth rotated by about 2.5 deg: the pad moves about 245 km in TEME
        d = np.linalg.norm(np.array(a.points[0].pos_eci_km) - np.array(b.points[0].pos_eci_km))
        self.assertAlmostEqual(d, 0.40881 * 600.0, delta=2.0)


# ─── Screens ───────────────────────────────────────────────────────────────────

COMPARED = ("outcome", "encounters_total", "encounters", "low_confidence_total", "low_confidence_encounters",
            "unresolved_total", "unresolved", "unresolved_banner", "not_screened_note", "objects_screened",
            "freshness", "screening_radius_km_min", "max_trajectory_altitude_km", "launch_time_utc")


class Screens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.near, cls.far, cls.stale = near_object(), far_object(), stale_object()

    def screen(self, catalog, no_elements=15816):
        return run(s2.screen_v2_at_liftoff(v2(), L, catalog, OK, feeds={"groups": ["active"], "since": None},
                                           no_elements=no_elements))

    def test_close_approach(self):
        res = self.screen([self.near, self.far])
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        self.assertEqual(res["encounters"][0]["norad_id"], 91001)
        self.assertLess(res["encounters"][0]["miss_distance_km"], 75.0)

    def test_clear_wording(self):
        res = self.screen([self.far])
        self.assertEqual(res["outcome"], "CLEAR")
        self.assertIn("Hermite-interpolated from supplied states at most 15 s apart", res["statement"])
        for word in ("safe", "cleared", "go"):
            self.assertNotIn(f" {word} ", f" {res['statement'].lower()} ")

    def test_unresolved_blocks_clear_unchanged(self):
        res = self.screen([self.far, self.stale])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertEqual(res["unresolved_total"], 1)
        self.assertTrue(res["unresolved_banner"].startswith("Cannot be CLEAR: 1 object(s)"))

    def test_not_screened_sentence_unchanged(self):
        res = self.screen([self.far])
        self.assertEqual(res["not_screened_note"], no_elements_sentence(15816))

    def test_v2_fields(self):
        res = self.screen([self.far])
        self.assertEqual(res["format"], "v2")
        self.assertFalse(res["launch_time_locked"])
        self.assertNotIn("launch_time_lock_reason", res)
        self.assertEqual(res["liftoff_utc"], "2027-01-10T14:30:00Z")
        self.assertEqual(res["label"], s2.PLANNING_LABEL)
        self.assertIn("18th Space Defense Squadron (18 SDS)", res["warning"])
        self.assertTrue(res["synthetic"])
        self.assertEqual(res["synthetic_banner"], s2.SYNTHETIC_BANNER)
        self.assertIn("fixed-azimuth", res["fixed_azimuth_assumption"])
        self.assertTrue(res["sampling"]["self_check"]["passed"])
        self.assertEqual(res["sampling"]["screen_step_s"], 1.0)
        self.assertGreater(res["frame_conversion"]["position_bound_m"], 400.0)
        self.assertIn("m (computed for", res["frame_conversion"]["statement"])

    def test_equivalent_to_a_v1_upload_of_the_same_states(self):
        """The V2 path changes nothing in the verdict: same result as a V1 file with the converted states."""
        v1, _, _ = s2.to_v1_at_liftoff(v2(), L)
        uploaded = ProvidedTrajectory.model_validate(json.loads(json.dumps(v1.model_dump(mode="json"))))
        for catalog in ([self.near, self.far], [self.far], [self.far, self.stale], [self.near, self.stale]):
            with self.subTest(catalog=[c["norad_id"] for c in catalog]):
                a = self.screen(catalog)
                b = run(screen_provided_trajectory(uploaded, catalog, OK, name="provided-trajectory-v2",
                                                   feeds={"groups": ["active"], "since": None}, no_elements=15816))
                for key in COMPARED:
                    self.assertEqual(a[key], b[key], key)
                if a["outcome"] != "CLEAR":
                    self.assertEqual(a["statement"], b["statement"])

    @unittest.skipUnless(vf.astropy_or_none() is not None, "astropy not installed (dev-only reference)")
    def test_equivalent_to_an_independently_converted_v1_file(self):
        """V1 file converted by astropy (its own IERS EOP) instead of our frames module: same verdict and
        objects; miss distances agree within the stated no-EOP bound."""
        traj = v2()
        grid, r, v, _ = s2.resample(traj)
        times = [L + timedelta(seconds=float(t)) for t in grid]
        with vf.no_network():
            r_t, v_t = vf._astropy_itrs_to_teme(times, r, v)
        indep = ProvidedTrajectory.model_validate({
            "reference_frame": "TEME", "reference_epoch_utc": L, "time_convention": "seconds_since_reference_epoch",
            "position_units": "km", "velocity_units": "km/s",
            "points": [{"t_sec": float(t), "pos_eci_km": list(map(float, a)), "vel_eci_kms": list(map(float, b))}
                       for t, a, b in zip(grid, r_t, v_t)]})
        for catalog in ([self.near, self.far], [self.far], [self.far, self.stale]):
            with self.subTest(catalog=[c["norad_id"] for c in catalog]):
                a = self.screen(catalog)
                b = run(screen_provided_trajectory(indep, catalog, OK, name="x", no_elements=15816))
                self.assertEqual(a["outcome"], b["outcome"])
                self.assertEqual([e["norad_id"] for e in a["encounters"]], [e["norad_id"] for e in b["encounters"]])
                bound_km = a["frame_conversion"]["position_bound_m"] / 1000.0
                for ea, eb in zip(a["encounters"], b["encounters"]):
                    self.assertLessEqual(abs(ea["miss_distance_km"] - eb["miss_distance_km"]), bound_km)
                self.assertEqual(a["unresolved_total"], b["unresolved_total"])


class Endpoint(unittest.TestCase):
    SECRET = "test-secret-" + "x" * 40

    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": cls.SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)   # lifespan (DB pool) not started

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def headers(self):
        now = int(time.time())
        tok = jwt.encode({"sub": "tester", "role": "analyst", "iat": now, "exp": now + 600}, self.SECRET,
                         algorithm="HS256")
        return {"Authorization": "Bearer " + tok}

    def post(self, body, auth=True):
        return self.client.post("/plan/v2/screen", json=body, headers=self.headers() if auth else {})

    def test_requires_token(self):
        self.assertEqual(self.post({"liftoff_utc": "2027-01-10T14:30:00Z", "trajectory": DOC_15S}, auth=False).status_code, 401)

    def test_invalid_trajectory_422(self):
        bad = copy.deepcopy(DOC_15S)
        bad["reference_frame"] = "TEME"
        r = self.post({"liftoff_utc": "2027-01-10T14:30:00Z", "trajectory": bad})
        self.assertEqual(r.status_code, 422)
        self.assertIn("reference_frame", json.dumps(r.json()))

    def test_liftoff_outside_window_refused_before_any_db_read(self):
        r = self.post({"liftoff_utc": "2027-01-10T18:00:00Z", "trajectory": DOC_15S})
        self.assertEqual(r.status_code, 422)                    # the DB pool is not started: no read happened
        self.assertIn("outside the supplier's declared window", json.dumps(r.json()))

    def test_naive_liftoff_refused(self):
        r = self.post({"liftoff_utc": "2027-01-10T14:30:00", "trajectory": DOC_15S})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
