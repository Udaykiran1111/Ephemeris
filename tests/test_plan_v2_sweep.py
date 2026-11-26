"""Plan V2 window sweep engine, jobs and worker processes (Step B5). Offline: no DB, no network.

Inputs: the labelled SYNTHETIC ascent (tests/fixtures/synthetic_ascent.py, not a real vehicle) and
synthetic catalogue objects (tests/test_plan_v2_screen.py helpers). Some tests start real worker
processes (spawn); they are small."""
import asyncio
import copy
import json
import math
import os
import random
import re
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import jwt
import numpy as np
from fastapi.testclient import TestClient
from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.data_scope import OWNER, SHARED
from backend.plan import frames
from backend.plan import screen_v2 as s2
from backend.plan import sweep as sw
from backend.plan import workers as wk
from backend.plan.conjunction import effective_screening_radius
from backend.plan.provided_screen import screen_provided_trajectory
from backend.plan.sweep_jobs import JobNotFound, SweepBusy, SweepTracker
from tests import test_plan_v2_screen as T

L = T.L
W0 = L - timedelta(seconds=99)           # crafted epochs (L + 800 s, TLE-rounded) are never after a final sample
W1 = L + timedelta(seconds=501)
FORBIDDEN = re.compile(r"\b(safe|safely|cleared|go/no-go|no-go|window open|probability)\b", re.IGNORECASE)


def broken_record():
    """An OMM with no elements: cannot be built or dated, kept in band by the V1 fail-safe -> unresolved."""
    return {"entity_id": 91009, "norad_id": 91009, "name": "BROKEN", "object_type": "debris", "decay_date": None,
            "line1": None, "line2": None, "element_format": "OMM", "omm": {}, "element_source": "celestrak"}


CATALOGUES = {}


def catalogues():
    if not CATALOGUES:
        near, far, stale = T.near_object(), T.far_object(), T.stale_object()
        CATALOGUES["clear_possible"] = [near, far]
        CATALOGUES["with_unresolved"] = [near, far, stale, broken_record()]
    return CATALOGUES


def engine(catalog, start=W0, end=W1, propagator=None, ingestion=T.OK):
    return sw.SweepEngine(T.v2(), start, end, catalog, ingestion, feeds={"groups": ["active"], "since": None},
                          no_elements=15816, propagator=propagator)


def reference(catalog, liftoff, ingestion=T.OK):
    """The single V1-path screen (B3) at this liftoff."""
    return asyncio.run(s2.screen_v2_at_liftoff(T.v2(), liftoff, catalog, ingestion,
                                               feeds={"groups": ["active"], "since": None}, no_elements=15816))


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


IGNORED = {"screened_at", "engine"}


def comparable(d):
    return {k: v for k, v in d.items() if k not in IGNORED}


# ─── Oracle ──────────────────────────────────────────────────────────────────

class Oracle(unittest.TestCase):
    """The sweep's per-liftoff result equals the single V1-path screen at that liftoff."""

    def _check(self, name, ks):
        cat = catalogues()[name]
        eng = engine(cat)
        eng.run(0)
        for k in ks:
            with self.subTest(catalogue=name, k=k):
                self.assertEqual(comparable(eng.detail(k)), comparable(reference(cat, W0 + timedelta(seconds=k))))
                self.assertEqual(eng.verdict[k], reference(cat, W0 + timedelta(seconds=k))["outcome"])
        return eng

    def test_20_random_liftoffs_clear_possible(self):
        rng = random.Random(20261126)
        eng = self._check("clear_possible", sorted(rng.sample(range(0, 601), 20)))
        self.assertTrue(set(eng.verdict) >= {"CLEAR", "CLOSE_APPROACH"})

    def test_20_random_liftoffs_with_unresolved(self):
        rng = random.Random(7)
        eng = self._check("with_unresolved", sorted(rng.sample(range(0, 601), 20)))
        self.assertNotIn("CLEAR", set(eng.verdict))           # unresolved objects block CLEAR everywhere

    def test_liftoffs_around_the_encounter(self):
        eng = engine(catalogues()["clear_possible"])
        eng.run(0)
        ks = np.nonzero(eng.verdict == "CLOSE_APPROACH")[0]
        self.assertGreater(len(ks), 5)
        self._check("clear_possible", [int(ks[0]) - 1, int(ks[0]), int(ks[len(ks) // 2]), int(ks[-1]), int(ks[-1]) + 1])

    def test_zero_length_window_equals_single_screen(self):
        cat = catalogues()["with_unresolved"]
        eng = engine(cat, start=L, end=L)
        eng.run(0)
        self.assertEqual(eng.K, 0)
        self.assertEqual(comparable(eng.detail(0)), comparable(reference(cat, L)))

    def test_stale_ingestion_gate(self):
        cat = catalogues()["clear_possible"]
        eng = engine(cat, ingestion=T.STALE if hasattr(T, "STALE") else
                     {"state": "STALE", "label": "Ingestion stale", "reasons": ["x"], "last_success_at": None})
        eng.run(0)
        self.assertTrue((eng.verdict == "CANNOT_SCREEN").all())
        self.assertEqual(eng.summary()["window_outcome"], "CANNOT_SCREEN")

    def test_worker_processes_equal_inline(self):
        cat = catalogues()["with_unresolved"]
        a, b = engine(cat), engine(cat)
        a.run(0)
        b.run(2)
        for key in ("k", "b", "j"):
            self.assertTrue(np.array_equal(a.rows[key], b.rows[key]), key)
        self.assertTrue(np.allclose(a.rows["d"], b.rows["d"]))
        sa, sb = a.summary(), b.summary()
        sa.pop("engine"), sb.pop("engine")
        self.assertEqual(sa, sb)


# ─── Mechanics with an injected propagator ─────────────────────────────────────────

RIDE = {}


def ride_along(inputs, jd, fr):
    """Object 0 rides the trajectory curve, offset radially by RIDE['d'] km, for liftoff RIDE['k0'] only."""
    g = inputs.groups[0]
    taus = (fr - inputs.w0_fr) * 86400.0
    theta = frames.gmst82(jd, fr)
    n, T_ = len(inputs.records), len(fr)
    r = np.zeros((n, T_, 3))
    far = -g.points[0] * 1.2
    for c in range(T_):
        t = taus[c] - RIDE["k0"]
        i = int(round(t))
        if 0 <= i < len(g.points) and abs(t - i) < 1e-6:
            p = g.points[i]
            p = p + RIDE["d"] * p / np.linalg.norm(p)
        else:
            p = far
        cs, sn = math.cos(theta[c]), math.sin(theta[c])
        r[:, c] = [cs * p[0] - sn * p[1], sn * p[0] + cs * p[1], p[2]]       # PEF -> TEME
    return np.zeros((n, T_), dtype=np.int32), r


def fresh_object_at(epoch):
    jd, fr = jday(epoch.year, epoch.month, epoch.day, epoch.hour, epoch.minute, epoch.second)
    sat = Satrec()
    sat.sgp4init(WGS72, "i", 92001, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0, 0.9006, 0.0,
                 15.22 * 2 * math.pi / 1440.0, 0.5)
    l1, l2 = export_tle(sat)
    return {"entity_id": 92001, "norad_id": 92001, "name": "INJECTED", "object_type": "debris", "decay_date": None,
            "line1": l1, "line2": l2, "element_format": "TLE", "omm": None, "element_source": "celestrak"}


class Mechanics(unittest.TestCase):
    def _run(self, d):
        RIDE.update(k0=120, d=d)
        eng = engine([fresh_object_at(W0)], propagator=ride_along)
        eng.run(0)
        return eng

    def test_radius_is_75_km_for_a_fresh_element_set(self):
        self.assertEqual(effective_screening_radius(0.5, 50.0, "provided")[0], 75.0)

    def test_74_9_km_is_inside(self):
        eng = self._run(74.9)
        self.assertEqual(eng.verdict[120], "CLOSE_APPROACH")
        sel = eng.rows["k"] == 120
        self.assertAlmostEqual(float(eng.rows["d"][sel].min()), 74.9, places=6)
        self.assertTrue(any(i["start_utc"] <= sw._iso(W0 + timedelta(seconds=120)) <= i["end_utc"]
                            for i in eng.summary()["blocked_intervals"]))

    def test_75_1_km_is_outside(self):
        eng = self._run(75.1)
        self.assertEqual(eng.verdict[120], "CLEAR")
        self.assertFalse((eng.rows["k"] == 120).any())

    def test_vectorised_radius_equals_v1_rule(self):
        ages = np.linspace(0.0, 40.0, 4001)
        vec = sw.effective_radius_vec(ages)
        for a, v in zip(ages, vec):
            self.assertAlmostEqual(v, effective_screening_radius(float(a), 50.0, "provided")[0], places=9)


# ─── Intervals and summary ───────────────────────────────────────────────────

class Summary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = engine(catalogues()["with_unresolved"])
        cls.eng.run(0)
        cls.s = cls.eng.summary()

    def test_counts_add_up(self):
        c = self.s["liftoff_seconds"]
        self.assertEqual(sum(c.values()), 601)
        self.assertEqual(self.s["liftoff_times"], 601)
        self.assertEqual(self.s["window_outcome"], "CANNOT_SCREEN")

    def test_blocked_intervals_match_verdicts(self):
        blocked = sum(i["liftoff_seconds"] for i in self.s["blocked_intervals"])
        self.assertEqual(blocked, self.s["liftoff_seconds"]["CLOSE_APPROACH"])
        self.assertEqual(self.s["blocked_intervals"][0]["objects"][0]["norad_id"], 91001)

    def test_low_confidence_separate_and_never_blocking(self):
        low_norads = {o["norad_id"] for i in self.s["low_confidence_intervals"] for o in i["objects"]}
        blocked_norads = {o["norad_id"] for i in self.s["blocked_intervals"] for o in i["objects"]}
        self.assertTrue(low_norads <= {91003, 91009})
        self.assertFalse(low_norads & blocked_norads)

    def test_unresolved_banner_and_sentence_unchanged(self):
        self.assertEqual(self.s["unresolved_total"], 2)
        self.assertTrue(self.s["unresolved_banner"].startswith("Cannot be CLEAR:"))
        self.assertTrue(self.s["not_screened_note"].startswith("Not screened: 15,816"))

    def test_v2_labels(self):
        self.assertIn("18 SDS", self.s["warning"])
        self.assertEqual(self.s["label"], s2.PLANNING_LABEL)
        self.assertEqual(self.s["synthetic_banner"], s2.SYNTHETIC_BANNER)
        self.assertIn("computed for", self.s["frame_conversion"]["statement"])

    def test_closest_approach_per_second(self):
        c = self.s["closest_approach_per_second"]
        self.assertEqual(len(c["km"]), 601)
        self.assertEqual(len(c["norad_id"]), 601)
        self.assertEqual(sum(c["tiers"].values()), 601)
        for k in range(601):
            v = c["km"][k]
            if self.eng.verdict[k] == "CLOSE_APPROACH":
                self.assertIsNotNone(v)
                resolved = [e for e in self.eng.detail(k)["encounters"]] if k % 50 == 0 else None
                if resolved:
                    self.assertAlmostEqual(v, resolved[0]["miss_distance_km"], delta=0.002)
                    self.assertEqual(c["norad_id"][k], resolved[0]["norad_id"])
            else:
                self.assertIsNone(v)                           # unresolved (low-confidence) objects never count
        self.assertEqual(c["tiers"]["none_inside_radius"], 601 - self.s["liftoff_seconds"]["CLOSE_APPROACH"])

    def test_ui_fields(self):
        runs = self.s["verdict_runs"]
        self.assertEqual(sum(n for _, n in runs), 601)
        expanded = [v for v, n in runs for _ in range(n)]
        self.assertEqual(expanded, list(self.eng.verdict))
        low = self.s["low_confidence_closest_per_second"]
        self.assertEqual(len(low["km"]), 601)
        for k, v in enumerate(low["km"]):
            if v is not None:
                self.assertTrue(self.eng.low[k])
        for n in [x for x in self.s["closest_approach_per_second"]["norad_id"] + low["norad_id"] if x is not None]:
            self.assertIn(str(n), self.s["objects_lookup"])

    def test_wording_lint(self):
        texts = list(strings(self.s)) + list(strings(self.eng.detail(110))) + list(strings(self.eng.detail(0)))
        offending = [t for t in texts if FORBIDDEN.search(t)]
        self.assertEqual(offending, [])


# ─── Jobs: cancel, hard stop, scope isolation, busy ────────────────────────────────

def slow(inputs, jd, fr):
    time.sleep(0.2)
    n = len(inputs.records)
    return np.zeros((n, len(fr)), dtype=np.int32), np.full((n, len(fr), 3), 1.0e5)


class Jobs(unittest.TestCase):
    def _run_job(self, tracker, job, workers, max_s, cancel_after=None):
        cat = catalogues()["clear_possible"]

        async def main():
            task = asyncio.create_task(tracker.run(
                job, lambda: engine(cat, start=L - timedelta(minutes=30), end=L + timedelta(minutes=30), propagator=slow),
                workers, max_s, lambda e: e.summary()))
            if cancel_after is not None:
                await asyncio.sleep(cancel_after)
                tracker.cancel(job)
            await task
        t0 = time.monotonic()
        asyncio.run(main())
        return time.monotonic() - t0

    def test_cancel_inline(self):
        tr = SweepTracker()
        job = tr.create("alice", SHARED, "window")
        self._run_job(tr, job, 0, 300, cancel_after=0.6)
        self.assertEqual(job.status, "CANCELLED")
        self.assertIsNone(job.result)
        self.assertIsNone(job.engine)

    def test_cancel_worker_processes(self):
        tr = SweepTracker()
        job = tr.create("alice", SHARED, "window")
        took = self._run_job(tr, job, 2, 300, cancel_after=3.0)
        self.assertEqual(job.status, "CANCELLED")
        self.assertLess(took, 30.0)

    def test_hard_stop(self):
        tr = SweepTracker()
        job = tr.create("alice", SHARED, "window")
        self._run_job(tr, job, 0, 0.5)
        self.assertEqual(job.status, "STOPPED")
        self.assertIn("hard stop", job.error)
        self.assertIsNone(job.result)

    def test_scope_isolation(self):
        tr = SweepTracker()
        shared_job = tr.create("alice", SHARED, "window")
        tr._finish(shared_job, "CANCELLED")
        owner_job = tr.create("owner", OWNER, "window")
        self.assertIs(tr.get(shared_job.job_id, "alice", SHARED), shared_job)
        with self.assertRaises(JobNotFound):
            tr.get(shared_job.job_id, "bob", SHARED)                 # another user: not disclosed
        self.assertIs(tr.get(owner_job.job_id, "owner", OWNER), owner_job)
        with self.assertRaises(JobNotFound):
            tr.get(owner_job.job_id, "owner", SHARED)               # owner-scope job never served in shared scope
        with self.assertRaises(JobNotFound):
            tr.get(owner_job.job_id, "bob", SHARED)

    def test_one_running_one_queued(self):
        tr = SweepTracker()
        tr.create("a", SHARED, "window")
        queued = tr.create("b", SHARED, "window")
        self.assertEqual(queued.status, "QUEUED")
        with self.assertRaises(SweepBusy):
            tr.create("c", SHARED, "window")
        tr.cancel(queued)
        self.assertEqual(queued.status, "CANCELLED")
        tr.create("c", SHARED, "window")


# ─── Workers rule and V1 screens in a worker process ─────────────────────────────

class Workers(unittest.TestCase):
    def test_default_rule(self):
        with mock.patch.dict(os.environ, {wk.WORKERS_ENV: ""}):
            self.assertEqual(wk.default_workers(12), 6)
            self.assertEqual(wk.default_workers(8), 6)
            self.assertEqual(wk.default_workers(4), 2)
            self.assertEqual(wk.default_workers(2), 1)
        with mock.patch.dict(os.environ, {wk.WORKERS_ENV: "2"}):
            self.assertEqual(wk.default_workers(2), 2)
        with mock.patch.dict(os.environ, {wk.WORKERS_ENV: "99"}):
            self.assertEqual(wk.default_workers(12), 6)

    def test_hard_stop_default(self):
        with mock.patch.dict(os.environ, {wk.MAX_SWEEP_S_ENV: ""}):
            self.assertEqual(wk.max_sweep_seconds(), 300.0)

    def test_worker_env_restored(self):
        before = os.environ.get("OPENBLAS_NUM_THREADS")
        with wk.worker_env():
            self.assertEqual(os.environ["OPENBLAS_NUM_THREADS"], "1")
            self.assertEqual(os.environ["OMP_NUM_THREADS"], "1")
        self.assertEqual(os.environ.get("OPENBLAS_NUM_THREADS"), before)

    def test_v1_screen_in_worker_equals_direct(self):
        cat = catalogues()["with_unresolved"]
        v1, _, _ = s2.to_v1_at_liftoff(T.v2(), L)
        for c in (cat, cat[:2], cat[1:2]):
            with self.subTest(catalog=[r["norad_id"] for r in c]):
                direct = asyncio.run(screen_provided_trajectory(v1, c, T.OK, name="x", no_elements=5))
                inproc = asyncio.run(wk.run_v1_screen_in_worker(v1, c, T.OK, name="x", no_elements=5))
                self.assertEqual(comparable(direct), comparable(inproc))

    def test_public_window_default_is_4_h(self):
        from backend.plan.trajectory_v2 import max_window_hours
        with mock.patch.dict(os.environ, {"EPHEMERIS_DEPLOYMENT": "public", "EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS": ""}):
            self.assertEqual(max_window_hours(), 4.0)
        with mock.patch.dict(os.environ, {"EPHEMERIS_DEPLOYMENT": "", "EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS": ""}):
            self.assertEqual(max_window_hours(), 6.0)


# ─── Endpoints (no DB: everything refused before a read, or tracker-only) ─────────────

class Endpoints(unittest.TestCase):
    SECRET = "test-secret-" + "x" * 40

    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": cls.SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def headers(self, sub="tester"):
        now = int(time.time())
        tok = jwt.encode({"sub": sub, "role": "analyst", "iat": now, "exp": now + 600}, self.SECRET, algorithm="HS256")
        return {"Authorization": "Bearer " + tok}

    def body(self, start, end):
        return {"window_start_utc": start, "window_end_utc": end, "trajectory": T.DOC_15S}

    def test_requires_token(self):
        self.assertEqual(self.client.post("/plan/v2/sweeps", json=self.body("2027-01-10T14:00:00Z", "2027-01-10T15:00:00Z")).status_code, 401)
        self.assertEqual(self.client.get("/plan/v2/sweeps/abc").status_code, 401)

    def test_window_refusals_before_any_db_read(self):
        for start, end, frag in (("2027-01-10T15:00:00Z", "2027-01-10T14:00:00Z", "must not be before"),
                                 ("2027-01-10T13:00:00Z", "2027-01-10T14:30:00Z", "outside the supplier"),
                                 ("2027-01-10T14:00:00", "2027-01-10T15:00:00Z", "UTC")):
            r = self.client.post("/plan/v2/sweeps", json=self.body(start, end), headers=self.headers())
            self.assertEqual(r.status_code, 422, (start, end))
            self.assertIn(frag, json.dumps(r.json()))

    def test_window_limit(self):
        # A 1.5 h sweep window with a 1 h deployment limit is refused before any DB read.
        doc = copy.deepcopy(T.DOC_15S)
        doc["valid_liftoff_window_utc"] = {"start": "2027-01-10T14:00:00Z", "end": "2027-01-10T15:30:00Z"}
        with mock.patch.dict(os.environ, {"EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS": "2"}):
            ok = doc                                          # declared window passes validation at 2 h
        with mock.patch.dict(os.environ, {"EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS": "1"}):
            r = self.client.post("/plan/v2/sweeps", json={"window_start_utc": "2027-01-10T14:00:00Z",
                                                          "window_end_utc": "2027-01-10T15:30:00Z", "trajectory": ok},
                                 headers=self.headers())
        self.assertEqual(r.status_code, 422)
        self.assertIn("1 h", json.dumps(r.json()))

    def test_job_visibility(self):
        from backend.plan.sweep_jobs import tracker
        job = tracker.create("alice", SHARED, "window")
        tracker._finish(job, "CANCELLED")
        self.assertEqual(self.client.get(f"/plan/v2/sweeps/{job.job_id}", headers=self.headers("alice")).status_code, 200)
        self.assertEqual(self.client.get(f"/plan/v2/sweeps/{job.job_id}", headers=self.headers("bob")).status_code, 404)
        self.assertEqual(self.client.post(f"/plan/v2/sweeps/{job.job_id}/cancel", headers=self.headers("bob")).status_code, 404)
        r = self.client.get(f"/plan/v2/sweeps/{job.job_id}/at", params={"liftoff_utc": "2027-01-10T14:30:00Z"},
                            headers=self.headers("alice"))
        self.assertEqual(r.status_code, 409)                  # details only for a completed sweep


if __name__ == "__main__":
    unittest.main()
