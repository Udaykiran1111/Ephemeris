"""Step 11: shared positions computation, cache warm-up, public timeouts/fallbacks, alert-monitor honesty.
Offline: no DB, no network (upstream calls and the positions computation are patched)."""
import asyncio
import os
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import httpx
from fastapi import Response

import backend.routers.entities as ent
import backend.routers.launches as launches
import backend.routers.public as public
from backend.routers.alerts import ALL_TIME_HOURS, MONITOR_QUIET_AFTER, monitor_status


def run(coro):
    return asyncio.run(coro)


class SharedComputation(unittest.TestCase):
    def setUp(self):
        self.calls = []

        async def slow_impl(**kw):
            self.calls.append(kw)
            await asyncio.sleep(0.05)
            body = json.dumps([{"filter": kw["filter"], "n": len(self.calls)}]).encode()
            return Response(content=body, media_type="application/json")
        self.p1 = mock.patch.object(ent, "_bulk_positions_impl", side_effect=slow_impl)
        self.p2 = mock.patch("backend.audit.log_action", mock.AsyncMock())
        self.p1.start()
        self.p2.start()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()

    def call(self, filter="active", limit=20000):
        return ent.get_bulk_positions(object_type=None, filter=filter, limit=limit, q=None, at=None, actor="t")

    def test_identical_concurrent_requests_share_one_computation(self):
        async def both():
            return await asyncio.gather(self.call(), self.call(), self.call())
        a, b, c = run(both())
        self.assertEqual(len(self.calls), 1)                       # one computation for three requests
        self.assertEqual(a.body, b.body)
        self.assertEqual(b.body, c.body)
        joined = [r for r in (a, b, c) if r.headers.get("x-shared-computation") == "joined"]
        self.assertEqual(len(joined), 2)
        self.assertEqual(ent._INFLIGHT, {})                         # nothing left behind

    def test_different_keys_are_computed_separately(self):
        async def both():
            return await asyncio.gather(self.call("active"), self.call("in_orbit"))
        run(both())
        self.assertEqual(sorted(c["filter"] for c in self.calls), ["active", "in_orbit"])

    def test_leader_failure_reaches_followers_and_is_not_cached(self):
        async def boom(**kw):
            await asyncio.sleep(0.02)
            raise RuntimeError("db down")
        with mock.patch.object(ent, "_bulk_positions_impl", side_effect=boom):
            async def both():
                return await asyncio.gather(self.call(), self.call(), return_exceptions=True)
            res = run(both())
        self.assertTrue(all(isinstance(r, RuntimeError) for r in res))
        self.assertEqual(ent._INFLIGHT, {})
        run(self.call())                                            # next request computes again
        self.assertEqual(len(self.calls), 1)


class WarmUp(unittest.TestCase):
    def test_warms_both_global_views_and_never_raises(self):
        seen = []

        async def fake(**kw):
            seen.append((kw["filter"], kw["limit"], kw["actor"]))
            if kw["filter"] == "in_orbit":
                raise RuntimeError("db not ready")
            return Response(content=b"[]", media_type="application/json")
        with mock.patch.object(ent, "_bulk_positions_impl", side_effect=fake), \
             mock.patch("backend.audit.log_action", mock.AsyncMock()):
            run(ent.warm_positions_cache())                         # failure is logged, not raised
        self.assertEqual(seen, [("active", 20000, "system:cache-warm"), ("in_orbit", 20000, "system:cache-warm"),
                                ("active", 5000, "system:cache-warm")])


def _expire_all():
    """Simulate the 15-min cache period and the failure back-off passing (S-06 server cache)."""
    from backend import upstream_cache
    for e in upstream_cache._entries.values():
        e["good_until"], e["retry_at"] = 0.0, None


class PublicFallbacks(unittest.TestCase):
    def setUp(self):
        from backend import upstream_cache
        upstream_cache.clear()
        self._env = mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"})
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_total_deadline_covers_slow_connect_plus_read(self):
        import time as _t

        async def slow_fetch(url, params):
            await asyncio.sleep(5)                       # e.g. slow connect followed by a slow read
        with mock.patch.object(public, "UPSTREAM_TIMEOUT_S", 0.2), mock.patch.object(public, "_fetch", side_effect=slow_fetch):
            t0 = _t.perf_counter()
            body = run(public.astronomy_picture_of_the_day(Response()))
            elapsed = _t.perf_counter() - t0
        self.assertEqual(body["available"], False)
        self.assertLess(elapsed, 1.0)

    def test_upstream_timeout_is_three_seconds(self):
        self.assertEqual(public.UPSTREAM_TIMEOUT_S, 3.0)
        self.assertEqual(launches.QUERY_TIMEOUT_S, 3.0)

    def test_news_unavailable_then_last_good(self):
        r1 = Response()
        with mock.patch.object(public, "_get_json", side_effect=httpx.ConnectTimeout("slow")):
            self.assertEqual(run(public.space_news(r1, limit=6)), [])
        self.assertEqual(r1.headers["x-ephemeris-fallback"], "unavailable")
        _expire_all()
        good = {"results": [{"id": 1, "title": "T", "summary": "S", "url": "u", "image_url": None,
                             "news_site": "x", "published_at": "2026-11-25"}]}
        with mock.patch.object(public, "_get_json", mock.AsyncMock(return_value=good)):
            fresh = run(public.space_news(Response(), limit=6))
        _expire_all()
        r3 = Response()
        with mock.patch.object(public, "_get_json", side_effect=httpx.HTTPStatusError("500", request=None, response=None)):
            self.assertEqual(run(public.space_news(r3, limit=6)), fresh)
        self.assertEqual(r3.headers["x-ephemeris-fallback"], "stale-cache")
        self.assertIn("x-ephemeris-fetched-at", r3.headers)

    def test_apod_fallback_is_clean_not_placeholder(self):
        r = Response()
        with mock.patch.object(public, "_get_json", side_effect=httpx.ReadTimeout("slow")):
            body = run(public.astronomy_picture_of_the_day(r))
        self.assertEqual(body["available"], False)
        self.assertNotIn("url", body)                               # no stand-in picture
        self.assertEqual(r.headers["x-ephemeris-fallback"], "unavailable")
        _expire_all()
        with mock.patch.object(public, "_get_json", mock.AsyncMock(return_value={"title": "Nebula", "url": "https://apod.nasa.gov/apod/image/2611/x.jpg",
                                                                                  "media_type": "image", "date": "2026-11-25",
                                                                                  "explanation": "E"})):
            good = run(public.astronomy_picture_of_the_day(Response()))
        _expire_all()
        r2 = Response()
        with mock.patch.object(public, "_get_json", side_effect=httpx.ReadTimeout("slow")):
            self.assertEqual(run(public.astronomy_picture_of_the_day(r2)), good)
        self.assertEqual(r2.headers["x-ephemeris-fallback"], "stale-cache")

    def test_launches_query_timeout_falls_back(self):

        async def slow(limit):
            await asyncio.sleep(1)
            return []
        with mock.patch.object(launches, "QUERY_TIMEOUT_S", 0.05), mock.patch.object(launches, "_query_upcoming", side_effect=slow):
            r = Response()
            self.assertEqual(run(launches.upcoming_launches(r, limit=6)), [])
        self.assertEqual(r.headers["x-ephemeris-fallback"], "unavailable")
        _expire_all()
        rows = [{"id": 1, "launch_library_id": "a", "name": "L", "provider": None, "vehicle": None, "net": None,
                 "status": None, "pad_location": None, "entity_id": None}]
        with mock.patch.object(launches, "_query_upcoming", mock.AsyncMock(return_value=rows)):
            run(launches.upcoming_launches(Response(), limit=6))
        _expire_all()
        with mock.patch.object(launches, "QUERY_TIMEOUT_S", 0.05), mock.patch.object(launches, "_query_upcoming", side_effect=slow):
            r2 = Response()
            self.assertEqual(run(launches.upcoming_launches(r2, limit=6)), rows)
        self.assertEqual(r2.headers["x-ephemeris-fallback"], "stale-cache")


class MonitorHonesty(unittest.TestCase):
    NOW = datetime(2026, 11, 25, 6, 0, tzinfo=timezone.utc)

    def test_quiet_and_not_running_is_inactive_with_the_date(self):
        s = monitor_status(datetime(2026, 10, 19, 14, 0, tzinfo=timezone.utc), False, self.NOW)
        self.assertTrue(s["inactive"])
        self.assertIn("Alert monitors inactive since 2026-10-19", s["message"])
        self.assertIn("an absence of alerts does not mean there is no risk", s["message"])

    def test_recent_alert_is_not_inactive(self):
        s = monitor_status(self.NOW - timedelta(hours=47), False, self.NOW)
        self.assertFalse(s["inactive"])
        self.assertIsNone(s["message"])
        self.assertEqual(MONITOR_QUIET_AFTER, timedelta(hours=48))

    def test_running_but_quiet_and_never(self):
        s = monitor_status(self.NOW - timedelta(days=5), True, self.NOW)
        self.assertTrue(s["inactive"])
        self.assertIn("running but no alert produced since", s["message"])
        s = monitor_status(None, False, self.NOW)
        self.assertTrue(s["inactive"])
        self.assertIn("never produced", s["message"])

    def test_newest_alert_counts_only_risk_monitor_rules(self):
        import backend.routers.alerts as al
        self.assertNotIn("catalog_gap", al.MONITORED_RULES)
        self.assertEqual(set(al.MONITORED_RULES), {"orbit_decay_anomaly", "maneuver_detected",
                                                   "conjunction_risk", "co_orbital_proximity"})
        self.assertIn("synthetic_test_data", al.NEWEST_MONITOR_ALERT_SQL)

        class Conn:
            async def fetchval(self, sql, *args):
                if "to_regclass" in sql:               # migration 013 not applied: no monitor ledger
                    return False
                self.sql, self.args = sql, args
                return datetime(2026, 10, 19, 14, 0, tzinfo=timezone.utc)
        conn = Conn()

        class Pool:
            def acquire(self):
                class Ctx:
                    async def __aenter__(self_):
                        return conn

                    async def __aexit__(self_, *a):
                        return False
                return Ctx()

        class Req:
            class app:
                class state:
                    pass
        with mock.patch.object(al, "get_pool", return_value=Pool()):
            out = run(al.get_monitor_status(Req()))
        self.assertEqual(conn.args[0], list(al.MONITORED_RULES))
        self.assertFalse(out["monitors_running"])
        self.assertIn("inactive since 2026-10-19", out["message"])

    def test_alerts_route_accepts_all_time(self):
        from backend.main import app
        params = app.openapi()["paths"]["/alerts"]["get"]["parameters"]
        hours = next(p for p in params if p["name"] == "hours")
        self.assertEqual(hours["schema"]["maximum"], ALL_TIME_HOURS)


if __name__ == "__main__":
    unittest.main()
