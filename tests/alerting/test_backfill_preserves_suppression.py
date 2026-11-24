"""Re-rating must never un-suppress reviewed suppressions (e.g. synthetic_test_data). Offline."""
import asyncio
import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "backfill004", Path(__file__).resolve().parents[2] / "tools" / "db" / "backfill_alert_severity_004.py")
backfill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backfill)


class NoDbConn:
    async def fetchrow(self, *a):
        return None   # no element sets -> age unknown, no propagation


def row(**over):
    base = {"id": 1, "rule": "maneuver_detected", "trigger_value": 0.25, "detail": "{}",
            "created_at": datetime(2026, 8, 14, tzinfo=timezone.utc), "status": "open",
            "existing_suppressed": None, "entity_id": 10, "related_entity_id": None,
            "norad_a": 26113, "norad_b": None}
    base.update(over)
    return base


def plan(r):
    p, _ = asyncio.run(backfill.plan_row(NoDbConn(), r))
    return p[4]


class PreserveSuppression(unittest.TestCase):
    def test_synthetic_kept_on_rerate(self):
        self.assertEqual(plan(row(existing_suppressed="synthetic_test_data")), "synthetic_test_data")
        self.assertEqual(plan(row(rule="conjunction_risk", trigger_value=3.42, related_entity_id=11,
                                  norad_a=68883, norad_b=26113, existing_suppressed="synthetic_test_data")),
                         "synthetic_test_data")

    def test_invalid_elements_kept_on_rerate(self):
        self.assertEqual(plan(row(existing_suppressed="invalid_elements")), "invalid_elements")

    def test_derived_reasons_are_recomputed(self):
        # A stale derived reason does not stick when the rule no longer applies.
        self.assertIsNone(plan(row(existing_suppressed="same_assembly:co_moving")))
        self.assertEqual(plan(row(rule="catalog_gap", existing_suppressed=None)), "superseded_by_ingestion_status")


if __name__ == "__main__":
    unittest.main()
