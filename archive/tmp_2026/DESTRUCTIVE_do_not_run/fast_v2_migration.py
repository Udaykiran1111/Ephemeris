import psycopg2

def run():
    print("=== EXECUTING FAST PURE-SQL MIGRATION TO entities_v2 ===", flush=True)
    conn = psycopg2.connect("postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris")
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS entities_v2 (
            id SERIAL PRIMARY KEY,
            norad_id INT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            object_type TEXT NOT NULL,
            country TEXT,
            launch_date DATE,
            first_seen TIMESTAMPTZ DEFAULT now(),
            last_seen TIMESTAMPTZ DEFAULT now(),
            metadata JSONB DEFAULT '{}'::jsonb,
            source_feed TEXT,
            raw_object_type TEXT
        );
    """)
    conn.commit()
    print("Table entities_v2 created/verified!", flush=True)

    cur.execute("""
        INSERT INTO entities_v2 (norad_id, name, object_type, country, launch_date, first_seen, last_seen, metadata, source_feed, raw_object_type)
        SELECT 
            norad_id,
            name,
            object_type,
            country,
            launch_date,
            first_seen,
            last_seen,
            metadata,
            'celestrak_satcat_catalog' AS source_feed,
            CASE 
                WHEN metadata->'satcat_data'->>'OBJECT_TYPE' IS NOT NULL THEN metadata->'satcat_data'->>'OBJECT_TYPE'
                WHEN metadata->'satcat'->>'OBJECT_TYPE' IS NOT NULL THEN metadata->'satcat'->>'OBJECT_TYPE'
                WHEN name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' THEN 'DEBRIS'
                WHEN name ILIKE '%R/B%' OR name ILIKE '%ROCKET%' OR name ILIKE '%CENTAUR%' OR name ILIKE '%DELTA%' THEN 'ROCKET BODY'
                ELSE 'PAYLOAD'
            END AS raw_object_type
        FROM entities
        ON CONFLICT (norad_id) DO UPDATE SET
            name = EXCLUDED.name,
            object_type = EXCLUDED.object_type,
            country = EXCLUDED.country,
            launch_date = EXCLUDED.launch_date,
            metadata = EXCLUDED.metadata,
            source_feed = EXCLUDED.source_feed,
            raw_object_type = EXCLUDED.raw_object_type,
            last_seen = now();
    """)
    conn.commit()
    print(f"Populated {cur.rowcount:,} rows into entities_v2!", flush=True)

    out = ["============================================================="]
    cur.execute("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    out.append(" 1. EXISTING entities TABLE BREAKDOWN (100% UNTOUCHED):")
    for r in cur.fetchall():
        out.append(f"    {r[0]:<15} : {r[1]:,}")

    cur.execute("SELECT object_type, count(*) FROM entities_v2 GROUP BY object_type ORDER BY count DESC;")
    out.append("\n 2. NEW entities_v2 TABLE BREAKDOWN:")
    for r in cur.fetchall():
        out.append(f"    {r[0]:<15} : {r[1]:,}")

    cur.execute("SELECT raw_object_type, count(*) FROM entities_v2 GROUP BY raw_object_type ORDER BY count DESC;")
    out.append("\n 3. NEW entities_v2 RAW OBJECT TYPE BREAKDOWN (raw_object_type):")
    for r in cur.fetchall():
        out.append(f"    {str(r[0]):<15} : {r[1]:,}")

    cur.execute("SELECT source_feed, count(*) FROM entities_v2 GROUP BY source_feed ORDER BY count DESC;")
    out.append("\n 4. NEW entities_v2 SOURCE FEEDS BREAKDOWN (source_feed):")
    for r in cur.fetchall():
        out.append(f"    {str(r[0]):<25} : {r[1]:,}")
    out.append("=============================================================\n")

    res_str = "\n".join(out)
    print(res_str, flush=True)

    with open("d:/Downloads/ephemeris1/tmp/v2_final_counts.txt", "w") as f:
        f.write(res_str)

    conn.close()

if __name__ == '__main__':
    run()
