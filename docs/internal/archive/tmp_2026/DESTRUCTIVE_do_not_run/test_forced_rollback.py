"""
Forced Rollback Test Script.

1. Attempts to create a case titled '[AUTO] ROLLBACK_TEST_CASE' inside `async with conn.transaction():`.
2. Intentionally inserts a invalid alert_id (99999999) to trigger a PostgreSQL Foreign Key Violation.
3. Catches the exception and verifies that SELECT * FROM cases WHERE title LIKE '%ROLLBACK_TEST_CASE%' returns ZERO rows.
"""
import asyncio
import asyncpg

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    print("=== STEP 1: Starting Transaction for ROLLBACK_TEST_CASE ===")
    
    test_title = "[AUTO] ROLLBACK_TEST_CASE"
    
    try:
        async with conn.transaction():
            case_row = await conn.fetchrow(
                """
                INSERT INTO cases (title, created_by, notes)
                VALUES ($1, 'conjunction_engine', 'This row should be rolled back cleanly')
                RETURNING id
                """,
                test_title
            )
            print(f"  Inside transaction: Inserted case #{case_row['id']}")

            # Insert valid alert link (e.g. alert ID 396636)
            await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)", case_row["id"], 396636)
            print("  Inside transaction: Inserted valid case_alerts link for alert 396636")

            # FORCED FAILURE: Attempt to insert non-existent alert_id to trigger FK violation
            print("  Inside transaction: Executing invalid INSERT with non-existent alert_id=99999999...")
            await conn.execute("INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, 99999999)", case_row["id"])
            
    except asyncpg.exceptions.ForeignKeyViolationError as fk_err:
        print(f"\n>>> EXPECTED EXCEPTION CAUGHT: {fk_err.__class__.__name__}: {fk_err}")
    except Exception as err:
        print(f"\n>>> EXCEPTION CAUGHT: {err.__class__.__name__}: {err}")

    print("\n=== STEP 2: Verifying Rollback in Database ===")
    matching_cases = await conn.fetch("SELECT id, title, created_at FROM cases WHERE title LIKE '%ROLLBACK_TEST_CASE%'")
    print(f"  Query: SELECT * FROM cases WHERE title LIKE '%ROLLBACK_TEST_CASE%'")
    print(f"  Rows returned: {len(matching_cases)}")
    for r in matching_cases:
        print("    ", dict(r))
        
    if len(matching_cases) == 0:
        print("\n>>> SUCCESS: Zero rows returned! Transaction rolled back cleanly and completely.")
    else:
        print("\n>>> FAILURE: Row still exists in database!")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
