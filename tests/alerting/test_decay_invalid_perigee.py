"""Decay rule ignores physically impossible perigees (Step 8b-2; alert 403425 case)."""
import asyncio
import unittest
from datetime import datetime, timezone

from backend.anomaly import check_orbit_decay_and_maneuvers, perigees_physically_valid


class _Conn:
    def __init__(self, rows):
        self.rows = rows
        self.inserts = []

    async def fetch(self, sql, *args):
        return self.rows

    async def fetchval(self, sql, *args):
        return None  # no cooldown hit

    async def execute(self, sql, *args):
        if "INSERT INTO alerts" in sql:
            self.inserts.append(args)


def _row(prev_per, curr_per, entity_id=26464):
    return {
        "entity_id": entity_id, "norad_id": 26464, "days_elapsed": 2.0,
        "curr_inc": 90.0, "prev_inc": 90.0,                      # no inclination change
        "curr_perigee": curr_per, "prev_perigee": prev_per,
        "curr_epoch": datetime(2026, 8, 26, tzinfo=timezone.utc),
        # decay pair (2026-12-06): the newest set vs the newest set >= 12 h older
        "entity_name": "TEST OBJECT", "entity_decay_date": None, "curr_tle_history_id": 2,
        "decay_prev_tle_history_id": 1, "decay_prev_epoch": datetime(2026, 8, 24, tzinfo=timezone.utc),
        "decay_prev_perigee": prev_per, "decay_days_elapsed": 2.0,
    }


class InvalidPerigee(unittest.TestCase):
    def test_helper(self):
        self.assertTrue(perigees_physically_valid(150.0, 0.0))
        self.assertFalse(perigees_physically_valid(-101.5))
        self.assertFalse(perigees_physically_valid(120.0, -0.1))
        self.assertFalse(perigees_physically_valid(None))

    def test_negative_perigee_writes_no_decay_alert(self):
        conn = _Conn([_row(-87.2, -101.5)])            # the CLUSTER II-FM8 pattern
        self.assertEqual(asyncio.run(check_orbit_decay_and_maneuvers(conn)), 0)
        conn = _Conn([_row(150.0, -20.0)])             # crosses into impossible
        self.assertEqual(asyncio.run(check_orbit_decay_and_maneuvers(conn)), 0)
        self.assertEqual(conn.inserts, [])

    def test_real_reentry_still_alerts(self):
        conn = _Conn([_row(180.0, 150.0)])              # 15 km/day, perigee 150 km
        self.assertEqual(asyncio.run(check_orbit_decay_and_maneuvers(conn)), 1)


if __name__ == "__main__":
    unittest.main()
