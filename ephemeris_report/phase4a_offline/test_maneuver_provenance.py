"""Dependency-free tests for Phase 4A provenance; no database or API startup."""

from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime, timezone

from backend.maneuver_provenance import (
    MANEUVER_ALGORITHM_VERSION,
    RAW_TLE_HASH_FORMAT,
    build_maneuver_provenance,
    canonical_configuration,
    compose_maneuver_alert_detail,
    configuration_digest,
    raw_tle_hash,
)
from backend.schemas import AlertOut
from backend.anomaly import check_orbit_decay_and_maneuvers


PREV_EPOCH = datetime(2026, 8, 2, 21, 56, 34, 315566, tzinfo=timezone.utc)
CURR_EPOCH = datetime(2026, 8, 2, 23, 30, 43, 725599, tzinfo=timezone.utc)
PROCESSING_TIME = datetime(2026, 8, 3, 18, 54, 27, 601469, tzinfo=timezone.utc)


def sample_row(**overrides):
    row = {
        "prev_tle_history_id": 190361,
        "curr_tle_history_id": 205334,
        "prev_epoch": PREV_EPOCH,
        "curr_epoch": CURR_EPOCH,
        "prev_line1": "1 64391U 25127X   26214.91428606  .00024688  00000+0  90291-3 0  9992",
        "prev_line2": "2 64391  42.9959  73.6829 0000686 229.1405 130.9388 15.27607162 64831",
        "curr_line1": "1 64391U 25127X   26214.97967275  .00023185  00000+0  84894-3 0  9991",
        "curr_line2": "2 64391  43.0026  73.3158 0001552 267.7653  92.3021 15.27597357 64846",
        "prev_source": "celestrak",
        "curr_source": "celestrak",
        "prev_fetched_at": datetime(2026, 8, 3, 4, 55, 26, 250570, tzinfo=timezone.utc),
        "curr_fetched_at": datetime(2026, 8, 3, 18, 35, 24, 683363, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


def sample_configuration(**overrides):
    config = canonical_configuration(
        threshold_deg_per_day=0.1,
        cooldown_days=7,
        history_window_days=14,
        minimum_gap_seconds_exclusive=3600,
    )
    config.update(overrides)
    return config


def build_sample(**overrides):
    values = {
        "entity_id": 197417,
        "norad_id": 64391,
        "previous": sample_row(),
        "current": sample_row(),
        "elapsed_seconds": 5649.410033,
        "previous_inclination_deg": 42.9959,
        "current_inclination_deg": 43.0026,
        "rate_deg_per_day": 0.10246733669865765,
        "threshold_deg_per_day": 0.1,
        "configuration": sample_configuration(),
        "processing_timestamp": PROCESSING_TIME,
        "run_id": "test-run-001",
        "algorithm_version": MANEUVER_ALGORITHM_VERSION,
        "source_revision": "test-revision",
    }
    values.update(overrides)
    return build_maneuver_provenance(**values)


class ManeuverProvenanceTests(unittest.TestCase):
    def test_captures_exact_tle_ids_and_full_precision_calculation(self):
        provenance = build_sample()
        self.assertEqual(provenance["provenance_status"], "complete")
        self.assertEqual(provenance["inputs"]["previous"]["tle_history_id"], 190361)
        self.assertEqual(provenance["inputs"]["current"]["tle_history_id"], 205334)
        self.assertEqual(provenance["inputs"]["previous"]["epoch"], PREV_EPOCH.isoformat())
        self.assertEqual(provenance["inputs"]["current"]["epoch"], CURR_EPOCH.isoformat())
        self.assertEqual(provenance["calculation"]["elapsed_seconds"], 5649.410033)
        self.assertAlmostEqual(provenance["calculation"]["signed_inclination_delta_deg"], 0.006700000000002149)
        self.assertEqual(provenance["calculation"]["absolute_inclination_rate_deg_per_day"], 0.10246733669865765)

    def test_raw_hashes_and_configuration_digest_are_deterministic(self):
        row = sample_row()
        expected_hash = hashlib.sha256(
            f"{RAW_TLE_HASH_FORMAT}\x00{row['prev_line1']}\n{row['prev_line2']}".encode("utf-8")
        ).hexdigest()
        self.assertEqual(raw_tle_hash(row["prev_line1"], row["prev_line2"]), expected_hash)
        self.assertNotEqual(raw_tle_hash(row["prev_line1"] + " ", row["prev_line2"]), expected_hash)
        first = configuration_digest({"b": 2, "a": 1})
        second = configuration_digest({"a": 1, "b": 2})
        self.assertEqual(first, second)
        self.assertNotEqual(first, configuration_digest({"a": 1, "b": 3}))

    def test_comparison_key_is_stable_for_repeated_runs(self):
        first = build_sample(run_id="run-a", processing_timestamp=PROCESSING_TIME)
        second = build_sample(run_id="run-b", processing_timestamp=datetime(2026, 8, 4, tzinfo=timezone.utc))
        self.assertEqual(first["comparison"]["key"], second["comparison"]["key"])
        self.assertNotEqual(first["processing"]["run_id"], second["processing"]["run_id"])

    def test_comparison_key_changes_for_input_or_configuration_change(self):
        baseline = build_sample()["comparison"]["key"]
        changed_input = build_sample(previous=sample_row(prev_tle_history_id=190362))["comparison"]["key"]
        changed_config = build_sample(configuration=sample_configuration(threshold_deg_per_day=0.2))["comparison"]["key"]
        self.assertNotEqual(baseline, changed_input)
        self.assertNotEqual(baseline, changed_config)

    def test_legacy_alert_detail_contract_is_preserved(self):
        provenance = build_sample()
        detail = compose_maneuver_alert_detail(
            previous_inclination_deg=42.9959,
            current_inclination_deg=43.0026,
            rate_deg_per_day=0.10246733669865765,
            days_elapsed=5649.410033 / 86400.0,
            current_epoch=CURR_EPOCH,
            provenance=provenance,
        )
        self.assertEqual(
            {"type", "prev_inc_deg", "curr_inc_deg", "inc_rate_deg_per_day", "days_elapsed", "curr_epoch"},
            set(detail) - {"provenance"},
        )
        self.assertEqual(detail["provenance"]["comparison"]["key"], provenance["comparison"]["key"])

    def test_alert_api_model_accepts_historical_and_provenance_details(self):
        historical = {
            "id": 1,
            "entity_id": 197417,
            "related_entity_id": None,
            "rule": "maneuver_detected",
            "trigger_value": 0.10246733669865765,
            "threshold_value": 0.1,
            "detail": {"type": "inclination_change", "curr_epoch": CURR_EPOCH.isoformat()},
            "created_at": PROCESSING_TIME,
            "status": "open",
        }
        self.assertEqual(AlertOut(**historical).detail, historical["detail"])
        new_detail = dict(historical["detail"])
        new_detail["provenance"] = build_sample()
        self.assertEqual(AlertOut(**{**historical, "detail": new_detail}).detail, new_detail)

    def test_missing_provenance_is_explicit_and_does_not_fabricate_key(self):
        missing = sample_row(prev_tle_history_id=None, prev_line1=None, prev_line2=None)
        provenance = build_sample(previous=missing, current=missing)
        self.assertEqual(provenance["provenance_status"], "incomplete")
        self.assertIsNone(provenance["inputs"]["previous"]["raw_tle_sha256"])
        self.assertIsNone(provenance["comparison"]["key"])
        self.assertTrue(any(warning.startswith("missing_required_provenance:") for warning in provenance["quality_warnings"]))

    def test_detector_keeps_threshold_behavior_and_writes_namespaced_provenance(self):
        row = sample_row()
        detector_row = {
            **row,
            "entity_id": 197417,
            "norad_id": 64391,
            "curr_inc": 0.1,
            "prev_inc": 0.0,
            "curr_perigee": 500.0,
            "prev_perigee": 500.0,
            "days_elapsed": 1.0,
            "curr_epoch": CURR_EPOCH,
            "prev_epoch": PREV_EPOCH,
        }

        class FakeConnection:
            def __init__(self):
                self.executed = []

            async def fetch(self, *_args):
                return [detector_row]

            async def fetchval(self, *_args):
                return None

            async def execute(self, *args):
                self.executed.append(args)

        async def run_detector():
            connection = FakeConnection()
            count = await check_orbit_decay_and_maneuvers(connection)
            return count, connection.executed

        # The fake connection's awaitables complete synchronously, so drive the
        # coroutine directly.  This stays offline and avoids creating Windows'
        # Proactor event loop (which is blocked in this sandbox environment).
        coroutine = run_detector()
        try:
            coroutine.send(None)
        except StopIteration as completed:
            count, executed = completed.value
        else:
            coroutine.close()
            self.fail("Fake detector work unexpectedly required an event loop")
        self.assertEqual(count, 1)  # exact 0.1 remains an inclusive threshold hit
        self.assertEqual(len(executed), 1)
        detail = json.loads(executed[0][4])
        self.assertEqual(detail["inc_rate_deg_per_day"], 0.1)
        self.assertEqual(detail["provenance"]["inputs"]["previous"]["tle_history_id"], 190361)
        self.assertEqual(detail["provenance"]["inputs"]["current"]["tle_history_id"], 205334)


if __name__ == "__main__":
    unittest.main()
