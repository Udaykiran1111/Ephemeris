"""Offline tests for the V1 Provided Trajectory contract and verdict logic.

These tests deliberately use no database, Docker service, background job, or
catalogue download.  They validate only deterministic request parsing,
timeline construction, candidate generation, and no-data verdict handling.
"""
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from backend.plan.batch_runner import _build_summary, _evaluate_single_candidate_async, execute_adaptive_batch, generate_hourly_candidate_times, generate_minute_rescan_times
from backend.plan.conjunction import evaluate_launch_conjunctions
from backend.plan.mission import TerminalOrbit
from backend.plan.models import ConjunctionMatch, ConjunctionReport, LaunchPlanRequest, MissionRequest
from backend.plan.pdf_report import generate_machine_pdf, generate_plan_pdf
from backend.plan.trajectory import build_trajectory


def provided_payload(**overrides):
    payload = {
        "reference_frame": "TEME",
        "reference_epoch_utc": "2026-01-01T00:00:00Z",
        "time_convention": "seconds_since_reference_epoch",
        "position_units": "km",
        "velocity_units": "km/s",
        "points": [
            {"t_sec": 0, "pos_eci_km": [6378.137, 0, 0], "vel_eci_kms": [0, 0.1, 0]},
            {"t_sec": 15, "pos_eci_km": [6378.2, 1.5, 0], "vel_eci_kms": [0, 0.1, 0]},
        ],
    }
    payload.update(overrides)
    return payload


def mission(payload=None) -> MissionRequest:
    return MissionRequest.model_validate(
        {
            "mission_name": "offline-test",
            "candidate_launch_time": "2026-01-01T00:00:00Z",
            "window_duration_hours": 2,
            "provided_trajectory": payload or provided_payload(),
        }
    )


def complete_without_io(coroutine):
    """Run a coroutine that is expected to complete before an I/O suspension."""
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("offline coroutine unexpectedly suspended for I/O")


class ProvidedTrajectoryContractTests(unittest.TestCase):
    def test_accepts_explicit_teme_envelope(self):
        request = mission()
        self.assertEqual(request.provided_trajectory.reference_frame, "TEME")
        self.assertEqual(request.provided_trajectory.points[1].t_sec, 15)

    def test_rejects_ambiguous_frame_and_sparse_coverage(self):
        with self.assertRaises(ValidationError):
            mission(provided_payload(reference_frame="ECI"))
        with self.assertRaises(ValidationError):
            mission(
                provided_payload(
                    points=[
                        {"t_sec": 0, "pos_eci_km": [6378.137, 0, 0], "vel_eci_kms": [0, 0.1, 0]},
                        {"t_sec": 16, "pos_eci_km": [6378.2, 1.5, 0], "vel_eci_kms": [0, 0.1, 0]},
                    ]
                )
            )

    def test_rejects_duplicate_timestamp_and_non_utc_epoch(self):
        with self.assertRaises(ValidationError):
            mission(
                provided_payload(
                    points=[
                        {"t_sec": 0, "pos_eci_km": [6378.137, 0, 0], "vel_eci_kms": [0, 0.1, 0]},
                        {"t_sec": 0, "pos_eci_km": [6378.2, 1.5, 0], "vel_eci_kms": [0, 0.1, 0]},
                    ]
                )
            )
        with self.assertRaises(ValidationError):
            mission(provided_payload(reference_epoch_utc="2026-01-01T05:30:00+05:30"))

    def test_timeline_retains_source_metadata_and_state_vectors(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="source-provenance",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        self.assertEqual(timeline.reference_frame, "TEME")
        self.assertEqual(timeline.source_reference_epoch_utc, "2026-01-01T00:00:00+00:00")
        self.assertEqual(timeline.points[1].pos_eci, [6378.2, 1.5, 0.0])
        self.assertEqual(timeline.points[1].timestamp, "2026-01-01T00:00:15+00:00")


class CandidateAndVerdictTests(unittest.TestCase):
    def test_hourly_and_minute_candidate_generation_is_bounded_and_deduplicated(self):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        hourly = generate_hourly_candidate_times(base, 2.0)
        self.assertEqual(hourly, [base, base.replace(hour=1), base.replace(hour=2)])
        fine = generate_minute_rescan_times([hourly[1]], base, 2.0, hourly)
        self.assertEqual(fine[0], base.replace(hour=0, minute=50))
        self.assertEqual(fine[-1], base.replace(hour=1, minute=10))
        self.assertNotIn(hourly[1], fine)
        self.assertEqual(len(fine), 20)

    def test_missing_catalogue_is_cannot_screen_not_clear(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="cannot-screen",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        orbit = TerminalOrbit.from_state_vector(timeline.points[-1].pos_eci, timeline.points[-1].vel_eci)
        report = ConjunctionReport(
            plan_name=timeline.plan_name,
            candidate_launch_time=timeline.liftoff_time,
            total_objects_scanned=0,
            conjunctions_found=0,
            matches=[],
            screenable=False,
            data_quality_warnings=["No active catalogue TLE records were available; a clear corridor cannot be determined."],
        )
        result = _build_summary("HOURLY-01", request, request.candidate_launch_time, timeline, orbit, report, "hourly")
        self.assertEqual(result.screening_outcome, "CANNOT_SCREEN")
        self.assertEqual(result.status, "REJECTED")
        self.assertIsNone(result.worst_miss_distance_km)
        self.assertIsNone(result.delta_v_margin_pct)

    def test_offline_batch_returns_cannot_screen_for_every_hour_without_catalogue(self):
        result = complete_without_io(execute_adaptive_batch(None, mission(), catalog=[]))
        self.assertEqual(result.total_simulated, 3)
        self.assertEqual(len(result.top_plans), 0)
        self.assertTrue(all(plan.screening_outcome == "CANNOT_SCREEN" for plan in result.rejection_ledger))

    def test_reports_render_for_unscreenable_provided_trajectory(self):
        request = mission()
        result = complete_without_io(execute_adaptive_batch(None, request, catalog=[]))
        machine_pdf = generate_machine_pdf(request, "MACHINE-OFFLINE", result)
        plan_pdf = generate_plan_pdf(request, "MACHINE-OFFLINE", result, [result.rejection_ledger[0].plan_id])
        self.assertGreater(len(machine_pdf.getvalue()), 100)
        self.assertGreater(len(plan_pdf.getvalue()), 100)

    def test_nearby_object_is_close_approach_and_retains_norad(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="close-approach",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        orbit = TerminalOrbit.from_state_vector(timeline.points[-1].pos_eci, timeline.points[-1].vel_eci)
        encounter = ConjunctionMatch(
            norad_id=25544,
            entity_name="ISS (ZARYA)",
            trajectory_timestamp=timeline.points[1].timestamp,
            t_sec=15,
            miss_distance_km=25.0,
            relative_velocity_km_s=7.5,
            risk_level="low",
        )
        report = ConjunctionReport(
            plan_name=timeline.plan_name,
            candidate_launch_time=timeline.liftoff_time,
            total_objects_scanned=1,
            conjunctions_found=1,
            matches=[encounter],
        )
        result = _build_summary("HOURLY-02", request, request.candidate_launch_time, timeline, orbit, report, "hourly")
        self.assertEqual(result.screening_outcome, "CLOSE_APPROACH")
        self.assertEqual(result.status, "ACCEPTABLE")
        self.assertEqual(result.nearby_objects[0].norad_id, 25544)

    def test_screening_keeps_only_each_objects_closest_sample(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="deduplicate-samples",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        catalog = [{"entity_id": 1, "norad_id": 25544, "name": "synthetic-test-object", "line1": "invalid", "line2": "invalid"}]

        def propagated_state(_catalog, at_time):
            point = timeline.points[0] if at_time.isoformat() == timeline.points[0].timestamp else timeline.points[1]
            # 40 km at the first sample and 20 km at the second sample.
            offset = 40.0 if point.t_sec == 0 else 20.0
            return [{
                "entity_id": 1,
                "norad_id": 25544,
                "name": "synthetic-test-object",
                "eci_x_km": point.pos_eci[0] - offset,
                "eci_y_km": point.pos_eci[1],
                "eci_z_km": point.pos_eci[2],
                "eci_vx_kms": point.vel_eci[0],
                "eci_vy_kms": point.vel_eci[1],
                "eci_vz_kms": point.vel_eci[2],
            }]

        with patch("backend.plan.conjunction.prefilter_catalog_by_altitude", return_value=catalog), patch(
            "backend.plan.conjunction.propagate_positions_vectorized", side_effect=propagated_state
        ), patch(
            "backend.plan.conjunction.get_sat_epoch_dt_from_rec", return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)
        ):
            report = complete_without_io(evaluate_launch_conjunctions(timeline=timeline, catalog=catalog, threshold_km=50.0))

        self.assertTrue(report.screenable)
        self.assertEqual(report.conjunctions_found, 1)
        self.assertEqual(report.matches[0].norad_id, 25544)
        self.assertEqual(report.matches[0].miss_distance_km, 20.0)
        self.assertEqual(report.matches[0].t_sec, 15.0)

    def test_partial_propagation_is_not_a_clearable_catalogue(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="partial-catalogue",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        catalog = [
            {"entity_id": 1, "norad_id": 10001, "name": "one", "line1": "x", "line2": "y"},
            {"entity_id": 2, "norad_id": 10002, "name": "two", "line1": "x", "line2": "y"},
        ]
        propagated = [{
            "entity_id": 1, "norad_id": 10001, "name": "one",
            "eci_x_km": 7000.0, "eci_y_km": 0.0, "eci_z_km": 0.0,
            "eci_vx_kms": 0.0, "eci_vy_kms": 0.0, "eci_vz_kms": 0.0,
        }]
        with patch("backend.plan.conjunction.prefilter_catalog_by_altitude", return_value=catalog), patch(
            "backend.plan.conjunction.propagate_positions_vectorized", return_value=propagated
        ), patch(
            "backend.plan.conjunction.get_sat_epoch_dt_from_rec", return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)
        ):
            report = complete_without_io(evaluate_launch_conjunctions(timeline=timeline, catalog=catalog, threshold_km=1.0))

        self.assertFalse(report.screenable)
        self.assertTrue(any("did not propagate" in warning for warning in report.data_quality_warnings))

    def test_stale_altitude_relevant_tle_is_not_clearable(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="stale-catalogue",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        catalog = [{"entity_id": 1, "norad_id": 10001, "name": "one", "line1": "x", "line2": "y"}]
        propagated = [{
            "entity_id": 1, "norad_id": 10001, "name": "one",
            "eci_x_km": 7000.0, "eci_y_km": 0.0, "eci_z_km": 0.0,
            "eci_vx_kms": 0.0, "eci_vy_kms": 0.0, "eci_vz_kms": 0.0,
        }]
        with patch("backend.plan.conjunction.prefilter_catalog_by_altitude", return_value=catalog), patch(
            "backend.plan.conjunction.propagate_positions_vectorized", return_value=propagated
        ), patch(
            "backend.plan.conjunction.get_sat_epoch_dt_from_rec", return_value=datetime(2025, 12, 1, tzinfo=timezone.utc)
        ):
            report = complete_without_io(evaluate_launch_conjunctions(timeline=timeline, catalog=catalog, threshold_km=1.0))

        self.assertFalse(report.screenable)
        self.assertTrue(any("freshness boundary" in warning for warning in report.data_quality_warnings))

    def test_future_epoch_tle_is_not_used_for_historical_clear(self):
        request = mission()
        timeline = build_trajectory(
            LaunchPlanRequest(
                name="future-epoch-catalogue",
                launch_site_lat=0,
                launch_site_lon=0,
                candidate_launch_time=request.candidate_launch_time,
                provided_trajectory=request.provided_trajectory,
            )
        )
        catalog = [{"entity_id": 1, "norad_id": 10001, "name": "one", "line1": "x", "line2": "y"}]
        propagated = [{
            "entity_id": 1, "norad_id": 10001, "name": "one",
            "eci_x_km": 7000.0, "eci_y_km": 0.0, "eci_z_km": 0.0,
            "eci_vx_kms": 0.0, "eci_vy_kms": 0.0, "eci_vz_kms": 0.0,
        }]
        with patch("backend.plan.conjunction.prefilter_catalog_by_altitude", return_value=catalog), patch(
            "backend.plan.conjunction.propagate_positions_vectorized", return_value=propagated
        ), patch(
            "backend.plan.conjunction.get_sat_epoch_dt_from_rec", return_value=datetime(2026, 1, 2, tzinfo=timezone.utc)
        ):
            report = complete_without_io(evaluate_launch_conjunctions(timeline=timeline, catalog=catalog, threshold_km=1.0))

        self.assertFalse(report.screenable)
        self.assertTrue(any("later than the screening window" in warning for warning in report.data_quality_warnings))

    def test_shifted_provided_trajectory_candidate_is_not_screened(self):
        request = mission()
        shifted_candidate = request.candidate_launch_time.replace(hour=1)
        summary = complete_without_io(
            _evaluate_single_candidate_async("HOURLY-02", request, shifted_candidate, catalog=[], scan_phase="hourly")
        )
        self.assertEqual(summary.screening_outcome, "CANNOT_SCREEN")
        self.assertTrue(any("differs from the supplied trajectory reference epoch" in warning for warning in summary.data_quality_warnings))


if __name__ == "__main__":
    unittest.main()
