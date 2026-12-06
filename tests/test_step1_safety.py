"""Step 1 safety regressions. Offline only: fake connections, no DB/network."""
import asyncio
import os
import unittest
from contextlib import asynccontextmanager
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")


class _RecordingConn:
    """Records every SQL statement; returns configured rows for fetch()."""

    def __init__(self, fetch_rows=None, fetchrow_result=None, fetchval_result=None):
        self.statements = []
        self._fetch_rows = list(fetch_rows or [])
        self._fetchrow_result = fetchrow_result
        self._fetchval_result = fetchval_result

    @asynccontextmanager
    async def _tx(self):
        yield self

    def transaction(self):
        return self._tx()

    async def fetch(self, sql, *args):
        self.statements.append(("fetch", sql, args))
        return self._fetch_rows.pop(0) if self._fetch_rows else []

    async def fetchrow(self, sql, *args):
        self.statements.append(("fetchrow", sql, args))
        return self._fetchrow_result

    async def fetchval(self, sql, *args):
        self.statements.append(("fetchval", sql, args))
        return self._fetchval_result

    async def execute(self, sql, *args):
        self.statements.append(("execute", sql, args))


class _FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        @asynccontextmanager
        async def _cm():
            yield conn

        return _cm()


class DeleteMockRouteRemoved(unittest.TestCase):
    def test_route_not_registered(self):
        # NOTE: app.routes hides included routers in FastAPI >= 0.140, which made the
        # original version of this check vacuous. registered_paths walks them.
        from backend.main import app
        from tests.routes import registered_paths
        paths = registered_paths(app)
        self.assertIn("/public/apod", paths)            # proves the walk sees router paths
        self.assertNotIn("/public/delete-mock", paths)
        self.assertNotIn("/entities/debug/db-check", paths)


class IngestionPollingOff(unittest.TestCase):
    def test_hard_disabled(self):
        import backend.main as main
        self.assertFalse(main.INGESTION_POLLING_ENABLED)

    def test_background_jobs_default_false(self):
        import backend.main as main
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ENABLE_BACKGROUND_JOBS", None)
            self.assertFalse(main.background_jobs_enabled())
        with mock.patch.dict(os.environ, {"ENABLE_BACKGROUND_JOBS": "true"}):
            self.assertTrue(main.background_jobs_enabled())

    def test_lifespan_never_starts_ingestion_even_with_jobs_flag(self):
        import backend.main as main
        from fastapi import FastAPI

        app = FastAPI()
        started = []

        def fake_create_task(coro):
            started.append(coro.__qualname__)
            coro.close()
            return None

        async def run():
            async with main.lifespan(app):
                pass

        conn = _RecordingConn()
        with mock.patch.dict(os.environ, {"ENABLE_BACKGROUND_JOBS": "true", "SEED_DEMO_DATA": "false",
                                          "JWT_SECRET": "x" * 48}), \
             mock.patch.object(main, "init_pool", mock.AsyncMock()), \
             mock.patch.object(main, "close_pool", mock.AsyncMock()), \
             mock.patch.object(main, "get_pool", return_value=_FakePool(conn)), \
             mock.patch.object(main.asyncio, "create_task", side_effect=fake_create_task):
            asyncio.run(run())

        self.assertNotIn("run_ingestion_background_loop", started)
        self.assertNotIn("run_satcat_background_loop", started)
        # 2026-12-06: the API never starts alert monitors either (python -m backend.monitors --once does).
        self.assertNotIn("run_anomaly_background_loop", started)
        self.assertNotIn("run_conjunction_background_loop", started)


class SeedPurgeOnlyDemo(unittest.TestCase):
    def test_disabled_has_no_side_effects(self):
        from backend.seed_ops import prune_and_seed_db
        conn = _RecordingConn()
        with mock.patch.dict(os.environ, {"SEED_DEMO_DATA": "false"}), \
             mock.patch("os.remove") as rm:
            asyncio.run(prune_and_seed_db(conn))
        self.assertEqual(conn.statements, [])
        rm.assert_not_called()

    def test_enabled_purges_only_demo_rows(self):
        from backend.seed_ops import prune_and_seed_db
        import tempfile
        conn = _RecordingConn(fetch_rows=[[{"id": 1, "rule": "conjunction_risk"}], []])
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {"SEED_DEMO_DATA": "true", "EPHEMERIS_LOG_DIR": d}):
            try:
                asyncio.run(prune_and_seed_db(conn))
            except Exception:
                pass  # seeding half needs a real DB; only the purge SQL matters here
        alert_select = conn.statements[0][1]
        case_select = conn.statements[2][1]
        self.assertIn("is_demo_data", alert_select)
        self.assertIn("[DEMO DATA]", case_select)


class AlertStatusPatch(unittest.TestCase):
    def test_string_detail_does_not_crash(self):
        from datetime import datetime, timezone
        import backend.routers.alerts as alerts_router

        row = {"id": 7, "entity_id": 1, "related_entity_id": None, "rule": "orbit_decay_anomaly",
               "trigger_value": 6.0, "threshold_value": 5.0, "detail": '{"a": 1}',
               "created_at": datetime.now(timezone.utc), "status": "acknowledged"}
        conn = _RecordingConn(fetchrow_result=row, fetchval_result="open")  # current status
        with mock.patch.object(alerts_router, "get_pool", return_value=_FakePool(conn)), \
             mock.patch.object(alerts_router, "log_action", mock.AsyncMock()):
            out = asyncio.run(alerts_router.update_alert_status(7, "acknowledged", {"username": "t"}))
        self.assertEqual(out["detail"], {"a": 1})


if __name__ == "__main__":
    unittest.main()
