"""Staged OMM pipeline: response classification, ledger, interval, status. Offline (fake HTTP + fake DB)."""
import asyncio
import json
import unittest
from datetime import datetime, timedelta, timezone

from sgp4 import exporter
from sgp4.api import Satrec

from pipeline import celestrak_omm
from pipeline.normalize_omm import validate_records, write_validated
from pipeline.run import run_group
from pipeline.status import evaluate_status, get_ingestion_status
from tests.fakes import FakeHttp, FakeLedgerConn

L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
NOW = datetime(2019, 12, 10, 0, 0, tzinfo=timezone.utc)  # ~7.4 h after the fixture epoch


def omm(**over):
    r = exporter.export_omm(Satrec.twoline2rv(L1, L2), "ISS (ZARYA)")
    r.update(over)
    return r


def run(coro):
    return asyncio.run(coro)


class ResponseClassification(unittest.TestCase):
    U = "https://example.invalid"

    def test_403_not_updated_is_not_modified(self):
        r = celestrak_omm.classify_response("stations", self.U, 403,
            "GP data has not updated since your last successful download of GROUP=stations at ...")
        self.assertEqual(r.status, "not_modified")

    def test_other_403_and_404_are_http_errors(self):
        self.assertEqual(celestrak_omm.classify_response("active", self.U, 403, "Forbidden").status, "http_error")
        self.assertEqual(celestrak_omm.classify_response("x", self.U, 404, "Not Found").status, "http_error")
        self.assertEqual(celestrak_omm.classify_response("x", self.U, 503, "").status, "http_error")

    def test_empty_bodies(self):
        self.assertEqual(celestrak_omm.classify_response("s", self.U, 200, "").status, "empty")
        self.assertEqual(celestrak_omm.classify_response("s", self.U, 200, "  []  ").status, "empty")

    def test_plain_text_or_wrong_shape_is_parse_error(self):
        self.assertEqual(celestrak_omm.classify_response("s", self.U, 200, "No GP data found").status, "parse_error")
        self.assertEqual(celestrak_omm.classify_response("s", self.U, 200, '{"a":1}').status, "parse_error")
        self.assertEqual(celestrak_omm.classify_response("s", self.U, 200, "[1,2]").status, "parse_error")

    def test_list_of_objects_is_success(self):
        r = celestrak_omm.classify_response("s", self.U, 200, json.dumps([omm()]))
        self.assertEqual((r.status, len(r.records)), ("success", 1))


class FetchRequest(unittest.TestCase):
    def test_honest_user_agent_and_omm_format(self):
        http = FakeHttp(200, json.dumps([omm()]))
        run(celestrak_omm.fetch_group(http, "stations"))
        call = http.calls[0]
        self.assertIn("FORMAT=json", call["url"])
        self.assertIn("GROUP=stations", call["url"])
        ua = call["headers"]["User-Agent"]
        self.assertTrue(ua.startswith("Ephemeris/"))
        self.assertNotIn("Mozilla", ua)
        self.assertNotIn("@", ua)  # no personal contact details

    def test_transport_error_is_http_error(self):
        r = run(celestrak_omm.fetch_group(FakeHttp(exc=TimeoutError("slow")), "stations"))
        self.assertEqual(r.status, "http_error")

    def test_removed_groups_rejected(self):
        for g in ("last-30-days", "geostationary"):
            with self.assertRaises(ValueError):
                celestrak_omm.group_url(g)


class Validation(unittest.TestCase):
    def test_reject_dedupe_and_future(self):
        bad = omm(); del bad["MEAN_MOTION"]
        future = omm(EPOCH="2019-12-12T00:00:00.000000")  # > 24 h after NOW
        rep = validate_records([omm(), omm(), bad, future], now=NOW)
        self.assertEqual(len(rep.valid), 1)
        self.assertEqual(rep.duplicates_in_feed, 1)
        reasons = sorted(r["reason"] for r in rep.rejected)
        self.assertTrue(any("missing:MEAN_MOTION" in r for r in reasons))
        self.assertIn("epoch_too_far_in_future", reasons)

    def test_catalogue_number_beyond_sgp4_limit_rejected_explicitly(self):
        rep = validate_records([omm(NORAD_CAT_ID=340000)], now=NOW)
        self.assertEqual(len(rep.valid), 0)
        self.assertIn("339999", rep.rejected[0]["reason"])

    def test_sgp4_failure_at_epoch_rejected(self):
        rep = validate_records([omm(MEAN_MOTION=40.0)], now=NOW)  # a < 1 Earth radius
        self.assertEqual(len(rep.valid), 0)
        self.assertEqual(len(rep.rejected), 1)

    def test_write_inserts_omm_rows_with_null_lines(self):
        conn = FakeLedgerConn()
        rep = validate_records([omm(), omm(NORAD_CAT_ID=270123, OBJECT_ID="2026-999A")], now=NOW)
        n = run(write_validated(conn, rep.valid))
        self.assertEqual(n, 2)
        sql = conn.tle_rows[0]["sql"]
        self.assertIn("NULL, NULL, 'OMM'", sql)
        self.assertEqual(run(write_validated(conn, rep.valid)), 0)  # (entity, epoch) dedupe


class StagedRun(unittest.TestCase):
    def _go(self, http, conn=None, now=NOW):
        conn = conn or FakeLedgerConn()
        out = run(run_group(conn, http, "stations", now=now))
        return conn, out

    def test_success_records_three_stages(self):
        conn, out = self._go(FakeHttp(200, json.dumps([omm()])))
        self.assertEqual(conn.stages(), [("fetch", "success"), ("validate", "success"), ("normalize", "success")])
        self.assertEqual((out.records_valid, out.rows_inserted), (1, 1))

    def test_not_modified_404_empty_stop_after_fetch(self):
        cases = [(FakeHttp(403, "data has not updated since your last successful download"), "not_modified"),
                 (FakeHttp(404, "Not Found"), "http_error"),
                 (FakeHttp(200, "[]"), "empty"),
                 (FakeHttp(200, "Invalid query"), "parse_error")]
        for http, status in cases:
            with self.subTest(status=status):
                conn, out = self._go(http)
                self.assertEqual(conn.stages(), [("fetch", status)])
                self.assertEqual(out.fetch_status, status)
                self.assertEqual(conn.tle_rows, [])

    def test_all_records_invalid_fails_validate_and_writes_nothing(self):
        conn, _ = self._go(FakeHttp(200, json.dumps([omm(MEAN_MOTION=None)])))
        self.assertEqual(conn.stages(), [("fetch", "success"), ("validate", "failed")])

    def test_two_hour_interval_enforced_without_http_call(self):
        prior = [{"id": 1, "run_id": None, "stage": "fetch", "source": "celestrak", "feed_group": "stations",
                  "status": "not_modified", "started_at": NOW - timedelta(minutes=90), "finished_at": NOW}]
        http = FakeHttp(200, json.dumps([omm()]))
        conn, out = self._go(http, FakeLedgerConn(prior_runs=prior))
        self.assertEqual(out.fetch_status, "skipped")
        self.assertEqual(http.calls, [])


class IngestionStatus(unittest.TestCase):
    def fresh(self, now, **over):
        return {"finished_at": now, "newest_epoch": now - timedelta(hours=6), **over}

    def test_stale_without_any_recorded_success(self):
        self.assertEqual(evaluate_status({}, [], NOW)["state"], "STALE")
        self.assertEqual(run(get_ingestion_status(FakeLedgerConn(ledger_exists=False), NOW))["state"], "STALE")
        self.assertEqual(run(get_ingestion_status(FakeLedgerConn(), NOW))["state"], "STALE")

    def test_not_modified_or_failed_runs_do_not_clear_stale(self):
        conn = FakeLedgerConn()
        run(run_group(conn, FakeHttp(403, "has not updated"), "active", now=NOW))
        run(run_group(conn, FakeHttp(404, "Not Found"), "stations", now=NOW))
        self.assertEqual(run(get_ingestion_status(conn, NOW))["state"], "STALE")

    def test_small_group_success_cannot_make_catalogue_fresh(self):
        now = datetime.now(timezone.utc)
        st = evaluate_status({"stations": self.fresh(now)}, [], now)
        self.assertEqual(st["state"], "STALE")
        self.assertIn("required group 'active'", " ".join(st["reasons"]))

    def test_required_group_fresh_is_ok_and_ages_to_stale(self):
        now = datetime.now(timezone.utc)
        self.assertEqual(evaluate_status({"active": self.fresh(now)}, [], now)["state"], "OK")
        old_run = self.fresh(now, finished_at=now - timedelta(hours=30))
        self.assertEqual(evaluate_status({"active": old_run}, [], now)["state"], "STALE")
        old_epoch = self.fresh(now, newest_epoch=now - timedelta(days=4))
        self.assertEqual(evaluate_status({"active": old_epoch}, [], now)["state"], "STALE")

    def test_real_ledger_success_with_old_elements_is_stale(self):
        conn = FakeLedgerConn()
        out = run(run_group(conn, FakeHttp(200, json.dumps([omm()])), "active", now=NOW))
        self.assertEqual(out.rows_inserted, 1)
        st = run(get_ingestion_status(conn, datetime.now(timezone.utc)))
        self.assertEqual(st["state"], "STALE")   # fixture epoch is 2019
        self.assertIn("older than 3 days", " ".join(st["reasons"]))

    def test_failing_group_degrades(self):
        now = datetime.now(timezone.utc)
        st = evaluate_status({"active": self.fresh(now)},
                             [{"feed_group": "cosmos-2251-debris", "status": "http_error"},
                              {"feed_group": "active", "status": "not_modified"}], now)
        self.assertEqual((st["state"], st["failing_groups"]), ("DEGRADED", ["cosmos-2251-debris"]))

    def test_supplementary_group_never_makes_catalogue_look_fresher(self):
        now = datetime.now(timezone.utc)
        active = self.fresh(now - timedelta(hours=10))
        debris = self.fresh(now, newest_epoch=now - timedelta(minutes=30))
        st = evaluate_status({"active": active, "fengyun-1c-debris": debris}, [], now)
        self.assertEqual(st["last_success_at"], active["finished_at"])        # not the newer debris run
        self.assertEqual(st["newest_epoch"], active["newest_epoch"])
        self.assertEqual(st["supplementary_groups"]["fengyun-1c-debris"]["finished_at"], debris["finished_at"])
        # A fresh supplementary group cannot rescue a stale 'active'.
        stale_active = self.fresh(now - timedelta(hours=30))
        self.assertEqual(evaluate_status({"active": stale_active, "fengyun-1c-debris": debris}, [], now)["state"], "STALE")

    def test_status_never_reads_tle_history(self):
        conn = FakeLedgerConn()
        run(get_ingestion_status(conn, NOW))
        self.assertFalse(any("tle_history" in s for s in conn.sql_log))


if __name__ == "__main__":
    unittest.main()
