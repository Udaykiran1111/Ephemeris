import psycopg2
import sys

def inspect_db():
    log_path = "d:/Downloads/ephemeris1/tmp/inspect_log.txt"
    logs = []

    conn = None
    for port in [5435, 5432]:
        try:
            conn = psycopg2.connect(dbname='ephemeris', user='ephemeris', password='ephemeris', host='127.0.0.1', port=port)
            logs.append(f"Connected to DB on port {port}")
            break
        except Exception as e:
            logs.append(f"Port {port} error: {e}")

    if not conn:
        with open(log_path, "w") as f:
            f.write("\n".join(logs))
        print("Failed to connect")
        return

    cur = conn.cursor()

    cur.execute("SELECT object_type, count(*) FROM entities GROUP BY object_type ORDER BY count DESC;")
    logs.append("Current DB Breakdown:")
    for r in cur.fetchall():
        logs.append(f"  {r[0]:<15} : {r[1]}")

    # Let's inspect rocket bodies or names that SHOULD be rocket bodies or debris!
    cur.execute("SELECT id, norad_id, name, object_type FROM entities WHERE name ILIKE '%R/B%' OR name ILIKE '%ROCKET%' OR name ILIKE '%STAGE%' OR name ILIKE '%DELTA%' OR name ILIKE '%CENTAUR%' LIMIT 20;")
    logs.append("\nSample rocket body matching names in DB:")
    rb_samples = cur.fetchall()
    for r in rb_samples:
        logs.append(f"  norad={r[1]} | name={r[2]} | object_type={r[3]}")

    logs.append(f"Total matching rocket body names found: {len(rb_samples)}")

    # Let's check how many total entities in DB have 'R/B' or rocket names
    cur.execute("""
        SELECT COUNT(*) FROM entities 
        WHERE name ILIKE '%R/B%' OR name ILIKE '%ROCKET%' OR name ILIKE '%STAGE%' 
           OR name ILIKE '%CENTAUR%' OR name ILIKE '%DELTA%' OR name ILIKE '%ATLAS%' 
           OR name ILIKE '%TITAN%' OR name ILIKE '%AGENA%' OR name ILIKE '%SL-%' 
           OR name ILIKE '%BRIZ%' OR name ILIKE '%FREGAT%' OR name ILIKE '%CZ-%' 
           OR name ILIKE '%ARIANE%' OR name ILIKE '%PSLV%' OR name ILIKE '%GSLV%';
    """)
    logs.append(f"DB entities matching common rocket body tokens: {cur.fetchone()[0]}")

    cur.execute("""
        SELECT COUNT(*) FROM entities 
        WHERE name ILIKE '%DEB%' OR name ILIKE '%DEBRIS%' OR name ILIKE '%FRAGMENT%' OR name ILIKE '%FRAG %';
    """)
    logs.append(f"DB entities matching debris tokens: {cur.fetchone()[0]}")

    conn.close()

    with open(log_path, "w") as f:
        f.write("\n".join(logs))
    print("Inspection written to tmp/inspect_log.txt")

if __name__ == '__main__':
    inspect_db()
