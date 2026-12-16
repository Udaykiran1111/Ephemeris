import psycopg2
import sys

def main():
    print("=== LIVE DB SATCAT RECLASSIFICATION MIGRATION ===")
    conn = None
    for port in [5435, 5432]:
        try:
            conn = psycopg2.connect(
                dbname='ephemeris', user='ephemeris', password='ephemeris',
                host='127.0.0.1', port=port, connect_timeout=2
            )
            print(f"Connected to Postgres on port {port}")
            break
        except Exception as e:
            print(f"Port {port} failed: {e}")

    if not conn:
        print("ERROR: Cannot connect to Postgres")
        return

    cur = conn.cursor()

    # Pre-migration breakdown
    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    print("BEFORE Migration object_type Breakdown:")
    for r in cur.fetchall():
        print(f"  {r[0]}: {r[1]}")

    # Run reclassification SQL
    cur.execute("""
        UPDATE entities
        SET object_type = 'debris'
        WHERE (name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' OR name ILIKE '%FRAG %');
    """)
    deb_updated = cur.rowcount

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
    rb_updated = cur.rowcount

    conn.commit()

    # Post-migration breakdown
    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    print("\nAFTER Migration object_type Breakdown:")
    for r in cur.fetchall():
        print(f"  {r[0]}: {r[1]}")

    conn.close()

if __name__ == '__main__':
    main()
