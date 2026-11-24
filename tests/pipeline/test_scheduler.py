"""Controlled ingestion scheduler: switches, intervals, one request per tick, stop/halt rules,
pipeline-only, never touches alerts. Offline (fake HTTP + fake DB)."""
import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone

from pipeline import scheduler as sch
from tests.fakes import FakeHttp, FakeLedgerConn

NOW = datetime(2026, 11, 25, 6, 0, tzinfo=timezone.utc)
ON = {sch.ENV_SWITCH: "true"}


def ago(hours):
    return NOW - timedelta(hours=hours)


class Plan(unittest.TestCase):
    def last(self, **kw):
        base = {j.name: ago(1) for j in sch.JOBS}
        base.update(kw)
        return base

    def test_both_switches_required_and_default_off(self):
        row = {"enabled": True, "halted_at": None}
        self.assertEqual(sch.plan_tick(NOW, self.last(), env_on=False, db_row=row)["action"], "disabled")
        self.assertEqual(sch.plan_tick(NOW, self.last(), env_on=True, db_row={"enabled": False})["action"], "disabled")
        self.assertEqual(sch.plan_tick(NOW, self.last(), env_on=True, db_row=None)["action"], "disabled")
        self.assertFalse(sch.env_enabled({}))
        self.assertFalse(sch.env_enabled({sch.ENV_SWITCH: "1"}))           # only the literal 'true'

    def test_halt_blocks_everything(self):
        d = sch.plan_tick(NOW, self.last(active=ago(10)), env_on=True,
                          db_row={"enabled": True, "halted_at": ago(1), "halted_reason": "HTTP 429"})
        self.assertEqual((d["action"], d["reason"]), ("halted", "HTTP 429"))

    def test_active_every_3h_never_within_2h(self):
        row = {"enabled": True}
        self.assertEqual(sch.plan_tick(NOW, self.last(active=ago(2.9)), env_on=True, db_row=row)["action"], "idle")
        d = sch.plan_tick(NOW, self.last(active=ago(3.0)), env_on=True, db_row=row)
        self.assertEqual((d["action"], d["job"]), ("run", "active"))
        self.assertGreaterEqual(sch.next_due(sch.JOBS[0], ago(0)) - NOW, sch.MIN_GAP)

    def test_daily_jobs_and_priority(self):
        row = {"enabled": True}
        d = sch.plan_tick(NOW, self.last(planet=ago(30), satcat=ago(25)), env_on=True, db_row=row)
        self.assertEqual(d["job"], "planet")                                 # most overdue daily job
        d = sch.plan_tick(NOW, self.last(active=None, planet=ago(30)), env_on=True, db_row=row)
        self.assertEqual(d["job"], "active")                                 # active always first
        self.assertEqual(sch.plan_tick(NOW, self.last(planet=ago(23)), env_on=True, db_row=row)["action"], "idle")


class SchedConn(FakeLedgerConn):
    """Ledger fake + scheduler row; fails the test if any SQL mentions alerts."""
    def __init__(self, enabled=True, **kw):
        super().__init__(**kw)
        self.state = {"enabled": enabled, "halted_at": None, "halted_reason": None,
                      "last_tick_at": None, "last_tick_result": {}}

    def _guard(self, sql):
        assert "alerts" not in sql.lower(), f"scheduler touched alerts: {sql[:80]}"

    async def fetchval(self, sql, *a):
        self._guard(sql)
        if "ingestion_scheduler" in sql:
            return True
        if "SELECT http_status FROM ingestion_runs" in sql:
            fetches = [r for r in self.runs if r["stage"] == "fetch" and r["feed_group"] == a[0]]
            return fetches[-1].get("http_status") if fetches else None
        return await super().fetchval(sql, *a)

    async def fetchrow(self, sql, *a):
        self._guard(sql)
        if "FROM ingestion_scheduler" in sql:
            return dict(self.state)
        return await super().fetchrow(sql, *a)

    async def fetch(self, sql, *a):
        self._guard(sql)
        if "GROUP BY feed_group" in sql:
            out = {}
            for r in self.runs:
                if r["stage"] == "fetch":
                    out[r["feed_group"]] = max(out.get(r["feed_group"], r["started_at"]), r["started_at"])
            return [{"feed_group": g, "last": t} for g, t in out.items()]
        return await super().fetch(sql, *a)

    async def execute(self, sql, *a):
        self._guard(sql)
        if "UPDATE ingestion_scheduler" in sql:
            now, result, halt = a
            self.state["last_tick_at"] = now
            self.state["last_tick_result"] = json.loads(result)
            if halt:
                self.state["halted_at"], self.state["halted_reason"] = now, halt
            return "UPDATE 1"
        return await super().execute(sql, *a)


def tick(conn, http, environ=ON):
    return asyncio.run(sch.run_tick(conn, http, now=datetime.now(timezone.utc), environ=environ))


class Tick(unittest.TestCase):
    def test_disabled_makes_no_request_and_no_ledger_row(self):
        conn, http = SchedConn(enabled=True), FakeHttp(200, "[]")
        self.assertEqual(tick(conn, http, environ={})["action"], "disabled")
        conn2 = SchedConn(enabled=False)
        self.assertEqual(tick(conn2, http)["action"], "disabled")
        self.assertEqual(http.calls, [])
        self.assertEqual(conn.runs + conn2.runs, [])

    def test_one_request_per_tick_through_the_pipeline(self):
        conn, http = SchedConn(), FakeHttp(403, "GP data has not updated since your last successful download")
        res = tick(conn, http)
        self.assertEqual((res["job"], len(http.calls)), ("active", 1))
        self.assertIn("GROUP=active", http.calls[0]["url"])
        self.assertIn("Ephemeris/", http.calls[0]["headers"]["User-Agent"])
        self.assertFalse(res["stopped"])                                      # 'not updated' 403 is normal
        self.assertEqual([r["stage"] for r in conn.runs], ["fetch"])
        self.assertEqual(conn.state["last_tick_result"]["job"], "active")

    def test_429_and_other_403_halt_and_are_recorded(self):
        for status, body in ((429, "Too Many Requests"), (403, "Forbidden")):
            conn, http = SchedConn(), FakeHttp(status, body)
            res = tick(conn, http)
            self.assertTrue(res["stopped"] and res["halted"], status)
            self.assertEqual(len(http.calls), 1)                              # no retry
            self.assertEqual(conn.runs[0]["status"], "http_error")
            self.assertIn(f"HTTP {status}", conn.state["halted_reason"])
            self.assertEqual(tick(conn, FakeHttp(200, "[]"))["action"], "halted")   # stays halted

    def test_5xx_stops_without_halting(self):
        conn, http = SchedConn(), FakeHttp(503, "Service Unavailable")
        res = tick(conn, http)
        self.assertTrue(res["stopped"])
        self.assertFalse(res["halted"])
        self.assertIsNone(conn.state["halted_at"])
        self.assertEqual(len(http.calls), 1)

    def test_never_uses_legacy_loaders(self):
        import pathlib
        src = pathlib.Path(sch.__file__).read_text(encoding="utf-8")
        for legacy in ("ingestion.satcat_bulk", "ingestion.main", "celestrak_client", "refresh_satcat_database"):
            self.assertNotIn(legacy, src)


if __name__ == "__main__":
    unittest.main()
