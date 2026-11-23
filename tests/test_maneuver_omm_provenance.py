"""Maneuver provenance hashes canonical OMM JSON when line1/line2 are NULL. Offline."""
import hashlib
import json
import unittest
from datetime import datetime, timezone

from sgp4 import exporter
from sgp4.api import Satrec

from backend.maneuver_provenance import (
    RAW_OMM_HASH_FORMAT, RAW_TLE_HASH_FORMAT, build_maneuver_provenance, canonical_configuration,
    element_set_hash, raw_omm_hash, raw_tle_hash,
)

L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
OMM = exporter.export_omm(Satrec.twoline2rv(L1, L2), "ISS (ZARYA)")
CFG = canonical_configuration(threshold_deg_per_day=0.1, cooldown_days=7,
                              history_window_days=14, minimum_gap_seconds_exclusive=3600)


def _expected_omm_hash(fields: dict) -> str:
    canon = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(f"{RAW_OMM_HASH_FORMAT}\x00{canon}".encode("utf-8")).hexdigest()


def _row(**over):
    base = {
        "prev_tle_history_id": 1, "curr_tle_history_id": 2,
        "prev_epoch": datetime(2026, 11, 20, tzinfo=timezone.utc),
        "curr_epoch": datetime(2026, 11, 21, tzinfo=timezone.utc),
        "prev_line1": None, "prev_line2": None, "curr_line1": None, "curr_line2": None,
        "prev_omm": OMM, "curr_omm": json.dumps(OMM),   # dict and jsonb-text forms
        "prev_source": "celestrak", "curr_source": "celestrak",
    }
    base.update(over)
    return base


def _build(row):
    return build_maneuver_provenance(
        entity_id=10, norad_id=25544, previous=row, current=row, elapsed_seconds=86400.0,
        previous_inclination_deg=51.6, current_inclination_deg=51.8, rate_deg_per_day=0.2,
        threshold_deg_per_day=0.1, configuration=CFG,
        processing_timestamp=datetime(2026, 11, 24, tzinfo=timezone.utc), run_id="r",
        source_revision="test")


class OmmProvenance(unittest.TestCase):
    def test_omm_rows_hash_canonical_json_and_are_complete(self):
        p = _build(_row())
        self.assertEqual(p["provenance_status"], "complete", p["quality_warnings"])
        for side in ("previous", "current"):
            inp = p["inputs"][side]
            self.assertEqual(inp["element_format"], "OMM")
            self.assertEqual(inp["raw_element_hash_format"], RAW_OMM_HASH_FORMAT)
            self.assertEqual(inp["raw_element_sha256"], _expected_omm_hash(OMM))
            self.assertIsNone(inp["raw_tle_sha256"])
        # dict vs jsonb text of the same record hash identically
        self.assertEqual(p["inputs"]["previous"]["raw_element_sha256"],
                         p["inputs"]["current"]["raw_element_sha256"])

    def test_value_change_changes_hash(self):
        changed = {**OMM, "INCLINATION": OMM["INCLINATION"] + 1e-4}
        self.assertNotEqual(raw_omm_hash(OMM), raw_omm_hash(changed))

    def test_tle_rows_unchanged(self):
        fmt, hfmt, h = element_set_hash(L1, L2, OMM)
        self.assertEqual((fmt, hfmt), ("TLE", RAW_TLE_HASH_FORMAT))
        self.assertEqual(h, raw_tle_hash(L1, L2))   # lines win when both are present

    def test_neither_lines_nor_omm_is_incomplete(self):
        p = _build(_row(prev_omm=None))
        self.assertEqual(p["provenance_status"], "incomplete")
        self.assertIsNone(p["inputs"]["previous"]["raw_element_sha256"])
        self.assertTrue(any("previous_line1" in w for w in p["quality_warnings"]))


if __name__ == "__main__":
    unittest.main()
