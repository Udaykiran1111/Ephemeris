"""Phase 3 (S3): deploy/smoke_test.py remote mode (--base-url) and the early per-user sweep refusal. Offline."""
import asyncio
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import httpx

from deploy import smoke_test as st


class FakeServer:
    def __init__(self):
        self.seen: list[tuple[str, str, bool]] = []
        self.apod = 0
        self.ip = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path, auth = req.url.path, "authorization" in req.headers
        self.seen.append((req.method, path, auth))
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "db": "ok"})
        if path == "/health/status":
            return httpx.Response(200, text="ephemeris OK | db ok | ingestion OK | scheduler off | monitors off\n")
        if req.method == "OPTIONS":
            o = req.headers.get("origin")
            return httpx.Response(200, headers={"access-control-allow-origin": o} if o == "https://localhost" else {})
        if path == "/public/apod":
            self.apod += 1
            return httpx.Response(429 if self.apod > 30 else 200, json={}, headers={"retry-after": "5"})
        if path == "/ingestion/status":
            self.ip += 1
            return httpx.Response(429 if self.ip > 600 else 200, json={}, headers={"retry-after": "5"})
        if path in ("/docs", "/redoc", "/openapi.json"):
            return httpx.Response(404)
        return httpx.Response(401, json={"detail": "Not authenticated"})


class RemoteMode(unittest.TestCase):
    def setUp(self):
        st.results.clear()

    def run_remote(self, argv, server):
        c = httpx.Client(base_url="http://test", transport=httpx.MockTransport(server))
        return st.remote_main(argv, client=c, password="x")

    def test_read_only_mode_never_logs_in_or_writes(self):
        srv = FakeServer()
        code = self.run_remote(["--base-url", "http://127.0.0.1:8020", "--api-prefix", "", "--origin",
                                "https://localhost", "--no-edge", "--expect-scheduler", "off"], srv)
        self.assertEqual(code, 0, [r for r in st.results if not r[1]])
        writes = [(m, p) for m, p, _a in srv.seen if m not in ("GET", "OPTIONS")]
        self.assertTrue(all(p in ("/assistant/ask", "/alerts/1/acknowledge") for _m, p in writes), writes)
        self.assertFalse(any(a for _m, _p, a in srv.seen))                 # no token was ever sent
        self.assertNotIn("/auth/login", [p for _m, p, _a in srv.seen if _m == "POST"])

    def test_skip_limits_and_prefix(self):
        srv = FakeServer()
        self.run_remote(["--base-url", "https://x.example", "--api-prefix", "api", "--no-edge", "--skip-limits"], srv)
        self.assertTrue(all(p.startswith("/api/") for _m, p, _a in srv.seen), srv.seen[:3])
        self.assertFalse(any(p.endswith("/ingestion/status") for _m, p, _a in srv.seen))

    def test_argument_rules(self):
        with self.assertRaises(SystemExit):
            st.parse_remote_args(["--base-url", "http://x", "--allow-writes"])         # needs --user
        with self.assertRaises(SystemExit):
            st.parse_remote_args(["--base-url", "http://x", "--lockout"])               # needs --allow-writes
        self.assertEqual(st.parse_remote_args(["--base-url", "https://a.example/"]).origin, "https://a.example")

    def test_eight_hour_check_widens_the_declared_window(self):
        src = (st.ROOT / "deploy/smoke_test.py").read_text(encoding="utf-8")
        self.assertEqual(src.count('"valid_liftoff_window_utc": {**w, "end"'), 2)  # both modes
        self.assertGreaterEqual(src.count('.get("status") or "").lower()'), 3)


class EarlyBusyRefusal(unittest.TestCase):
    def test_tracker_busy(self):
        from backend.plan.sweep_jobs import SweepTracker
        tr = SweepTracker()
        self.assertFalse(tr.busy("ana"))
        tr.create("ana", "shared", "window")
        self.assertTrue(tr.busy("ana"))
        self.assertFalse(tr.busy("ben"))

    def test_second_sweep_refused_before_the_catalogue_load(self):
        from fastapi import HTTPException
        from backend.routers import plan
        doc = json.loads((st.ROOT / "testpack/v2/v2_valid_550km_2h.json").read_text(encoding="utf-8"))
        load = mock.AsyncMock(side_effect=AssertionError("catalogue loaded for a refused request"))
        busy = mock.Mock(return_value=True)
        with mock.patch.object(plan, "_load_screen_inputs", load), mock.patch.object(plan, "_actor", return_value="ana"), \
             mock.patch("backend.plan.sweep_jobs.tracker.busy", busy):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(plan._start_v2_job("x", doc, datetime(2026, 12, 7, tzinfo=timezone.utc),
                                               datetime(2026, 12, 7, 1, tzinfo=timezone.utc), "window", "Bearer t"))
        self.assertEqual(ctx.exception.status_code, 409)
        load.assert_not_awaited()
        busy.assert_called_once_with("ana")


if __name__ == "__main__":
    unittest.main()
