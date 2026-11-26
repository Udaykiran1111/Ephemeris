"""Space-Track client, credential redaction, timing guard, merge counters. Offline: httpx.MockTransport only.
The credentials below are synthetic test values, not the owner's."""
import asyncio
import json
import logging
import re
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import httpx
from sgp4 import exporter
from sgp4.api import Satrec

from pipeline import spacetrack_client as st
from pipeline.normalize_omm import validate_records
from pipeline.spacetrack_gp import KnownEntity, elements_differ, plan_merge, write_merge, INSERT_SQL

USER = "synthetic.user@example.invalid"
PASSWORD = "Pa ss/&=+%w0rd-SYNTH"
ENV = {st.ENV_ENABLED: "true", st.ENV_USER: USER, st.ENV_PASSWORD: PASSWORD}
IN_WINDOW = datetime(2026, 11, 26, 6, 15, tzinfo=timezone.utc)      # UTC minute 15
L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
FIXTURE_NOW = datetime(2019, 12, 10, 0, 0, tzinfo=timezone.utc)


def omm(**over):
    r = exporter.export_omm(Satrec.twoline2rv(L1, L2), "ISS (ZARYA)")
    r.update(over)
    return r


def leaks(text) -> bool:
    s = text if isinstance(text, str) else json.dumps(text, default=str)
    return any(v in s for v in (USER, PASSWORD, quote_plus(USER), quote_plus(PASSWORD), "synthetic.user", "SYNTH"))


def run_fetch(handler, *, env=ENV, now=IN_WINDOW, last=None, path=st.GP_FULL_PATH):
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(wrapped)) as c:
            return await st.fetch_gp(c, path=path, now=now, last_gp_query_at=last, environ=env)
    return asyncio.run(go()), seen


def ok_login_then(query_response):
    def h(req):
        if req.url.path == st.LOGIN_PATH:
            return httpx.Response(200, text='""')
        if req.url.path == st.LOGOUT_PATH:
            return httpx.Response(200, text='"Successfully logged out"')
        return query_response(req) if callable(query_response) else query_response
    return h


class Redaction(unittest.TestCase):
    def setUp(self):
        self.c = st.Credentials(USER, PASSWORD)

    def test_all_encodings_are_replaced_before_truncation(self):
        for raw in (f"bad user {USER}", f"identity={quote_plus(USER)}&password={quote_plus(PASSWORD)}",
                    json.dumps({"u": USER, "p": PASSWORD}), "x" * 290 + PASSWORD):
            self.assertFalse(leaks(st.redact(raw, self.c)), raw[:40])
        self.assertLessEqual(len(st.redact("y" * 1000, self.c)), st.MESSAGE_LIMIT)

    def test_repr_never_shows_values(self):
        self.assertFalse(leaks(repr(self.c)) or leaks(str(self.c)) or leaks(f"{self.c}"))

    def test_missing_credentials_fail_closed_naming_keys_only(self):
        with self.assertRaises(st.CredentialsMissing) as cm:
            st.load_credentials({st.ENV_USER: USER})
        self.assertIn(st.ENV_PASSWORD, str(cm.exception))
        self.assertFalse(leaks(str(cm.exception)))

    def test_logging_filter(self):
        lg = logging.getLogger("pipeline.test_st")
        with self.assertLogs("pipeline.test_st", level="INFO") as cap:
            f = st.RedactingFilter(self.c)
            lg.addFilter(f)
            try:
                lg.info("POST body identity=%s password=%s", USER, PASSWORD)
            finally:
                lg.removeFilter(f)
        self.assertFalse(leaks("\n".join(cap.output)))


class TimingGuard(unittest.TestCase):
    def t(self, minute, hour=6):
        return datetime(2026, 11, 26, hour, minute, tzinfo=timezone.utc)

    def test_windows(self):
        for m in (10, 15, 20, 40, 45, 50):
            st.check_timing(self.t(m), None)
        for m in (0, 9, 21, 30, 39, 51, 59):
            with self.assertRaises(st.TimingRefused):
                st.check_timing(self.t(m), None)

    def test_ist_offset_task_minutes_land_in_windows(self):
        # Proposed IngestionTick at IST :17 and :47 -> UTC :47 and :17 (IST = UTC+5:30).
        ist = timezone(timedelta(hours=5, minutes=30))
        for m in (17, 47):
            self.assertTrue(st.in_window(datetime(2026, 11, 26, 12, m, tzinfo=ist)))

    def test_at_most_once_per_hour(self):
        with self.assertRaises(st.TimingRefused):
            st.check_timing(self.t(45), self.t(15))           # 30 min later
        st.check_timing(self.t(15, hour=7), self.t(15))         # exactly 1 h later

    def test_refusals_open_no_connection(self):
        def boom(_):
            raise AssertionError("no request may be sent")
        for kw, status in (({"now": self.t(30)}, "refused"),
                           ({"last": IN_WINDOW - timedelta(minutes=20)}, "refused"),
                           ({"env": {**ENV, st.ENV_ENABLED: "false"}}, "disabled"),
                           ({"env": {st.ENV_ENABLED: "true"}}, "failed")):
            res, seen = run_fetch(boom, **kw)
            self.assertEqual((res.status, seen), (status, []), kw)
        res, _ = run_fetch(boom, env={st.ENV_ENABLED: "true"})
        self.assertTrue(res.halt)                               # missing credentials halts


class Fetch(unittest.TestCase):
    def test_success_sequence_one_query_credentials_only_in_login_body(self):
        res, seen = run_fetch(ok_login_then(httpx.Response(200, json=[omm()])))
        self.assertEqual(res.status, "success")
        self.assertEqual([r.url.path for r in seen], [st.LOGIN_PATH, "/basicspacedata/query/class/gp/decay_date/null-val/epoch/%3Enow-10/format/json".replace("%3E", ">"), st.LOGOUT_PATH])
        self.assertEqual([c["step"] for c in res.calls], ["login", "query", "logout"])
        login, query, logout = seen
        self.assertEqual(login.method, "POST")
        self.assertIn(quote_plus(PASSWORD).encode(), login.content)
        for r in (query, logout):
            self.assertFalse(leaks(str(r.url)) or leaks(r.content.decode() or "") or leaks(str(dict(r.headers))))
        self.assertFalse(leaks(str(login.url)))
        self.assertIn("Ephemeris/", login.headers["user-agent"])
        self.assertFalse(leaks({**res.__dict__, "records": []}))

    def test_documented_query_path(self):
        self.assertEqual(st.GP_FULL_PATH, "/basicspacedata/query/class/gp/decay_date/null-val/epoch/%3Enow-10/format/json")
        self.assertNotIn("now-30", st.GP_FULL_PATH)

    def test_failed_login_halts_and_never_queries(self):
        res, seen = run_fetch(lambda req: httpx.Response(200, json={"Login": "Failed", "echo": USER}))
        self.assertEqual((res.status, res.halt), ("login_failed", True))
        self.assertEqual([r.url.path for r in seen], [st.LOGIN_PATH])     # no query, no logout, no retry
        self.assertFalse(leaks(res.message) or leaks(res.calls))

    def test_401_403_429_and_rate_text_halt(self):
        for code, body in ((401, "Unauthorized"), (403, f"Forbidden for {USER}"), (429, "slow down"),
                           (500, "You have violated your query rate limit")):
            res, seen = run_fetch(ok_login_then(httpx.Response(code, text=body)))
            self.assertTrue(res.halt, code)
            self.assertEqual(seen[-1].url.path, st.LOGOUT_PATH)               # still logs out
            self.assertFalse(leaks(res.message), code)

    def test_5xx_and_network_errors_stop_without_halt(self):
        res, _ = run_fetch(ok_login_then(httpx.Response(503, text=f"Service Unavailable {PASSWORD}")))
        self.assertEqual((res.status, res.halt), ("http_error", False))
        self.assertFalse(leaks(res.message))

        def raise_mid(req):
            raise httpx.ConnectError(f"TLS failure while sending password={PASSWORD} for {USER}")
        res, _ = run_fetch(ok_login_then(raise_mid))
        self.assertEqual((res.status, res.halt), ("http_error", False))
        self.assertFalse(leaks(res.message))

        def login_raises(req):
            raise httpx.ConnectError(f"cannot connect identity={quote_plus(USER)}")
        res, seen = run_fetch(login_raises)
        self.assertEqual((res.status, len(seen)), ("http_error", 1))
        self.assertFalse(leaks(res.message))

    def test_error_object_and_empty_list(self):
        res, _ = run_fetch(ok_login_then(httpx.Response(200, json={"error": "bad query"})))
        self.assertEqual(res.status, "http_error")
        res, _ = run_fetch(ok_login_then(httpx.Response(200, json=[])))
        self.assertEqual(res.status, "empty")

    def test_httpx_log_lines_carry_no_credentials(self):
        with self.assertLogs("httpx", level="INFO") as cap:
            run_fetch(ok_login_then(httpx.Response(200, json=[omm()])))
        self.assertFalse(leaks("\n".join(cap.output)))

    def test_tiny_query_path(self):
        res, seen = run_fetch(ok_login_then(httpx.Response(200, json=[omm()])), path=st.gp_single_path(25544))
        self.assertEqual(seen[1].url.path, "/basicspacedata/query/class/gp/NORAD_CAT_ID/25544/format/json")


class Merge(unittest.TestCase):
    def setUp(self):
        self.valid = validate_records([omm(), omm(NORAD_CAT_ID=99001, OBJECT_NAME="NEW"),
                                       omm(NORAD_CAT_ID=99002), omm(NORAD_CAT_ID=99003),
                                       omm(NORAD_CAT_ID=99004)], now=FIXTURE_NOW).valid
        self.assertEqual(len(self.valid), 5)
        iss = self.valid[0]
        self.known = {25544: KnownEntity(1, False), 99002: KnownEntity(2, True),
                      99003: KnownEntity(3, False), 99004: KnownEntity(4, False)}
        self.existing = {(1, iss.epoch): {**iss.elements, "source": "celestrak"},                  # identical
                         (3, iss.epoch): {**iss.elements, "inclination_deg": iss.elements["inclination_deg"] + 0.01,
                                          "source": "celestrak"}}                                  # mismatch

    def test_rules(self):
        p = plan_merge(self.valid, self.known, self.existing)
        self.assertEqual(p.counts, {"new_epoch": 1, "duplicate_same_epoch": 2, "same_epoch_mismatch": 1,
                                    "not_in_entities": 1, "decayed_in_entities": 1})
        self.assertEqual([(e, r.norad_id) for e, r in p.inserts], [(4, 99004)])
        self.assertEqual(p.not_in_entities_sample, [99001])
        self.assertEqual(p.mismatch_examples[0]["fields"], ["inclination_deg"])
        self.assertEqual(p.mismatch_examples[0]["stored_source"], "celestrak")
        json.dumps(p.detail())

    def test_rounding_and_angle_wrap_are_not_mismatches(self):
        a = {"raan_deg": 359.99999, "eccentricity": 0.0007417, "mean_motion_rev_per_day": 15.50103472}
        b = {"raan_deg": 0.000005, "eccentricity": 0.00074170001, "mean_motion_rev_per_day": 15.501034720001}
        self.assertEqual(elements_differ(a, b), [])

    def test_writer_inserts_only_planned_rows_as_space_track(self):
        p = plan_merge(self.valid, self.known, self.existing)

        class Conn:
            def __init__(self):
                self.sql = []

            def transaction(self):
                class T:
                    async def __aenter__(s): return s
                    async def __aexit__(s, *a): return False
                return T()

            async def execute(self, sql, *args):
                self.sql.append(sql)
                return "INSERT 0 1"

            async def fetchval(self, sql, *args):
                return 2                                    # migration 010 views present
        conn = Conn()
        self.assertEqual(asyncio.run(write_merge(conn, p)), 1)
        self.assertEqual(len(conn.sql), 1)
        self.assertIn("'space-track'", INSERT_SQL)
        self.assertIn("ON CONFLICT (entity_id, epoch) DO NOTHING", INSERT_SQL)
        for word in ("UPDATE", "DELETE", "INTO entities"):
            self.assertNotIn(word, INSERT_SQL)

    def test_concurrent_duplicate_is_recounted(self):
        p = plan_merge(self.valid, self.known, self.existing)

        class Conn:
            def transaction(self):
                class T:
                    async def __aenter__(s): return s
                    async def __aexit__(s, *a): return False
                return T()

            async def execute(self, sql, *args):
                return "INSERT 0 0"

            async def fetchval(self, sql, *args):
                return 2
        self.assertEqual(asyncio.run(write_merge(Conn(), p)), 0)
        self.assertEqual((p.counts["new_epoch"], p.counts["duplicate_same_epoch"]), (0, 3))


if __name__ == "__main__":
    unittest.main()


class WriterNeedsBoundary(unittest.TestCase):
    def test_refuses_before_migration_010(self):
        valid = validate_records([omm()], now=FIXTURE_NOW).valid
        p = plan_merge(valid, {25544: KnownEntity(1, False)}, {})

        class Conn:
            async def fetchval(self, sql, *a):
                return 0

            async def execute(self, sql, *a):
                raise AssertionError("no write before 010")
        with self.assertRaises(RuntimeError):
            asyncio.run(write_merge(Conn(), p))


class DryRun(unittest.TestCase):
    """pipeline.spacetrack_run: ledger rows only; never tle_history/entities; refusals write nothing."""

    class Conn:
        def __init__(self, last=None):
            self.rows, self.sql, self.last = [], [], last

        async def fetchval(self, sql, *a):
            self.sql.append(sql)
            if "max(started_at)" in sql:
                return self.last
            if "INSERT INTO ingestion_runs" in sql:
                self.rows.append({"id": len(self.rows) + 1, "args": a})
                return len(self.rows)
            raise AssertionError(sql)

        async def execute(self, sql, *a):
            self.sql.append(sql)
            row = self.rows[a[0] - 1]
            row.update({"status": a[2], "http_status": a[3], "message": a[9], "detail": a[10]})
            return "UPDATE 1"

        async def fetch(self, sql, *a):
            self.sql.append(sql)
            return [{"norad_id": 25544, "id": 7, "decayed": False}] if "FROM entities" in sql else []

        async def fetchrow(self, sql, *a):
            self.sql.append(sql)
            return {"epoch": datetime(2019, 12, 9, 12, tzinfo=timezone.utc), "source": "celestrak"}

    def go(self, conn, handler, **kw):
        from pipeline.spacetrack_run import run_spacetrack_gp

        async def g():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await run_spacetrack_gp(c and conn, c, norad_id=kw.get("norad", 25544),
                                               dry_run=kw.get("dry", True), now=kw.get("now", FIXTURE_NOW.replace(minute=15)),
                                               environ=kw.get("env", ENV))
        return asyncio.run(g())

    def test_dry_run_writes_only_ledger_and_reports_plan(self):
        conn = self.Conn()
        out = self.go(conn, ok_login_then(httpx.Response(200, json=[omm()])))
        self.assertEqual(out["status"], "success")
        self.assertEqual(out["tle_history_rows_written"], 0)
        self.assertEqual(out["would_write"]["merge"]["new_epoch"], 1)
        self.assertEqual(out["object"]["our_latest_source"], "celestrak")
        writes = [s for s in conn.sql if re.search(r"\b(INSERT|UPDATE|DELETE)\b", s)]
        self.assertTrue(writes)
        self.assertTrue(all("ingestion_runs" in s for s in writes), writes)
        self.assertFalse(leaks([r for r in conn.rows]) or leaks(out))
        self.assertEqual([r["args"][2] for r in conn.rows], ["space-track", "space-track"])

    def test_refusals_write_no_ledger_row(self):
        def boom(_):
            raise AssertionError("no request")
        for kw in ({"env": {**ENV, st.ENV_ENABLED: ""}}, {"now": FIXTURE_NOW.replace(minute=30)},
                   {"dry": False}, {"norad": None}):
            conn = self.Conn()
            out = self.go(conn, boom, **kw)
            self.assertIn(out["status"], ("disabled", "refused"), kw)
            self.assertEqual(conn.rows, [], kw)

    def test_hourly_guard_uses_ledger(self):
        def boom(_):
            raise AssertionError("no request")
        conn = self.Conn(last=FIXTURE_NOW.replace(minute=15) - timedelta(minutes=40))
        self.assertEqual(self.go(conn, boom)["status"], "refused")

    def test_failed_login_is_recorded_redacted(self):
        conn = self.Conn()
        out = self.go(conn, lambda r: httpx.Response(200, json={"Login": "Failed"}))
        self.assertEqual((out["status"], out["halt"]), ("login_failed", True))
        self.assertEqual(conn.rows[0]["status"], "http_error")
        self.assertFalse(leaks(conn.rows) or leaks(out))


class CelesTrakConfirmsSpaceTrackRows(unittest.TestCase):
    """After 010: a CelesTrak set identical (entity, epoch) to a stored row is stamped celestrak_confirmed_at;
    before 010 (no column) nothing extra is sent; new rows are never stamped."""

    def run_write(self, column):
        from pipeline.normalize_omm import write_validated
        from tests.fakes import FakeLedgerConn
        conn = FakeLedgerConn()
        conn.confirm_column = column
        valid = validate_records([omm()], now=FIXTURE_NOW).valid
        asyncio.run(write_validated(conn, valid))            # first: inserted
        asyncio.run(write_validated(conn, valid))            # second: conflict -> candidate for the stamp
        return conn

    def test_stamp_only_with_column(self):
        conn = self.run_write(1)
        self.assertEqual(len(getattr(conn, "confirmed", [])), 1)
        from pipeline.normalize_omm import CONFIRM_SQL
        self.assertIn("t.source = 'space-track'", CONFIRM_SQL)
        self.assertIn("celestrak_confirmed_at IS NULL", CONFIRM_SQL)
        for word in ("DELETE", "inclination", "source ="):
            self.assertNotIn(f"SET {word}", CONFIRM_SQL)
        self.assertFalse(hasattr(self.run_write(0), "confirmed"))
