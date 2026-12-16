import asyncio
import asyncpg
from backend.config import load_settings
from backend.reports import build_situation_report

async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    print("=== TESTING PDF SITUATION REPORT REDESIGN GENERATION ===")
    
    pdf_bytes = await build_situation_report(conn, hours=24)
    out_path = "tmp/situation_report_redesign.pdf"
    with open(out_path, "wb") as f:
        f.write(pdf_bytes)
        
    print(f"Successfully generated redesign PDF situation report ({len(pdf_bytes):,} bytes) -> {out_path}")
    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
