"""Owner decisions 2026-11-26: legacy machine routes give 410 unless ENABLE_LEGACY_TRAJECTORY_TIERS is on,
the public deployment refuses that flag, and PDF exports / screens run in worker processes. Offline."""
import asyncio
import os
import time
import unittest
from unittest import mock

import jwt
from fastapi.testclient import TestClient

from backend import data_scope as ds
from backend.plan import workers as wk

SECRET = "test-secret-" + "x" * 40
LEGACY_ROUTES = [("POST", "/plan/machines"), ("GET", "/plan/machines"), ("GET", "/plan/machines/m1"),
                 ("POST", "/plan/machines/m1/run"), ("GET", "/plan/machines/m1/run-status/j1"),
                 ("POST", "/plan/machines/m1/best-hour"), ("GET", "/plan/machines/m1/runs/r1"),
                 ("GET", "/plan/machines/m1/best-hour-runs/r1")]


def double(x):
    return 2 * x


def boom(x):
    raise ValueError(f"bad {x}")


def sleepy(x):
    time.sleep(x)
    return x


class LegacyGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)
        now = int(time.time())
        cls.h = {"Authorization": "Bearer " + jwt.encode({"sub": "t", "role": "analyst", "iat": now, "exp": now + 600},
                                                         SECRET, algorithm="HS256")}

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_410_when_flag_off(self):
        with mock.patch.dict(os.environ, {"ENABLE_LEGACY_TRAJECTORY_TIERS": ""}):
            for method, path in LEGACY_ROUTES:
                r = self.client.request(method, path, headers=self.h, json={})
                self.assertEqual(r.status_code, 410, (method, path))
                self.assertIn("legacy vehicle simulator", r.json()["detail"])

    def test_auth_still_first(self):
        r = self.client.get("/plan/machines")
        self.assertEqual(r.status_code, 401)

    def test_available_when_flag_on(self):
        with mock.patch.dict(os.environ, {"ENABLE_LEGACY_TRAJECTORY_TIERS": "true"}):
            r = self.client.get("/plan/machines", headers=self.h)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.client.get("/plan/machines/nope", headers=self.h).status_code, 404)

    def test_pdf_routes_not_gated_and_404_without_runs(self):
        with mock.patch.dict(os.environ, {"ENABLE_LEGACY_TRAJECTORY_TIERS": ""}):
            r = self.client.post("/plan/pdf/plan", headers=self.h, json={"machine_id": "x", "run_id": "y", "plan_ids": ["p"]})
            self.assertEqual(r.status_code, 404)


class PublicDeployment(unittest.TestCase):
    class FakeDB:
        async def fetchval(self, sql, *a):
            return 0

    def test_public_refuses_legacy_flag(self):
        env = {"EPHEMERIS_DEPLOYMENT": "public", "ENABLE_LEGACY_TRAJECTORY_TIERS": "true"}
        reasons = asyncio.run(ds.deployment_check(self.FakeDB(), env))
        self.assertTrue(any("ENABLE_LEGACY_TRAJECTORY_TIERS" in r for r in reasons))
        self.assertEqual(asyncio.run(ds.deployment_check(self.FakeDB(), {"EPHEMERIS_DEPLOYMENT": "public"})), [])
        self.assertEqual(asyncio.run(ds.deployment_check(self.FakeDB(), {"ENABLE_LEGACY_TRAJECTORY_TIERS": "true"})), [])


class WorkerCalls(unittest.TestCase):
    def test_result(self):
        self.assertEqual(asyncio.run(wk.run_in_worker(double, 21)), 42)

    def test_exception_propagates(self):
        with self.assertRaises(ValueError):
            asyncio.run(wk.run_in_worker(boom, 1))

    def test_timeout(self):
        with mock.patch.dict(os.environ, {wk.MAX_SWEEP_S_ENV: "1"}):
            with self.assertRaises(wk.WorkerTimeout):
                asyncio.run(wk.run_in_worker(sleepy, 10))

    def test_pdf_helpers_are_module_level(self):
        import pickle
        for fn in (wk.machine_pdf_bytes, wk.plan_pdf_bytes, wk._kw_call):
            pickle.dumps(fn)


if __name__ == "__main__":
    unittest.main()
