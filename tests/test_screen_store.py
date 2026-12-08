"""Trajectory hashing/immutability and screen persistence (Step 7). Offline (fake DB).

Real PostgreSQL behaviour of the immutability trigger is verified on a scratch database by
tools/db/verify_migration_007.py; here we check the hash identity, idempotent storage, that the
migration defines the trigger, and that results are read back from the database (a fresh
connection standing in for an API restart), not from process memory.
"""
import asyncio
import json
import pathlib
import unittest

from backend.plan import screen_store
from tests.test_oem import oem_text

MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "db" / "migrations" / "007_plan_trajectories_and_screens.sql"


class FakeDb:
    """Shared 'database' state; each FakeConn is a separate connection to it."""
    def __init__(self):
        self.trajectories, self.screens = {}, []


class FakeConn:
    def __init__(self, db):
        self.db = db

    async def fetchval(self, sql, *a):
        if "information_schema.columns" in sql:      # Step 16 probe: migration 010 columns absent
            return 0
        assert "INSERT INTO plan_trajectories" in sql
        if a[0] in self.db.trajectories:
            return None
        self.db.trajectories[a[0]] = {"sha256": a[0], "source_format": a[1], "raw_content": a[2], "size_bytes": a[3],
                                      "reference_epoch_utc": a[5], "state_count": a[6], "normalized": a[7],
                                      "source_metadata": a[8], "created_at": "t", "created_by": a[9]}
        return a[0]

    async def fetchrow(self, sql, *a):
        if "INSERT INTO plan_screen_results" in sql:
            row = {"id": len(self.db.screens) + 1, "created_at": "2026-11-24T13:00:00Z", "trajectory_sha256": a[0],
                   "verdict": a[1], "launch_time_utc": a[2], "catalogue_snapshot": a[3], "unresolved": a[4],
                   "unresolved_total": a[5], "result": a[6], "screening_model": a[7], "created_by": a[8]}
            self.db.screens.append(row)
            return row
        if "FROM plan_trajectories WHERE sha256" in sql:
            return self.db.trajectories.get(a[0])
        if "FROM plan_screen_results s JOIN plan_trajectories" in sql:
            for s in self.db.screens:
                if s["id"] == a[0]:
                    t = self.db.trajectories[s["trajectory_sha256"]]
                    return {"screen_id": s["id"], **{k: s[k] for k in ("trajectory_sha256", "verdict", "launch_time_utc",
                            "catalogue_snapshot", "unresolved_total", "result", "screening_model", "created_at",
                            "created_by")}, "source_format": t["source_format"], "size_bytes": t["size_bytes"],
                            "state_count": t["state_count"], "object_name": json.loads(t["source_metadata"]).get("OBJECT_NAME")}
            return None
        raise AssertionError(sql[:60])


def run(c):
    return asyncio.run(c)


class HashAndImmutability(unittest.TestCase):
    def test_sha256_is_of_the_raw_bytes(self):
        raw = oem_text()
        v = screen_store.validate_raw(raw, "oem")
        import hashlib
        self.assertEqual(v["sha256"], hashlib.sha256(raw).hexdigest())
        crlf = oem_text(nl="\r\n")       # same content, different bytes → different identity
        self.assertNotEqual(screen_store.validate_raw(crlf, "oem")["sha256"], v["sha256"])

    def test_storage_is_idempotent_per_hash(self):
        db, raw = FakeDb(), oem_text()
        v = screen_store.validate_raw(raw, "oem")
        first = run(screen_store.store_trajectory(FakeConn(db), raw, "oem", v, "analyst"))
        again = run(screen_store.store_trajectory(FakeConn(db), raw, "oem", v, "someone-else"))
        self.assertEqual((first["created"], again["created"]), (True, False))
        self.assertEqual(db.trajectories[v["sha256"]]["created_by"], "analyst")     # never overwritten
        self.assertEqual(db.trajectories[v["sha256"]]["raw_content"], raw)

    def test_migration_defines_the_immutability_trigger(self):
        sql = MIGRATION.read_text(encoding="utf-8")
        self.assertIn("BEFORE UPDATE OR DELETE ON plan_trajectories", sql)
        self.assertIn("BEFORE TRUNCATE ON plan_trajectories", sql)
        self.assertIn("CHECK (sha256 ~ '^[0-9a-f]{64}$')", sql)
        self.assertNotIn("DROP TABLE", sql)
        self.assertNotIn("DELETE FROM", sql)

    def test_json_input_validated_with_the_same_contract(self):
        bad = json.dumps({"reference_frame": "ECI"}).encode()
        v = screen_store.validate_raw(bad, "json")
        self.assertFalse(v["ok"])
        self.assertTrue(any(e.startswith("reference_frame") for e in v["errors"]))


class Persistence(unittest.TestCase):
    def test_screen_is_read_back_through_a_new_connection(self):
        db, raw = FakeDb(), oem_text()
        v = screen_store.validate_raw(raw, "oem")
        run(screen_store.store_trajectory(FakeConn(db), raw, "oem", v, None))
        result = {"outcome": "CANNOT_SCREEN", "launch_time_utc": "2026-11-24T12:00:00Z", "statement": "x",
                  "unresolved": [{"norad_id": 1}], "unresolved_total": 1}
        saved = run(screen_store.save_screen(FakeConn(db), v["sha256"], result, {"feeds": {}}, "analyst"))
        # "Restart": a different connection object, nothing shared but the database.
        back = run(screen_store.get_screen(FakeConn(db), saved["screen_id"], "shared", "analyst"))
        self.assertEqual(back["verdict"], "CANNOT_SCREEN")
        self.assertEqual(back["result"]["unresolved_total"], 1)
        self.assertEqual(back["object_name"], "TESTSAT")
        self.assertEqual(back["trajectory_sha256"], v["sha256"])

    def test_store_module_keeps_no_result_state(self):
        mutable = [k for k, val in vars(screen_store).items()
                   if not k.startswith("__") and isinstance(val, (dict, list, set)) and k != "FORMATS"]
        self.assertEqual(mutable, [])


if __name__ == "__main__":
    unittest.main()


class StoredFormat(unittest.TestCase):
    """TEST_GUIDE 3.8 (found by tools/qa/run_guide_checks.py): a reopened screen equals the one first returned;
    datetimes were stored with str() ('2026-12-06 08:30:39+00:00') while the response said '...T08:30:39Z'."""

    def test_storage_matches_response_serialisation(self):
        from datetime import datetime, timezone

        from pydantic import TypeAdapter
        d = {"freshness": {"last_success_at": datetime(2026, 12, 6, 8, 30, 39, 576589, tzinfo=timezone.utc)}, "x": [1.5]}
        self.assertEqual(json.loads(screen_store._dumps(d)), json.loads(TypeAdapter(dict).dump_json(d)))
        src = pathlib.Path(screen_store.__file__).read_text(encoding="utf-8")
        save = src.split("async def save_screen", 1)[1].split("\nasync def ", 1)[0]
        self.assertNotIn("default=str", save)


class PerUserScreens(unittest.TestCase):
    """Saved screens are personal (security audit S-05): only the creator lists, reads or exports them."""

    def test_visibility_rule(self):
        mine = {"created_by": "ana", "result": {"data_scope": "shared"}}
        self.assertTrue(screen_store.visible(mine, "ana", "shared"))
        self.assertFalse(screen_store.visible(mine, "ben", "shared"))
        self.assertFalse(screen_store.visible(mine, None, "shared"))
        self.assertFalse(screen_store.visible(mine, "owner", "owner"))           # not even the owner scope
        legacy = {"created_by": None, "data_scope": "shared"}                    # stored before created_by existed
        self.assertFalse(screen_store.visible(legacy, "ana", "shared"))
        self.assertTrue(screen_store.visible(legacy, "owner", "owner"))
        owner_screen = {"created_by": "ana", "result": {"data_scope": "owner"}}
        self.assertFalse(screen_store.visible(owner_screen, "ana", "shared"))

    def test_other_users_screen_is_none_and_sql_filters_by_creator(self):
        db, raw = FakeDb(), oem_text()
        v = screen_store.validate_raw(raw, "oem")
        run(screen_store.store_trajectory(FakeConn(db), raw, "oem", v, "ana"))
        result = {"outcome": "CANNOT_SCREEN", "launch_time_utc": "2026-11-24T12:00:00Z", "statement": "x",
                  "unresolved": [], "unresolved_total": 0}
        saved = run(screen_store.save_screen(FakeConn(db), v["sha256"], result, {}, "ana"))
        self.assertIsNotNone(run(screen_store.get_screen(FakeConn(db), saved["screen_id"], "shared", "ana")))
        self.assertIsNone(run(screen_store.get_screen(FakeConn(db), saved["screen_id"], "shared", "ben")))
        self.assertIsNone(run(screen_store.get_screen(FakeConn(db), saved["screen_id"], "shared", None)))
        self.assertIn("s.created_by = $3", screen_store.VISIBLE_SQL)
        self.assertIn("s.created_by IS NULL AND $2::text = 'owner'", screen_store.VISIBLE_SQL)

    def test_routes_pass_the_requester(self):
        import inspect
        from backend.routers import plan
        for fn in (plan.list_saved_screens, plan.get_saved_screen, plan.export_saved_screen):
            self.assertIn("_actor(authorization)", inspect.getsource(fn))
