"""Step 16: private-data boundary. Offline: no database, no network.

* lint: no backend SQL reads tle_history / tle_history_usable directly outside the allow-list;
* scope resolution: owner only for the configured authenticated user; everything else shared;
* ScopedConnection replaces the __ELEMENTS__ token per scope; views vs pre-010 fallback;
* per-scope cache keys for positions; the public compact endpoint and warm-up are shared-only;
* Oracle rule (deployment_check) and startup refusal when private rows exist without the views.
"""
import asyncio
import os
import re
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

from backend import data_scope as ds  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# Files allowed to name the raw tables: the helper itself, count-only health tooling, and docstrings that
# only *mention* the table (checked separately below: no SQL keyword before the name).
ALLOW = {"backend/data_scope.py", "backend/db_health_check.py"}
SQL_READ = re.compile(r"\b(FROM|JOIN)\s+tle_history(_usable)?\b", re.I)


class Lint(unittest.TestCase):
    def test_no_direct_element_reads_in_backend(self):
        offenders = []
        for path in (ROOT / "backend").rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if rel in ALLOW:
                continue
            text = path.read_text(encoding="utf-8")
            for m in SQL_READ.finditer(text):
                line = text[text.rfind(chr(10), 0, m.start()) + 1:text.find(chr(10), m.end())]
                if "data-scope: count-only" in line and "space-track" in line:
                    continue            # existence/count check restricted to shared sources, marked inline
                offenders.append(f"{rel}:{text.count(chr(10), 0, m.start()) + 1}: {m.group(0)}")
            if "tle_history_usable" in text:
                offenders.append(f"{rel}: names tle_history_usable")
        self.assertEqual(offenders, [], "read element sets via __ELEMENTS__ + data_scope.scoped()")

    def test_every_token_user_imports_the_helper(self):
        for path in (ROOT / "backend").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "__ELEMENTS__" in text and path.name != "data_scope.py":
                self.assertIn("scoped", text, path)


class Scope(unittest.TestCase):
    ENV = {ds.ENV_OWNER: "owner1"}

    def test_owner_only_for_configured_user(self):
        self.assertEqual(ds.scope_for_user({"username": "owner1"}, self.ENV), ds.OWNER)
        self.assertEqual(ds.scope_for_user({"username": "analyst"}, self.ENV), ds.SHARED)
        self.assertEqual(ds.scope_for_user(None, self.ENV), ds.SHARED)
        self.assertEqual(ds.scope_for_user({"username": "owner1"}, {}), ds.SHARED)     # unset -> nobody
        self.assertEqual(ds.scope_for_user({"username": ""}, {ds.ENV_OWNER: ""}), ds.SHARED)

    def test_authorization_header(self):
        from backend.auth import create_token
        with mock.patch.dict(os.environ, {"JWT_SECRET": "x" * 40, "EPHEMERIS_ALLOW_DEV_JWT_SECRET": "1"}):
            try:
                tok = create_token("owner1", "admin")
            except Exception as exc:          # secret handling differs per environment
                self.skipTest(f"token creation unavailable offline: {exc}")
            self.assertEqual(ds.scope_from_authorization(f"Bearer {tok}", self.ENV), ds.OWNER)
            other = create_token("analyst", "analyst")
            self.assertEqual(ds.scope_from_authorization(f"Bearer {other}", self.ENV), ds.SHARED)
        for bad in (None, "", "Bearer", "Bearer not-a-jwt", "Basic abc"):
            self.assertEqual(ds.scope_from_authorization(bad, self.ENV), ds.SHARED)

    def test_unknown_scope_is_shared(self):
        self.assertEqual(ds.normalise_scope("OWNER"), ds.SHARED)
        self.assertEqual(ds.normalise_scope(None), ds.SHARED)


class Views(unittest.TestCase):
    def tearDown(self):
        ds._reset_for_tests()

    def test_views_mode_maps_scopes(self):
        ds._reset_for_tests("views")
        self.assertEqual(ds.scoped_sql("SELECT * FROM __ELEMENTS__", ds.SHARED), "SELECT * FROM tle_history_shared")
        self.assertEqual(ds.scoped_sql("SELECT * FROM __ELEMENTS__", ds.OWNER), "SELECT * FROM tle_history_owner")
        self.assertEqual(ds.scoped_sql("SELECT * FROM __ELEMENTS__", "x"), "SELECT * FROM tle_history_shared")

    def test_fallback_before_010(self):
        self.assertEqual(ds.elements_view(ds.OWNER), "tle_history_usable")
        with self.assertRaises(ValueError):
            ds.scoped_sql("SELECT 1", ds.SHARED)

    def test_scoped_connection(self):
        ds._reset_for_tests("views")

        class C:
            async def fetch(self, sql, *a):
                return sql

            def transaction(self):
                return "tx"
        c = ds.scoped(C(), ds.OWNER)
        self.assertEqual(asyncio.run(c.fetch("FROM __ELEMENTS__ t")), "FROM tle_history_owner t")
        self.assertEqual(asyncio.run(ds.scoped(c, ds.SHARED).fetch("FROM __ELEMENTS__")), "FROM tle_history_shared")
        self.assertEqual(c.transaction(), "tx")
        self.assertEqual(asyncio.run(c.fetch("SELECT 1")), "SELECT 1")

    class FakeDB:
        def __init__(self, views, st_rows, owner_screens=0, has_col=True, st_runs=0):
            self.v, self.n, self.o, self.c, self.r = views, st_rows, owner_screens, has_col, st_runs

        async def fetchval(self, sql, *a):
            if "pg_views" in sql:
                return self.v
            if "information_schema" in sql:
                return 1 if self.c else 0
            if "plan_screen_results" in sql:
                return self.o
            if "plan_sweep_runs" in sql:
                return 0
            if "ingestion_runs" in sql:
                return True if "to_regclass" in sql else self.r
            return self.n

    def test_initialise(self):
        self.assertEqual(asyncio.run(ds.initialise(self.FakeDB(2, 5)))["mode"], "views")
        self.assertEqual(ds.elements_view(ds.SHARED), "tle_history_shared")
        ds._reset_for_tests()
        self.assertEqual(asyncio.run(ds.initialise(self.FakeDB(0, 0)))["mode"], "fallback")
        with self.assertRaises(ds.PrivateDataError):
            asyncio.run(ds.initialise(self.FakeDB(0, 3)))

    def test_oracle_rule(self):
        pub = {ds.ENV_DEPLOYMENT: "public"}
        self.assertEqual(asyncio.run(ds.deployment_check(self.FakeDB(2, 0), pub)), [])
        self.assertEqual(asyncio.run(ds.deployment_check(self.FakeDB(2, 9, 2), {})), [])   # laptop: not checked
        reasons = asyncio.run(ds.deployment_check(
            self.FakeDB(2, 9, 2), {**pub, "SPACETRACK_ENABLED": "true", "SPACETRACK_USER": "someone"}))
        self.assertEqual(len(reasons), 4)
        self.assertFalse(any("someone" in r for r in reasons))                 # names only, never values
        # 2026-12-06: owner scope configured, or Space-Track ingestion-ledger rows, also refuse
        reasons = asyncio.run(ds.deployment_check(self.FakeDB(2, 0, st_runs=2), {**pub, ds.ENV_OWNER: "owner1"}))
        self.assertEqual(len(reasons), 2)
        self.assertTrue(any("owner scope" in r for r in reasons))
        self.assertTrue(any("2 non-CelesTrak ingestion run" in r for r in reasons))
        self.assertFalse(any("owner1" in r for r in reasons))


class PositionsCacheScope(unittest.TestCase):
    """The bulk-positions cache keys and in-flight keys include the scope; public paths pass no token."""

    def test_source_level_guarantees(self):
        src = (ROOT / "backend/routers/entities.py").read_text(encoding="utf-8")
        self.assertIn("key = (scope, filter, object_type, group, limit, q_clean", src)
        self.assertIn("cache_key = (scope, filter, object_type, group, limit, q_clean)", src)
        compact = src[src.index("async def get_compact_positions"):src.index("WARM_KEYS")]
        self.assertIn("request=None", compact)
        warm = src[src.index("async def warm_positions_cache"):src.index("async def _bulk_positions_impl")]
        self.assertIn("request=None", warm)


if __name__ == "__main__":
    unittest.main()


class OwnerScreens(unittest.TestCase):
    def test_scope_fields_from_catalogue(self):
        self.assertEqual(ds.screen_scope_fields([{"element_source": "celestrak"}] * 3),
                         {"data_scope": "shared", "element_sources": {"celestrak": 3}})
        f = ds.screen_scope_fields([{"element_source": "celestrak"}, {"element_source": "space-track"}])
        self.assertEqual(f["data_scope"], "owner")

    def test_exports_refuse_owner_data(self):
        ds.ensure_exportable({"data_scope": "shared"}, None, {"result": {"outcome": "CLEAR"}})
        for obj in ({"data_scope": "owner"}, {"result": {"data_scope": "owner"}}):
            with self.assertRaises(PermissionError) as cm:
                ds.ensure_exportable(obj)
            self.assertIn("cannot be exported", str(cm.exception))

    def test_store_filters_by_scope_and_hides_owner_screens(self):
        from backend.plan import screen_store as ss

        class Conn:
            def __init__(self):
                self.calls = []

            async def fetch(self, sql, *a):
                self.calls.append((sql, a))
                return []

            async def fetchrow(self, sql, *a):
                self.calls.append((sql, a))
                return None

            async def fetchval(self, sql, *a):
                return 0
        c = Conn()
        asyncio.run(ss.list_screens(c, 10))
        asyncio.run(ss.list_screens(c, 10, "owner"))
        self.assertIsNone(asyncio.run(ss.get_screen(c, 7, "shared")))
        asyncio.run(ss.get_screen(c, 7, "bogus"))
        self.assertEqual([a[-1] for _s, a in c.calls], ["shared", "owner", "shared", "shared"])
        self.assertIn("COALESCE(s.result->>'data_scope', 'shared')", c.calls[0][0])
        with self.assertRaises(RuntimeError):            # owner screen cannot be stored before 010
            asyncio.run(ss.save_screen(c, "a" * 64, {"outcome": "CLEAR", "launch_time_utc": "2026-11-26T00:00:00Z",
                                                     "data_scope": "owner"}, {}, None))

    def test_public_routes_do_not_declare_authorization(self):
        """Public entity routes read the header from the Request, so OpenAPI keeps them public and the
        'Authorization parameter means protected' rule (tests/test_auth_401) still holds."""
        src = (ROOT / "backend/routers/entities.py").read_text(encoding="utf-8")
        self.assertNotIn("Header(None)", src)
        self.assertGreaterEqual(src.count("scope_from_request(request)"), 4)
