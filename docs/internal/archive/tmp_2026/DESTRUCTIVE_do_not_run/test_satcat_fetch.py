import urllib.request
import json
import psycopg2
import sys

def run_satcat_bulk_sync():
    log_file = 'd:/Downloads/ephemeris1/tmp/satcat_sync_out.txt'
    out = ["=== CELESTRAK SATCAT BULK CLASSIFICATION MIGRATION ==="]

    conn = None
    for port in [5435, 5432]:
        try:
            conn = psycopg2.connect(
                dbname='ephemeris', user='ephemeris', password='ephemeris',
                host='127.0.0.1', port=port, connect_timeout=3
            )
            out.append(f"Connected to PostgreSQL on 127.0.0.1:{port}")
            break
        except Exception as e:
            out.append(f"Port {port} failed: {e}")

    if not conn:
        out.append("ERROR: Cannot connect to Postgres")
        with open(log_file, 'w') as f:
            f.write("\n".join(out))
        return

    cur = conn.cursor()

    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    out.append("\nBEFORE SATCAT Migration DB Breakdown:")
    for r in cur.fetchall():
        out.append(f"  {r[0]}: {r[1]}")

    # Fetch CelesTrak pub/satcat.json or satcat group API
    satcat_url = "https://celestrak.org/pub/satcat.json"
    out.append(f"\nFetching authoritative CelesTrak SATCAT catalog from {satcat_url}...")
    
    satcat_records = []
    try:
        req = urllib.request.Request(satcat_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_data = resp.read().decode('utf-8')
            satcat_records = json.loads(raw_data)
            out.append(f"Successfully downloaded {len(satcat_records):,} SATCAT entries from CelesTrak!")
    except Exception as e:
        out.append(f"Failed to fetch pub/satcat.json: {e}")
        # Try fetching satcat group URLs as fallback
        out.append("Attempting CelesTrak group SATCAT API fallback...")
        groups = ["active", "stations", "last-30-days", "starlink", "science", "geostationary"]
        for g in groups:
            url = f"https://celestrak.org/satcat/records.php?GROUP={g}&FORMAT=JSON"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    if isinstance(data, list):
                        satcat_records.extend(data)
                        out.append(f"  Fetched {len(data)} SATCAT records for group '{g}'")
            except Exception as ge:
                out.append(f"  Group '{g}' failed: {ge}")

    if not satcat_records:
        out.append("CRITICAL: No SATCAT records available from CelesTrak.")
        with open(log_file, 'w') as f:
            f.write("\n".join(out))
        return

    # Map CelesTrak OBJECT_TYPE to Ephemeris object_type
    # CelesTrak values: "PAYLOAD", "ROCKET BODY", "DEBRIS", "UNKNOWN"
    type_map = {
        "PAYLOAD": "payload",
        "ROCKET BODY": "rocket_body",
        "ROCKET STAGE": "rocket_body",
        "DEBRIS": "debris",
        "UNKNOWN": "unknown"
    }

    updated_count = 0
    payload_count = 0
    rb_count = 0
    deb_count = 0

    for item in satcat_records:
        norad_id = item.get("NORAD_CAT_ID") or item.get("norad_id")
        raw_type = (item.get("OBJECT_TYPE") or item.get("OBJTYPE") or "").upper().strip()
        
        if not norad_id or not raw_type:
            continue

        target_type = type_map.get(raw_type)
        if not target_type:
            continue

        cur.execute(
            """
            UPDATE entities
            SET object_type = %s
            WHERE norad_id = %s AND object_type != %s;
            """,
            (target_type, int(norad_id), target_type)
        )
        if cur.rowcount > 0:
            updated_count += cur.rowcount
            if target_type == "payload": payload_count += 1
            elif target_type == "rocket_body": rb_count += 1
            elif target_type == "debris": deb_count += 1

    conn.commit()
    out.append(f"\nMigration completed! Updated {updated_count:,} entity object_types from CelesTrak SATCAT:")
    out.append(f"  Payloads updated: {payload_count:,}")
    out.append(f"  Rocket Bodies updated: {rb_count:,}")
    out.append(f"  Debris updated: {deb_count:,}")

    cur.execute("SELECT object_type, COUNT(*) FROM entities GROUP BY object_type ORDER BY COUNT(*) DESC;")
    out.append("\nAFTER SATCAT Migration DB Breakdown:")
    for r in cur.fetchall():
        out.append(f"  {r[0]}: {r[1]}")

    conn.close()

    with open(log_file, 'w') as f:
        f.write("\n".join(out))

    print("SATCAT bulk sync complete! Output written to tmp/satcat_sync_out.txt")

if __name__ == '__main__':
    run_satcat_bulk_sync()
