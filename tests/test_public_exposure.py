"""Public routes never show analysts' names, audit events or case titles, and the public deployment collects no
e-mail addresses. Offline (no database: every refusal happens before a query)."""
import asyncio
import os
import time
import unittest
from unittest import mock

import jwt
from fastapi.testclient import TestClient

SECRET = "3f9a0c71be52d846" * 4


class PublicExposure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_system_logs_needs_a_login(self):
        r = self.client.get("/entities/stats/system_logs")
        self.assertEqual(r.status_code, 401)

    def test_subscriptions_are_off_in_production(self):
        with mock.patch.dict(os.environ, {"ENV": "production"}):
            r = self.client.post("/subscriptions/launches", json={"email": "a@b.example", "filter_type": "all"})
            self.assertEqual(r.status_code, 404)
            self.assertIn("not offered", r.json()["detail"])
            self.assertEqual(self.client.get("/subscriptions/confirm?token=x").status_code, 404)

    def test_public_alert_list_hides_analyst_names(self):
        from backend.routers import alerts
        row = {"severity": "high", "acknowledged_by": "ana", "closed_by": "ben"}

        class Conn:
            async def fetch(self, *a):
                return [row]

        class Pool:
            def acquire(self):
                class Ctx:
                    async def __aenter__(self):
                        return Conn()

                    async def __aexit__(self, *a):
                        return False
                return Ctx()
        token = jwt.encode({"sub": "ana", "role": "analyst", "exp": int(time.time()) + 60}, SECRET, algorithm="HS256")
        with mock.patch.object(alerts, "get_pool", return_value=Pool()), \
             mock.patch.object(alerts, "_shape", side_effect=lambda r: dict(r)):
            kw = dict(status=None, rule=None, min_severity="high", include_suppressed=False, hours=24, limit=10,
                      actor="x")
            req = lambda h: mock.Mock(headers=h)
            anon = asyncio.run(alerts.list_alerts(**kw, request=req({})))
            signed = asyncio.run(alerts.list_alerts(**kw, request=req({"authorization": "Bearer " + token})))
            forged = asyncio.run(alerts.list_alerts(**kw, request=req({"authorization": "Bearer not-a-token"})))
        self.assertEqual((anon[0]["acknowledged_by"], anon[0]["closed_by"]), (None, None))
        self.assertEqual((forged[0]["acknowledged_by"], forged[0]["closed_by"]), (None, None))
        self.assertEqual((signed[0]["acknowledged_by"], signed[0]["closed_by"]), ("ana", "ben"))


if __name__ == "__main__":
    unittest.main()
