"""Fast import test that avoids loading heavy RAG/transformer dependencies."""
import asyncio, asyncpg, sys, traceback

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)

    print("=== TEST 1: alert_report import ===")
    try:
        from backend.alert_report import build_alert_report, _compute_severity
        sev, ratio = _compute_severity(2.0, 1.0)
        print(f"  [OK] alert_report imported, severity fn: {sev} @ {ratio:.1f}x")
    except Exception as e:
        print(f"  [FAIL] {e}")
        traceback.print_exc()

    print("\n=== TEST 2: case_report import ===")
    try:
        from backend.case_report import build_case_report
        print("  [OK] case_report imported")
    except Exception as e:
        print(f"  [FAIL] {e}")
        traceback.print_exc()

    print("\n=== TEST 3: Alert Report PDF gen (336h, full window) ===")
    try:
        from backend.alert_report import build_alert_report
        pdf = await build_alert_report(conn, hours=336)
        print(f"  [OK] Alert PDF: {len(pdf):,} bytes")
        with open("tmp/test_alert_report.pdf", "wb") as f:
            f.write(pdf)
        print("  [OK] Saved to tmp/test_alert_report.pdf")
    except Exception as e:
        print(f"  [FAIL] {e}")
        traceback.print_exc()

    print("\n=== TEST 4: Case Report PDF gen (case #1) ===")
    try:
        from backend.case_report import build_case_report
        pdf = await build_case_report(conn, case_id=1)
        print(f"  [OK] Case PDF: {len(pdf):,} bytes")
        with open("tmp/test_case1_report.pdf", "wb") as f:
            f.write(pdf)
        print("  [OK] Saved to tmp/test_case1_report.pdf")
    except Exception as e:
        print(f"  [FAIL] {e}")
        traceback.print_exc()

    print("\n=== TEST 5: Live DB stats (with_tle, without_tle query) ===")
    try:
        active_ids = [r["id"] for r in await conn.fetch(
            "SELECT id FROM entities WHERE object_type='payload' AND ops_status_code IN ('+','P','B','X') AND decay_date IS NULL"
        )]
        with_tle = await conn.fetchval(
            "SELECT count(DISTINCT entity_id) FROM tle_history WHERE entity_id = ANY($1) AND epoch > now() - interval '30 days'",
            active_ids
        ) or 0
        without_tle = len(active_ids) - with_tle
        print(f"  [OK] Active payload IDs: {len(active_ids)}")
        print(f"  [OK] With TLE (last 30d): {with_tle}")
        print(f"  [OK] Without TLE: {without_tle}")
    except Exception as e:
        print(f"  [FAIL] {e}")
        traceback.print_exc()

    await conn.close()
    print("\n=== DONE ===")

if __name__ == "__main__":
    asyncio.run(main())
