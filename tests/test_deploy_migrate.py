"""deploy/migrate.py: order, idempotence, baseline for a restored seed, refusals. Offline (fake connection).
The real runs (empty DB -> 001..014, live-shaped schema at 012 -> 014) are in docs/internal/PLAN_AND_STATE.md item 2."""
import asyncio
import re
import unittest
from pathlib import Path

from deploy import migrate as m

ROOT = Path(__file__).resolve().parent.parent


class Plan(unittest.TestCase):
    def test_order_covers_every_schema_migration_and_no_data_action(self):
        self.assertEqual(m.versions(), ["001", "002", "003", "003b", "004", "005", "006", "007", "008", "009",
                                        "010", "011", "012", "013", "014", "015"])
        for _, path, _ in m.MIGRATIONS:
            self.assertTrue(path.exists(), path)
            self.assertIsNone(re.match(r"\d+b?_data_", path.name))
            self.assertNotIn("quarantine_cxo", path.name)
            self.assertFalse(path.name.endswith(".down.sql"))
        on_disk = {p.name for p in (ROOT / "db/migrations").glob("*.sql")
                   if not p.name.endswith(".down.sql") and not re.match(r"\d+b?_data_", p.name)
                   and "quarantine_cxo" not in p.name}
        self.assertEqual(on_disk, {p.name for _, p, _ in m.MIGRATIONS[1:]})   # a new file must be listed

    def test_plan(self):
        self.assertEqual(m.plan(set()), m.versions())
        self.assertEqual(m.plan(set(m.versions())), [])
        self.assertEqual(m.plan(set(m.versions()[:13])), ["013", "014", "015"])
        self.assertEqual(m.plan(set(), target="002"), ["001", "002"])
        with self.assertRaises(m.MigrationError):
            m.plan(set(), target="099")
        with self.assertRaises(m.MigrationError):                          # 011 missing below 012
            m.plan({"001", "002", "003", "003b", "004", "005", "006", "007", "008", "009", "010", "012"})


class FakeConn:
    def __init__(self, applied=(), tables=False):
        self.applied, self.tables, self.ran = set(applied), tables, []

    async def fetchval(self, sql, *args):
        if "pg_try_advisory_lock" in sql:
            return True
        if "schema_migrations" in sql and "to_regclass" in sql:
            return bool(self.applied) or bool(self.ran)
        if "public.entities" in sql:
            return self.tables or bool(self.applied)
        raise AssertionError(sql)

    async def fetch(self, sql, *args):
        return [{"version": v} for v in self.applied]

    async def execute(self, sql, *args):
        files = {p.read_text(encoding="utf-8"): v for v, p, _ in m.MIGRATIONS}
        if sql in files:                                        # a migration file: records itself from 003 on
            v = files[sql]
            self.ran.append(v)
            if v >= m.SELF_RECORDING_FROM:
                self.applied.add(v)
        elif "INSERT INTO schema_migrations" in sql and args:
            self.applied.add(args[0])


def up(conn, **kw):
    return asyncio.run(m.up(conn, log=lambda *_: None, **kw))


class Up(unittest.TestCase):
    def test_empty_database_gets_everything_once(self):
        c = FakeConn()
        self.assertEqual(up(c), m.versions())
        self.assertEqual(c.ran, m.versions())
        self.assertEqual(up(c), [])                                   # idempotent

    def test_restored_seed_at_012_gets_baseline_013_014_015_only(self):
        c = FakeConn(applied=m.versions()[2:13])                      # 003 .. 012, as live
        self.assertEqual(up(c), ["013", "014", "015"])
        self.assertEqual(c.ran, ["013", "014", "015"])                              # schema.sql is never re-run (it would
        self.assertIn("001", c.applied)                               # recreate the index 012 dropped)

    def test_tables_without_ledger_are_refused(self):
        with self.assertRaises(m.MigrationError):
            up(FakeConn(tables=True))


if __name__ == "__main__":
    unittest.main()
