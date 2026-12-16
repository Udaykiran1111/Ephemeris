import psycopg2

def run_migration():
    print("=== EXECUTING SATCAT RECLASSIFICATION ON LIVE POSTGRESQL ===")
    conn = None
    for port in [5435, 5432]:
        try:
            conn = psycopg2.connect(
                dbname='ephemeris', user='ephemeris', password='ephemeris',
                host='127.0.0.1', port=port, connect_timeout=3
            )
            print(f"Connected to PostgreSQL on 127.0.0.1:{port}")
            break
        except Exception as e:
            print(f"Connection port {port} failed: {e}")

    if not conn:
        print("ERROR: Could not connect to Postgres on port 5435 or 5432.")
        return

    cur = conn.cursor()

    print("\n--- 1. BEFORE MIGRATION BREAKDOWN ---")
    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    for r in cur.fetchall():
        print(f"  {r[0]:<15} | COUNT(*): {r[1]}")

    print("\n--- 2. EXECUTING RECLASSIFICATION SQL UPDATES ---")
    
    # 2a. Update debris based on name tokens
    cur.execute("""
        UPDATE entities
        SET object_type = 'debris'
        WHERE (name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' OR name ILIKE '%FRAG %');
    """)
    print(f"Debris rows updated: {cur.rowcount}")

    # 2b. Update rocket bodies based on launch stage / rocket tokens
    cur.execute("""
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
    print(f"Rocket Body rows updated: {cur.rowcount}")

    conn.commit()

    print("\n--- 3. AFTER MIGRATION BREAKDOWN ---")
    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    for r in cur.fetchall():
        print(f"  {r[0]:<15} | COUNT(*): {r[1]}")

    conn.close()

if __name__ == '__main__':
    run_migration()
