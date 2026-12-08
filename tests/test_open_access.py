"""AUTH_MODE=open (public deployment without accounts): browser identity, isolation, no shared-state writes."""
import asyncio
import os
import unittest
from contextlib import asynccontextmanager
from unittest import mock

from fastapi import HTTPException

from backend import identity

OPEN = {"AUTH_MODE": "open"}
SECRET = "3f9a0c71be52d846" * 4


def run(c):
    return asyncio.run(c)


def as_visitor(owner="b:" + "a" * 32, ip="10.1.1.1"):
    tok = identity._current.set({"owner": owner, "ip": ip, "browser_id": "x"})
    return tok


class Mode(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(identity.auth_mode({"ENV": "production"}), "open")
        self.assertEqual(identity.auth_mode({}), "login")
        self.assertEqual(identity.auth_mode({"ENV": "production", "AUTH_MODE": "login"}), "login")
        self.assertEqual(identity.auth_mode({"AUTH_MODE": "bogus"}), "login")

    def test_id_and_owner_key(self):
        bid = identity.new_browser_id()
        self.assertTrue(identity.valid_browser_id(bid))
        self.assertEqual(len(bid), 22)                                       # 16 bytes = 128 bits
        self.assertFalse(identity.valid_browser_id("short"))
        self.assertFalse(identity.valid_browser_id("a" * 21 + ";"))
        key = identity.owner_key(bid)
        self.assertTrue(key.startswith("b:") and len(key) == 34 and bid not in key)

    def test_cookie_attributes(self):
        h = identity.cookie_header("A" * 22, {})
        for part in ("HttpOnly", "SameSite=Lax", "Secure", "Path=/"):
            self.assertIn(part, h)
        self.assertNotIn("Secure", identity.cookie_header("A" * 22, {"COOKIE_SECURE": "false"}))


class Middleware(unittest.TestCase):
    def client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()

        @app.get("/who")
        async def who():
            return {"owner": identity.current_owner()}
        app.add_middleware(identity.VisitorMiddleware)
        return TestClient(app)

    def test_assigns_reuses_and_replaces(self):
        with mock.patch.dict(os.environ, OPEN):
            c = self.client()
            r1 = c.get("/who")
            set1 = r1.headers.get("set-cookie", "")
            self.assertIn("eph_bid=", set1)
            bid = set1.split("eph_bid=")[1].split(";")[0]
            r2 = c.get("/who", headers={"cookie": f"eph_bid={bid}"})
            self.assertNotIn("set-cookie", r2.headers)                        # existing id kept
            self.assertEqual(r2.json()["owner"], identity.owner_key(bid))
            r3 = c.get("/who", headers={"cookie": "eph_bid=forged;"})
            self.assertIn("set-cookie", r3.headers)                           # invalid id replaced
            self.assertNotEqual(r3.json()["owner"], r2.json()["owner"])
        with mock.patch.dict(os.environ, {"AUTH_MODE": "login"}):
            r = self.client().get("/who")
            self.assertNotIn("set-cookie", r.headers)
            self.assertIsNone(r.json()["owner"])


class TokensIgnoredAndOwnerUnreachable(unittest.TestCase):
    def setUp(self):
        self.tok = as_visitor()
        self.addCleanup(identity._current.reset, self.tok)

    def test_get_current_user_is_the_browser_even_with_an_owner_token(self):
        from backend.auth import create_token, get_current_user
        with mock.patch.dict(os.environ, {**OPEN, "JWT_SECRET": SECRET, "EPHEMERIS_OWNER_USERNAME": "owner"}):
            tok = create_token("owner", "admin")
            u = run(get_current_user("Bearer " + tok))
        self.assertEqual(u, {"username": "b:" + "a" * 32, "role": "analyst", "visitor": True})

    def test_scope_is_always_shared(self):
        from backend.auth import create_token
        from backend.data_scope import SHARED, scope_from_authorization
        with mock.patch.dict(os.environ, {"JWT_SECRET": SECRET}):
            tok = create_token("owner", "admin")
        self.assertEqual(scope_from_authorization("Bearer " + tok, {**OPEN, "EPHEMERIS_OWNER_USERNAME": "owner",
                                                                    "JWT_SECRET": SECRET}), SHARED)

    def test_plan_actor_is_the_browser(self):
        from backend.routers import plan
        with mock.patch.dict(os.environ, OPEN):
            self.assertEqual(plan._actor("Bearer whatever"), "b:" + "a" * 32)

    def test_supervisor_routes_stay_closed(self):
        from backend.auth import get_current_user, require_role
        with mock.patch.dict(os.environ, OPEN):
            user = run(get_current_user(None))
            with self.assertRaises(HTTPException) as ctx:
                run(require_role("supervisor")(user))
        self.assertEqual(ctx.exception.status_code, 403)


class Surface(unittest.TestCase):
    def test_login_404_and_system_logs_404(self):
        from backend.routers import auth as r
        from backend.routers import entities
        with mock.patch.dict(os.environ, OPEN):
            with self.assertRaises(HTTPException) as ctx:
                run(r.login(r.LoginRequest(username="owner", password="x" * 12), mock.Mock()))
            self.assertEqual(ctx.exception.status_code, 404)
            with self.assertRaises(HTTPException) as ctx:
                run(entities.entity_stats_system_logs({"username": "b:x", "role": "analyst", "visitor": True}))
            self.assertEqual(ctx.exception.status_code, 404)

    def test_visitor_actions_are_not_audited(self):
        from backend import audit
        pool = mock.Mock()
        with mock.patch.object(audit, "get_pool", return_value=pool), mock.patch.dict(os.environ, OPEN):
            run(audit.log_action("b:" + "a" * 32, "save_screen", "plan_screen", 1, {}))
            run(audit.log_action("anonymous", "x", None, None, {}))
        pool.acquire.assert_not_called()

    def test_browser_rate_limit_key(self):
        from backend import ratelimit
        ratelimit.requests_window.clear()
        env = {"RATE_LIMITS_ENABLED": "true", "RATE_LIMIT_USER_PER_MIN": "2", "RATE_LIMIT_IP_PER_MIN": "100"}
        got = [ratelimit.check_request("/alerts", f"10.0.0.{i}", None, env, now=1.0, browser="b:1") for i in range(3)]
        self.assertEqual([g > 0 for g in got], [False, False, True])     # same browser, different IPs

    def test_production_refusals(self):
        from backend import production
        env = {"ENV": "production", "EPHEMERIS_DEPLOYMENT": "public", "JWT_SECRET": SECRET,
               "PUBLIC_ORIGIN": "https://x.example", "COOKIE_SECURE": "false"}
        self.assertTrue(any("COOKIE_SECURE" in x for x in production.env_refusals(env)))

        class C:
            async def fetch(self, *a):
                return []

            async def fetchval(self, sql, *a):
                return 0 if "visitor_alert_marks" in sql else 1
        out = run(production.db_refusals(C(), {"ENV": "production"}))
        self.assertTrue(any("015" in x for x in out), out)


class FakeAlertsConn:
    def __init__(self):
        self.sql = []
        self.marks = {}

    async def fetchval(self, sql, *a):
        self.sql.append(sql)
        if "to_regclass" in sql:
            return True
        if "FROM visitor_alert_marks" in sql:
            return self.marks.get((a[0], a[1]))
        if "INSERT INTO visitor_alert_marks" in sql:
            self.marks[(a[0], a[1])] = a[2]
            return "2026-12-08T10:00:00Z"
        raise AssertionError(sql[:50])

    async def fetchrow(self, sql, *a):
        self.sql.append(sql)
        return {"id": a[0], "entity_id": 1, "related_entity_id": None, "rule": "orbit_decay", "trigger_value": 1.0,
                "threshold_value": 1.0, "detail": "{}", "created_at": "2026-12-08T00:00:00Z", "status": "open",
                "severity": "high", "severity_reason": "r", "severity_model": "m", "suppressed_reason": None,
                "acknowledged_by": "someone", "acknowledged_at": None, "closed_by": None, "closed_at": None,
                "close_reason": None}

    @asynccontextmanager
    async def transaction(self):
        yield


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class PersonalAlertMarks(unittest.TestCase):
    def test_ack_and_close_never_update_the_shared_row(self):
        from backend.routers import alerts
        conn = FakeAlertsConn()
        user = {"username": "b:" + "a" * 32, "role": "analyst", "visitor": True}
        with mock.patch.object(alerts, "get_pool", return_value=Pool(conn)):
            a = run(alerts.acknowledge_alert(7, user))
            c = run(alerts.close_alert(7, alerts.CloseRequest(reason="not relevant to me"), user))
            with self.assertRaises(HTTPException) as ctx:                     # already closed for this browser
                run(alerts.acknowledge_alert(7, user))
        self.assertEqual((a["status"], c["status"], c["close_reason"]), ("acknowledged", "closed", "not relevant to me"))
        self.assertIsNone(a["acknowledged_by"])                               # names are never shown
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertFalse(any("UPDATE alerts" in s for s in conn.sql))
        self.assertTrue(all(k[0] == user["username"] for k in conn.marks))


class PersonalCases(unittest.TestCase):
    def test_every_case_query_filters_by_the_browser(self):
        from backend.routers import cases
        seen = []

        class C:
            async def fetch(self, sql, *a):
                seen.append((sql, a))
                return []

            async def fetchrow(self, sql, *a):
                seen.append((sql, a))
                return None

            async def fetchval(self, sql, *a):
                seen.append((sql, a))
                return None

            async def execute(self, sql, *a):
                seen.append((sql, a))
                return "DELETE 0"
        user = {"username": "b:" + "b" * 32, "role": "analyst", "visitor": True}
        with mock.patch.object(cases, "get_pool", return_value=Pool(C())):
            run(cases.list_cases(None, user))
            for coro in (cases.update_case(5, cases.CaseUpdate(notes="x"), user), cases.delete_case(5, user),
                         cases.get_case_alerts(5, user), cases.get_case_tracking(5, user)):
                with self.assertRaises(HTTPException) as ctx:
                    run(coro)
                self.assertEqual(ctx.exception.status_code, 404)
        for sql, a in seen:
            self.assertIn("created_by", sql)
            self.assertIn(user["username"], a)


class SweepPerIp(unittest.TestCase):
    def test_open_mode_caps_sweeps_per_ip(self):
        import json
        from datetime import datetime, timezone
        from backend import ratelimit
        from backend.routers import plan
        from pathlib import Path
        ratelimit.requests_window.clear()
        doc = json.loads((Path(__file__).resolve().parent.parent / "testpack/v2/v2_valid_550km_2h.json").read_text())
        for _ in range(2):
            ratelimit.requests_window.hit("sweepip:10.9.9.9", 10 ** 9, 3600.0)
        tok = as_visitor(ip="10.9.9.9")
        try:
            with mock.patch.dict(os.environ, {**OPEN, "SWEEPS_PER_IP_PER_HOUR": "2"}), \
                 mock.patch.object(plan, "_load_screen_inputs", mock.AsyncMock(side_effect=AssertionError("loaded"))):
                with self.assertRaises(HTTPException) as ctx:
                    run(plan._start_v2_job("x", doc, datetime(2026, 12, 7, tzinfo=timezone.utc),
                                           datetime(2026, 12, 7, 1, tzinfo=timezone.utc), "window", None))
        finally:
            identity._current.reset(tok)
        self.assertEqual(ctx.exception.status_code, 429)


if __name__ == "__main__":
    unittest.main()
