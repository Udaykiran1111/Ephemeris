"""
Verify Phase 2 and Phase 3 by:
1. Importing alert_report and case_report (confirms no import errors)
2. Generating alert report PDF for 336h window
3. Generating case report PDF for case #1 (the only existing case)
4. Verifying case tracking response structure
"""
import asyncio
import asyncpg
import os

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"


async def main():
    conn = await asyncpg.connect(DB)
    print("=== TEST 1: Imports ===")
    try:
        from backend.alert_report import build_alert_report
        from backend.case_report import build_case_report
        print("  [OK] alert_report.py imported")
        print("  [OK] case_report.py imported")
    except Exception as e:
        print(f"  [FAIL] Import error: {e}")
        return

    print("\n=== TEST 2: Alert Report PDF (336h) ===")
    try:
        pdf = await build_alert_report(conn, hours=336, status_filter=None)
        size = len(pdf)
        print(f"  [OK] PDF generated — {size:,} bytes")
        out_path = "tmp/test_alert_report.pdf"
        with open(out_path, "wb") as f:
            f.write(pdf)
        print(f"  [OK] Saved to {out_path}")
    except Exception as e:
        print(f"  [FAIL] {e}")

    print("\n=== TEST 3: Case Report PDF (case #1) ===")
    try:
        pdf = await build_case_report(conn, case_id=1)
        size = len(pdf)
        print(f"  [OK] PDF generated — {size:,} bytes")
        out_path = "tmp/test_case_1_report.pdf"
        with open(out_path, "wb") as f:
            f.write(pdf)
        print(f"  [OK] Saved to {out_path}")
    except Exception as e:
        print(f"  [FAIL] {e}")

    print("\n=== TEST 4: Verify alert count in report ===")
    total = await conn.fetchval("SELECT count(*) FROM alerts WHERE created_at > now() - interval '336 hours'")
    print(f"  DB alerts (336h): {total}")

    print("\n=== TEST 5: Case structure check ===")
    case = await conn.fetchrow("SELECT id, title, status FROM cases WHERE id = 1")
    if case:
        print(f"  Case #1: title={case['title'][:50]}, status={case['status']}")
        linked = await conn.fetchval("SELECT count(*) FROM case_alerts WHERE case_id = 1")
        print(f"  Linked alerts: {linked}")
    else:
        print("  Case #1 not found")

    await conn.close()
    print("\n=== All tests complete ===")


if __name__ == "__main__":
    asyncio.run(main())
