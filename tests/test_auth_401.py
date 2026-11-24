"""Authentication: every protected route answers 401 (never 422) without a valid token, and every
/plan route is protected. Offline: FastAPI TestClient without lifespan (no DB, no background jobs);
authentication is resolved before any database access."""
import os
import re
import time
import unittest
from unittest import mock

import jwt
from fastapi.testclient import TestClient

SECRET = "test-secret-" + "x" * 40


def operations(app, predicate):
    """(method, concrete_path) for every OpenAPI operation matching predicate(path, op)."""
    out = []
    for path, item in app.openapi()["paths"].items():
        for method, op in item.items():
            if method in ("get", "post", "put", "patch", "delete") and predicate(path, op):
                out.append((method.upper(), re.sub(r"\{[^}]+\}", "1", path)))
    return out


def has_auth_header(op) -> bool:
    return any(p.get("in") == "header" and p.get("name", "").lower() == "authorization"
               for p in op.get("parameters", []))


class Auth401(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.app = app
        cls.client = TestClient(app, raise_server_exceptions=False)   # no `with`: lifespan (DB pool) not started

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def token(self, **claims):
        payload = {"sub": "tester", "role": "analyst", "iat": int(time.time()), "exp": int(time.time()) + 600}
        payload.update(claims)
        return jwt.encode(payload, SECRET, algorithm="HS256")

    def call(self, method, path, headers=None):
        return self.client.request(method, path, headers=headers or {}, content=b"{}")

    def test_every_plan_route_is_protected(self):
        plan_ops = operations(self.app, lambda p, op: p.startswith("/plan/"))
        self.assertGreaterEqual(len(plan_ops), 15)                  # machines, runs, pdfs, screens, oem, trajectories…
        for method, path in plan_ops:
            r = self.call(method, path)
            self.assertEqual(r.status_code, 401, f"{method} {path}: {r.status_code} {r.text[:120]}")
            self.assertEqual(r.headers.get("www-authenticate"), "Bearer", f"{method} {path}")

    def test_missing_header_is_401_not_422_everywhere(self):
        protected = operations(self.app, lambda p, op: has_auth_header(op))
        self.assertTrue(any(p.startswith("/assistant") for _, p in protected))
        self.assertTrue(any(p.startswith("/cases") for _, p in protected))
        self.assertTrue(any(p.startswith("/alerts") for _, p in protected))
        for method, path in protected:
            r = self.call(method, path)
            self.assertEqual(r.status_code, 401, f"{method} {path}: {r.status_code} {r.text[:120]}")

    def test_bad_tokens_are_401(self):
        cases = {
            "not bearer": {"Authorization": "Basic abc"},
            "garbage": {"Authorization": "Bearer not-a-jwt"},
            "expired": {"Authorization": "Bearer " + self.token(exp=int(time.time()) - 10)},
            "wrong secret": {"Authorization": "Bearer " + jwt.encode({"sub": "x", "role": "admin"}, "other-secret" + "y" * 40, algorithm="HS256")},
            "unknown role": {"Authorization": "Bearer " + self.token(role="guest")},
        }
        for name, headers in cases.items():
            r = self.call("POST", "/plan/oem/validate", headers)
            self.assertEqual(r.status_code, 401, name)

    def test_valid_analyst_token_passes(self):
        r = self.client.post("/plan/oem/validate", content=b"not an oem",
                             headers={"Authorization": "Bearer " + self.token(), "Content-Type": "text/plain"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["ok"])                           # reached the validator

    def test_public_routes_stay_public(self):
        r = self.client.get("/ingestion/scheduler")              # unauthenticated read-only state
        self.assertNotEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
