"""Offline fixture tests; run with the standard-library unittest runner."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from offline_validation import (
    exceeds_threshold,
    inclination_delta_deg,
    inclination_rate_deg_per_day,
    pair_level_alerts,
    recoverable_pair,
    tle_checksum_ok,
)


FIXTURE_PATH = Path(__file__).with_name("maneuver_pair_fixtures.json")


class OfflineManeuverFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.cases = cls.fixture["cases"]
        cls.threshold = cls.fixture["threshold_deg_per_day"]

    def test_frozen_tle_lines_have_valid_checksums(self) -> None:
        for case in self.cases:
            for role in ("previous", "current"):
                with self.subTest(case=case["case_id"], role=role):
                    tle = case[role]
                    self.assertTrue(tle_checksum_ok(tle["line1"]))
                    self.assertTrue(tle_checksum_ok(tle["line2"]))

    def test_deterministic_full_precision_rate_recomputation(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["case_id"]):
                expected = case["expected"]
                self.assertAlmostEqual(
                    inclination_delta_deg(case),
                    expected["inclination_delta_deg"],
                    delta=1e-12,
                )
                self.assertAlmostEqual(
                    inclination_rate_deg_per_day(case),
                    expected["inclination_rate_deg_per_day"],
                    delta=1e-12,
                )
                self.assertEqual(
                    exceeds_threshold(inclination_rate_deg_per_day(case), self.threshold),
                    expected["triggers_at_fixture_threshold"],
                )
                for alert in case["alert_records"]:
                    self.assertAlmostEqual(
                        alert["trigger_value"],
                        expected["inclination_rate_deg_per_day"],
                        delta=1e-12,
                    )

    def test_repeated_alert_rows_collapse_to_one_event_per_pair(self) -> None:
        repeated = [case for case in self.cases if case["case_id"].startswith(("C5_", "C6_", "C7_", "C8_"))]
        grouped = pair_level_alerts(repeated)
        self.assertEqual(len(repeated), 4)
        self.assertEqual(sum(len(case["alert_records"]) for case in repeated), 8)
        self.assertEqual({case["pair_key"] for case in repeated}, set(grouped))
        for case in repeated:
            self.assertEqual(len(grouped[case["pair_key"]]), 2)

    def test_missing_provenance_is_not_silently_reconstructed(self) -> None:
        exceptions = self.fixture["provenance_exceptions"]
        self.assertEqual(len(exceptions), 1)
        exception = exceptions[0]
        self.assertEqual(exception["case_id"], "C9_image_missing_provenance")
        self.assertEqual(exception["label"], "unknown")
        self.assertFalse(recoverable_pair(exception))
        self.assertNotIn("previous", exception)
        self.assertNotIn("current", exception)

    def test_inclusive_threshold_boundary(self) -> None:
        self.assertFalse(exceeds_threshold(self.threshold - 1e-12, self.threshold))
        self.assertTrue(exceeds_threshold(self.threshold, self.threshold))
        self.assertTrue(exceeds_threshold(self.threshold + 1e-12, self.threshold))

    def test_no_fixture_is_mislabeled_as_ground_truth(self) -> None:
        self.assertTrue(all(case["label"] == "unknown" for case in self.cases))
        self.assertTrue(all(item["label"] == "unknown" for item in self.fixture["provenance_exceptions"]))


if __name__ == "__main__":
    unittest.main()
