"""Plan V1 speed fix and limits (2026-12-06).

Speed: evaluate_launch_conjunctions builds the SGP4 objects once per screen instead of at every sample. Results are
unchanged: (1) the prepared propagation returns exactly the states propagate_positions_vectorized returned;
(2) the vectorised candidate pre-filter never changes a report (compared with the pre-filter disabled, for
radius-v3, radius-v2 and the legacy rule); (3) Satrec objects are built O(objects), not O(objects x samples).
End-to-end identity on the live catalogue snapshot is recorded in docs/internal/PLAN_AND_STATE.md.
Limits: <= MAX_SCREEN_POINTS (2,000) points (422) and one running screen per user (409). Offline."""
import asyncio
import json
import math
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi import HTTPException
from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan import conjunction as cj
from backend.plan import screen_limits
from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import prepare_screen
from backend.plan.radius_model import RADIUS_V2, radius_v3
from backend.propagation import propagate_positions_vectorized

ROOT = Path(__file__).resolve().parent.parent
EPOCH = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": [], "last_success_at": "2026-11-24T06:36:55Z"}


def sat_rec(norad, mean_anomaly_deg, age_days=0.0, raan_deg=0.0):
    when = EPOCH - timedelta(days=age_days)
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
    sat = Satrec()
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0, 0.9006, math.radians(mean_anomaly_deg % 360.0),
                 15.22 * 2 * math.pi / 1440.0, math.radians(raan_deg))
    l1, l2 = export_tle(sat)
    return sat, {"entity_id": norad, "norad_id": norad, "name": f"SYNTH-{norad}", "object_type": "payload",
                 "decay_date": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None}


def catalog():
    """A dense cluster around one orbit: 240 objects at small along-track offsets and element ages 0-20 days
    (so radii differ and some are stale), plus one unreadable record."""
    out = []
    for k in range(240):
        age = (0.0, 0.5, 1.0, 2.0, 3.5, 5.0, 8.0, 12.0, 16.0, 20.0)[k % 10]
        # same phase at EPOCH whatever the element age (mean motion 15.22 rev/day), spaced ~0.6 km along track
        ma = (k - 120) * 0.005 - 15.22 * 360.0 * age
        _, rec = sat_rec(90000 + k, mean_anomaly_deg=ma, age_days=age, raan_deg=(k % 7) * 0.002)
        out.append(rec)
    out.append({"entity_id": 1, "norad_id": 1, "name": "BROKEN", "object_type": "debris", "decay_date": None,
                "line1": "1 garbage", "line2": "2 garbage", "element_format": "TLE", "omm": None})
    return out


def rider(offset_km=4.0, n=61, step=10):
    sat, _ = sat_rec(90120, 0.0)
    pts = []
    for k in range(n):
        when = EPOCH + timedelta(seconds=k * step)
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
        _, r, v = sat.sgp4(jd, fr)
        pts.append({"t_sec": k * step, "pos_eci_km": [r[0] + offset_km, r[1], r[2]], "vel_eci_kms": list(v)})
    return ProvidedTrajectory.model_validate({
        "reference_frame": "TEME", "reference_epoch_utc": EPOCH.isoformat().replace("+00:00", "Z"),
        "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
        "points": pts})


def report(model, prefilter=True):
    cat = catalog()
    ctx = prepare_screen(rider(), cat, OK, radius_model=model or radius_v3())
    patch = (mock.patch.object(cj._PreparedCatalog, "candidates",
                               lambda self, ok, *a, **k: np.nonzero(ok & ~np.isnan(self.tle_ts))[0].tolist())
             if not prefilter else mock.patch.object(cj, "_CANDIDATE_MARGIN", cj._CANDIDATE_MARGIN))
    with patch:
        rep = asyncio.run(cj.evaluate_launch_conjunctions(conn=None, timeline=ctx["timeline"], catalog=ctx["in_orbit"],
                                                          threshold_km=25.0, radius_model=model, max_age_days=14.0))
    return json.loads(rep.model_dump_json())


class SameNumbers(unittest.TestCase):
    def test_prepared_propagation_equals_the_old_per_sample_call(self):
        cat = catalog()
        prep = cj._PreparedCatalog(cat, {c["norad_id"]: c for c in cat}, None, {})
        for t in (EPOCH, EPOCH + timedelta(seconds=7.25), EPOCH + timedelta(hours=3, microseconds=500)):
            ok, pos, vel = prep.propagate(t)
            old = {r["norad_id"]: r for r in propagate_positions_vectorized(cat, at_time=t)}
            self.assertEqual(prep.norads_where(ok), set(old))
            for i in np.nonzero(ok)[0]:
                o = old[int(prep.norad[i])]
                self.assertEqual([float(x) for x in pos[i]], [o["eci_x_km"], o["eci_y_km"], o["eci_z_km"]])
                self.assertEqual([float(x) for x in vel[i]], [o["eci_vx_kms"], o["eci_vy_kms"], o["eci_vz_kms"]])

    def test_prefilter_never_changes_a_report(self):
        for label, model in (("radius-v3", radius_v3()), ("radius-v2", RADIUS_V2), ("legacy", None)):
            with self.subTest(label):
                fast, full = report(model, True), report(model, False)
                self.assertEqual(fast, full)
                self.assertGreater(len(full["matches"]), 3, "the case must actually produce encounters")

    def test_satrec_objects_are_built_once_per_object(self):
        calls = {"n": 0}
        real = cj.satrec_from_record

        def counting(rec):
            calls["n"] += 1
            return real(rec)
        cat = catalog()
        ctx = prepare_screen(rider(n=120, step=10), cat, OK)
        with mock.patch.object(cj, "satrec_from_record", counting):
            asyncio.run(cj.evaluate_launch_conjunctions(conn=None, timeline=ctx["timeline"], catalog=ctx["in_orbit"],
                                                        threshold_km=25.0, radius_model=ctx["radius_model"],
                                                        max_age_days=14.0))
        self.assertLess(calls["n"], 6 * len(cat))          # was about (samples + 3) x objects = 123 x 241
        src = Path(cj.__file__).read_text(encoding="utf-8")
        self.assertNotIn("propagate_positions_vectorized(culled_catalog, at_time=dt_epoch)", src)


class Limits(unittest.TestCase):
    def test_point_limit_wording(self):
        self.assertEqual(screen_limits.MAX_SCREEN_POINTS, 2000)
        self.assertIsNone(screen_limits.point_limit_error(2000))
        msg = screen_limits.point_limit_error(2001)
        self.assertIn("2001 points", msg)
        self.assertIn("at most 2000", msg)
        self.assertIn("Resample it to fewer states", msg)
        ts = (ROOT / "frontend/src/components/plan/providedValidation.ts").read_text(encoding="utf-8")
        self.assertIn("export const MAX_SCREEN_POINTS = 2000;", ts)

    def test_v1_json_and_oem_validation_refuse_one_over_the_limit(self):
        from backend.plan.oem import parse_oem
        from backend.plan.screen_store import validate_raw
        N = screen_limits.MAX_SCREEN_POINTS + 1
        doc = json.loads((ROOT / "testpack/v1/v1_valid_550km.json").read_text(encoding="utf-8"))
        base = doc["points"]
        doc["points"] = [dict(base[k % len(base)], t_sec=float(k) * 10) for k in range(N)]
        for k, p in enumerate(doc["points"]):                     # keep a plausible orbit: reuse real states
            p["pos_eci_km"], p["vel_eci_kms"] = base[k % len(base)]["pos_eci_km"], base[k % len(base)]["vel_eci_kms"]
        out = validate_raw(json.dumps(doc).encode(), "json")
        self.assertFalse(out["ok"])
        self.assertIn("at most 2000", " ".join(out["errors"]))
        oem = (ROOT / "testpack/oem/oem_valid_teme_utc.oem").read_text(encoding="utf-8").splitlines()
        header = [ln for ln in oem if not ln[:4].isdigit()]
        data = [ln.split() for ln in oem if ln[:4].isdigit()]
        t0 = datetime(2026, 12, 7, tzinfo=timezone.utc)
        rows = [" ".join([(t0 + timedelta(seconds=2.5 * k)).strftime("%Y-%m-%dT%H:%M:%S.%f")] + data[k % len(data)][1:])
                for k in range(N)]
        header = [("STOP_TIME            = " + (t0 + timedelta(seconds=2.5 * (N - 1))).strftime("%Y-%m-%dT%H:%M:%S.000"))
                  if ln.startswith("STOP_TIME") else ln for ln in header]
        big = "\n".join(header + rows) + "\n"
        res = parse_oem(big.encode())                # OEM: the window rule applies (stated grid, never > 2000)
        self.assertTrue(res.ok, res.errors)
        self.assertLessEqual(len(res.trajectory.points), screen_limits.MAX_SCREEN_POINTS)
        self.assertEqual(res.summary["slice"]["file_states_in_window"], N)
        self.assertIn(f"{N:,} file states in the window", res.notes[0])

    def test_one_running_screen_per_user(self):
        with screen_limits.user_screen_slot("alice"):
            with self.assertRaises(screen_limits.ScreenBusy):
                with screen_limits.user_screen_slot("alice"):
                    pass
            with screen_limits.user_screen_slot("bob"):
                self.assertEqual(screen_limits.running_users(), 2)
        with self.assertRaises(ValueError):                      # released even when the screen fails
            with screen_limits.user_screen_slot("alice"):
                raise ValueError("boom")
        with screen_limits.user_screen_slot("alice"):
            pass
        self.assertEqual(screen_limits.running_users(), 0)

    def test_routes_answer_409_and_422(self):
        import inspect
        from unittest import mock
        from backend.routers import plan
        traj = rider()
        with mock.patch.object(plan, "_actor", return_value="alice"):
            with screen_limits.user_screen_slot("alice"):
                with self.assertRaises(HTTPException) as ctx:
                    with plan._v1_admitted(None):
                        pass
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail, screen_limits.BUSY_MESSAGE)
        self.assertEqual(inspect.getsource(plan).count("with _v1_admitted(authorization):"), 2)   # both V1 routes
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(plan._v1_screen(rider(n=screen_limits.MAX_SCREEN_POINTS + 1, step=5), [], OK, user="alice"))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertIn("_v1_screen_checks(body.trajectory)", inspect.getsource(plan.screen_provided))
        self.assertEqual(inspect.getsource(plan).count("user=_actor(authorization))"), 2)

    def test_global_admission_refuses_at_once_before_any_load(self):
        from unittest import mock
        from backend.routers import plan
        held = []
        for u in ("u1", "u2", "u3"):                                        # 2 running + 1 waiting
            cm = screen_limits.v1_admission(u)
            cm.__enter__()
            held.append(cm)
        try:
            with mock.patch.object(plan, "_actor", return_value="u4"):
                with self.assertRaises(HTTPException) as ctx:
                    with plan._v1_admitted(None):
                        pass
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (409, screen_limits.ENGINE_BUSY_MESSAGE))
        finally:
            for cm in held:
                cm.__exit__(None, None, None)
        with screen_limits.v1_admission("u4"):                             # free again
            pass
        self.assertEqual(screen_limits._admitted["n"], 0)

    def test_open_mode_caps_screens_per_ip(self):
        import os
        from unittest import mock
        from backend import identity, ratelimit
        from backend.routers import plan
        ratelimit.requests_window.clear()
        tok = identity._current.set({"owner": "b:" + "c" * 32, "ip": "10.7.7.7", "browser_id": "x"})
        try:
            with mock.patch.dict(os.environ, {"AUTH_MODE": "open", "SCREENS_PER_IP_PER_HOUR": "1"}):
                with plan._v1_admitted(None):
                    pass
                with self.assertRaises(HTTPException) as ctx:
                    with plan._v1_admitted(None):
                        pass
        finally:
            identity._current.reset(tok)
        self.assertEqual(ctx.exception.status_code, 429)

    def test_frontend_mirrors_the_limit(self):
        s = (ROOT / "frontend/src/components/plan/providedValidation.ts").read_text(encoding="utf-8")
        self.assertIn("export const MAX_SCREEN_POINTS = 2000;", s)
        self.assertIn("a screen accepts at most ${MAX_SCREEN_POINTS}", s)


if __name__ == "__main__":
    unittest.main()
