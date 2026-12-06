"""Single source of truth for catalogue counts. Offline (fake DB)."""
import asyncio
import inspect
import os
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

import backend.catalog_stats as cs  # noqa: E402

NOW = datetime(2026, 11, 24, tzinfo=timezone.utc)


def row(otype, in_orbit, active, freshness, n):
    return {"object_type": otype, "in_orbit": in_orbit, "active": active, "freshness": freshness, "n": n, "as_of": NOW}


ROWS = [
    row("payload", True, True, "current", 100),
    row("payload", True, True, "stale", 5),
    row("payload", True, False, "none", 7),      # in orbit, not operational
    row("payload", False, False, "stale", 40),   # decayed
    row("debris", True, False, "current", 30),
    row("debris", False, False, "none", 200),
    row("weird", True, False, "current", 2),     # unrecognised type -> unknown
]


class FakeConn:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    async def fetch(self, sql, *args):
        self.calls.append((sql, args))
        return self.rows

    async def fetchval(self, sql, *args):
        self.calls.append((sql, args))
        return 3


class Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        @asynccontextmanager
        async def cm():
            yield self.conn
        return cm()


class Aggregate(unittest.TestCase):
    def test_nested_tiers_and_freshness(self):
        t = cs.aggregate(ROWS)
        self.assertEqual(t["all"]["total"], 384)
        self.assertEqual(t["in_orbit"]["total"], 144)
        self.assertEqual(t["active"]["total"], 105)
        self.assertEqual(t["active"]["with_current_elements"], 100)
        self.assertEqual(t["active"]["with_stale_elements"], 5)
        self.assertEqual(t["in_orbit"]["without_elements"], 7)
        self.assertEqual(t["in_orbit"]["by_type"]["unknown"], 2)
        self.assertEqual(t["all"]["by_type"]["payload"], 152)
        for tier in t.values():   # every tier partitions exactly by freshness and by type
            self.assertEqual(tier["total"], tier["with_current_elements"] + tier["with_stale_elements"] + tier["without_elements"])
            self.assertEqual(tier["total"], sum(tier["by_type"].values()))
        self.assertLessEqual(t["active"]["total"], t["in_orbit"]["total"])
        self.assertLessEqual(t["in_orbit"]["total"], t["all"]["total"])


class Service(unittest.TestCase):
    def setUp(self):
        cs.clear_cache()

    def test_query_args_and_cache(self):
        conn = FakeConn(ROWS)
        a = asyncio.run(cs.get_catalog_counts(conn))
        b = asyncio.run(cs.get_catalog_counts(conn))
        self.assertIs(a, b)
        self.assertEqual(len(conn.calls), 1)
        sql, args = conn.calls[0]
        self.assertIn("tle_history_usable", sql)           # quarantined element sets never count
        self.assertEqual(args, (["+", "P", "B", "X"], 3.0, cs.CONSTELLATION_PATTERN))
        self.assertEqual(a["as_of"], NOW)
        self.assertIn("with_current_elements", a["definitions"])


class Consumers(unittest.TestCase):
    def setUp(self):
        cs.clear_cache()

    def test_stats_summary_derived_from_single_source(self):
        import backend.routers.entities as ent
        conn = FakeConn(ROWS)
        with mock.patch.object(ent, "get_pool", return_value=Pool(conn)):
            out = asyncio.run(ent.entity_stats_summary(filter="in_orbit", actor="t"))
        t = cs.aggregate(ROWS)
        self.assertEqual(out["total_entities"], t["all"]["total"])
        self.assertEqual(out["in_orbit_entities"], t["in_orbit"]["total"])
        self.assertEqual(out["active_entities"], t["active"]["total"])
        self.assertEqual(out["with_current_elements"], t["in_orbit"]["with_current_elements"])
        self.assertEqual(out["without_current_elements"],
                         t["in_orbit"]["total"] - t["in_orbit"]["with_current_elements"])
        # Deprecated aliases stay value-identical until removed
        self.assertEqual(out["with_tle"], out["with_current_elements"])
        self.assertEqual(out["without_tle"], out["without_current_elements"])
        self.assertIn("with_tle", out["deprecated_fields"])
        self.assertEqual(out["as_of"], NOW)
        alert_sql = next(s for s, _ in conn.calls if "FROM alerts" in s)
        self.assertIn("suppressed_reason IS NULL", alert_sql)

    def test_no_independent_count_queries_left(self):
        import backend.reports as reports
        import backend.routers.entities as ent
        self.assertNotIn("SELECT count(*) FROM entities WHERE object_type = 'payload'", inspect.getsource(reports))
        summary_src = inspect.getsource(ent.entity_stats_summary)
        self.assertNotIn("FROM entities", summary_src)
        logs_src = inspect.getsource(ent.entity_stats_system_logs)
        self.assertNotIn("timedelta(minutes=5)", logs_src)   # fabricated "fresh" ingest time removed

    def test_route_registered(self):
        from backend.main import app
        from tests.routes import registered_paths
        self.assertIn("/catalog/counts", registered_paths(app))


if __name__ == "__main__":
    unittest.main()
