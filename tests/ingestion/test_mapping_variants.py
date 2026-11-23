"""SATCAT OBJECT_TYPE mapping (promoted from tmp/test_mapping_variants.py). Pure, offline."""
import unittest

from ingestion.satcat_bulk import map_satcat_object_type


class SatcatTypeMapping(unittest.TestCase):
    def test_known_codes_and_words(self):
        cases = {
            "PAY": "payload", "PAYLOAD": "payload", " Payload ": "payload",
            "R/B": "rocket_body", "ROCKET BODY": "rocket_body", "ROCKET STAGE": "rocket_body",
            "rocket body": "rocket_body",
            "DEB": "debris", "DEBRIS": "debris", "DEBRIS (FRAG)": "debris",
            "UNK": "unknown", "UNKNOWN": "unknown", "": "unknown", None: "unknown",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(map_satcat_object_type(raw), want)

    def test_unrecognised_type_is_not_counted_as_payload(self):
        # Unrecognised values must never inflate payload counts.
        for raw in ("XYZ", "FOOBAR", "SPACE STATION"):
            self.assertEqual(map_satcat_object_type(raw), "unknown")


if __name__ == "__main__":
    unittest.main()
