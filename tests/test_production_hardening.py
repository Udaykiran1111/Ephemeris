"""Item 3: production hardening. Offline (fake pools/connections, a subprocess for the production app)."""
import asyncio
import os
import subprocess
import sys
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import bcrypt

from backend import accounts, production, ratelimit
from backend.plan.sweep_jobs import SweepBusy, SweepRateLimited, SweepTracker

ROOT = Path(__file__).resolve().parent.parent
GOOD = "q9V2fE7xLmA0pT3sRk8uYc1ZwN6hJdB4gH5iOvXa2bCe"           # 44 chars, decodes to 33 bytes
PROD = {"ENV": "production", "JWT_SECRET": GOOD, "EPHEMERIS_DEPLOYMENT": "public",
        "PUBLIC_ORIGIN": "https://ephemeris.example.org", "SEED_DEMO_DATA": "false"}


def run(c):
    return asyncio.run(c)


class Secrets(unittest.TestCase):
    def test_jwt_secret_strength(self):
        self.assertIsNone(production.jwt_secret_problem(GOOD))
        self.assertIsNone(production.jwt_secret_problem("3f9a0c71be52d846" * 4))    # 64 hex chars
        for bad in ("", "dev-secret-change-me", "changeme", "short-but-random-Xy7", "a" * 80, "ab12" * 8,
                    "please-change-this-to-something-long-and-random-123"):
            self.assertIsNotNone(production.jwt_secret_problem(bad), bad)

    def test_env_refusals(self):
        self.assertEqual(production.env_refusals(PROD), [])
        self.assertEqual(production.env_refusals({"SEED_DEMO_DATA": "true"}), [])          # laptop: not checked
        for change, needle in (({"SEED_DEMO_DATA": "true"}, "SEED_DEMO_DATA"), ({"JWT_SECRET": "x" * 20}, "JWT_SECRET"),
                               ({"JWT_SECRET": ""}, "not set"), ({"EPHEMERIS_DEPLOYMENT": ""}, "public"),
                               ({"PUBLIC_ORIGIN": ""}, "PUBLIC_ORIGIN"),
                               ({"EPHEMERIS_ALLOW_DEV_JWT_SECRET": "1"}, "DEV_JWT")):
            reasons = production.env_refusals({**PROD, **change})
            self.assertTrue(any(needle in r for r in reasons), (change, reasons))
            self.assertFalse(any(GOOD in r for r in reasons))                             # never echo the secret

    def test_db_refusals_demo_accounts_and_014(self):
        class Conn:
            def __init__(self, users, has014):
                self.users, self.has014 = users, has014

            async def fetch(self, sql, *a):
                return [{"username": u} for u in self.users if u in a[0]]

            async def fetchval(self, sql, *a):
                return 1 if self.has014 else 0
        self.assertEqual(run(production.db_refusals(Conn(["analyst1"], True), PROD)), [])
        r = run(production.db_refusals(Conn(["alice", "analyst1"], False), PROD))
        self.assertTrue(any("alice" in x for x in r) and any("014" in x for x in r))
        self.assertEqual(run(production.db_refusals(Conn(["alice"], False), {})), [])        # laptop

    def test_cors_and_docs(self):
        self.assertEqual(production.allowed_origins(PROD), ["https://ephemeris.example.org"])
        self.assertEqual(production.allowed_origins({}), ["*"])
        self.assertEqual(production.docs_kwargs(PROD), {"docs_url": None, "redoc_url": None, "openapi_url": None})
        self.assertEqual(production.docs_kwargs({}), {})

    def test_production_app_serves_no_docs_and_refuses_seeding(self):
        code = ("import backend.main as m, json; "
                "print(json.dumps([m.app.docs_url, m.app.redoc_url, m.app.openapi_url]))")
        env = {**os.environ, **PROD, "DATABASE_URL": "postgresql://x:y@127.0.0.1:1/none", "PYTHONIOENCODING": "utf-8"}
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "[null, null, null]", out.stderr[-500:])
        src = (ROOT / "backend/main.py").read_text(encoding="utf-8")
        self.assertIn("if not production.is_production():", src)                  # seeding never runs in production
        self.assertIn("production.env_refusals()", src)
        self.assertIn("production.db_refusals(conn)", src)


class RateLimits(unittest.TestCase):
    def setUp(self):
        ratelimit.requests_window.clear()
        ratelimit.login_failures_by_ip.clear()

    def test_sliding_window(self):
        w = ratelimit.SlidingWindow()
        self.assertEqual([w.hit("k", 3, 60, now=t) for t in (0, 1, 2)], [0, 0, 0])
        self.assertEqual(w.hit("k", 3, 60, now=3), 57)
        self.assertEqual(w.hit("k", 3, 60, now=60.5), 0)                     # the first hit left the window

    def test_requests_per_ip_only_when_enabled(self):
        env = {**PROD, "RATE_LIMIT_IP_PER_MIN": "2"}
        self.assertEqual(ratelimit.check_request("/x", "1.2.3.4", None, {}, now=0), 0)       # laptop: off
        self.assertEqual([ratelimit.check_request("/x", "1.2.3.4", None, env, now=t) for t in (0, 1)], [0, 0])
        self.assertGreater(ratelimit.check_request("/x", "1.2.3.4", None, env, now=2), 0)
        self.assertEqual(ratelimit.check_request("/x", "5.6.7.8", None, env, now=2), 0)      # other IP
        self.assertEqual(ratelimit.check_request("/health", "1.2.3.4", None, env, now=2), 0)  # exempt

    def test_requests_per_user(self):
        env = {**PROD, "RATE_LIMIT_IP_PER_MIN": "1000", "RATE_LIMIT_USER_PER_MIN": "1"}
        with mock.patch.object(ratelimit, "token_subject", return_value="ana"):
            self.assertEqual(ratelimit.check_request("/x", "1.1.1.1", "Bearer t", env, now=0), 0)
            self.assertGreater(ratelimit.check_request("/x", "2.2.2.2", "Bearer t", env, now=1), 0)  # same user

    def test_login_ip_throttle_and_memory_lockout(self):
        env = {"LOGIN_IP_MAX_PER_15MIN": "2", "LOGIN_MAX_FAILURES": "3", "LOGIN_LOCKOUT_MINUTES": "15"}
        for t in (0, 1):
            self.assertEqual(ratelimit.login_ip_blocked("9.9.9.9", env, now=t), 0)
            ratelimit.record_login_failure_ip("9.9.9.9", now=t)
        self.assertGreater(ratelimit.login_ip_blocked("9.9.9.9", env, now=2), 0)
        lk = ratelimit.MemoryLockouts()
        for t in (0, 1, 2):
            self.assertEqual(lk.locked_for("u", now=t), 0)
            lk.failure("u", env, now=t)
        self.assertEqual(lk.locked_for("u", now=3), 15 * 60 - 1)
        self.assertEqual(lk.locked_for("u", now=2 + 15 * 60), 0)


class Sweeps(unittest.TestCase):
    def test_one_job_per_user_and_six_per_hour(self):
        tr = SweepTracker()
        a = tr.create("ana", "shared", "window")
        with self.assertRaises(SweepBusy):
            tr.create("ana", "shared", "window")                          # running/queued: one at a time
        tr._finish(a, "COMPLETED")
        for _ in range(5):
            tr._finish(tr.create("ana", "shared", "window"), "COMPLETED")
        with self.assertRaises(SweepRateLimited) as ctx:                  # 7th within the hour
            tr.create("ana", "shared", "window")
        self.assertGreater(ctx.exception.retry_after, 0)
        tr.create("ben", "shared", "window")                              # others unaffected
        src = (ROOT / "backend/routers/plan.py").read_text(encoding="utf-8")
        self.assertIn("raise HTTPException(429, str(exc)", src)


class Accounts(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(accounts.validate_username("Analyst.One"), "analyst.one")
        for bad in ("alice", "_timing_test", "ab", "a b", "x" * 41):
            with self.assertRaises(accounts.AccountError):
                accounts.validate_username(bad)
        accounts.validate_password("correct horse battery", "ana")
        for bad in ("short", "ana-is-my-password-ok", "aaaaaaaaaaaaaaaa", "Zq8#" + "é" * 35):   # 74 bytes
            with self.assertRaises(accounts.AccountError):
                accounts.validate_password(bad, "ana")

    def test_no_password_on_the_command_line(self):
        src = (ROOT / "backend/accounts.py").read_text(encoding="utf-8")
        self.assertIn("getpass.getpass", src)
        self.assertNotIn('add_argument("password"', src)
        old = (ROOT / "backend/create_user.py").read_text(encoding="utf-8")
        self.assertNotIn("alice", old)
        self.assertIn("_main([\"create\", sys.argv[1], \"--role\", role])", old)   # password prompted, never argv


# ---------------------------------------------------------------- login route (DB lockout after 014)
class FakeUsersConn:
    def __init__(self, password="correct horse battery", disabled=False):
        self.row = {"username": "ana", "password_hash": bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode(),
                    "role": "analyst", "disabled_at": datetime.now(timezone.utc) if disabled else None,
                    "failed_logins": 0, "locked_until": None}

    async def fetchval(self, sql, *a):
        return 1                                                          # migration 014 present

    async def fetchrow(self, sql, *a):
        return dict(self.row) if a[0] == "ana" else None

    async def execute(self, sql, *a):
        if "failed_logins + 1" in sql:
            n = self.row["failed_logins"] + 1
            if n >= a[1]:
                self.row.update(failed_logins=0, locked_until=datetime.now(timezone.utc) + a[2])
            else:
                self.row["failed_logins"] = n
        elif "failed_logins = 0" in sql:
            self.row.update(failed_logins=0, locked_until=None)


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class Req:
    def __init__(self, ip):
        self.client = type("C", (), {"host": ip})()


class LoginRoute(unittest.TestCase):
    def setUp(self):
        accounts._cols_cache.clear()
        ratelimit.login_failures_by_ip.clear()
        ratelimit.memory_lockouts._state.clear()

    def attempt(self, conn, user, pw, ip="10.0.0.1"):
        from fastapi import HTTPException
        from backend.routers import auth as r
        body = r.LoginRequest(username=user, password=pw)
        with mock.patch.object(r, "get_pool", return_value=Pool(conn)), \
             mock.patch.object(r, "log_action", mock.AsyncMock()), \
             mock.patch.dict(os.environ, {"JWT_SECRET": GOOD, "LOGIN_MAX_FAILURES": "3", "LOGIN_IP_MAX_PER_15MIN": "50"}):
            try:
                return 200, run(r.login(body, Req(ip)))
            except HTTPException as exc:
                return exc.status_code, exc.detail

    def test_lockout_after_failures_then_unlock_by_time(self):
        conn = FakeUsersConn()
        self.assertEqual([self.attempt(conn, "ana", "wrong-password-x")[0] for _ in range(3)], [401, 401, 401])
        code, detail = self.attempt(conn, "ana", "correct horse battery")
        self.assertEqual(code, 429)                                       # locked even with the right password
        self.assertIn("for this account", detail)
        conn.row["locked_until"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.assertEqual(self.attempt(conn, "ana", "correct horse battery")[0], 200)

    def test_unknown_and_disabled_users_look_the_same(self):
        same = {self.attempt(FakeUsersConn(), "nobody", "whatever-password")[1],
                self.attempt(FakeUsersConn(disabled=True), "ana", "correct horse battery")[1],
                self.attempt(FakeUsersConn(), "ana", "wrong-password-x")[1]}
        self.assertEqual(same, {"Invalid username or password"})

    def test_over_long_password_or_username_is_a_plain_401(self):
        conn = FakeUsersConn()
        for user, pw in (("ana", "p" * 100), ("nobody", "p" * 100), ("ana", "é" * 40), ("u" * 65, "whatever")):
            self.assertEqual(self.attempt(conn, user, pw), (401, "Invalid username or password"))
        self.assertEqual(conn.row["failed_logins"], 2)                     # counted against the account
        self.assertGreater(ratelimit.login_ip_blocked("10.0.0.1", {"LOGIN_IP_MAX_PER_15MIN": "4"}), 0)

    def test_over_long_password_through_the_app_is_401_not_500(self):
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.routers import auth as r
        with mock.patch.object(r, "get_pool", return_value=Pool(FakeUsersConn())),              mock.patch.dict(os.environ, {"LOGIN_IP_MAX_PER_15MIN": "50", "ENABLE_BACKGROUND_JOBS": "false",
                                          "JWT_SECRET": GOOD}):
            resp = TestClient(app, raise_server_exceptions=False).post(
                "/auth/login", json={"username": "nobody", "password": "p" * 100})
        self.assertEqual(resp.status_code, 401)
        self.assertNotIn("p" * 100, resp.text)

    def test_ip_throttle(self):
        for _ in range(3):
            ratelimit.record_login_failure_ip("10.9.9.9")
        with mock.patch.dict(os.environ, {"LOGIN_IP_MAX_PER_15MIN": "3"}):
            from fastapi import HTTPException
            from backend.routers import auth as r
            with self.assertRaises(HTTPException) as ctx:
                run(r.login(r.LoginRequest(username="ana", password="x"), Req("10.9.9.9")))
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIn("from this address", ctx.exception.detail)


class EdgeAndDeploy(unittest.TestCase):
    def test_caddy_headers(self):
        c = (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8")
        for h in ("Strict-Transport-Security", "Content-Security-Policy", "X-Content-Type-Options \"nosniff\"",
                  "frame-ancestors 'none'", "Referrer-Policy", "-Server", "respond @apidocs 404"):
            self.assertIn(h, c)

    def test_env_template_lists_every_variable_commented(self):
        ex = (ROOT / "deploy/.env.production.example").read_text(encoding="utf-8")
        compose = (ROOT / "deploy/docker-compose.prod.yml").read_text(encoding="utf-8")
        import re
        for var in set(re.findall(r"\$\{([A-Z_]+)", compose)) - {"EPHEMERIS_VERSION", "AGE_KEY_FILE"}:
            self.assertRegex(ex, rf"(?m)^{var}=", var)
        lines = ex.splitlines()
        for i, line in enumerate(lines):
            if re.match(r"^[A-Z_]+=", line):
                self.assertTrue(lines[i - 1].startswith("#") or re.match(r"^[A-Z_]+=", lines[i - 1]), line)
        for secret in ("POSTGRES_PASSWORD", "JWT_SECRET", "GEMINI_API_KEY"):
            self.assertRegex(ex, rf"(?m)^{secret}=$")                       # template carries no values

    def test_containers_are_non_root(self):
        self.assertIn("USER 10001:10001", (ROOT / "deploy/api.Dockerfile").read_text(encoding="utf-8"))
        self.assertIn("USER 10002:10002", (ROOT / "deploy/web.Dockerfile").read_text(encoding="utf-8"))
        compose = (ROOT / "deploy/docker-compose.prod.yml").read_text(encoding="utf-8")
        self.assertNotIn("5432:", compose)                                   # database never published
        self.assertIn("internal: true", compose)

    def test_legacy_routes_stay_410(self):
        from fastapi import HTTPException
        from backend.routers import plan
        with mock.patch.dict(os.environ, PROD):
            os.environ.pop(plan.LEGACY_TIERS_ENV, None)
            with self.assertRaises(HTTPException) as ctx:
                plan.require_legacy_tiers()
        self.assertEqual(ctx.exception.status_code, 410)


if __name__ == "__main__":
    unittest.main()
