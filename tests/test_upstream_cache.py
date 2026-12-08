"""S-06: public routes that call outside services are served from a 15-minute server cache, with the last good
value on failure and an env switch that turns outside calls off. Offline: upstreams are mocked."""
import asyncio
import os
import unittest
from unittest import mock

from fastapi import Response

from backend import upstream_cache as uc


def run(c):
    return asyncio.run(c)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class CacheCore(unittest.TestCase):
    def setUp(self):
        uc.clear()
        self.clock = Clock()
        self.calls = 0

    def fetcher(self, value=None, fail=False):
        async def f():
            self.calls += 1
            if fail:
                raise RuntimeError("upstream down")
            return value
        return f

    def get(self, f, **kw):
        return run(uc.get("k", f, now=self.clock, **kw))

    def test_one_outside_request_per_ttl(self):
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true", "PUBLIC_UPSTREAM_TTL_S": "900"}):
            self.assertEqual(self.get(self.fetcher("a"))[:2], ("a", "fresh"))
            for _ in range(50):                                    # 50 page views
                self.assertEqual(self.get(self.fetcher("b"))[:2], ("a", "cached"))
            self.assertEqual(self.calls, 1)
            self.clock.t += 901
            self.assertEqual(self.get(self.fetcher("b"))[:2], ("b", "fresh"))
            self.assertEqual(self.calls, 2)

    def test_last_good_on_failure_and_backoff(self):
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            self.get(self.fetcher("good"))
            self.clock.t += 1000
            data, state, at = self.get(self.fetcher(fail=True))
            self.assertEqual((data, state), ("good", "stale-cache"))
            self.assertIsNotNone(at)
            for _ in range(20):                                    # backing off: no request per view
                self.assertEqual(self.get(self.fetcher(fail=True))[1], "stale-cache")
            self.assertEqual(self.calls, 2)
            self.clock.t += uc.FAILURE_BACKOFF_S + 1
            self.assertEqual(self.get(self.fetcher("new"))[:2], ("new", "fresh"))

    def test_never_good_is_unavailable(self):
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            self.assertEqual(self.get(self.fetcher(fail=True)), (None, "unavailable", None))

    def test_switch_off_makes_no_request(self):
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "false"}):
            self.assertEqual(self.get(self.fetcher("x")), (None, "unavailable", None))
            self.assertEqual(self.get(self.fetcher("x"), outside=False)[:2], ("x", "fresh"))   # database: not switched
        self.assertEqual(self.calls, 1)

    def test_single_flight(self):
        async def slow():
            self.calls += 1
            await asyncio.sleep(0.05)
            return "v"

        async def many():
            return await asyncio.gather(*(uc.get("k", slow) for _ in range(20)))
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            out = run(many())
        self.assertEqual(self.calls, 1)
        self.assertTrue(all(d == "v" for d, _s, _a in out))

    def test_bounded(self):
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            for i in range(uc.MAX_KEYS + 50):
                run(uc.get(f"k{i}", self.fetcher(i)))
        self.assertEqual(len(uc._entries), uc.MAX_KEYS)


class Routes(unittest.TestCase):
    def setUp(self):
        uc.clear()

    def test_news_and_apod_cached_and_switchable(self):
        import backend.routers.public as public
        u = "https://apod.nasa.gov/apod/image/2611/galaxy.jpg"
        apod = {"title": "A", "url": u, "media_type": "image", "date": "2026-11-25", "explanation": "e"}
        news = {"results": [{"id": 1, "title": "t", "url": "https://x", "summary": "s"}]}
        fake = mock.AsyncMock(side_effect=lambda url, params: apod if "nasa" in url else news)
        with mock.patch.object(public, "_get_json", fake), mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            for _ in range(10):
                run(public.astronomy_picture_of_the_day(Response()))
                run(public.space_news(Response(), limit=6))
        self.assertEqual(fake.await_count, 2)
        uc.clear()
        fake.reset_mock()
        with mock.patch.object(public, "_get_json", fake), mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "false"}):
            r = Response()
            self.assertFalse(run(public.astronomy_picture_of_the_day(r))["available"])
            self.assertEqual(r.headers["X-Ephemeris-Fallback"], "unavailable")
            self.assertEqual(run(public.space_news(Response(), limit=6)), [])
        fake.assert_not_awaited()

    def test_news_falls_back_to_last_good(self):
        import backend.routers.public as public
        news = {"results": [{"id": 1, "title": "t", "url": "https://x"}]}
        with mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true", "PUBLIC_UPSTREAM_TTL_S": "1"}):
            with mock.patch.object(public, "_get_json", mock.AsyncMock(return_value=news)):
                first = run(public.space_news(Response(), limit=3))
            uc._entries["space-news:3"]["good_until"] = 0          # expire
            r = Response()
            with mock.patch.object(public, "_get_json", mock.AsyncMock(side_effect=TimeoutError())):
                self.assertEqual(run(public.space_news(r, limit=3)), first)
            self.assertEqual(r.headers["X-Ephemeris-Fallback"], "stale-cache")

    def test_weather_rounded_key_and_switch(self):
        from backend.plan import weather
        ok = weather.SiteWeatherResponse(site_id="s", latitude=28.6, longitude=-80.6, temperature_c=20.0,
                                         wind_speed_kmh=5.0, wind_direction_deg=90.0, weather_code=0, is_daytime=True)
        with mock.patch.object(weather, "fetch_site_weather_sync", return_value=ok) as f, \
             mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "true"}):
            for lat, lon in ((28.61, -80.61), (28.62, -80.58), (28.6, -80.6)):
                out = run(weather.fetch_site_weather("cape", lat, lon))
            self.assertEqual((f.call_count, out.site_id, out.temperature_c), (1, "cape", 20.0))
        uc.clear()
        with mock.patch.object(weather, "fetch_site_weather_sync", return_value=ok) as f, \
             mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "false"}):
            out = run(weather.fetch_site_weather("cape", 28.6, -80.6))
        f.assert_not_called()
        self.assertTrue(out.status.startswith("UNAVAILABLE"))

    def test_launches_cached_one_query_per_period(self):
        from backend.routers import launches
        q = mock.AsyncMock(return_value=[])
        with mock.patch.object(launches, "_query_upcoming", q), mock.patch.dict(os.environ, {"ENABLE_PUBLIC_UPSTREAM": "false"}):
            for _ in range(10):
                run(launches.upcoming_launches(Response(), limit=10))
        self.assertEqual(q.await_count, 1)                          # database query, not switched off


if __name__ == "__main__":
    unittest.main()
