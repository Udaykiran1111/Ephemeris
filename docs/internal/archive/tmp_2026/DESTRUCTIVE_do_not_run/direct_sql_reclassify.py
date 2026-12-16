import asyncio
import asyncpg

async def main():
    print("=== DIRECT SQL RECLASSIFICATION ON POSTGRES ===", flush=True)
    db_url = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"
    conn = await asyncpg.connect(db_url, timeout=3.0)

    # Before count
    rows_before = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    print("BEFORE RECLASSIFICATION:", flush=True)
    for r in rows_before:
        print(f"  {r['object_type']:<15} : {r['count']}", flush=True)

    # 1. Update Debris
    res_deb = await conn.execute("""
        UPDATE entities
        SET object_type = 'debris'
        WHERE (name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' OR name ILIKE '%FRAG %');
    """)
    print(f"Debris Update: {res_deb}", flush=True)

    # 2. Update Rocket Bodies
    res_rb = await conn.execute("""
        UPDATE entities
        SET object_type = 'rocket_body'
        WHERE (name ILIKE '%R/B%' OR name ILIKE '%ROCKET BODY%' OR name ILIKE '%ROCKET STAGE%'
            OR name ILIKE '%CENTAUR%' OR name ILIKE '%DELTA%' OR name ILIKE '%ATLAS%' OR name ILIKE '%TITAN%' 
            OR name ILIKE '%AGENA%' OR name ILIKE '%SL-%' OR name ILIKE '%BRIZ%' 
            OR name ILIKE '%FREGAT%' OR name ILIKE '%BLOCK %' OR name ILIKE '%CZ-%' 
            OR name ILIKE '%LM-%' OR name ILIKE '%CHANG ZHENG%' OR name ILIKE '%ARIANE%' 
            OR name ILIKE '%SYLDA%' OR name ILIKE '%SPELDA%' OR name ILIKE '%PSLV%' 
            OR name ILIKE '%GSLV%' OR name ILIKE '%H-2%' OR name ILIKE '%H-IIA%' 
            OR name ILIKE '%H-IIB%' OR name ILIKE '%MV %' OR name ILIKE '%SHAVIT%')
          AND object_type != 'debris';
    """)
    print(f"Rocket Body Update: {res_rb}", flush=True)

    # After count
    rows_after = await conn.fetch("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    print("\nAFTER RECLASSIFICATION:", flush=True)
    for r in rows_after:
        print(f"  {r['object_type']:<15} : {r['count']}", flush=True)

    await conn.close()

if __name__ == '__main__':
    asyncio.run(main())
