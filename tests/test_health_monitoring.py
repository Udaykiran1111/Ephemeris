"""Item 7: /health pings the database; /health/status is one keyword-checkable line; host scripts exist."""
import asyncio
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from backend import health

ROOT = Path(__file__).resolve().parent.parent


class FakeConn:
    def __init__(self, sched=(True, None), monitors=False, broken=False):
        self.sched, self.monitors, self.broken = sched, monitors, broken

    async def fetchval(self, sql, *a):
        if self.broken:
            raise OSError("down")
        if "SELECT 1" in sql:
            return 1
        if "monitor_control" in sql:
            return self.monitors

    async def fetchrow(self, sql, *a):
        return {"enabled": self.sched[0], "halted_at": self.sched[1]}


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        pool = self

        class Ctx:
            async def __aenter__(self):
                return pool.conn

            async def __aexit__(self, *a):
                return False
        return Ctx()


def line(conn, ing="OK", env=None):
    st = {"state": ing, "last_success_at": datetime(2026, 12, 6, 5, 5, tzinfo=timezone.utc)}
    with mock.patch("pipeline.status.get_ingestion_status", mock.AsyncMock(return_value=st)), \
         mock.patch.dict(os.environ, env or {}, clear=False):
        return asyncio.run(health.status_line(FakePool(conn)))


class StatusLine(unittest.TestCase):
    def test_ok_line(self):
        level, text = line(FakeConn(), env={"EPHEMERIS_SCHEDULER_ENABLED": "true", "EPHEMERIS_MONITORS_ENABLED": "false"})
        self.assertEqual(level, "OK")
        self.assertEqual(text, "ephemeris OK | db ok | ingestion OK, last success 2026-12-06 05:05Z | scheduler on | monitors off")

    def test_halt_warns_and_stale_while_on_fails(self):
        self.assertEqual(line(FakeConn(sched=(True, datetime.now(timezone.utc))))[0], "WARN")
        self.assertEqual(line(FakeConn(), ing="STALE", env={"EPHEMERIS_SCHEDULER_ENABLED": "true"})[0], "FAIL")
        self.assertEqual(line(FakeConn(), ing="STALE", env={"EPHEMERIS_SCHEDULER_ENABLED": "false"})[0], "WARN")

    def test_db_down(self):
        self.assertEqual(line(FakeConn(broken=True)), ("FAIL", "ephemeris FAIL | db unreachable"))


class HostSide(unittest.TestCase):
    def test_log_rotation_and_timers(self):
        self.assertIn('"max-size": "10m"', (ROOT / "deploy/docker-daemon.json").read_text(encoding="utf-8"))
        self.assertIn("max-size", (ROOT / "deploy/docker-compose.prod.yml").read_text(encoding="utf-8"))
        self.assertIn("OnCalendar=hourly", (ROOT / "deploy/systemd/ephemeris-disk-alert.timer").read_text(encoding="utf-8"))
        for f in ("disk_alert.sh", "status.sh"):
            self.assertNotIn(b"\r\n", (ROOT / "deploy" / f).read_bytes())


if __name__ == "__main__":
    unittest.main()
