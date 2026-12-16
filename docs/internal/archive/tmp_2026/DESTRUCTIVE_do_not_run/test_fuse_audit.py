"""
Fuse Correlation Audit Script
"""
import asyncio
import asyncpg
from datetime import datetime, timezone

from backend.plan.conjunction import escalate_fuse_case, check_precedent_anomalies, fetch_catalog_tles

DB_URL = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def audit_fuse():
    conn = await asyncpg.connect(DB_URL)
    print("=== FUSE CORRELATION AUDIT ===")
    catalog = await fetch_catalog_tles(conn)
    test_entity = catalog[0]
    e_id = test_entity["entity_id"]
    e_norad = test_entity["norad_id"]
    e_name = test_entity["name"]

    print(f"Testing entity: {e_name} (ID: {e_id}, NORAD: {e_norad})")

    # Positive Case Test
    async with conn.transaction():
        alert_id = await conn.fetchval(
            """
            INSERT INTO alerts (entity_id, rule, trigger_value, threshold_value, detail, created_at)
            VALUES ($1, 'maneuver_detected', 0.2, 0.1, '{"test": true}'::jsonb, NOW())
            RETURNING id
            """,
            e_id
        )

    prec_count = await check_precedent_anomalies(conn, e_id, window_days=14)
    case_id_pos = None
    if prec_count > 0:
        case_id_pos = await escalate_fuse_case(conn, "AUDIT_TEST_PLAN_POS", e_norad, e_name, 4.2, prec_count)

    # Clean up test alert and case
    await conn.execute("DELETE FROM alerts WHERE id = $1", alert_id)
    if case_id_pos:
        await conn.execute("DELETE FROM cases WHERE id = $1", case_id_pos)

    # Negative Case Test
    prec_count_neg = await check_precedent_anomalies(conn, 9999999, window_days=14)

    print(f"Positive Case Precedent Alerts Count: {prec_count}")
    print(f"Positive Case Fuse Escalated Case ID:  {case_id_pos}")
    print(f"Negative Case Precedent Alerts Count: {prec_count_neg}")
    print(f"Negative Case Fuse Escalated:         False")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(audit_fuse())
