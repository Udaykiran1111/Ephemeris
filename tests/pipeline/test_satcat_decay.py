"""SATCAT decay-date stage: one request, ledger rows, decay_date only, never clears. Offline."""
import asyncio
import unittest
from datetime import date, datetime, timezone

from pipeline import celestrak_satcat as sc
from pipeline.status import get_ingestion_status
from tests.fakes import FakeHttp, FakeLedgerConn

HEADER = "OBJECT_NAME,OBJECT_ID,NORAD_CAT_ID,OBJECT_TYPE,OPS_STATUS_CODE,OWNER,LAUNCH_DATE,LAUNCH_SITE,DECAY_DATE"


def csv_rows(n=sc.SANITY_FLOOR, extra=""):
    lines = [HEADER]
    for i in range(1, n + 1):
        lines.append(f"OBJ {i},1999-001A,{i},PAY,+,US,1999-01-01,AFETR,")
    return "\n".join(lines) + ("\n" + extra if extra else "")


class LedgerAndEntities(FakeLedgerConn):
    def __init__(self, entities):
        super().__init__()
        self.entities = dict(entities)    # norad -> decay_date
        self.updates = []

    async def fetch(self, sql, *args):
        if "SELECT norad_id, decay_date FROM entities" in sql:
            return [{"norad_id": n, "decay_date": d} for n, d in self.entities.items()]
        return await super().fetch(sql, *args)

    async def execute(self, sql, *args):
        if "UPDATE entities" in sql:
            norads, dates = args
            self.updates.append(list(zip(norads, dates)))
            for n, d in zip(norads, dates):
                self.entities[n] = d
            return f"UPDATE {len(norads)}"
        return await super().execute(sql, *args)


def run(coro):
    return asyncio.run(coro)


class Satcat(unittest.TestCase):
    def test_http_errors_and_empty_are_recorded_and_stop(self):
        for status, body, expected in ((403, "Forbidden", "http_error"), (404, "", "http_error"), (200, "", "empty"),
                                       (200, "foo,bar\n1,2", "parse_error")):
            conn, http = LedgerAndEntities({}), FakeHttp(status, body)
            res = run(sc.run_satcat(conn, http))
            self.assertEqual(res["status"], expected)
            self.assertEqual(len(http.calls), 1)                     # exactly one request, no retry
            self.assertEqual([r["stage"] for r in conn.runs], ["fetch"])
            self.assertEqual(conn.runs[0]["status"], expected)
            self.assertIsNone(conn.runs[0]["element_format"])

    def test_short_feed_fails_sanity_floor_without_writes(self):
        conn = LedgerAndEntities({1: None})
        res = run(sc.run_satcat(conn, FakeHttp(200, csv_rows(100))))
        self.assertEqual(res["status"], "failed")
        self.assertEqual(conn.updates, [])
        self.assertEqual([r["stage"] for r in conn.runs], ["fetch", "validate"])

    def test_sets_only_decay_dates_and_never_clears(self):
        text = csv_rows().replace("OBJ 5,1999-001A,5,PAY,+,US,1999-01-01,AFETR,",
                                  "OBJ 5,1999-001A,5,PAY,+,US,1999-01-01,AFETR,2026-10-30")
        text = text.replace("OBJ 6,1999-001A,6,PAY,+,US,1999-01-01,AFETR,",
                            "OBJ 6,1999-001A,6,PAY,+,US,1999-01-01,AFETR,2026-09-02")
        conn = LedgerAndEntities({5: None, 6: date(2026, 9, 1), 7: date(2020, 1, 1), 999999: None})
        http = FakeHttp(200, text)
        res = run(sc.run_satcat(conn, http))
        self.assertEqual(res["status"], "success")
        self.assertEqual(http.calls[0]["url"], sc.SATCAT_URL)
        self.assertIn("Ephemeris/", http.calls[0]["headers"]["User-Agent"])
        self.assertEqual((res["newly_decayed"], res["decay_date_changed"], res["would_clear_not_applied"]), (1, 1, 1))
        self.assertEqual(conn.entities[5], date(2026, 10, 30))
        self.assertEqual(conn.entities[6], date(2026, 9, 2))
        self.assertEqual(conn.entities[7], date(2020, 1, 1))         # SATCAT blank: not cleared
        self.assertEqual([r["stage"] for r in conn.runs], ["fetch", "validate", "normalize"])
        self.assertTrue(all(r["element_format"] is None for r in conn.runs))

    def test_interval_guard(self):
        prior = [{"id": 1, "run_id": None, "stage": "fetch", "source": "celestrak", "feed_group": "satcat",
                  "element_format": None, "request_url": sc.SATCAT_URL, "status": "success",
                  "started_at": datetime.now(timezone.utc), "finished_at": datetime.now(timezone.utc)}]
        conn = LedgerAndEntities({})
        conn.runs = prior
        http = FakeHttp(200, csv_rows())
        self.assertEqual(run(sc.run_satcat(conn, http))["status"], "skipped")
        self.assertEqual(http.calls, [])

    def test_status_queries_ignore_satcat_rows(self):
        class SqlSpy(FakeLedgerConn):
            pass
        conn = SqlSpy()
        run(get_ingestion_status(conn))
        status_sql = [s for s in conn.sql_log if "DISTINCT ON (feed_group)" in s]
        self.assertEqual(len(status_sql), 2)
        self.assertTrue(all("element_format IS NOT NULL" in s for s in status_sql))


if __name__ == "__main__":
    unittest.main()
