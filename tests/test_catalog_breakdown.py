"""Step 13: read-only catalogue breakdown, pure classification rules (no database)."""
import unittest
from datetime import date, datetime, timedelta, timezone

from backend.catalog_breakdown import REASON_ORDER, REASON_TEXT, age_bucket, no_element_reason, sgp4_status

TODAY = date(2026, 11, 25)


def ent(**kw):
    base = {"norad_id": 30000, "name": "OBJECT A", "object_type": "debris", "ops_status_code": "",
            "country": "CIS", "launch_date": date(2005, 1, 1)}
    return {**base, **kw}


class NoElementReason(unittest.TestCase):
    def test_satcat_evidence_wins(self):
        self.assertEqual(no_element_reason(ent(), {"ORBIT_CENTER": "SU", "ORBIT_TYPE": "ORB"}, TODAY)[0], "not_earth_orbit")
        self.assertEqual(no_element_reason(ent(), {"ORBIT_CENTER": "EA", "ORBIT_TYPE": "LAN"}, TODAY)[0], "not_earth_orbit")
        self.assertEqual(no_element_reason(ent(), {"ORBIT_CENTER": "EA", "ORBIT_TYPE": "ORB", "DATA_STATUS_CODE": "NCE"},
                                           TODAY)[0], "satcat_no_elements")

    def test_own_columns(self):
        self.assertEqual(no_element_reason(ent(norad_id=100500, launch_date=date(2026, 11, 1)), None, TODAY)[0],
                         "norad_above_tle_limit")
        self.assertEqual(no_element_reason(ent(launch_date=date(2026, 10, 20)), None, TODAY)[0], "recent_launch")
        self.assertEqual(no_element_reason(ent(name="USA 245", country="US", object_type="payload"), None, TODAY)[0],
                         "us_classified_pattern")
        self.assertEqual(no_element_reason(ent(name="USA 245", country="CIS"), None, TODAY)[0], "outside_ingested_feeds")
        self.assertEqual(no_element_reason(ent(), None, TODAY)[0], "outside_ingested_feeds")

    def test_every_reason_is_explained(self):
        self.assertEqual(set(REASON_ORDER), set(REASON_TEXT))


class Buckets(unittest.TestCase):
    def test_age_buckets_match_catalog_counts_threshold(self):
        self.assertEqual(age_bucket(3.0), "current (<= 3 d)")
        self.assertEqual(age_bucket(3.01), "3-14 d")
        self.assertEqual(age_bucket(14.5), "> 14 d")

    def test_sgp4_status(self):
        iss = {"line1": "1 25544U 98067A   26328.50000000  .00016717  00000-0  30000-3 0  9990",
               "line2": "2 25544  51.6400 208.9163 0006317  69.9862  25.2906 15.50000000 10000",
               "element_format": "TLE", "omm": None}
        status, alt = sgp4_status(iss, datetime(2026, 11, 24, 12, tzinfo=timezone.utc))
        self.assertEqual(status, "ok")
        self.assertTrue(300 < alt < 500)
        self.assertEqual(sgp4_status({"element_format": "TLE", "line1": None, "line2": None, "omm": None},
                                     datetime(2026, 11, 24, tzinfo=timezone.utc))[0], "element_set_invalid")
        decayed, _ = sgp4_status(iss, datetime(2026, 11, 24, tzinfo=timezone.utc) + timedelta(days=3000))
        self.assertTrue(decayed.startswith("sgp4_error_"))


if __name__ == "__main__":
    unittest.main()
