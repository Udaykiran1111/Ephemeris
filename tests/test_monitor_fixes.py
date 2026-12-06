"""Alert-monitor fixes before they are ever switched on (2026-12-06). Offline.

a) decay: newest set vs the newest set >= 12 h older; constellations, decayed objects and perigees >= 1,000 km
   excluded. b) decay and maneuver alerts carry "TLE-based screening, not operational" (maneuver keeps
   "Experimental") in the API, UI and PDF. c) `python -m backend.monitors --once`: env + DB kill switches, lock,
   ledger row, exit codes; the API never starts monitors. d) footer: active (run in the last 24 h) vs inactive."""
import asyncio
import inspect
import re
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend import anomaly, monitors
from backend.alerting.severity import EXPERIMENTAL_MANEUVER_LABEL, SCREENING_LABEL, classify
from backend.catalog_stats import CONSTELLATION_PATTERN
from backend.routers.alerts import ACTIVE_FOOTER, monitor_status

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def pair(name="TEST OBJECT", prev_per=300.0, curr_per=280.0, days=2.0, decay_date=None, has_prev=True):
    return {"entity_id": 7, "norad_id": 70000, "entity_name": name, "entity_decay_date": decay_date,
            "days_elapsed": 0.1, "curr_inc": 51.6, "prev_inc": 51.6,
            "curr_perigee": curr_per, "prev_perigee": curr_per, "curr_epoch": NOW,
            "curr_tle_history_id": 2, "decay_prev_tle_history_id": 1 if has_prev else None,
            "decay_prev_epoch": NOW - timedelta(days=days) if has_prev else None,
            "decay_prev_perigee": prev_per if has_prev else None, "decay_days_elapsed": days if has_prev else None}


class Conn:
    def __init__(self, rows):
        self.rows, self.inserts = rows, []

    async def fetch(self, sql, *args):
        self.sql, self.args = sql, args
        return self.rows

    async def fetchval(self, sql, *args):
        return None                                   # no cooldown hit

    async def execute(self, sql, *args):
        if "INSERT INTO alerts" in sql:
            self.inserts.append(args)


def decay_run(*rows):
    conn, stats = Conn(list(rows)), {}
    n = asyncio.run(anomaly.check_orbit_decay_and_maneuvers(conn, stats=stats))
    return n, stats, conn


class DecayRules(unittest.TestCase):
    def test_real_low_perigee_decay_still_alerts(self):
        n, st, conn = decay_run(pair(prev_per=300.0, curr_per=280.0, days=2.0))     # 10 km/day
        self.assertEqual((n, st["decay_written"]), (1, 1))
        detail = conn.inserts[0][3]
        self.assertIn('"min_gap_hours": 12.0', detail)
        self.assertIn('"prev_epoch"', detail)

    def test_constellations_are_excluded(self):
        for name in ("STARLINK-31415", "ONEWEB-0012", "KUIPER-00502", "QIANFAN-12", "HULIANWANG DIGUI-01", "IRIDIUM 180"):
            n, st, _ = decay_run(pair(name=name))
            self.assertEqual((n, st["decay_excluded_constellation"]), (0, 1), name)
        self.assertIs(anomaly.CONSTELLATION_PATTERN, CONSTELLATION_PATTERN)          # one definition

    def test_decayed_objects_are_excluded(self):
        n, st, _ = decay_run(pair(decay_date=date(2026, 12, 1)))
        self.assertEqual((n, st["decay_excluded_decayed"]), (0, 1))
        n, st, _ = decay_run(pair(decay_date=date(2027, 1, 1)))          # predicted, not yet: still checked
        self.assertEqual(n, 1)

    def test_needs_a_set_at_least_12_h_older(self):
        n, st, _ = decay_run(pair(has_prev=False))
        self.assertEqual((n, st["decay_no_set_12h_older"]), (0, 1))
        sql = anomaly.ANOMALY_PAIRS_SQL
        self.assertIn("r.epoch <= l.epoch - make_interval(secs => $2 * 3600.0)", sql)
        self.assertEqual(anomaly.DECAY_MIN_GAP_HOURS, 12.0)

    def test_high_perigee_is_not_drag_decay(self):
        n, st, _ = decay_run(pair(prev_per=36000.0, curr_per=35800.0, days=1.0))
        self.assertEqual((n, st["decay_excluded_high_perigee"]), (0, 1))

    def test_maneuver_rule_unchanged(self):
        row = pair(has_prev=False)
        row.update(prev_inc=51.0, curr_inc=51.6, days_elapsed=1.0)      # 0.6 deg/day, > 1 h apart
        n, st, _ = decay_run(row)
        self.assertEqual(st["maneuver_written"], 1)
        row.update(days_elapsed=3000 / 86400)                            # < 1 h apart: never
        n, st, _ = decay_run(row)
        self.assertEqual(st["maneuver_written"], 0)

    def test_maneuver_skips_constellations_and_decayed(self):
        for kw, key in ((dict(name="STARLINK-1007"), "maneuver_excluded_constellation"),
                        (dict(name="IRIDIUM 106"), "maneuver_excluded_constellation"),
                        (dict(decay_date=date(2026, 12, 1)), "maneuver_excluded_decayed")):
            row = pair(has_prev=False, **kw)
            row.update(prev_inc=51.0, curr_inc=51.6, days_elapsed=1.0)
            n, st, _ = decay_run(row)
            self.assertEqual((n, st["maneuver_written"], st[key]), (0, 0, 1), kw)
        self.assertTrue(classify("maneuver_detected", 0.5).experimental)        # still "Experimental"

    def test_production_call_is_unchanged_without_as_of(self):
        conn = Conn([])
        asyncio.run(anomaly.check_orbit_decay_and_maneuvers(conn))
        self.assertEqual(conn.args, (None, 12.0))                        # as_of None -> now()
        self.assertIn("$1::timestamptz IS NULL OR", anomaly.ANOMALY_PAIRS_SQL)


class Labels(unittest.TestCase):
    def test_decay_and_maneuver_labels(self):
        self.assertEqual(classify("orbit_decay_anomaly", 10.0, {"curr_perigee_km": 150.0}).label, SCREENING_LABEL)
        self.assertEqual(classify("orbit_decay_anomaly", 10.0, {"curr_perigee_km": 450.0}).label, SCREENING_LABEL)
        self.assertEqual(classify("orbit_decay_anomaly", 10.0, {}).label, SCREENING_LABEL)
        m = classify("maneuver_detected", 0.5)
        self.assertTrue(m.label.startswith("TLE-based screening, not operational. "))
        self.assertIn(EXPERIMENTAL_MANEUVER_LABEL, m.label)
        self.assertTrue(m.experimental)

    def test_api_ui_and_pdf_show_them(self):
        from backend.routers import alerts
        self.assertIn('d["label"] = sev.label', inspect.getsource(alerts))
        panel = (ROOT / "frontend/src/components/AlertsPanel.tsx").read_text(encoding="utf-8")
        self.assertIn("{a.label && <div", panel)
        self.assertIn("All alerts (conjunction, proximity, decay, maneuver) are TLE-based screening, not operational", panel)
        pdf = (ROOT / "backend/alert_report.py").read_text(encoding="utf-8")
        self.assertIn('elif rule == "orbit_decay_anomaly":', pdf)
        self.assertIn("MANEUVER_LABEL + \". Two-element-set", pdf)


class FakeMonitorConn:
    def __init__(self, installed=True, db_on=True, lock_free=True, last=None):
        self.installed, self.db_on, self.lock_free, self.last = installed, db_on, lock_free, last or {}
        self.ledger, self.unlocked = [], False

    async def fetchval(self, sql, *args):
        if sql == monitors.INSTALLED_SQL:
            return self.installed
        if "monitor_control" in sql:
            return self.db_on
        if "pg_try_advisory_lock" in sql:
            return self.lock_free
        if sql == monitors.LAST_JOB_SQL:
            return self.last.get(args[0])
        if "INSERT INTO monitor_runs" in sql:
            self.ledger.append({"status": "running"})
            return len(self.ledger)
        if "pg_views" in sql or "count(*) FROM tle_history" in sql:   # data_scope.initialise
            return 2 if "pg_views" in sql else 0
        raise AssertionError(sql[:60])

    async def execute(self, sql, *args):
        if "pg_advisory_unlock" in sql:
            self.unlocked = True
        elif "UPDATE monitor_runs" in sql:
            self.ledger[-1]["status"] = re.search(r"status = '(\w+)'", sql).group(1)
            self.ledger[-1]["args"] = args


def once(conn, env="true", jobs=None, **kw):
    saved = dict(monitors.JOBS)
    if jobs is not None:
        monitors.JOBS.update(jobs)
    try:
        return asyncio.run(monitors.run_once(conn, environ={monitors.ENV_SWITCH: env}, now=NOW, log=lambda *_: None, **kw))
    finally:
        monitors.JOBS.clear()
        monitors.JOBS.update(saved)


async def _ok(conn):
    return {"written": 3}


async def _boom(conn):
    raise RuntimeError("db went away")


class Runner(unittest.TestCase):
    JOBS = {"anomaly": _ok, "conjunction": _ok}

    def test_kill_switches_and_install_check(self):
        self.assertEqual(once(FakeMonitorConn(), env="false"), monitors.EXIT_OK)
        self.assertEqual(once(FakeMonitorConn(installed=False)), monitors.EXIT_NOT_INSTALLED)
        c = FakeMonitorConn(db_on=False)
        self.assertEqual(once(c), monitors.EXIT_OK)
        self.assertEqual(c.ledger, [])

    def test_lock_prevents_overlap(self):
        c = FakeMonitorConn(lock_free=False)
        self.assertEqual(once(c, jobs=self.JOBS), monitors.EXIT_LOCKED)
        self.assertEqual(c.ledger, [])

    def test_success_writes_one_ledger_row_and_unlocks(self):
        c = FakeMonitorConn()
        self.assertEqual(once(c, jobs=self.JOBS), monitors.EXIT_OK)
        self.assertEqual([r["status"] for r in c.ledger], ["success"])
        self.assertEqual(c.ledger[0]["args"][1:3], (["anomaly", "conjunction"], 6))
        self.assertTrue(c.unlocked)

    def test_failure_is_recorded_with_exit_1(self):
        c = FakeMonitorConn()
        self.assertEqual(once(c, jobs={"anomaly": _boom, "conjunction": _ok}), monitors.EXIT_FAILED)
        self.assertEqual(c.ledger[0]["status"], "failed")
        self.assertIn("db went away", c.ledger[0]["args"][3])
        self.assertTrue(c.unlocked)

    def test_due_intervals(self):
        last = {"anomaly": NOW - timedelta(hours=11), "conjunction": NOW - timedelta(hours=7)}
        self.assertEqual(monitors.due_jobs(last, NOW, only=None, force=False), ["conjunction"])
        self.assertEqual(monitors.due_jobs(last, NOW, only=None, force=True), ["anomaly", "conjunction"])
        self.assertEqual(monitors.due_jobs({}, NOW, only="anomaly", force=False), ["anomaly"])
        c = FakeMonitorConn(last={"anomaly": NOW - timedelta(hours=1), "conjunction": NOW - timedelta(hours=1)})
        self.assertEqual(once(c, jobs=self.JOBS), monitors.EXIT_OK)
        self.assertEqual(c.ledger[0]["status"], "skipped")

    def test_api_never_starts_monitors(self):
        src = (ROOT / "backend/main.py").read_text(encoding="utf-8")
        self.assertNotIn("create_task(run_anomaly_background_loop", src)
        self.assertNotIn("create_task(run_conjunction_background_loop", src)
        self.assertIn("python -m backend.monitors --once", src)

    def test_migration_013_is_additive_and_created_disabled(self):
        up = (ROOT / "db/migrations/013_monitor_runs.sql").read_text(encoding="utf-8")
        self.assertIn("INSERT INTO monitor_control (id, enabled) VALUES (1, false);", up)
        for word in ("ALTER TABLE", "DROP ", "UPDATE ", "DELETE "):
            self.assertNotIn(word, up)
        down = (ROOT / "db/migrations/013_monitor_runs.down.sql").read_text(encoding="utf-8")
        self.assertIn("monitor_runs has rows", down)


class Footer(unittest.TestCase):
    def test_active_when_a_run_finished_in_the_last_24_h(self):
        s = monitor_status(NOW - timedelta(days=3), True, NOW,
                           {"finished_at": NOW - timedelta(hours=5), "alerts_written": 34})
        self.assertTrue(s["active"])
        self.assertFalse(s["inactive"])
        self.assertEqual(s["active_message"], "Automated alerts: TLE-based screening, not operational; "
                                              "no collision probability; last run 2026-12-06 07:00 UTC.")
        self.assertEqual(ACTIVE_FOOTER.format(when="X"), s["active_message"].replace("2026-12-06 07:00", "X"))

    def test_inactive_banner_otherwise(self):
        for last in (None, {"finished_at": NOW - timedelta(hours=25), "alerts_written": 1}):
            s = monitor_status(NOW - timedelta(days=5), False, NOW, last)
            self.assertFalse(s["active"])
            self.assertTrue(s["inactive"])
            self.assertIn("Alert monitors inactive since 2026-12-01", s["message"])
            self.assertIsNone(s["active_message"])

    def test_footer_component_shows_both_states(self):
        f = (ROOT / "frontend/src/components/StatusFooter.tsx").read_text(encoding="utf-8")
        self.assertIn('monitor?.active && monitor.active_message', f)
        self.assertIn('data-testid="monitors-active"', f)
        self.assertIn('data-testid="monitors-inactive"', f)
        self.assertLess(f.index("monitors-active"), f.index("monitors-inactive"))


if __name__ == "__main__":
    unittest.main()
