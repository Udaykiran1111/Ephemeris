"""OMM element path: parity with TLE, record dispatch, validation. Offline."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from sgp4 import exporter
from sgp4.api import Satrec

from backend.elements import (
    ElementSetError, canonical_omm_json, international_designator, normalize_omm_epoch,
    rev_at_epoch, satrec_from_omm, satrec_from_record, validate_omm,
)
from backend.propagation import elements_from_record, elements_from_tle, propagate_position, propagate_record

L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
T0 = datetime(2019, 12, 9, 20, 42, 0, tzinfo=timezone.utc)


def iss_omm() -> dict:
    return exporter.export_omm(Satrec.twoline2rv(L1, L2), "ISS (ZARYA)")


class OmmTleParity(unittest.TestCase):
    def test_propagation_matches_tle_within_1m(self):
        tle = {"line1": L1, "line2": L2, "element_format": "TLE", "omm": None}
        omm = {"line1": None, "line2": None, "element_format": "OMM", "omm": iss_omm()}
        for hours in (0, 1.5, 12, 72):
            t = T0 + timedelta(hours=hours)
            a, b = propagate_record(tle, t), propagate_record(omm, t)
            dr = sum((x - y) ** 2 for x, y in zip(a["position_km"], b["position_km"])) ** 0.5
            dv = sum((x - y) ** 2 for x, y in zip(a["velocity_km_s"], b["velocity_km_s"])) ** 0.5
            self.assertLess(dr, 1e-3, f"{hours} h: {dr} km")
            self.assertLess(dv, 1e-6, f"{hours} h: {dv} km/s")

    def test_tle_record_path_identical_to_legacy_function(self):
        rec = {"line1": L1, "line2": L2}
        self.assertEqual(propagate_record(rec, T0), propagate_position(L1, L2, T0))
        self.assertEqual(elements_from_record(rec), elements_from_tle(L1, L2))

    def test_derived_elements_agree(self):
        a = elements_from_tle(L1, L2)
        b = elements_from_record({"omm": iss_omm()})
        for k in ("inclination_deg", "eccentricity", "raan_deg", "apogee_km", "perigee_km"):
            self.assertAlmostEqual(a[k], b[k], places=6, msg=k)


class RecordDispatch(unittest.TestCase):
    def test_jsonb_text_omm_accepted(self):
        rec = {"line1": None, "line2": None, "omm": json.dumps(iss_omm())}
        self.assertIsNotNone(propagate_record(rec, T0))

    def test_six_digit_catalogue_number(self):
        f = iss_omm()
        f.update(NORAD_CAT_ID=270123, OBJECT_ID="2026-999A", OBJECT_NAME="SIX DIGIT TEST")
        rec = {"line1": None, "line2": None, "element_format": "OMM", "omm": f}
        self.assertEqual(satrec_from_record(rec).satnum, 270123)
        self.assertIsNotNone(propagate_record(rec, T0))
        self.assertEqual(international_designator(rec), "2026-999A")
        self.assertEqual(rev_at_epoch(rec), 20248)

    def test_no_elements_is_an_error_not_a_guess(self):
        with self.assertRaises(ElementSetError):
            satrec_from_record({"line1": None, "line2": None, "omm": None})
        self.assertIsNone(propagate_record({"line1": None, "line2": None}, T0))

    def test_tle_designator_and_rev_fallbacks(self):
        rec = {"line1": L1, "line2": L2}
        self.assertEqual(international_designator(rec), "1998-067A")
        self.assertEqual(rev_at_epoch(rec), 20248)
        # Single-digit year: legacy parser produced "205-..." for 2005.
        l1_2005 = L1[:9] + "05012A  " + L1[17:]
        self.assertEqual(international_designator({"line1": l1_2005}), "2005-012A")


class OmmValidation(unittest.TestCase):
    def test_missing_and_bad_fields_rejected(self):
        f = iss_omm(); del f["BSTAR"]
        self.assertIn("missing:BSTAR", validate_omm(f))
        f = iss_omm(); f["EPOCH"] = "yesterday"
        self.assertIn("bad:EPOCH", validate_omm(f))
        f = iss_omm(); f["ECCENTRICITY"] = float("nan")
        self.assertIn("nonfinite:ECCENTRICITY", validate_omm(f))
        f = iss_omm(); f["ECCENTRICITY"] = 1.2
        self.assertIn("range:ECCENTRICITY", validate_omm(f))
        with self.assertRaises(ElementSetError):
            satrec_from_omm({**iss_omm(), "MEAN_MOTION": None})

    def test_epoch_normalisation(self):
        self.assertEqual(normalize_omm_epoch("2026-11-23T10:00:00"), "2026-11-23T10:00:00.000000")
        self.assertEqual(normalize_omm_epoch("2026-11-23T10:00:00.5Z"), "2026-11-23T10:00:00.5")
        self.assertEqual(validate_omm({**iss_omm(), "EPOCH": "2019-12-09T16:38:29"}), [])

    def test_canonical_json_is_order_and_whitespace_independent(self):
        f = iss_omm()
        reordered = json.loads(json.dumps(dict(reversed(list(f.items()))), indent=4))
        self.assertEqual(canonical_omm_json(f), canonical_omm_json(reordered))


if __name__ == "__main__":
    unittest.main()
