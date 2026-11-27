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
        base = {j.name: {"at": ago(1), "ok": True} for j in sch.JOBS}
        for k, v in kw.items():
            base[k] = None if v is None else {"at": v, "ok": True}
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
        self.recovery_updates = []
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
        if "DISTINCT ON (f.feed_group)" in sql:
            latest = {}
            for r in self.runs:
                if r["stage"] == "fetch" and (r["feed_group"] not in latest
                                              or r["started_at"] >= latest[r["feed_group"]]["started_at"]):
                    latest[r["feed_group"]] = r
            return [{"feed_group": g, "at": f["started_at"], "fetch_status": f["status"],
                     "http_status": f.get("http_status"),
                     "normalized": any(n["run_id"] == f["run_id"] and n["stage"] == "normalize"
                                       and n["status"] == "success" for n in self.runs),
                     "write_incomplete": any(n["run_id"] == f["run_id"] and n["stage"] == "normalize"
                                             and n["status"] in ("failed", "running") for n in self.runs)}
                    for g, f in latest.items()]
        if "WHERE status = 'running' AND started_at <" in sql:
            cutoff = a[0]
            return [{k: r.get(k) for k in ("id", "run_id", "stage", "feed_group", "status", "started_at")}
                    for r in self.runs if r["status"] == "running" and r["started_at"] < cutoff]
        if sql.lstrip().startswith("UPDATE ingestion_runs") and "RETURNING id" in sql:
            ids, now, message, cutoff = a
            done = []
            for r in self.runs:
                if r["id"] in ids and r["status"] == "running" and r["started_at"] < cutoff:   # same guard as SQL
                    r.update(status="failed", finished_at=now, message=message)
                    done.append({"id": r["id"]})
            self.recovery_updates.append(done)
            return done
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


def stuck_run(conn, group="active", minutes_ago=40, status="running", stage="normalize", run_id="r-stuck",
              with_fetch=True):
    """Append a killed run: fetch + validate succeeded, normalize left 'running' (the 2026-11-24 case)."""
    started = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    rows = []
    if with_fetch:
        rows += [("fetch", "success"), ("validate", "success")]
    rows.append((stage, status))
    for st, s in rows:
        conn.runs.append({"id": len(conn.runs) + 1, "run_id": run_id, "stage": st, "source": "celestrak",
                          "feed_group": group, "element_format": "OMM", "request_url": None, "status": s,
                          "started_at": started, "finished_at": None if s == "running" else started,
                          "http_status": 200 if st == "fetch" else None, "records_valid": None})
    return started


class StuckRunRecovery(unittest.TestCase):
    def test_dry_run_lists_but_changes_nothing(self):
        conn = SchedConn()
        stuck_run(conn)
        res = asyncio.run(sch.recover_stuck_runs(conn, datetime.now(timezone.utc), apply=False))
        self.assertEqual([r["stage"] for r in res["rows"]], ["normalize"])
        self.assertFalse(res["applied"])
        self.assertEqual(conn.runs[-1]["status"], "running")
        self.assertEqual(conn.recovery_updates, [])

    def test_only_old_running_rows_are_marked_failed(self):
        conn = SchedConn()
        stuck_run(conn, minutes_ago=40, run_id="old")
        stuck_run(conn, group="planet", minutes_ago=10, run_id="young")        # possibly still in progress
        res = asyncio.run(sch.recover_stuck_runs(conn, datetime.now(timezone.utc), apply=True))
        by_run = {(r["run_id"], r["stage"]): r for r in conn.runs}
        self.assertEqual(by_run[("old", "normalize")]["status"], "failed")
        self.assertIn("interrupted", by_run[("old", "normalize")]["message"])
        self.assertEqual(by_run[("young", "normalize")]["status"], "running")   # under 30 min: untouched
        self.assertEqual(by_run[("old", "fetch")]["status"], "success")         # completed stages untouched
        self.assertEqual(res["updated_ids"], [by_run[("old", "normalize")]["id"]])

    def test_guard_skips_a_row_that_finished_meanwhile(self):
        conn = SchedConn()
        stuck_run(conn)
        listed = asyncio.run(sch.find_stuck_runs(conn, datetime.now(timezone.utc)))
        conn.runs[-1]["status"] = "success"                                     # finished between list and update
        orig = sch.find_stuck_runs

        async def stale_listing(c, now):
            return listed
        sch.find_stuck_runs = stale_listing
        try:
            res = asyncio.run(sch.recover_stuck_runs(conn, datetime.now(timezone.utc), apply=True))
        finally:
            sch.find_stuck_runs = orig
        self.assertEqual(res["updated_ids"], [])
        self.assertEqual(conn.runs[-1]["status"], "success")

    def test_failed_run_is_never_a_success_and_retries_after_2h_not_3h(self):
        conn = SchedConn()
        started = stuck_run(conn, minutes_ago=40)
        asyncio.run(sch.recover_stuck_runs(conn, datetime.now(timezone.utc), apply=True))
        last = asyncio.run(sch.last_attempts(conn))["active"]
        self.assertFalse(last["ok"])
        self.assertEqual(sch.next_due(sch.JOBS[0], last), started + sch.MIN_GAP)        # 2 h, not 3 h
        ok = {"at": started, "ok": True}
        self.assertEqual(sch.next_due(sch.JOBS[0], ok), started + timedelta(hours=3))  # completed: 3 h
        from pipeline.status import evaluate_status
        failed_only = {}                                         # status reads only successful normalize stages
        self.assertEqual(evaluate_status(failed_only, [], datetime.now(timezone.utc))["state"], "STALE")

    def test_enabled_tick_recovers_then_runs_after_the_min_gap(self):
        conn = SchedConn()
        stuck_run(conn, minutes_ago=125)                         # killed 2 h 5 min ago
        http = FakeHttp(403, "GP data has not updated since your last successful download")
        res = tick(conn, http)
        self.assertEqual(res["recovered_stuck_runs"]["updated_ids"], [3])
        self.assertEqual((res["action"], res["job"]), ("run", "active"))  # not held back until 3 h
        self.assertEqual(len(http.calls), 1)
        self.assertEqual(conn.state["last_tick_result"]["recovered_stuck_run_ids"], [3])

    def test_recent_killed_run_does_not_block_but_respects_min_gap(self):
        conn = SchedConn()
        stuck_run(conn, minutes_ago=45)
        http = FakeHttp(200, "[]")
        res = tick(conn, http)
        self.assertEqual(res["recovered_stuck_runs"]["updated_ids"], [3])   # recovered…
        self.assertNotEqual(res.get("job"), "active")                       # …but < 2 h since the attempt
        self.assertTrue(all("GROUP=active" not in c["url"] for c in http.calls))

    def test_paused_scheduler_does_not_recover_or_request(self):
        conn = SchedConn(enabled=False)
        stuck_run(conn)
        http = FakeHttp(200, "[]")
        self.assertEqual(tick(conn, http)["action"], "disabled")
        self.assertEqual(conn.runs[-1]["status"], "running")
        self.assertEqual((http.calls, conn.recovery_updates), ([], []))


if __name__ == "__main__":
    unittest.main()


class DatabaseUnreachable(unittest.TestCase):
    """A tick that cannot reach the database prints one line and exits 3: no traceback, no request."""

    def test_short_message_and_exit_code(self):
        import contextlib
        import io
        from unittest import mock

        async def refuse(*a, **k):
            raise ConnectionRefusedError("[WinError 1225] connect call failed ('127.0.0.1', 5435)")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("asyncpg.connect", refuse), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = asyncio.run(sch._main(["--once"]))
        self.assertEqual(code, sch.EXIT_DB_UNREACHABLE)
        line = out.getvalue().strip()
        self.assertEqual(len(line.splitlines()), 1)
        self.assertIn("database unreachable (ConnectionRefusedError)", line)
        self.assertNotIn("Traceback", out.getvalue() + err.getvalue())
        self.assertNotIn("5435", line)                     # no connection parameters echoed
