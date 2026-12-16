import psycopg2
import urllib.request
import json
import sys

def debug_satcat():
    print("=== DEBUGGING SATCAT DATABASE UPDATE ===")
    conn = None
    for port in [5435, 5432]:
        try:
            conn = psycopg2.connect(dbname='ephemeris', user='ephemeris', password='ephemeris', host='127.0.0.1', port=port)
            print(f"Connected to DB on port {port}")
            break
        except Exception as e:
            print(f"Port {port} failed: {e}")

    if not conn:
        print("Could not connect to database!")
        return

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), MIN(norad_id), MAX(norad_id) FROM entities;")
    ent_count, min_id, max_id = cur.fetchone()
    print(f"Entities in DB: count={ent_count}, min_norad={min_id}, max_norad={max_id}")

    # Inspect a few entities
    cur.execute("SELECT id, norad_id, name, object_type FROM entities LIMIT 10;")
    print("Sample DB entities:")
    for r in cur.fetchall():
        print(f"  {r}")

    # Fetch CelesTrak pub/satcat.json
    url = "https://celestrak.org/pub/satcat.json"
    print(f"\nFetching CelesTrak SATCAT from {url}...")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            print(f"Downloaded {len(data)} SATCAT records.")
            if data:
                print("Sample CelesTrak SATCAT item:")
                print(data[0])
                
                # Check how many NORAD IDs match DB entities
                satcat_map = {}
                for item in data:
                    norad = item.get("NORAD_CAT_ID")
                    obj_type = item.get("OBJECT_TYPE")
                    if norad:
                        satcat_map[int(norad)] = obj_type

                print(f"Total unique NORAD IDs in CelesTrak SATCAT map: {len(satcat_map)}")

                cur.execute("SELECT norad_id, object_type, name FROM entities;")
                db_entities = cur.fetchall()
                
                matches = 0
                matched_types = {}
                for norad_id, current_obj_type, name in db_entities:
                    if norad_id in satcat_map:
                        matches += 1
                        st = satcat_map[norad_id]
                        matched_types[st] = matched_types.get(st, 0) + 1

                print(f"Matching DB entities in SATCAT: {matches} / {len(db_entities)}")
                print(f"CelesTrak SATCAT types for DB entities: {matched_types}")

                # Execute UPDATE now and report exact SQL result
                type_map = {
                    "PAYLOAD": "payload",
                    "ROCKET BODY": "rocket_body",
                    "DEBRIS": "debris",
                    "UNKNOWN": "unknown"
                }

                updates = 0
                for norad_id, current_obj_type, name in db_entities:
                    if norad_id in satcat_map:
                        raw_st = satcat_map[norad_id]
                        mapped_type = type_map.get(raw_st, "unknown")
                        if mapped_type != current_obj_type:
                            cur.execute("UPDATE entities SET object_type = %s WHERE norad_id = %s;", (mapped_type, norad_id))
                            updates += cur.rowcount

                conn.commit()
                print(f"EXECUTED UPDATE: {updates} rows updated in DB!")

                cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
                print("\nAFTER UPDATE POSTGRES DB BREAKDOWN:")
                for r in cur.fetchall():
                    print(f"  {r[0]:<15} | COUNT(*): {r[1]}")

    except Exception as e:
        print(f"Error during debugging: {e}")

    conn.close()

if __name__ == '__main__':
    debug_satcat()
