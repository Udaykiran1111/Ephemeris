import asyncio
import asyncpg

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    cases = await conn.fetch("SELECT id, title, status FROM cases ORDER BY id")
    print("=== CASES ===")
    for c in cases:
        print(f"  id={c['id']} status={c['status']} title={c['title'][:60]}")
    
    if cases:
        real_id = cases[0]["id"]
        print(f"\n=== Case Report PDF for case #{real_id} ===")
        from backend.case_report import build_case_report
        pdf = await build_case_report(conn, case_id=real_id)
        print(f"  [OK] Case PDF: {len(pdf):,} bytes")
        out_path = f"tmp/test_case_{real_id}_report.pdf"
        with open(out_path, "wb") as f:
            f.write(pdf)
        print(f"  [OK] Saved to {out_path}")
    
    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
