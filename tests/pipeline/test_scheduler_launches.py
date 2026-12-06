"""Step 17: CelesTrak per-launch jobs in the scheduler. Offline (fake HTTP + fake ledger).

Owner rules (2026-11-27): one launch per tick via gp.php?INTDES=<yyyy-nnn>&FORMAT=json; 1999-025 last;
re-fetch a launch only after 72 h; stop everything on any 403 or 429; no retry within 2 h of a failure;
shared scope only; honest User-Agent; TLS checks never disabled; own kill switch, default off."""
import asyncio
import inspect
import json
import pathlib
import unittest
from datetime import datetime, timedelta, timezone

from pipeline import celestrak_omm, normalize_omm, run as pipeline_run
from pipeline import scheduler as sch
from tests.fakes import FakeHttp
from tests.pipeline.test_pipeline import omm
from tests.pipeline.test_scheduler import SchedConn

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
ON = {sch.ENV_SWITCH: "true", sch.LAUNCH_ENV_SWITCH: "true"}
ROW = {"enabled": True, "halted_at": None}
LAUNCHES = [j.name for j in sch.LAUNCH_JOBS]
NOT_UPDATED = "GP data has not updated since your last successful download of INTDES=2022-151 at ..."


def ago(hours, now=NOW):
    return now - timedelta(hours=hours)


def fresh(now=NOW, **kw):
    """Every non-launch job completed 1 h ago (not due); launches never attempted unless given."""
    base = {j.name: ({"at": ago(1, now), "ok": True} if j.kind != "launch" else None) for j in sch.JOBS}
    base.update(kw)
    return base


class Definition(unittest.TestCase):
    def test_fifteen_launches_in_plan_order_with_1999_025_last(self):
        self.assertEqual(len(sch.LAUNCH_JOBS), 15)
        self.assertEqual(LAUNCHES[0], "intdes:2022-151")
        self.assertEqual(LAUNCHES[-1], "intdes:1999-025")
        self.assertEqual(len(set(LAUNCHES)), 15)
        for j in sch.LAUNCH_JOBS:
            self.assertEqual((j.kind, j.every), ("launch", timedelta(hours=72)))

    def test_existing_jobs_unchanged(self):
        self.assertEqual([(j.name, j.every.total_seconds() / 3600) for j in sch.JOBS if j.kind != "launch"],
                         [("active", 3), ("fengyun-1c-debris", 24), ("cosmos-2251-debris", 24),
                          ("iridium-33-debris", 24), ("planet", 24), ("satcat", 24)])

    def test_launch_url_is_strict(self):
        self.assertEqual(celestrak_omm.feed_url("intdes:2022-151"),
                         "https://celestrak.org/NORAD/elements/gp.php?INTDES=2022-151&FORMAT=json")
        for bad in ("2022-151A", "22-151", "2022-15", "2022-1512", "2022-151&GROUP=active", "", "1899-001"):
            with self.assertRaises(ValueError, msg=bad):
                celestrak_omm.feed_url("intdes:" + bad)
        self.assertEqual(celestrak_omm.feed_url("active"),
                         "https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=json")

    def test_shared_scope_only(self):
        self.assertEqual(inspect.signature(normalize_omm.write_validated).parameters["source"].default, "celestrak")
        src = inspect.getsource(pipeline_run.run_group)
        self.assertIn("write_validated(conn, report.valid, stats=write_stats)", src)   # no source override
        self.assertNotIn("spacetrack", inspect.getsource(sch).lower())

    def test_tls_never_disabled_and_honest_user_agent(self):
        root = pathlib.Path(sch.__file__).parent
        for f in root.glob("*.py"):
            text = f.read_text(encoding="utf-8").replace(" ", "")
            self.assertNotIn("verify=False", text, f.name)
        self.assertIn("httpx.AsyncClient()", pathlib.Path(sch.__file__).read_text(encoding="utf-8"))
        self.assertTrue(celestrak_omm.USER_AGENT.startswith("Ephemeris/"))
        self.assertNotIn("Mozilla", celestrak_omm.USER_AGENT)


class Plan(unittest.TestCase):
    def plan(self, last, now=NOW, **kw):
        kw.setdefault("launches_on", True)
        return sch.plan_tick(now, last, env_on=True, db_row=ROW, **kw)

    def test_switch_off_by_default(self):
        d = sch.plan_tick(NOW, fresh(), env_on=True, db_row=ROW)
        self.assertEqual((d["action"], d["launches_enabled"]), ("idle", False))
        self.assertFalse(sch.launches_enabled({}))
        self.assertFalse(sch.launches_enabled({sch.LAUNCH_ENV_SWITCH: "1"}))
        d = sch.plan_tick(NOW, fresh(), env_on=True, db_row=ROW, only_launches=True)
        self.assertEqual(d["action"], "disabled")
        self.assertIn(sch.LAUNCH_ENV_SWITCH, d["reason"])

    def test_first_launch_when_nothing_else_is_due(self):
        d = self.plan(fresh())
        self.assertEqual((d["action"], d["job"], d["kind"]), ("run", "intdes:2022-151", "launch"))

    def test_other_jobs_keep_priority(self):
        self.assertEqual(self.plan(fresh(active={"at": ago(3), "ok": True}))["job"], "active")
        self.assertEqual(self.plan(fresh(planet={"at": ago(25), "ok": True}))["job"], "planet")

    def test_launches_only_never_picks_another_feed(self):
        d = self.plan(fresh(active={"at": ago(5), "ok": True}), only_launches=True)
        self.assertEqual(d["job"], "intdes:2022-151")
        done = fresh(active={"at": ago(5), "ok": True}, **{n: {"at": ago(1), "ok": True} for n in LAUNCHES})
        self.assertEqual(self.plan(done, only_launches=True)["action"], "idle")

    def test_refetch_only_after_72h(self):
        last = fresh(**{n: {"at": ago(71.9), "ok": True} for n in LAUNCHES})
        self.assertEqual(self.plan(last)["action"], "idle")
        last = fresh(**{n: {"at": ago(72), "ok": True} for n in LAUNCHES})
        self.assertEqual(self.plan(last)["job"], "intdes:2022-151")

    def test_failure_pauses_all_launches_for_2h(self):
        last = fresh(**{"intdes:2022-151": {"at": ago(1.9), "ok": False}})
        d = self.plan(last)
        self.assertEqual(d["action"], "idle")
        self.assertIn("launches paused until", d["reason"])
        self.assertEqual(self.plan(last, only_launches=True)["action"], "idle")
        last = fresh(**{"intdes:2022-151": {"at": ago(2.0), "ok": False}})
        self.assertEqual(self.plan(last)["job"], "intdes:2024-140")       # never-attempted launches first

    def test_failure_does_not_block_other_feeds(self):
        last = fresh(active={"at": ago(3), "ok": True}, **{"intdes:2022-151": {"at": ago(0.5), "ok": False}})
        self.assertEqual(self.plan(last)["job"], "active")

    def test_first_pass_order_then_idle_then_72h(self):
        last, order, t, others = fresh(), [], NOW, 0
        while len(order) < 15 and t < NOW + timedelta(hours=24):
            d = self.plan(last, now=t)
            if d["action"] == "run":
                (order.append(d["job"]) if d["kind"] == "launch" else None)
                others += d["kind"] != "launch"                     # 'active' interleaves when it is due
                last[d["job"]] = {"at": t, "ok": True}
            t += timedelta(minutes=30)
        self.assertEqual(order, LAUNCHES)
        self.assertGreater(others, 0)
        d = self.plan(last, now=t, only_launches=True)
        self.assertEqual(d["action"], "idle")
        self.assertEqual(self.plan(last, now=NOW + timedelta(hours=72), only_launches=True)["job"],
                         "intdes:2022-151")


def launch_conn(now):
    """Scheduler fake where every non-launch job completed 1 h before `now`."""
    conn = SchedConn()
    for j in sch.JOBS:
        if j.kind == "launch":
            continue
        rid = f"r-{j.name}"
        for stage in ("fetch", "validate", "normalize"):
            # ids kept apart from the fake's own counter (which starts at 1)
            conn.runs.append({"id": 10_000 + len(conn.runs), "run_id": rid, "stage": stage, "source": "celestrak",
                              "feed_group": j.name, "element_format": "OMM", "request_url": None,
                              "status": "success", "started_at": now - timedelta(hours=1),
                              "finished_at": now - timedelta(hours=1), "http_status": 200 if stage == "fetch" else None,
                              "records_valid": 1})
    return conn


def tick(conn, http, now, environ=ON, only_launches=False):
    return asyncio.run(sch.run_tick(conn, http, now=now, environ=environ, only_launches=only_launches))


class Tick(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)            # the fake ledger stamps rows with the real clock
        self.conn = launch_conn(self.now)

    def launch_rows(self):
        return [r for r in self.conn.runs if str(r["feed_group"]).startswith("intdes:")]

    def test_one_launch_request_through_the_pipeline(self):
        http = FakeHttp(200, json.dumps([omm(OBJECT_ID="2022-151A")]))
        res = tick(self.conn, http, self.now, only_launches=True)
        self.assertEqual((res["job"], res["kind"], len(http.calls)), ("intdes:2022-151", "launch", 1))
        self.assertEqual(http.calls[0]["url"],
                         "https://celestrak.org/NORAD/elements/gp.php?INTDES=2022-151&FORMAT=json")
        self.assertEqual(http.calls[0]["headers"]["User-Agent"], celestrak_omm.USER_AGENT)
        self.assertEqual([(r["stage"], r["status"]) for r in self.launch_rows()],
                         [("fetch", "success"), ("validate", "success"), ("normalize", "success")])
        self.assertEqual(len(self.conn.tle_rows), 1)
        self.assertFalse(res["stopped"] or res["halted"])
        # completed: the same launch is not due again for 72 h; the next tick takes the next launch
        res2 = tick(self.conn, FakeHttp(200, "[]"), self.now + timedelta(minutes=30))
        self.assertEqual(res2["job"], "intdes:2024-140")

    def test_any_403_or_429_halts_everything(self):
        for status, body in ((403, NOT_UPDATED), (403, "Forbidden"), (429, "Too Many Requests")):
            conn, http = launch_conn(self.now), FakeHttp(status, body)
            res = tick(conn, http, self.now, only_launches=True)
            self.assertTrue(res["stopped"] and res["halted"], (status, body))
            self.assertEqual(len(http.calls), 1)                       # no retry
            self.assertIn(f"HTTP {status} on 'intdes:2022-151'", conn.state["halted_reason"])
            later = FakeHttp(200, "[]")
            self.assertEqual(tick(conn, later, self.now + timedelta(hours=3))["action"], "halted")
            self.assertEqual(later.calls, [])                          # nothing else runs either

    def test_network_failure_pauses_launches_2h_without_halting(self):
        http = FakeHttp(exc=ConnectionError("hotspot dropped"))
        res = tick(self.conn, http, self.now, only_launches=True)
        self.assertTrue(res["stopped"])
        self.assertFalse(res["halted"])
        quiet = FakeHttp(200, "[]")
        res = tick(self.conn, quiet, self.now + timedelta(minutes=119))
        self.assertEqual((res["action"], quiet.calls), ("idle", []))
        res = tick(self.conn, quiet, self.now + timedelta(hours=2, minutes=1), only_launches=True)
        self.assertEqual(res["job"], "intdes:2024-140")             # never-attempted launches come first
        self.assertEqual(len(quiet.calls), 1)

    def test_5xx_stops_without_halting(self):
        res = tick(self.conn, FakeHttp(503, "Service Unavailable"), self.now, only_launches=True)
        self.assertTrue(res["stopped"])
        self.assertFalse(res["halted"])

    def test_empty_answer_counts_for_72h(self):
        tick(self.conn, FakeHttp(200, "[]"), self.now, only_launches=True)
        last = asyncio.run(sch.last_attempts(self.conn))["intdes:2022-151"]
        self.assertTrue(last["ok"])
        self.assertEqual(sch.next_due(sch.LAUNCH_JOBS[0], last) - last["at"], timedelta(hours=72))

    def test_group_not_updated_403_still_normal(self):
        """The existing group rule is unchanged: 'not updated' on 'active' does not halt."""
        conn = SchedConn()
        res = tick(conn, FakeHttp(403, "GP data has not updated since your last successful download"),
                   datetime.now(timezone.utc))
        self.assertEqual(res["job"], "active")
        self.assertFalse(res["halted"])


if __name__ == "__main__":
    unittest.main()
