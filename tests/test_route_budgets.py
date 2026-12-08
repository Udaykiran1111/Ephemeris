"""S-07: CPU-heavy and outside-service public routes have per-IP budgets much smaller than the general 600/min."""
import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import ratelimit

ON = {"RATE_LIMITS_ENABLED": "true"}


class Budgets(unittest.TestCase):
    def setUp(self):
        ratelimit.requests_window.clear()

    def test_paths_map_to_budgets(self):
        cases = {"/entities/positions/bulk": ("positions", 60), "/entities/positions/compact": ("positions", 60),
                 "/entities/12/orbit_details": ("orbit", 12), "/entities/norad/25544/orbit_details": ("orbit", 12),
                 "/lookangle/overhead": ("lookangle", 30), "/reports/situation": ("pdf", 10),
                 "/plan/pdf/plan": ("pdf", 10), "/public/apod": ("upstream", 30), "/public/space-news": ("upstream", 30),
                 "/mission/weather": ("upstream", 30), "/launches/upcoming": ("upstream", 30), "/plan/trajectories": ("upload", 20),
                 "/plan/v2/sweeps": ("upload", 20), "/plan/oem/validate": ("upload", 20)}
        for path, want in cases.items():
            self.assertEqual(ratelimit.route_budget(path, {}), want, path)
        for path in ("/entities/12", "/entities/12/history", "/alerts", "/catalog/counts", "/health"):
            self.assertIsNone(ratelimit.route_budget(path, {}), path)
        for _n, _p, _e, default in ratelimit.ROUTE_BUDGETS:
            self.assertLessEqual(default * 10, 600)                        # at least 10x stricter than general

    def test_orbit_details_429_after_budget_per_ip_only(self):
        p = "/entities/norad/25544/orbit_details"
        got = [ratelimit.check_request(p, "1.1.1.1", None, ON, now=100.0 + i) for i in range(13)]
        self.assertEqual(got[:12], [0] * 12)
        self.assertGreater(got[12], 0)
        self.assertEqual(ratelimit.check_request(p, "2.2.2.2", None, ON, now=113.0), 0)          # other IP
        self.assertEqual(ratelimit.check_request("/entities/12", "1.1.1.1", None, ON, now=113.0), 0)  # other route
        self.assertEqual(ratelimit.check_request(p, "1.1.1.1", None, ON, now=161.0), 0)          # window moved on

    def test_env_override_and_off_on_laptop(self):
        env = {**ON, "RATE_LIMIT_PDF_PER_MIN": "2"}
        got = [ratelimit.check_request("/reports/alerts", "3.3.3.3", None, env, now=1.0) for _ in range(3)]
        self.assertEqual([g > 0 for g in got], [False, False, True])
        self.assertEqual(ratelimit.check_request("/reports/alerts", "3.3.3.3", None, {}, now=1.0), 0)

    def test_scrubber_rate_fits_positions_budget(self):
        got = [ratelimit.check_request("/entities/positions/bulk", "4.4.4.4", None, ON, now=500.0 + i) for i in range(60)]
        self.assertEqual(set(got), {0})                                     # one request per second for a minute

    def test_app_answers_429_with_retry_after(self):
        with mock.patch.dict(os.environ, {**ON, "RATE_LIMIT_UPSTREAM_PER_MIN": "1", "ENABLE_PUBLIC_UPSTREAM": "false",
                                          "ENABLE_BACKGROUND_JOBS": "false", "JWT_SECRET": "3f9a0c71be52d846" * 4}):
            from backend.main import app
            c = TestClient(app, raise_server_exceptions=False)
            self.assertEqual(c.get("/public/apod").status_code, 200)
            r = c.get("/public/apod")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)


if __name__ == "__main__":
    unittest.main()
