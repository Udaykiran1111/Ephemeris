import psycopg2
import sys

for port in [5435, 5432]:
    print(f"Trying port {port}...", flush=True)
    try:
        conn = psycopg2.connect(
            f"postgresql://ephemeris:ephemeris@127.0.0.1:{port}/ephemeris",
            connect_timeout=2
        )
        cur = conn.cursor()
        cur.execute("SELECT object_type, count(*) FROM entities GROUP BY object_type;")
        rows = cur.fetchall()
        print(f"SUCCESS on port {port}:", rows, flush=True)
        cur.close()
        conn.close()
        break
    except Exception as e:
        print(f"FAILED on port {port}: {e}", flush=True)
