"""Conjunction monitor exclusions/severity, alert lifecycle API, ingestion status route. Offline fakes."""
import asyncio
import inspect
import json
import os
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

import backend.conjunction as conj  # noqa: E402
import backend.routers.alerts as alerts_router  # noqa: E402

NOW = datetime.now(timezone.utc)


def run(c):
    return asyncio.run(c)


class MonitorConn:
    """Serves latest element sets by entity id; records alert inserts."""

    def __init__(self, recs):
        self.recs, self.inserts = recs, []

    async def fetchrow(self, sql, *args):
        if "FROM tle_history_usable" in sql:
            return self.recs.get(args[0])
        return None  # no recent maneuver

    async def fetchval(self, sql, *args):
        return None  # not already flagged

    async def execute(self, sql, *args):
        if "INSERT INTO alerts" in sql:
            self.inserts.append((sql, args))


def rec(norad, age_days):
    return {"line1": "x", "line2": "y", "element_format": "TLE", "omm": None,
            "epoch": NOW - timedelta(days=age_days), "norad_id": norad}


def approach(km, seps, speeds):
    return {"distance_km": km, "time": NOW, "rel_speed_kms": speeds[0],
            "separations_km": seps, "rel_speeds_kms": speeds}


class ConjunctionMonitor(unittest.TestCase):
    def test_registry_and_co_moving_pairs_excluded_and_counted(self):
        conn = MonitorConn({1: rec(25544, 0.2), 2: rec(26400, 0.2)})   # ZARYA-ZVEZDA
        with mock.patch.object(conj, "_closest_approach", return_value=approach(0.0, [0.0], [0.0])):
            n = run(conj.check_conjunctions(conn, [1, 2]))
        self.assertEqual((n, conn.inserts), (0, []))
        self.assertEqual(conj.last_run_stats["excluded_same_assembly"], 1)

        conn = MonitorConn({1: rec(99001, 0.2), 2: rec(99002, 0.2)})   # docked visitor: co-moving
        with mock.patch.object(conj, "_closest_approach", return_value=approach(0.05, [0.05, 0.3], [0.0, 0.0005])):
            self.assertEqual(run(conj.check_conjunctions(conn, [1, 2])), 0)
        self.assertEqual(conj.last_run_stats["excluded_same_assembly"], 1)

    def test_real_pair_written_with_stored_severity_and_label(self):
        conn = MonitorConn({1: rec(64001, 0.4), 2: rec(64002, 1.1)})
        with mock.patch.object(conj, "_closest_approach", return_value=approach(0.855, [0.855, 40.0], [7.1, 7.0])):
            self.assertEqual(run(conj.check_conjunctions(conn, [1, 2])), 1)
        sql, args = conn.inserts[0]
        self.assertIn("severity", sql)
        detail = json.loads(args[4])
        self.assertEqual(args[5], "critical")
        self.assertEqual(detail["screening_basis"], "TLE-based screening, not operational")
        self.assertAlmostEqual(detail["max_element_age_days"], 1.1, places=2)

    def test_stale_pair_downgraded(self):
        conn = MonitorConn({1: rec(64001, 0.4), 2: rec(64002, 30.0)})
        with mock.patch.object(conj, "_closest_approach", return_value=approach(0.5, [0.5, 50.0], [7.0, 7.0])):
            run(conj.check_conjunctions(conn, [1, 2]))
        self.assertEqual(conn.inserts[0][1][5], "medium")

    def test_watchlist_uses_norad_ids_not_names(self):
        sql, args = conj.watchlist_query()
        self.assertNotIn("ILIKE", sql.upper())
        self.assertIn(25544, args[0])
        self.assertIn("decay_date IS NULL", sql)

    def test_anomaly_loop_no_longer_writes_catalog_gaps(self):
        import backend.main as main
        src = inspect.getsource(main.run_anomaly_background_loop)
        self.assertNotIn("check_catalog_gaps(", src)


# ---------------- API ----------------

class ApiConn:
    def __init__(self, status="open", rows=None):
        self.status, self.rows, self.fetch_args = status, rows or [], None

    @asynccontextmanager
    async def _tx(self):
        yield self

    def transaction(self):
        return self._tx()

    async def fetch(self, sql, *args):
        self.fetch_args = args
        return self.rows

    async def fetchval(self, sql, *args):
        return self.status

    async def fetchrow(self, sql, *args):
        new = "acknowledged" if "acknowledged_by = $2" in sql else "closed"
        return alert_row(status=new, closed_by="ana" if new == "closed" else None,
                         close_reason=args[2] if new == "closed" else None)


class Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        @asynccontextmanager
        async def cm():
            yield self.conn
        return cm()


def alert_row(**over):
    base = {"id": 7, "entity_id": 1, "related_entity_id": 2, "rule": "conjunction_risk",
            "trigger_value": 0.3, "threshold_value": 5.0, "detail": json.dumps({"max_element_age_days": 0.5}),
            "created_at": NOW, "status": "open", "severity": None, "severity_reason": None,
            "severity_model": None, "suppressed_reason": None, "acknowledged_by": None,
            "acknowledged_at": None, "closed_by": None, "closed_at": None, "close_reason": None}
    base.update(over)
    return base


USER = {"username": "ana", "role": "analyst"}


class AlertsApi(unittest.TestCase):
    def call(self, conn, coro_fn, *a, **kw):
        with mock.patch.object(alerts_router, "get_pool", return_value=Pool(conn)), \
             mock.patch.object(alerts_router, "log_action", mock.AsyncMock()):
            return run(coro_fn(*a, **kw))

    def test_default_list_is_critical_high_unsuppressed(self):
        rows = [alert_row(), alert_row(id=8, rule="maneuver_detected", trigger_value=0.2, detail="{}")]
        conn = ApiConn(rows=rows)
        out = self.call(conn, alerts_router.list_alerts, status=None, rule=None, min_severity="high",
                        include_suppressed=False, hours=24, limit=500, actor="t")
        hours, status, rule, include_suppressed, levels, limit = conn.fetch_args
        self.assertEqual((include_suppressed, levels), (False, ["critical", "high"]))
        self.assertEqual([a["id"] for a in out], [7])            # provisional maneuver (medium) filtered out
        self.assertEqual(out[0]["severity"], "critical")
        self.assertTrue(out[0]["severity_provisional"])
        self.assertEqual(out[0]["label"], "TLE-based screening, not operational")

    def test_acknowledge_then_close(self):
        a = self.call(ApiConn("open"), alerts_router.acknowledge_alert, 7, USER)
        self.assertEqual(a["status"], "acknowledged")
        c = self.call(ApiConn("acknowledged"), alerts_router.close_alert, 7,
                      alerts_router.CloseRequest(reason="false positive: stale element set"), USER)
        self.assertEqual((c["status"], c["close_reason"]), ("closed", "false positive: stale element set"))

    def test_invalid_transitions(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as e:
            self.call(ApiConn("closed"), alerts_router.acknowledge_alert, 7, USER)
        self.assertEqual(e.exception.status_code, 409)
        with self.assertRaises(HTTPException) as e:
            self.call(ApiConn(None), alerts_router.close_alert, 7, alerts_router.CloseRequest(reason="abc"), USER)
        self.assertEqual(e.exception.status_code, 404)

    def test_close_requires_reason(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            alerts_router.CloseRequest(reason="")

    def test_legacy_patch_refuses_dismiss(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as e:
            self.call(ApiConn("open"), alerts_router.update_alert_status, 7, "dismissed", USER)
        self.assertEqual(e.exception.status_code, 400)


class IngestionStatusRoute(unittest.TestCase):
    def test_stale_label_without_ledger(self):
        import backend.routers.ingestion as ing
        from tests.fakes import FakeLedgerConn
        conn = FakeLedgerConn(ledger_exists=False)
        with mock.patch.object(ing, "get_pool", return_value=Pool(conn)):
            out = run(ing.ingestion_status())
        self.assertEqual((out["state"], out["label"]), ("STALE", "Ingestion stale"))

    def test_route_registered(self):
        from backend.main import app
        from tests.routes import registered_paths
        paths = registered_paths(app)
        for p in ("/ingestion/status", "/alerts/{alert_id}/acknowledge", "/alerts/{alert_id}/close"):
            self.assertIn(p, paths)


if __name__ == "__main__":
    unittest.main()


class MonitorCoDeployed(unittest.TestCase):
    def test_monitor_passes_designators_and_speed(self):
        omm_a = {"OBJECT_ID": "2026-156BE"}
        omm_b = {"OBJECT_ID": "2026-156BG"}
        ra = {**rec(69921, 0.5), "line1": None, "line2": None, "element_format": "OMM", "omm": omm_a}
        rb = {**rec(69923, 0.7), "line1": None, "line2": None, "element_format": "OMM", "omm": omm_b}
        conn = MonitorConn({1: ra, 2: rb})
        with mock.patch.object(conj, "_closest_approach",
                               return_value=approach(0.924, [0.924, 30.0], [0.0042, 0.004])):
            run(conj.check_conjunctions(conn, [1, 2]))
        sql, args = conn.inserts[0]
        detail = json.loads(args[4])
        self.assertEqual(detail["international_designators"], ["2026-156BE", "2026-156BG"])
        self.assertEqual(args[5], "medium")
        self.assertIn("co-deployed cluster", args[6])
        self.assertEqual(args[7], "severity-v2")
