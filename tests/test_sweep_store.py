"""Plan V2 B6: saved sweeps (migration 011, backend/plan/sweep_store.py). Offline: no DB.
The real table was exercised on a scratch copy by tools/db/verify_migration_011.py (see docs/internal/plan_v2_b6_persistence.md)."""
import asyncio
import json
import os
import re
import time
import unittest
from pathlib import Path
from unittest import mock

import jwt
from fastapi.testclient import TestClient

from backend import data_scope as ds
from backend.plan import sweep_store as st
from backend.plan.sweep_jobs import SweepTracker

ROOT = Path(__file__).resolve().parent.parent
UP = (ROOT / "db" / "migrations" / "011_plan_sweep_runs.sql").read_text(encoding="utf-8")
DOWN = (ROOT / "db" / "migrations" / "011_plan_sweep_runs.down.sql").read_text(encoding="utf-8")
SECRET = "test-secret-" + "x" * 40


class Packing(unittest.TestCase):
    def test_round_trip_and_hash(self):
        s = {"liftoff_times": 3, "closest_approach_per_second": {"km": [1.5, None, 70.0]}, "verdict_runs": [["CLEAR", 3]]}
        blob, size, sha = st.pack_summary(s)
        self.assertLess(len(blob), size + 40)
        self.assertEqual(st.unpack_summary(blob, sha), s)
        with self.assertRaises(ValueError):
            st.unpack_summary(blob, "0" * 64)

    def test_compression_on_a_realistic_shape(self):
        s = {"km": [None] * 5000 + [round(30 + i % 40 * 1.1, 3) for i in range(5000)], "norad": [None] * 10000}
        blob, size, _ = st.pack_summary(s)
        self.assertLess(len(blob), size / 5)

    def test_canonical_hash_ignores_key_order(self):
        self.assertEqual(st.canonical_sha256({"a": 1, "b": [1, 2]}), st.canonical_sha256({"b": [1, 2], "a": 1}))
        self.assertNotEqual(st.canonical_sha256({"a": 1}), st.canonical_sha256({"a": 2}))
        self.assertRegex(st.canonical_sha256({}), "^[0-9a-f]{64}$")

    def test_visibility(self):
        row = {"owner_user_id": "alice", "data_scope": "shared"}
        self.assertTrue(st.visible(row, "alice", ds.SHARED))
        self.assertFalse(st.visible(row, "bob", ds.SHARED))
        self.assertFalse(st.visible(row, None, ds.SHARED))
        owner_row = {"owner_user_id": "owner", "data_scope": "owner"}
        self.assertFalse(st.visible(owner_row, "owner", ds.SHARED))
        self.assertTrue(st.visible(owner_row, "owner", ds.OWNER))


class MigrationFile(unittest.TestCase):
    def test_retention_matches_the_code(self):
        self.assertEqual(int(re.search(r"LIMIT (\d+)\);", UP).group(1)), st.RETENTION_PER_USER)

    def test_required_columns(self):
        for col in ("owner_user_id", "data_scope", "radius_model_name", "trajectory_sha256", "synthetic",
                    "window_start_utc", "window_end_utc", "element_snapshot_utc", "created_at", "status", "summary_gzip"):
            self.assertRegex(UP, rf"\n    {col}\s")

    def test_triggers_and_down(self):
        self.assertIn("AFTER INSERT ON plan_sweep_runs", UP)
        self.assertIn("BEFORE UPDATE ON plan_sweep_runs", UP)
        self.assertIn("VALUES ('011'", UP)
        self.assertIn("RAISE EXCEPTION 'plan_sweep_runs has rows", DOWN)
        self.assertIn("DELETE FROM schema_migrations WHERE version = '011'", DOWN)

    def test_sql_filters_on_owner(self):
        self.assertIn("WHERE owner_user_id = $1", st.LIST_SQL)
        self.assertIn("owner_user_id = $2", st.GET_SQL)
        self.assertIn("data_scope <> 'owner'", st.GET_SQL)


class FakeConn:
    def __init__(self, exists=True):
        self.exists, self.inserts = exists, []

    async def fetchval(self, sql, *a):
        return self.exists

    async def fetchrow(self, sql, *a):
        self.inserts.append(a)
        return {"id": 7, "created_at": "2026-11-26T00:00:00Z"}


class Job:
    def __init__(self, status="COMPLETED", result=None, scope=ds.SHARED):
        self.status, self.kind, self.scope, self.error = status, "window", scope, None
        self.result = result if result is not None else ({"liftoff_times": 3, "window_outcome": "CANNOT_SCREEN",
                                                          "liftoff_seconds": {"CLEAR": 3}, "unresolved_total": 1}
                                                         if status == "COMPLETED" else None)


META = {"owner_user_id": "alice", "name": "n", "trajectory_sha256": "a" * 64, "synthetic": True,
        "window_start_utc": "2026-11-27T00:00:00Z", "window_end_utc": "2026-11-27T00:00:02Z",
        "radius_model_name": "radius-v3", "max_element_age_days": 14.0}


class Save(unittest.TestCase):
    def test_not_applied(self):
        out = asyncio.run(st.save_sweep(FakeConn(exists=False), job=Job(), meta=META))
        self.assertEqual(out, {"saved": False, "reason": st.NOT_APPLIED})

    def test_no_identity(self):
        out = asyncio.run(st.save_sweep(FakeConn(), job=Job(), meta={**META, "owner_user_id": None}))
        self.assertFalse(out["saved"])

    def test_completed_row(self):
        conn = FakeConn()
        out = asyncio.run(st.save_sweep(conn, job=Job(), meta=META))
        self.assertEqual(out["id"], 7)
        args = conn.inserts[0]
        self.assertEqual(args[0], "alice")
        self.assertEqual(args[3], "COMPLETED")
        self.assertEqual(args[16], "CANNOT_SCREEN")
        self.assertIsNotNone(args[19])                       # summary_gzip
        self.assertEqual(st.unpack_summary(args[19], args[21])["liftoff_times"], 3)

    def test_cancelled_row_has_no_summary(self):
        conn = FakeConn()
        asyncio.run(st.save_sweep(conn, job=Job(status="CANCELLED"), meta=META))
        self.assertIsNone(conn.inserts[0][19])


class TrackerHook(unittest.TestCase):
    def _run(self, on_finish):
        tr = SweepTracker()
        job = tr.create("alice", ds.SHARED, "window")

        class E:
            def run(self, *a, **k):
                pass

        asyncio.run(tr.run(job, lambda: E(), 0, 300, lambda e: {"ok": 1}, on_finish))
        return job

    def test_saved_recorded(self):
        async def ok(job):
            return {"saved": True, "id": 3}
        job = self._run(ok)
        self.assertEqual(job.status, "COMPLETED")
        self.assertEqual(job.public()["saved"], {"saved": True, "id": 3})

    def test_save_failure_is_reported_not_raised(self):
        async def boom(job):
            raise RuntimeError("db down")
        job = self._run(boom)
        self.assertEqual(job.status, "COMPLETED")
        self.assertFalse(job.saved["saved"])
        self.assertIn("RuntimeError", job.saved["reason"])


class DeploymentCheck(unittest.TestCase):
    class DB:
        async def fetchval(self, sql, *a):
            if "to_regclass('public.plan_sweep_runs')" in sql:
                return True
            if "FROM plan_sweep_runs" in sql:
                return 2
            if "information_schema" in sql:
                return 0
            return 0

    def test_public_refuses_owner_sweeps(self):
        reasons = asyncio.run(ds.deployment_check(self.DB(), {ds.ENV_DEPLOYMENT: "public"}))
        self.assertIn("2 owner-only Plan sweep(s)", reasons)


class Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def h(self, sub="alice"):
        now = int(time.time())
        return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "role": "analyst", "iat": now, "exp": now + 600},
                                                        SECRET, algorithm="HS256")}

    def _pool(self):
        class Acq:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *a):
                return False

        class Pool:
            def acquire(self):
                return Acq()
        return Pool()

    def test_auth(self):
        self.assertEqual(self.client.get("/plan/v2/saved-sweeps").status_code, 401)

    def test_list_note_when_not_applied(self):
        with mock.patch("backend.routers.plan.get_pool", self._pool), \
             mock.patch.object(st, "table_exists", mock.AsyncMock(return_value=False)), \
             mock.patch.object(st, "list_sweeps", mock.AsyncMock(return_value=[])):
            r = self.client.get("/plan/v2/saved-sweeps", headers=self.h())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["note"], st.NOT_APPLIED)
        self.assertEqual(r.json()["retention_per_user"], 20)

    def test_404_when_not_visible(self):
        with mock.patch("backend.routers.plan.get_pool", self._pool), \
             mock.patch.object(st, "get_sweep", mock.AsyncMock(return_value=None)):
            self.assertEqual(self.client.get("/plan/v2/saved-sweeps/5", headers=self.h("bob")).status_code, 404)
            self.assertEqual(self.client.get("/plan/v2/saved-sweeps/5/export", headers=self.h("bob")).status_code, 404)

    def test_export_refused_for_owner_scope(self):
        row = {"id": 5, "data_scope": "owner", "summary": {"x": 1}}
        with mock.patch("backend.routers.plan.get_pool", self._pool), \
             mock.patch.object(st, "get_sweep", mock.AsyncMock(return_value=row)):
            r = self.client.get("/plan/v2/saved-sweeps/5/export", headers=self.h("owner"))
        self.assertEqual(r.status_code, 403)
        self.assertIn("cannot be exported", r.text)

    def test_export_shared(self):
        row = {"id": 5, "data_scope": "shared", "summary": {"x": 1}}
        with mock.patch("backend.routers.plan.get_pool", self._pool), \
             mock.patch.object(st, "get_sweep", mock.AsyncMock(return_value=row)):
            r = self.client.get("/plan/v2/saved-sweeps/5/export", headers=self.h())
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["content-disposition"])
        self.assertIn("18 SDS", r.json()["warning"])
        self.assertEqual(r.json()["sweep"]["summary"], {"x": 1})


if __name__ == "__main__":
    unittest.main()
