"""Migration 012 (storage trims): the pipeline writes NULL raw_payload for new OMM rows only once the column is
nullable, and the migration files keep their guards. Offline."""
import asyncio
import unittest
from pathlib import Path

from pipeline import normalize_omm, spacetrack_gp

ROOT = Path(__file__).resolve().parents[2]


class FakeConn:
    def __init__(self, nullable):
        self.nullable = nullable
        self.queries = []

    async def fetchval(self, sql, *args):
        self.queries.append(sql)
        return self.nullable


class RawPayloadSwitch(unittest.TestCase):
    def test_before_012_keeps_the_copy(self):
        self.assertEqual(asyncio.run(normalize_omm.raw_payload_for_omm(FakeConn(False))), "$3::jsonb")
        self.assertEqual(asyncio.run(normalize_omm.raw_payload_for_omm(FakeConn(None))), "$3::jsonb")

    def test_after_012_writes_null(self):
        conn = FakeConn(True)
        self.assertEqual(asyncio.run(normalize_omm.raw_payload_for_omm(conn)), "NULL")
        self.assertIn("column_name = 'raw_payload'", conn.queries[0])

    def test_both_writers_use_the_switch(self):
        src = Path(normalize_omm.__file__).read_text(encoding="utf-8")
        self.assertIn("raw_expr = await raw_payload_for_omm(conn)", src)
        self.assertIn('$12, $13, """ + raw_expr + """)', src)
        self.assertIn("{raw})", spacetrack_gp.INSERT_SQL)
        st = Path(spacetrack_gp.__file__).read_text(encoding="utf-8")
        self.assertIn("INSERT_SQL.format(raw=await raw_payload_for_omm(conn))", st)
        for sql in (spacetrack_gp.INSERT_SQL.format(raw="NULL"), spacetrack_gp.INSERT_SQL.format(raw="$3::jsonb")):
            self.assertIn("ON CONFLICT (entity_id, epoch) DO NOTHING", sql)


class MigrationText(unittest.TestCase):
    up = (ROOT / "db/migrations/012_storage_trims.sql").read_text(encoding="utf-8")
    down = (ROOT / "db/migrations/012_storage_trims.down.sql").read_text(encoding="utf-8")

    def test_up_changes_no_rows(self):
        self.assertIn("ALTER COLUMN raw_payload DROP NOT NULL", self.up)
        self.assertIn("DROP INDEX IF EXISTS idx_tle_entity_epoch;", self.up)
        self.assertIn("tle_history_entity_id_epoch_key", self.up)            # refuses without the unique index
        self.assertIn("'012 is already applied'", self.up)
        for word in ("UPDATE ", "DELETE ", "TRUNCATE"):
            self.assertNotIn(word, self.up)

    def test_down_restores_the_copy_and_index(self):
        self.assertIn("UPDATE tle_history SET raw_payload = omm", self.down)
        self.assertIn("WHERE raw_payload IS NULL AND element_format = 'OMM' AND omm IS NOT NULL", self.down)
        self.assertIn("SET NOT NULL", self.down)
        self.assertIn("CREATE INDEX IF NOT EXISTS idx_tle_entity_epoch ON tle_history (entity_id, epoch DESC)", self.down)
        self.assertIn("DELETE FROM schema_migrations WHERE version = '012'", self.down)


if __name__ == "__main__":
    unittest.main()
