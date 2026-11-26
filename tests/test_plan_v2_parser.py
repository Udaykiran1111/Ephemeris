"""Provided Trajectory V2 parser/validator (Plan V2, Step B1). Offline: no DB, no network.

Inputs come from the SYNTHETIC ascent generator (tests/fixtures/synthetic_ascent.py), which is
labelled as not a real vehicle."""
import copy
import json
import math
import os
import time
import unittest
from unittest import mock

import jwt
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.plan import screen_store
from backend.plan import trajectory_v2 as v2
from tests.fixtures.synthetic_ascent import PRODUCER, synthetic_ascent

OMEGA = 7.292115146706979e-5
BASE = synthetic_ascent(duration_s=120.0, step_s=1.0)


def doc(**changes):
    d = copy.deepcopy(BASE)
    for k, val in changes.items():
        if val is _DROP:
            d.pop(k, None)
        else:
            d[k] = val
    return d


_DROP = object()


def check(d) -> v2.V2Result:
    return v2.validate_v2(json.dumps(d).encode())


def errs(d) -> str:
    return " | ".join(check(d).errors)


class Valid(unittest.TestCase):
    def test_synthetic_file_is_valid_and_normalised(self):
        res = check(BASE)
        self.assertTrue(res.ok, res.errors)
        t = res.trajectory
        self.assertEqual(t.reference_frame, "ITRF")
        self.assertTrue(t.source.synthetic)
        self.assertEqual(t.source.producer, PRODUCER)
        self.assertEqual(len(t.points), 121)
        s = res.summary
        self.assertEqual(s["states"], 121)
        self.assertEqual(s["max_gap_s"], 1.0)
        self.assertEqual(s["start_offset_from_site_m"], 0.0)
        self.assertEqual(s["start_speed_m_s"], 0.0)
        self.assertEqual(s["window_hours"], 2.0)
        self.assertEqual(s["window_limit_hours"], 6.0)
        self.assertEqual(len(res.sha256), 64)

    def test_full_synthetic_ascent_with_15_s_steps_is_valid(self):
        res = check(synthetic_ascent(duration_s=900.0, step_s=15.0))
        self.assertTrue(res.ok, res.errors)
        self.assertGreater(res.summary["max_altitude_km"], 540.0)

    def test_wgs84_alias_is_stored_as_itrf_with_a_note(self):
        res = check(doc(reference_frame="WGS84_ECEF"))
        self.assertTrue(res.ok, res.errors)
        self.assertEqual(res.trajectory.reference_frame, "ITRF")
        self.assertIn("alias", " ".join(res.notes))

    def test_unknown_top_level_fields_are_noted_not_fatal(self):
        res = check(doc(comment="hello"))
        self.assertTrue(res.ok, res.errors)
        self.assertIn("comment", " ".join(res.notes))

    def test_as_dict_shape(self):
        out = check(BASE).as_dict()
        self.assertEqual(out["format"], v2.FORMAT_ID)
        self.assertTrue(out["ok"])
        self.assertEqual(out["trajectory"]["reference_frame"], "ITRF")


class MandatoryFields(unittest.TestCase):
    def test_each_top_level_field_is_required(self):
        for key in v2.TOP_LEVEL_KEYS:
            with self.subTest(key=key):
                res = check(doc(**{key: _DROP}))
                self.assertFalse(res.ok)
                self.assertIn(key, " ".join(res.errors))

    def test_window_and_kind_are_mandatory_d8(self):
        self.assertIn("valid_liftoff_window_utc: missing", errs(doc(valid_liftoff_window_utc=_DROP)))
        self.assertIn("trajectory_kind: missing", errs(doc(trajectory_kind=_DROP)))

    def test_synthetic_flag_required_and_boolean(self):
        for bad in (_DROP, "yes", 1):
            d = doc()
            if bad is _DROP:
                d["source"].pop("synthetic")
            else:
                d["source"]["synthetic"] = bad
            self.assertIn("source.synthetic", errs(d))

    def test_site_fields(self):
        d = doc()
        d["launch_site"]["datum"] = "NAD83"
        self.assertIn("launch_site.datum", errs(d))
        d = doc()
        d["launch_site"]["lat_deg"] = 91
        self.assertIn("launch_site.lat_deg", errs(d))
        d = doc()
        d["launch_site"]["alt_m"] = True
        self.assertIn("launch_site.alt_m", errs(d))


class FramesAndUnits(unittest.TestCase):
    def test_wrong_frames_are_rejected_not_converted(self):
        for frame in ("ECI", "TEME", "ECEF", "GCRF", "J2000", "itrf", None):
            with self.subTest(frame=frame):
                e = errs(doc(reference_frame=frame))
                self.assertIn("reference_frame", e)
                self.assertIn("rejected, not converted", e)

    def test_units_and_time_convention_exact(self):
        self.assertIn("position_units", errs(doc(position_units="m")))
        self.assertIn("velocity_units", errs(doc(velocity_units="m/s")))
        self.assertIn("time_convention", errs(doc(time_convention="seconds_since_reference_epoch")))

    def test_plane_targeted_kind_rejected_with_reason(self):
        e = errs(doc(trajectory_kind="plane_targeted"))
        self.assertIn("fixed-azimuth", e)

    def test_inertial_state_labelled_itrf_is_caught_by_pad_speed(self):
        d = doc()
        for p in d["points"]:                           # add omega x r: what an inertial file would carry
            x, y, _ = p["pos_ecef_km"]
            p["vel_ecef_kms"] = [p["vel_ecef_kms"][0] - OMEGA * y, p["vel_ecef_kms"][1] + OMEGA * x, p["vel_ecef_kms"][2]]
        e = errs(d)
        self.assertIn("inertial", e)
        self.assertIn("m/s at liftoff", e)

    def test_point_zero_far_from_site(self):
        d = doc()
        d["launch_site"]["lat_deg"] += 0.1               # about 11 km
        self.assertIn("from the declared launch site", errs(d))

    def test_point_zero_not_on_the_ground(self):
        d = doc()
        d["points"][0]["pos_ecef_km"] = [c * (1 + 10 / 6378.0) for c in d["points"][0]["pos_ecef_km"]]
        e = errs(d)
        self.assertIn("ellipsoidal height", e)


class Points(unittest.TestCase):
    def test_first_time_must_be_zero(self):
        d = doc()
        d["points"] = d["points"][1:]
        self.assertIn("points[0].t_sec: must be 0", errs(d))

    def test_non_monotonic_and_duplicate(self):
        d = doc()
        d["points"][5]["t_sec"] = 4.0
        self.assertIn("strictly increase", errs(d))

    def test_gap_over_15_s(self):
        d = doc()
        d["points"] = [p for p in d["points"] if not 10 < p["t_sec"] < 30]
        self.assertIn("gap of 20 s exceeds 15 s", errs(d))

    def test_duration_limit(self):
        d = synthetic_ascent(duration_s=3615.0, step_s=15.0)
        self.assertIn("duration limit", errs(d))
        self.assertTrue(check(synthetic_ascent(duration_s=3600.0, step_s=15.0)).ok)

    def test_magnitudes(self):
        d = doc()
        d["points"][3]["pos_ecef_km"] = [1000.0, 0.0, 0.0]
        d["points"][4]["vel_ecef_kms"] = [13.0, 0.0, 0.0]
        e = errs(d)
        self.assertIn("points[3].pos_ecef_km: |r|", e)
        self.assertIn("points[4].vel_ecef_kms: |v|", e)

    def test_bad_vectors_and_numbers(self):
        d = doc()
        d["points"][2]["pos_ecef_km"] = [1, 2]
        d["points"][3]["vel_ecef_kms"] = [0, "x", 0]
        d["points"][4]["t_sec"] = True
        d["points"][5] = "nope"
        e = errs(d)
        for frag in ("points[2].pos_ecef_km: must be a list of 3", "points[3].vel_ecef_kms: every component",
                     "points[4].t_sec: missing or not a finite number", "points[5]: must be an object"):
            self.assertIn(frag, e)

    def test_nan_is_rejected(self):
        raw = json.dumps(BASE).replace('"t_sec": 7.0', '"t_sec": NaN', 1).encode()
        self.assertIn("points[7].t_sec", " ".join(v2.validate_v2(raw).errors))

    def test_too_few_points(self):
        d = doc()
        d["points"] = d["points"][:1]
        self.assertIn("fewer than 2", errs(d))


class Window(unittest.TestCase):
    def test_inverted_window(self):
        d = doc(valid_liftoff_window_utc={"start": "2027-01-10T16:00:00Z", "end": "2027-01-10T14:00:00Z"})
        self.assertIn("end must be after start", errs(d))

    def test_declared_window_is_not_limited_by_the_sweep_limit(self):
        # Owner decision 2026-11-26: the deployment limit applies to the requested sweep window only.
        res = check(synthetic_ascent(duration_s=60.0, window_hours=6.5))
        self.assertTrue(res.ok, res.errors)
        self.assertIn("sweep limit (6 h", " ".join(res.notes))
        self.assertTrue(check(synthetic_ascent(duration_s=60.0, window_hours=6.0)).ok)
        self.assertEqual(check(synthetic_ascent(duration_s=60.0, window_hours=6.0)).notes, [])

    def test_limit_configurable_per_deployment(self):
        with mock.patch.dict(os.environ, {v2.WINDOW_HOURS_ENV: "2"}):
            self.assertEqual(v2.max_window_hours(), 2.0)
            res = check(synthetic_ascent(duration_s=60.0, window_hours=3.0))
            self.assertTrue(res.ok, res.errors)
            self.assertIn("sweep limit (2 h", " ".join(res.notes))
            self.assertEqual(res.summary["window_limit_hours"], 2.0)

    def test_bad_limit_values_fall_back_to_default(self):
        for raw in ("0", "0.1", "25", "-3", "abc", "nan", "inf"):
            with self.subTest(raw=raw), mock.patch.dict(os.environ, {v2.WINDOW_HOURS_ENV: raw}):
                self.assertEqual(v2.max_window_hours(), v2.DEFAULT_MAX_WINDOW_HOURS)

    def test_times_must_be_utc_and_aware(self):
        for bad in ("2027-01-10T14:00:00", "2027-01-10T19:30:00+05:30", "tomorrow", 1700000000):
            with self.subTest(bad=bad):
                d = doc(valid_liftoff_window_utc={"start": bad, "end": "2027-01-10T16:00:00Z"})
                self.assertIn("valid_liftoff_window_utc.start", errs(d))
        self.assertTrue(check(doc(valid_liftoff_window_utc={"start": "2027-01-10T14:00:00+00:00",
                                                            "end": "2027-01-10T15:00:00Z"})).ok)


class Reporting(unittest.TestCase):
    def test_all_problems_reported_together(self):
        d = doc(reference_frame="ECI", position_units="m", trajectory_kind="x")
        d["points"][5]["t_sec"] = 4.0
        res = check(d)
        self.assertGreaterEqual(len(res.errors), 4)

    def test_error_list_is_capped(self):
        d = doc()
        for p in d["points"]:
            p["vel_ecef_kms"] = [20.0, 0.0, 0.0]
        out = check(d).as_dict()
        self.assertEqual(len(out["errors"]), v2.MAX_ERRORS + 1)
        self.assertIn("only the first 50", out["errors"][-1])

    def test_not_json_and_too_large(self):
        self.assertIn("Not valid JSON", " ".join(v2.validate_v2(b"{nope").errors))
        self.assertIn("The document must be a JSON object", " ".join(v2.validate_v2(b"[1,2]").errors))
        big = b" " * (v2.MAX_FILE_BYTES + 1)
        self.assertIn("limit is", " ".join(v2.validate_v2(big).errors))

    def test_v1_file_sent_to_v2_names_v1_endpoints(self):
        v1 = {"reference_frame": "TEME", "reference_epoch_utc": "2026-11-24T12:00:00Z",
              "time_convention": "seconds_since_reference_epoch", "position_units": "km",
              "velocity_units": "km/s", "points": []}
        e = errs(v1)
        self.assertIn("Provided Trajectory V1", e)
        self.assertIn("/plan/provided-trajectory/screen", e)


class V1PathsUnchanged(unittest.TestCase):
    def test_v2_file_to_v1_json_upload_names_v2_endpoint(self):
        out = screen_store.validate_raw(json.dumps(BASE).encode(), "json")
        self.assertFalse(out["ok"])
        self.assertEqual(out["errors"], [v2.WRONG_ENDPOINT_FOR_V2])

    def test_v2_file_to_v1_screen_request_names_v2_endpoint(self):
        from backend.routers.plan import ProvidedScreenRequest
        with self.assertRaises(ValidationError) as ctx:
            ProvidedScreenRequest.model_validate({"trajectory": BASE})
        self.assertIn("/plan/v2/validate", str(ctx.exception))

    def test_v1_json_still_validates(self):
        r, v = 6928.137, math.sqrt(398600.4418 / 6928.137)
        v1 = {"reference_frame": "TEME", "reference_epoch_utc": "2026-11-24T12:00:00Z",
              "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
              "points": [{"t_sec": float(t), "pos_eci_km": [r, 0.0, 0.0], "vel_eci_kms": [0.0, v, 0.0]}
                         for t in (0, 10, 20)]}
        out = screen_store.validate_raw(json.dumps(v1).encode(), "json")
        self.assertTrue(out["ok"], out["errors"])


class Endpoint(unittest.TestCase):
    SECRET = "test-secret-" + "x" * 40

    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": cls.SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)   # lifespan (DB) not started

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def headers(self):
        now = int(time.time())
        token = jwt.encode({"sub": "tester", "role": "analyst", "iat": now, "exp": now + 600}, self.SECRET,
                           algorithm="HS256")
        return {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    def test_requires_token(self):
        r = self.client.post("/plan/v2/validate", content=b"{}")
        self.assertEqual(r.status_code, 401)

    def test_valid_file(self):
        r = self.client.post("/plan/v2/validate", content=json.dumps(BASE).encode(), headers=self.headers())
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"], body["errors"])
        self.assertNotIn("trajectory", body)                 # validation answer only, nothing stored
        self.assertTrue(body["summary"]["synthetic"])

    def test_invalid_file_lists_reasons(self):
        r = self.client.post("/plan/v2/validate", content=json.dumps(doc(reference_frame="TEME")).encode(),
                             headers=self.headers())
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["ok"])
        self.assertIn("reference_frame", " ".join(r.json()["errors"]))


if __name__ == "__main__":
    unittest.main()
