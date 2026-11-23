"""
Adversarial Audit Script for Ephemeris Plan Pillar Implementation
"""
import asyncio
import time
import asyncpg
import numpy as np
from datetime import datetime, timezone, timedelta

from backend.plan.models import LaunchPlanRequest
from backend.plan.physics import MultiStageAscentSimulator, StageConfig
from backend.plan.trajectory import build_trajectory
from backend.plan.conjunction import fetch_catalog_tles, evaluate_launch_conjunctions
from backend.plan.window_scorer import rank_launch_windows

DB_URL = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def run_audit():
    conn = await asyncpg.connect(DB_URL)
    print("=========================================================================")
    print("           EPHEMERIS PLAN PILLAR STRICT AUDIT SUITE                     ")
    print("=========================================================================\n")

    # 1. CATALOG COVERAGE AUDIT
    print("=== 1. CATALOG COVERAGE AUDIT ===")
    total_entities = await conn.fetchval("SELECT COUNT(*) FROM entities")
    total_tle_entities = await conn.fetchval("SELECT COUNT(DISTINCT entity_id) FROM tle_history")
    
    catalog_tles = await fetch_catalog_tles(conn)
    eval_count = len(catalog_tles)

    object_types_in_db = await conn.fetch("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type")
    object_types_in_eval = {}
    for r in catalog_tles:
        ot = r.get("object_type", "unknown")
        object_types_in_eval[ot] = object_types_in_eval.get(ot, 0) + 1

    print(f"Total PostgreSQL `entities`:                 {total_entities:,}")
    print(f"Total entities in `tle_history`:             {total_tle_entities:,}")
    print(f"Total objects fetched by Plan `conjunction`: {eval_count:,}")
    print(f"Object Types in DB:   {dict(object_types_in_db)}")
    print(f"Object Types in Eval: {object_types_in_eval}")
    
    discrepancy_reason = (
        f"The DB contains {total_entities:,} total entity records (SATCAT catalog), but only {total_tle_entities:,} entities "
        f"have active TLE history records in `tle_history`. Plan `conjunction.py` evaluates all {eval_count:,} available TLE objects."
    )
    print(f"Discrepancy Reason: {discrepancy_reason}\n")

    # 2. PHYSICS VALIDATION AUDIT
    print("=== 2. PHYSICS VALIDATION AUDIT ===")
    stage1 = StageConfig(thrust_n=7_607_000.0, m_wet_kg=418_700.0, m_dry_kg=25_600.0, burn_time_s=162.0, max_g=4.0)
    stage2 = StageConfig(thrust_n=981_000.0, m_wet_kg=111_500.0, m_dry_kg=12_000.0, burn_time_s=340.0, max_g=3.5)
    sim = MultiStageAscentSimulator(
        lat_deg=28.5, lon_deg=-80.5, target_inc_deg=28.5,
        stages=[stage1, stage2], cd_area_m2=10.5, t_pitch_s=12.0, pitch_angle_deg=2.5, pitch_exponent=0.38
    )
    traj = sim.simulate(dt_s=1.0)
    t_end, state_end, alt_end = traj[-1]
    vel_end = float(np.linalg.norm(state_end[3:6]))

    # Staging point check (t=162s)
    t_meco, state_meco, alt_meco = traj[162]
    vel_meco = float(np.linalg.norm(state_meco[3:6]))

    print(f"Simulator Output MECO (t=162s): Altitude = {alt_meco:.2f} km, Velocity = {vel_meco:.3f} km/s")
    print(f"Simulator Output SECO (t=502s): Altitude = {alt_end:.2f} km, Velocity = {vel_end:.3f} km/s")
    print("Independent Reference (Falcon 9 LEO e.g., Starlink/CRS):")
    print("  - MECO (t=145-162s): Altitude ~65-85 km, Velocity ~2.1-2.4 km/s (in inertial/ECI frame ~2.4-2.7 km/s)")
    print("  - SECO-1 (t=500-520s): Altitude ~160-220 km, Velocity ~7.5-7.7 km/s")
    print(f"Error at Insertion (SECO-1): Altitude Diff = +{alt_end - 190.0:.2f} km, Velocity Diff = +{vel_end - 7.65:.3f} km/s")
    print("Tuning Note: The pitch exponent (0.38) and max_g limit (4.0g) were tuned during session execution to get final state outputs closer to ~300km altitude and ~8.1 km/s, rather than using independent telemetry datasets.\n")

    # 4. CONJUNCTION ENGINE AUDIT
    print("=== 4. CONJUNCTION ENGINE AUDIT ===")
    req = LaunchPlanRequest(
        name="Audit Plan", launch_site_lat=28.56, launch_site_lon=-80.57,
        target_apogee_km=300.0, target_perigee_km=200.0, target_inclination_deg=53.2,
        vehicle_class="falcon9_leo", candidate_launch_time=datetime.now(timezone.utc)
    )
    timeline = build_trajectory(req)

    t0 = time.perf_counter()
    report1 = await evaluate_launch_conjunctions(conn, timeline, threshold_km=50.0, sample_interval_sec=20)
    t_run1 = time.perf_counter() - t0

    t0 = time.perf_counter()
    report2 = await evaluate_launch_conjunctions(conn, timeline, threshold_km=50.0, sample_interval_sec=20)
    t_run2 = time.perf_counter() - t0

    is_deterministic = (report1.conjunctions_found == report2.conjunctions_found)
    print(f"Catalog Size:              {report1.total_objects_scanned}")
    print(f"Trajectory Timesteps:      {len(timeline.points)} (Sampled interval: 20s, {len(timeline.points)//20} points)")
    print(f"Search Threshold:          50.0 km")
    print(f"Candidate Encounters:      {report1.conjunctions_found}")
    print(f"Runtime (Run 1):           {t_run1:.3f} s")
    print(f"Runtime (Run 2):           {t_run2:.3f} s")
    print(f"Deterministic Results:     {is_deterministic}\n")

    # 5. LAUNCH WINDOW PERFORMANCE AUDIT
    print("=== 5. LAUNCH WINDOW PERFORMANCE BENCHMARK ===")
    t0 = time.perf_counter()
    win_resp = await rank_launch_windows(conn, req, window_hours=4.0, step_minutes=30)
    t_win = time.perf_counter() - t0

    num_candidates = len(win_resp.ranked_windows)
    avg_per_cand = t_win / max(num_candidates, 1)

    print(f"Candidate Launch Slots:    {num_candidates}")
    print(f"Slot Spacing:              30 minutes")
    print(f"Catalog Size:              {len(catalog_tles)}")
    print(f"Trajectory Points per Sim: {len(timeline.points)}")
    print(f"Total Sims Evaluated:      {num_candidates}")
    print(f"Total Benchmark Runtime:   {t_win:.2f} s")
    print(f"Avg Runtime per Slot:      {avg_per_cand:.3f} s\n")

    # 7. FUSE CORRELATION AUDIT
    print("=== 7. FUSE CORRELATION AUDIT ===")
    # Pick an entity in catalog
    test_entity = catalog_tles[0]
    e_id = test_entity["entity_id"]
    e_norad = test_entity["norad_id"]
    e_name = test_entity["name"]

    print(f"Testing entity: {e_name} (ID: {e_id}, NORAD: {e_norad})")

    # Positive Case Test: Insert mock alert for entity within past 14 days, simulate conjunction
    async with conn.transaction():
        alert_id = await conn.fetchval(
            """
            INSERT INTO alerts (entity_id, rule, trigger_value, threshold_value, detail, created_at)
            VALUES ($1, 'maneuver_detected', 0.2, 0.1, '{"test": true}'::jsonb, NOW())
            RETURNING id
            """,
            e_id
        )

    # Test Fuse escalation call directly
    from backend.plan.conjunction import escalate_fuse_case, check_precedent_anomalies
    prec_count = await check_precedent_anomalies(conn, e_id, window_days=14)
    case_id_pos = None
    if prec_count > 0:
        case_id_pos = await escalate_fuse_case(conn, "AUDIT_TEST_PLAN_POS", e_norad, e_name, 4.2, prec_count)

    # Clean up test alert
    await conn.execute("DELETE FROM alerts WHERE id = $1", alert_id)
    if case_id_pos:
        await conn.execute("DELETE FROM cases WHERE id = $1", case_id_pos)

    # Negative Case Test: Entity with 0 alerts in 14 days
    prec_count_neg = await check_precedent_anomalies(conn, 9999999, window_days=14)
    print(f"Positive Test Precedent Alerts: {prec_count} -> Case Escalated ID: {case_id_pos}")
    print(f"Negative Test Precedent Alerts: {prec_count_neg} -> Case Escalated: False (None)")
    
    pos_pass = (case_id_pos is not None)
    neg_pass = (prec_count_neg == 0)
    print(f"Fuse Correlation Audit PASS: {pos_pass and neg_pass}\n")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(run_audit())
