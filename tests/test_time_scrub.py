"""Time scrubber backend (Step 8c): ±48 h cap, 60-s buckets, bucket-keyed cache. Offline."""
import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException

from backend.time_scrub import ScrubCache, ScrubTimeError, resolve_scrub_time

NOW = datetime(2026, 11, 24, 12, 0, 30, tzinfo=timezone.utc)


class Resolve(unittest.TestCase):
    def test_live_and_bucketing(self):
        self.assertIsNone(resolve_scrub_time(None, NOW))
        b = resolve_scrub_time(NOW + timedelta(hours=3, seconds=59), NOW)
        self.assertEqual(b, datetime(2026, 11, 24, 15, 1, 0, tzinfo=timezone.utc))
        # Two requests inside the same minute share a bucket.
        self.assertEqual(resolve_scrub_time(NOW + timedelta(seconds=5), NOW),
                         resolve_scrub_time(NOW + timedelta(seconds=25), NOW))

    def test_cap_and_naive_rejected(self):
        self.assertIsNotNone(resolve_scrub_time(NOW - timedelta(hours=48), NOW))
        with self.assertRaises(ScrubTimeError):
            resolve_scrub_time(NOW + timedelta(hours=48, minutes=1), NOW)
        with self.assertRaises(ScrubTimeError):
            resolve_scrub_time(NOW - timedelta(days=3), NOW)
        with self.assertRaises(ScrubTimeError):
            resolve_scrub_time(datetime(2026, 11, 24, 13, 0), NOW)

    def test_cache_lru_and_ttl(self):
        c = ScrubCache(max_entries=2, ttl_sec=10)
        c.put(("a",), b"1", 1, 0.0)
        c.put(("b",), b"2", 1, 0.0)
        c.get(("a",), 1.0)                      # a becomes most recent
        c.put(("c",), b"3", 1, 1.0)             # evicts b
        self.assertIsNone(c.get(("b",), 1.0))
        self.assertEqual(c.get(("a",), 1.0)[0], b"1")
        self.assertIsNone(c.get(("a",), 20.0))  # expired


class _Conn:
    def __init__(self):
        self.fetches = 0

    async def fetch(self, sql, *args):
        self.fetches += 1
        return [{"entity_id": 1, "norad_id": 25544, "name": "ISS (ZARYA)", "object_type": "payload",
                 "line1": "x", "line2": "y", "element_format": "TLE", "omm": None, "metadata": {}}]


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return pool.conn

            async def __aexit__(self, *a):
                return False
        return _Ctx()


class Endpoint(unittest.TestCase):
    def setUp(self):
        import backend.routers.entities as ent
        self.ent = ent
        ent._SCRUB_CACHE = ScrubCache()
        self.conn = _Conn()
        self.times = []

        def fake_propagate(records, at_time):
            self.times.append(at_time)
            return [{"entity_id": 1, "norad_id": 25544, "name": "ISS (ZARYA)", "object_type": "payload",
                     "computed_at": at_time}]
        self.patches = [
            mock.patch.object(ent, "get_pool", return_value=_Pool(self.conn)),
            mock.patch.object(ent, "propagate_positions_vectorized", side_effect=fake_propagate),
            mock.patch("backend.audit.log_action", mock.AsyncMock()),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def call(self, at):
        return asyncio.run(self.ent.get_bulk_positions(object_type=None, filter="active", limit=10, q=None,
                                                       at=at, actor="t"))

    def test_scrubbed_request_uses_bucket_time_and_cache(self):
        at = datetime.now(timezone.utc) + timedelta(hours=6)
        r1 = self.call(at)
        r2 = self.call(at + timedelta(seconds=1) if at.second < 58 else at)
        bucket = resolve_scrub_time(at, datetime.now(timezone.utc))
        self.assertEqual(self.times, [bucket])                 # propagated once, at the bucket start
        self.assertEqual(r1.headers["X-Scrub-Cache"], "miss")
        self.assertEqual(r2.headers["X-Scrub-Cache"], "hit")
        self.assertEqual(r1.headers["X-Propagated-At"], bucket.isoformat())
        self.assertEqual(json.loads(r1.body)[0]["computed_at"], bucket.isoformat())
        self.assertEqual(self.conn.fetches, 1)

    def test_out_of_range_is_422(self):
        with self.assertRaises(HTTPException) as cm:
            self.call(datetime.now(timezone.utc) + timedelta(hours=49))
        self.assertEqual(cm.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
