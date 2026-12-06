"""Approved severity table and same-assembly rules. Pure, offline."""
import unittest

from backend.alerting.assemblies import (
    STATION_CORE_NORADS, is_co_moving, registry_assembly, same_assembly_reason,
)
from backend.alerting.severity import (
    CRITICAL, EXPERIMENTAL_MANEUVER_LABEL, HIGH, INFO, LOW, MEDIUM, SCREENING_LABEL,
    at_least, classify, display_severity,
)

FRESH = 0.5  # days


class ConjunctionSeverity(unittest.TestCase):
    def test_inversion_regression(self):
        # Old ratio model: 0.1 km / 5 km = 0.02 -> "Low". Must be CRITICAL.
        self.assertEqual(classify("conjunction_risk", 0.1, max_element_age_days=FRESH).level, CRITICAL)
        self.assertEqual(display_severity("conjunction_risk", 0.1, {"max_element_age_days": FRESH}), "Critical")

    def test_boundaries(self):
        cases = [(0.0, CRITICAL), (0.999, CRITICAL), (1.0, HIGH), (3.42, HIGH), (5.0, HIGH), (5.01, LOW)]
        for km, want in cases:
            with self.subTest(km=km):
                self.assertEqual(classify("conjunction_risk", km, max_element_age_days=FRESH).level, want)

    def test_stale_or_unknown_age_downgrades_to_medium(self):
        s = classify("conjunction_risk", 0.2, max_element_age_days=3.5)
        self.assertEqual(s.level, MEDIUM)
        self.assertIn("stale data", s.reason)
        self.assertIn("would be critical", s.reason)
        self.assertEqual(classify("conjunction_risk", 0.2, max_element_age_days=3.0).level, CRITICAL)
        self.assertEqual(classify("conjunction_risk", 0.2).level, MEDIUM)

    def test_label_on_conjunction_rules(self):
        self.assertEqual(classify("conjunction_risk", 2.0, max_element_age_days=1).label, SCREENING_LABEL)
        self.assertEqual(SCREENING_LABEL, "TLE-based screening, not operational")
        p = classify("co_orbital_proximity", 3.4, max_element_age_days=FRESH)
        self.assertEqual((p.level, p.label), (HIGH, SCREENING_LABEL))


class OtherRules(unittest.TestCase):
    def test_decay(self):
        self.assertEqual(classify("orbit_decay_anomaly", 40, {"curr_perigee_km": 199.9}).level, HIGH)
        self.assertEqual(classify("orbit_decay_anomaly", 40, {"curr_perigee_km": 200.0}).level, MEDIUM)
        self.assertEqual(classify("orbit_decay_anomaly", 40, {}).level, MEDIUM)

    def test_maneuver_is_experimental_and_capped(self):
        s = classify("maneuver_detected", 50.0)  # any rate
        self.assertEqual((s.level, s.experimental), (MEDIUM, True))
        # every alert carries the screening label; maneuver keeps its "Experimental" wording after it
        self.assertEqual(s.label, "TLE-based screening, not operational. " + EXPERIMENTAL_MANEUVER_LABEL)

    def test_catalog_gap_is_info_even_when_very_stale(self):
        # Old ratio model: 30 d / 3 d = 10 -> "Critical".
        self.assertEqual(classify("catalog_gap", 30.0).level, INFO)

    def test_default_visibility(self):
        self.assertTrue(at_least(CRITICAL, HIGH) and at_least(HIGH, HIGH))
        self.assertFalse(at_least(MEDIUM, HIGH) or at_least(INFO, HIGH))

    def test_display_prefers_stored(self):
        self.assertEqual(display_severity("conjunction_risk", 0.1, {}, "high"), "High")


class Assemblies(unittest.TestCase):
    def test_registry_pairs_from_live_alerts(self):
        self.assertEqual(registry_assembly(26400, 25544), "ISS")    # ZVEZDA-ZARYA
        self.assertEqual(registry_assembly(36086, 49044), "ISS")    # POISK-NAUKA
        self.assertEqual(registry_assembly(48274, 54216), "CSS")    # TIANHE-MENGTIAN
        self.assertIsNone(registry_assembly(25544, 48274))          # ISS-CSS: different stations
        self.assertIsNone(registry_assembly(25544, 69796))          # ISS - deployed free-flyer
        self.assertIsNone(registry_assembly(25544, 25544))
        self.assertIn(36086, STATION_CORE_NORADS)

    def test_co_moving(self):
        self.assertTrue(is_co_moving([0.01, 0.2, 0.9], [0.0, 0.0002, 0.0009]))
        self.assertFalse(is_co_moving([0.01, 1.2], [0.0, 0.0]))          # separates > 1 km
        self.assertFalse(is_co_moving([0.01, 0.2], [0.0, 0.01]))         # relative speed > 1 m/s
        self.assertFalse(is_co_moving([], []))

    def test_reason_strings_match_db_check_constraint(self):
        allowed = {"registry:ISS", "registry:CSS", "co_moving"}
        self.assertIn(same_assembly_reason(25544, 26700), allowed)
        self.assertEqual(same_assembly_reason(1, 2, [0.1], [0.0]), "co_moving")
        self.assertIsNone(same_assembly_reason(1, 2, [0.1, 3.0], [0.0, 0.5]))


if __name__ == "__main__":
    unittest.main()


class CoDeployedClusterV2(unittest.TestCase):
    """severity-v2: same launch + slow relative drift -> MEDIUM (never suppressed)."""

    def test_launch_key(self):
        from backend.alerting.severity import launch_key
        self.assertEqual(launch_key("2026-156BD"), "2026-156")
        self.assertEqual(launch_key("2026-156BE"), launch_key("2026-156BG"))
        self.assertNotEqual(launch_key("2026-095V"), launch_key("2000-017A"))
        self.assertIsNone(launch_key(None))
        self.assertIsNone(launch_key("bogus"))

    def test_live_cases(self):
        from backend.alerting.severity import SEVERITY_MODEL_VERSION
        self.assertEqual(SEVERITY_MODEL_VERSION, "severity-v3")
        # RAFS / NOVA-1: fresh elements, 0.924 km, same launch 2026-156, 4.2 m/s
        s = classify("conjunction_risk", 0.939, max_element_age_days=0.7,
                     launch_a="2026-156BG", launch_b="2026-156BE", rel_speed_kms=0.0042)
        self.assertEqual(s.level, MEDIUM)
        self.assertIn("co-deployed cluster: same launch 2026-156", s.reason)
        self.assertIn("would be critical", s.reason)
        self.assertEqual(s.label, SCREENING_LABEL)
        # IMAGE / KUIPER: different launches, km/s -> distance rule only
        s = classify("conjunction_risk", 3.42, max_element_age_days=0.5,
                     launch_a="2026-095V", launch_b="2000-017A", rel_speed_kms=5.3)
        self.assertEqual(s.level, HIGH)

    def test_needs_both_same_launch_and_slow_drift(self):
        fast = classify("conjunction_risk", 0.5, max_element_age_days=0.5,
                        launch_a="2026-156BD", launch_b="2026-156BE", rel_speed_kms=0.011)
        self.assertEqual(fast.level, CRITICAL)            # same launch but > 10 m/s
        unknown = classify("conjunction_risk", 0.5, max_element_age_days=0.5,
                           launch_a="2026-156BD", launch_b="2026-156BE", rel_speed_kms=None)
        self.assertEqual(unknown.level, CRITICAL)         # no speed -> no downgrade guess
        other = classify("conjunction_risk", 0.5, max_element_age_days=0.5,
                         launch_a="2026-156BD", launch_b="2026-157A", rel_speed_kms=0.001)
        self.assertEqual(other.level, CRITICAL)

    def test_co_orbital_downgraded_too_and_both_reasons_kept(self):
        p = classify("co_orbital_proximity", 0.8, launch_a="2026-156BD", launch_b="2026-156BE",
                     rel_speed_kms=0.003)
        self.assertEqual(p.level, MEDIUM)
        s = classify("conjunction_risk", 0.855, max_element_age_days=7.06,
                     launch_a="2026-156BE", launch_b="2026-156BD", rel_speed_kms=0.0032)
        self.assertIn("stale data", s.reason)
        self.assertIn("co-deployed cluster", s.reason)


class CoOrbitalStaleV3(unittest.TestCase):
    """severity-v3: co_orbital_proximity gets the same stale-data downgrade as conjunctions."""

    def test_fresh_stays_high(self):
        self.assertEqual(classify("co_orbital_proximity", 3.4, max_element_age_days=1.0).level, HIGH)

    def test_stale_or_unknown_age_downgrades(self):
        s = classify("co_orbital_proximity", 3.42, max_element_age_days=9.55,
                     launch_a="2026-095V", launch_b="2000-017A", rel_speed_kms=5.3)
        self.assertEqual(s.level, MEDIUM)
        self.assertIn("stale data: element set 9.6 d old > 3 d", s.reason)
        self.assertIn("would be high", s.reason)
        self.assertEqual(classify("co_orbital_proximity", 3.42).level, MEDIUM)

    def test_boundary_and_combined_reasons(self):
        self.assertEqual(classify("co_orbital_proximity", 1.0, max_element_age_days=3.0).level, HIGH)
        s = classify("co_orbital_proximity", 0.8, max_element_age_days=4.0,
                     launch_a="2026-156BD", launch_b="2026-156BE", rel_speed_kms=0.003)
        self.assertIn("stale data", s.reason)
        self.assertIn("co-deployed cluster", s.reason)
