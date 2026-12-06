"""Item 5: the clean-seed filter only runs on a build copy and removes every excluded category. Offline, static."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL = (ROOT / "deploy/seed_filter.sql").read_text(encoding="utf-8")
MAKE = (ROOT / "deploy/make_seed.sh").read_text(encoding="utf-8")


class SeedFilter(unittest.TestCase):
    def test_refuses_any_database_but_a_build_copy(self):
        guard = SQL.index("current_database() NOT LIKE 'ephemeris\_seed\_build%'")
        first_change = min(SQL.index(k) for k in ("DELETE", "TRUNCATE", "DROP", "UPDATE"))
        self.assertLess(guard, first_change)
        self.assertIn('BUILD="ephemeris_seed_build_', MAKE)
        self.assertRegex(MAKE, r"pg_dump -U ephemeris -d '\$SRC_DB' -Fc \|")       # the source is only dumped

    def test_every_excluded_category_is_removed(self):
        for stmt in ("DELETE FROM tle_history WHERE source <> 'celestrak'",
                     "DELETE FROM ingestion_runs WHERE source <> 'celestrak'",
                     "DELETE FROM alerts WHERE suppressed_reason = 'synthetic_test_data'",
                     "DROP TABLE IF EXISTS launch_conjunctions, launch_plans, entities_v2"):
            self.assertIn(stmt, SQL)
        truncated = " ".join(re.findall(r"TRUNCATE ([^;]+);", SQL))
        for t in ("users", "cases", "case_alerts", "audit_log", "launch_subscriptions",
                  "plan_trajectories", "plan_screen_results", "plan_sweep_runs"):
            self.assertIn(t, truncated)
        self.assertIn("UPDATE ingestion_scheduler SET enabled = false", SQL)

    def test_immutability_trigger_is_restored(self):
        self.assertEqual(SQL.count("DISABLE TRIGGER USER"), SQL.count("ENABLE TRIGGER USER"))


if __name__ == "__main__":
    unittest.main()
