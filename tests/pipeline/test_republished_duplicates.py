"""Republished duplicate element sets (owner-approved 2026-12-06; docs/internal/iss_duplicate_element_sets.md).

An incoming OMM row is skipped when the same entity already has a row from the same source with the same
ELEMENT_SET_NO and REV_AT_EPOCH and an epoch within 2 ms; never when either number differs or is missing.
Uses the two real ISS OMMs (rows 1438292 / 1457537). Offline: a fake connection emulates the range query."""
import asyncio
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.elements import collapse_republished, is_republished, set_identity
from pipeline import normalize_omm, run as pipeline_run, status as pipeline_status
from pipeline.normalize_omm import validate_records, write_validated

FIX = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "iss_republished_omm.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def recs(*records):
    return [copy.deepcopy(r) for r in records]


class FakeTxn:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeConn:
    """Stores tle_history rows as dicts; understands the statements write_validated issues."""

    def __init__(self, stored=()):
        self.rows = [dict(r) for r in stored]          # {entity_id, epoch, source, element_format, omm}
        self.ids = {25544: 1}

    def transaction(self):
        return FakeTxn()

    async def fetchval(self, sql, *args):
        return False                                    # raw_payload NOT NULL (pre-012); no confirm column

    async def fetch(self, sql, *args):
        if "INSERT INTO entities" in sql:
            return [{"norad_id": n, "id": self.ids.setdefault(n, len(self.ids) + 1)} for n in args[0]]
        if sql == normalize_omm.STORED_NEAR_SQL:
            ents, epochs, tol, source = args
            out = []
            for i, (e, ep) in enumerate(zip(ents, epochs), start=1):
                for r in self.rows:
                    if (r["entity_id"] == e and r["source"] == source and r["element_format"] == "OMM"
                            and r["epoch"] != ep and abs((r["epoch"] - ep).total_seconds()) <= tol):
                        out.append({"i": i, "epoch": r["epoch"], "set_no": _s(r["omm"].get("ELEMENT_SET_NO")),
                                    "rev": _s(r["omm"].get("REV_AT_EPOCH"))})
            return out
        raise AssertionError("unexpected fetch: " + sql[:60])

    async def execute(self, sql, *args):
        assert "INSERT INTO tle_history" in sql
        entity_id, epoch, omm = args[0], args[1], json.loads(args[2])
        if any(r["entity_id"] == entity_id and r["epoch"] == epoch for r in self.rows):
            return "INSERT 0 0"
        self.rows.append({"entity_id": entity_id, "epoch": epoch, "source": args[12], "element_format": "OMM", "omm": omm})
        return "INSERT 0 1"


def _s(v):
    return None if v is None else str(v)


def write(conn, records, source="celestrak"):
    report = validate_records(records, now=NOW)
    stats = {}
    n = asyncio.run(write_validated(conn, report.valid, source=source, stats=stats))
    return report, n, stats


class Identity(unittest.TestCase):
    def test_real_pair_is_republished(self):
        a, b = FIX["first"], FIX["republished"]
        self.assertEqual(set_identity(a), (999, 59822))
        self.assertEqual(set_identity(a), set_identity(b))
        ea = validate_records(recs(a), now=NOW).valid[0].epoch
        eb = validate_records(recs(b), now=NOW).valid[0].epoch
        self.assertLess(abs((ea - eb).total_seconds()), 0.002)
        self.assertTrue(is_republished(ea, set_identity(a), eb, set_identity(b)))

    def test_missing_or_different_identity_is_never_republished(self):
        e = NOW
        self.assertFalse(is_republished(e, None, e, (1, 2)))
        self.assertFalse(is_republished(e, (1, 2), e, (1, 3)))
        self.assertFalse(is_republished(e, (1, 2), e + timedelta(milliseconds=2.1), (1, 2)))
        self.assertTrue(is_republished(e, (1, 2), e + timedelta(milliseconds=2), (1, 2)))
        self.assertIsNone(set_identity({"ELEMENT_SET_NO": "", "REV_AT_EPOCH": 5}))
        self.assertEqual(set_identity({"ELEMENT_SET_NO": " 999", "REV_AT_EPOCH": "59822"}), (999, 59822))


class Ingest(unittest.TestCase):
    def test_second_real_iss_omm_is_skipped(self):
        conn = FakeConn()
        _, n1, s1 = write(conn, recs(FIX["first"]))
        _, n2, s2 = write(conn, recs(FIX["republished"]))
        self.assertEqual((n1, s1["duplicates_republished"]), (1, 0))
        self.assertEqual((n2, s2["duplicates_republished"]), (0, 1))
        self.assertEqual(len(conn.rows), 1)
        self.assertEqual(conn.rows[0]["omm"]["EPOCH"], FIX["first"]["EPOCH"])      # stored row unchanged

    def test_genuine_new_set_is_stored(self):
        conn = FakeConn()
        write(conn, recs(FIX["first"]))
        new = copy.deepcopy(FIX["first"])
        new["EPOCH"] = "2026-12-05T06:10:00.000000"
        new["ELEMENT_SET_NO"] = 999                     # CelesTrak keeps 999; the revolution moves on
        new["REV_AT_EPOCH"] = 59827
        _, n, s = write(conn, [new])
        self.assertEqual((n, s["duplicates_republished"]), (1, 0))
        self.assertEqual(len(conn.rows), 2)

    def test_near_epoch_but_different_set_number_or_rev_is_stored(self):
        for field, value in (("ELEMENT_SET_NO", 998), ("REV_AT_EPOCH", 59823)):
            conn = FakeConn()
            write(conn, recs(FIX["first"]))
            other = copy.deepcopy(FIX["republished"])
            other[field] = value
            _, n, s = write(conn, [other])
            self.assertEqual((n, s["duplicates_republished"]), (1, 0), field)

    def test_same_epoch_different_set_number_is_stored_not_merged(self):
        conn = FakeConn()
        write(conn, recs(FIX["first"]))
        twin = copy.deepcopy(FIX["republished"])
        twin["EPOCH"] = FIX["first"]["EPOCH"]
        twin["ELEMENT_SET_NO"] = 998
        _, n, s = write(conn, [twin])
        self.assertEqual(s["duplicates_republished"], 0)                  # not a republished skip ...
        self.assertEqual(n, 0)                                            # ... the (entity, epoch) key decides
        conn2 = FakeConn()
        write(conn2, recs(twin))
        _, n, s = write(conn2, recs(FIX["republished"]))                  # 0.86 ms away, set no. 999 vs 998
        self.assertEqual((n, s["duplicates_republished"]), (1, 0))

    def test_duplicates_inside_one_file(self):
        report = validate_records(recs(FIX["first"], FIX["republished"], FIX["first"]), now=NOW)
        self.assertEqual(len(report.valid), 1)
        self.assertEqual(report.duplicates_in_feed, 1)                     # exact same epoch (existing rule)
        self.assertEqual(report.duplicates_republished, 1)                 # 0.86 ms, same set no. + rev
        conn = FakeConn()
        _, n, _ = write(conn, recs(FIX["first"], FIX["republished"]))
        self.assertEqual(n, 1)

    def test_other_source_never_causes_a_skip(self):
        conn = FakeConn([{"entity_id": 1, "epoch": validate_records(recs(FIX["first"]), now=NOW).valid[0].epoch,
                          "source": "space-track", "element_format": "OMM", "omm": FIX["first"]}])
        _, n, s = write(conn, recs(FIX["republished"]), source="celestrak")
        self.assertEqual((n, s["duplicates_republished"]), (1, 0))


class Ledger(unittest.TestCase):
    def test_run_detail_and_status_carry_the_count(self):
        src = Path(pipeline_run.__file__).read_text(encoding="utf-8")
        self.assertIn('"duplicates_republished": report.duplicates_republished', src)
        self.assertIn("stats=write_stats", src)
        st = Path(pipeline_status.__file__).read_text(encoding="utf-8")
        self.assertIn("(detail->>'duplicates_republished')::int", st)
        out = pipeline_status.evaluate_status(
            {"active": {"finished_at": NOW, "newest_epoch": NOW, "duplicates_republished": 7}}, [], NOW)
        self.assertEqual(out["duplicates_republished"], {"active": 7})

    def test_stored_query_is_same_source_and_omm_only(self):
        sql = normalize_omm.STORED_NEAR_SQL
        self.assertIn("t.source = $4", sql)
        self.assertIn("t.element_format = 'OMM'", sql)
        self.assertNotIn("UPDATE", sql.upper())


class ReadCollapse(unittest.TestCase):
    def test_history_draws_one_point_per_set(self):
        e = datetime(2026, 12, 4, 22, 34, 13, tzinfo=timezone.utc)
        rows = [{"epoch": e, "set_no": "999", "rev": "59822"},
                {"epoch": e + timedelta(microseconds=845), "set_no": "999", "rev": "59822"},
                {"epoch": e + timedelta(hours=8), "set_no": "999", "rev": "59827"},
                {"epoch": e + timedelta(hours=8, microseconds=500), "set_no": "999", "rev": "59828"},
                {"epoch": e + timedelta(hours=9), "set_no": None, "rev": None},
                {"epoch": e + timedelta(hours=9, microseconds=100), "set_no": None, "rev": None}]
        out = collapse_republished(rows)
        self.assertEqual(len(out), 5)
        self.assertEqual(out[0]["epoch"], e)

    def test_history_endpoint_uses_it(self):
        import inspect
        from backend.routers import entities
        src = inspect.getsource(entities.get_tle_history)
        self.assertIn("collapse_republished(", src)
        self.assertEqual(src.count("omm->>'ELEMENT_SET_NO' AS set_no"), 2)
        self.assertIn('k not in ("set_no", "rev")', src)


if __name__ == "__main__":
    unittest.main()
