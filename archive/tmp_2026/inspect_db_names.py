import asyncpg
import asyncio

async def inspect_entity_names():
    log_path = "d:/Downloads/ephemeris1/tmp/inspect_out.txt"
    lines = ["=== INSPECTING ACTUAL ENTITY NAMES IN DATABASE ==="]

    def log(msg):
        lines.append(msg)
        with open(log_path, "w") as f:
            f.write("\n".join(lines))
        print(msg, flush=True)

    log("Connecting to PostgreSQL...")
    conn = await asyncpg.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    
    total = await conn.fetchval("SELECT count(*) FROM entities;")
    log(f"Total rows in entities table: {total}")

    keywords = ["R/B", "ROCKET", "STAGE", "CENTAUR", "DELTA", "ATLAS", "TITAN", "AGENA", "SL-", "BRIZ", "FREGAT", "CZ-", "LM-", "ARIANE", "PSLV", "GSLV"]
    
    found = {}
    for kw in keywords:
        count = await conn.fetchval("SELECT count(*) FROM entities WHERE name ILIKE $1;", f"%{kw}%")
        found[kw] = count

    log("\nName keyword counts in entities table:")
    for kw, count in found.items():
        log(f"  {kw:<15} : {count}")

    # Check how many distinct NORAD IDs in entities match CelesTrak SATCAT OBJECT_TYPE
    # Let's inspect some names that DO NOT match payload or debris
    samples = await conn.fetch("SELECT norad_id, name, object_type FROM entities WHERE object_type = 'payload' LIMIT 30;")
    log("\nSample entities categorized as 'payload':")
    for s in samples:
        log(f"  norad={s['norad_id']:<6} | name={s['name']:<35} | type={s['object_type']}")

    await conn.close()
    log("Done inspection!")

if __name__ == '__main__':
    asyncio.run(inspect_entity_names())
