"""
Bulk SATCAT Ingestion Module for Ephemeris.
Fetches and parses CelesTrak's authoritative bulk catalog (pub/satcat.csv)
with defensive object type mapping, error logging, and record profiling.
"""

import csv
import io
import json
import logging
import subprocess
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("satcat_bulk")

CELESTRAK_BULK_SATCAT_URL = "https://celestrak.org/pub/satcat.csv"


def map_satcat_object_type(raw_type: str) -> str:
    """
    Defensively maps CelesTrak raw OBJECT_TYPE to Ephemeris internal object_type.
    
    Mapping rules:
    - 'PAY' / 'PAYLOAD' -> 'payload'
    - 'R/B' / 'ROCKET BODY' / 'ROCKET STAGE' -> 'rocket_body'
    - 'DEB' / 'DEBRIS' -> 'debris'
    - 'UNK' / 'UNKNOWN' / empty -> 'unknown'
    - String containing 'PAY' -> 'payload'
    - String containing 'ROCKET', 'R/B', 'STAGE' -> 'rocket_body'
    - String containing 'DEB' -> 'debris'
    - Default fallback -> 'unknown'
    """
    if not raw_type:
        return "unknown"
    
    t = str(raw_type).strip().upper()
    
    if t in ("PAY", "PAYLOAD"):
        return "payload"
    elif t in ("R/B", "ROCKET BODY", "ROCKET STAGE"):
        return "rocket_body"
    elif t in ("DEB", "DEBRIS"):
        return "debris"
    elif t in ("UNK", "UNKNOWN", ""):
        return "unknown"
    elif "PAY" in t:
        return "payload"
    elif "ROCKET" in t or "R/B" in t or "STAGE" in t:
        return "rocket_body"
    elif "DEB" in t:
        return "debris"
    
    return "unknown"


def default_satcat_cache_path() -> str:
    """Offline fallback cache location (gitignored). Override with EPHEMERIS_CACHE_DIR."""
    import os
    return os.path.join(os.getenv("EPHEMERIS_CACHE_DIR", "data/cache"), "satcat_bulk_cache.csv")


def fetch_raw_satcat_csv(url: str = CELESTRAK_BULK_SATCAT_URL, timeout_sec: int = 90, cache_path: str | None = None) -> str:
    """
    Fetches raw CSV content from CelesTrak bulk SATCAT endpoint.
    Uses curl.exe with direct file output (-o) to prevent stdout pipe buffering stalls.
    """
    import os
    if cache_path is None:
        cache_path = default_satcat_cache_path()
    norm_path = os.path.normpath(os.path.abspath(cache_path))
    logger.info(f"Fetching SATCAT bulk CSV from {url} to {norm_path} (timeout={timeout_sec}s)...")
    t0 = time.time()
    
    # Ensure parent dir exists
    os.makedirs(os.path.dirname(norm_path), exist_ok=True)
    
    cmd = [
        "curl.exe", "-fsS", "-m", str(timeout_sec),
        "--retry", "5", "--retry-delay", "3",
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) Ephemeris/1.0",
        url,
        "-o", norm_path
    ]
    
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec + 10)
        dt = time.time() - t0
        
        if os.path.exists(norm_path) and os.path.getsize(norm_path) > 1000:
            size_mb = os.path.getsize(norm_path) / (1024 * 1024)
            logger.info(f"Successfully downloaded SATCAT CSV ({size_mb:.2f} MB) in {dt:.2f}s")
            with open(norm_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        else:
            err_msg = proc.stderr.strip() or f"curl exit code {proc.returncode}, file size={os.path.getsize(norm_path) if os.path.exists(norm_path) else 0}"
            logger.warning(f"Fetch failed after {dt:.2f}s: {err_msg}")
    except Exception as e:
        logger.warning(f"Download exception: {e}")

    # Fallback to existing local cache if present
    if os.path.exists(norm_path) and os.path.getsize(norm_path) > 1000:
        logger.info(f"Using fallback cached SATCAT CSV from {norm_path} ({os.path.getsize(norm_path):,} bytes)")
        with open(norm_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    raise RuntimeError(f"CelesTrak SATCAT CSV download failed and no cache found at {norm_path}")


def parse_satcat_csv_content(csv_content: str) -> List[Dict[str, Any]]:
    """
    Parses raw SATCAT CSV string into structured record dicts.
    Extracts norad_id, name, raw_object_type, object_type, ops_status_code, etc.
    """
    t0 = time.time()
    reader = csv.DictReader(io.StringIO(csv_content))
    records = []
    
    raw_type_counts: Dict[str, int] = {}
    mapped_type_counts: Dict[str, int] = {}
    
    for row in reader:
        raw_norad = (row.get("NORAD_CAT_ID") or "").strip()
        if not raw_norad.isdigit():
            continue
            
        norad_id = int(raw_norad)
        name = (row.get("OBJECT_NAME") or f"SATCAT-{norad_id}").strip()
        raw_obj_type = (row.get("OBJECT_TYPE") or "").strip()
        ops_status = (row.get("OPS_STATUS_CODE") or "").strip()
        owner = (row.get("OWNER") or "").strip()
        launch_date = (row.get("LAUNCH_DATE") or "").strip()
        decay_date = (row.get("DECAY_DATE") or "").strip()
        launch_site = (row.get("LAUNCH_SITE") or "").strip()
        intl_designator = (row.get("OBJECT_ID") or "").strip()
        
        mapped_type = map_satcat_object_type(raw_obj_type)
        
        # Diagnostics tracking
        raw_type_counts[raw_obj_type] = raw_type_counts.get(raw_obj_type, 0) + 1
        mapped_type_counts[mapped_type] = mapped_type_counts.get(mapped_type, 0) + 1
        
        record = {
            "norad_id": norad_id,
            "name": name,
            "object_id": intl_designator,
            "raw_object_type": raw_obj_type,
            "object_type": mapped_type,
            "ops_status_code": ops_status,
            "owner": owner,
            "launch_date": launch_date if launch_date else None,
            "decay_date": decay_date if decay_date else None,
            "launch_site": launch_site if launch_site else None,
            "source_feed": "celestrak_satcat_csv"
        }
        records.append(record)
        
    dt = time.time() - t0
    logger.info(f"Parsed {len(records):,} SATCAT records in {dt:.2f}s")
    logger.info(f"Raw Object Types: {raw_type_counts}")
    logger.info(f"Mapped Object Types: {mapped_type_counts}")
    
    return records


def fetch_and_parse_satcat(url: str = CELESTRAK_BULK_SATCAT_URL, timeout_sec: int = 45) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    High-level entry point: fetches raw CSV and parses all records.
    Returns (records, summary_stats).
    """
    t0 = time.time()
    csv_text = fetch_raw_satcat_csv(url, timeout_sec)
    records = parse_satcat_csv_content(csv_text)
    total_time = time.time() - t0
    
    raw_breakdown: Dict[str, int] = {}
    mapped_breakdown: Dict[str, int] = {}
    norad_ids = []
    
    for r in records:
        raw_t = r["raw_object_type"]
        mapped_t = r["object_type"]
        raw_breakdown[raw_t] = raw_breakdown.get(raw_t, 0) + 1
        mapped_breakdown[mapped_t] = mapped_breakdown.get(mapped_t, 0) + 1
        norad_ids.append(r["norad_id"])
        
    stats = {
        "total_records": len(records),
        "min_norad_id": min(norad_ids) if norad_ids else 0,
        "max_norad_id": max(norad_ids) if norad_ids else 0,
        "norad_ge_60k": len([n for n in norad_ids if n >= 60000]),
        "norad_ge_100k": len([n for n in norad_ids if n >= 100000]),
        "raw_object_types": raw_breakdown,
        "mapped_object_types": mapped_breakdown,
        "elapsed_sec": round(total_time, 2)
    }
    
    return records, stats


async def refresh_satcat_database(pool: Any, sanity_floor: int = 25000) -> Dict[str, Any]:
    """
    Unified, authoritative SATCAT refresh pipeline function.
    Executes:
    1. Fetch and parse CelesTrak bulk SATCAT CSV.
    2. Sanity Gate Check: Aborts if record count < sanity_floor (default 25,000).
    3. Transactional populate/upsert satcat_staging.
    4. Transactional live update entities table (setting object_type_prev = e.object_type).
    5. Transactional insert of newly cataloged NORAD IDs into entities.
    
    Returns a dictionary of execution metrics and status.
    """
    records, stats = fetch_and_parse_satcat()
    total_fetched = len(records)
    
    if total_fetched < sanity_floor:
        raise ValueError(f"SANITY GATE ABORT: Fetched record count {total_fetched:,} < {sanity_floor:,} floor.")
        
    staging_data = []
    for r in records:
        ldate = datetime.strptime(r["launch_date"], "%Y-%m-%d").date() if r.get("launch_date") else None
        ddate = datetime.strptime(r["decay_date"], "%Y-%m-%d").date() if r.get("decay_date") else None
        staging_data.append((
            r["norad_id"],
            r["name"],
            r["raw_object_type"],
            r["object_type"],
            r["ops_status_code"],
            r["owner"],
            ldate,
            ddate,
            r["launch_site"],
            r["object_id"],
            r["source_feed"]
        ))

    async with pool.acquire() as conn:
        async with conn.transaction():
            # 1. Populate/Upsert satcat_staging
            await conn.executemany(
                """
                INSERT INTO satcat_staging (
                    norad_id, name, raw_object_type, object_type, ops_status_code,
                    owner, launch_date, decay_date, launch_site, intl_designator, source_feed
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (norad_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    raw_object_type = EXCLUDED.raw_object_type,
                    object_type = EXCLUDED.object_type,
                    ops_status_code = EXCLUDED.ops_status_code,
                    owner = EXCLUDED.owner,
                    launch_date = EXCLUDED.launch_date,
                    decay_date = EXCLUDED.decay_date,
                    launch_site = EXCLUDED.launch_site,
                    intl_designator = EXCLUDED.intl_designator,
                    fetched_at = NOW();
                """,
                staging_data
            )

            # 2. Live update existing entities
            update_res = await conn.execute("""
                UPDATE entities e
                SET object_type_prev = e.object_type,
                    object_type = s.object_type,
                    satcat_object_type = s.raw_object_type,
                    ops_status_code = s.ops_status_code,
                    decay_date = s.decay_date,
                    country = COALESCE(NULLIF(s.owner, ''), e.country),
                    launch_date = COALESCE(s.launch_date, e.launch_date),
                    satcat_updated_at = NOW(),
                    last_seen = NOW()
                FROM satcat_staging s
                WHERE e.norad_id = s.norad_id;
            """)

            # 3. Insert newly cataloged NORAD IDs into entities
            insert_res = await conn.execute("""
                INSERT INTO entities (
                    norad_id, name, object_type, country, launch_date,
                    first_seen, last_seen, ops_status_code, satcat_object_type,
                    satcat_updated_at, decay_date
                )
                SELECT 
                    s.norad_id, s.name, s.object_type, NULLIF(s.owner, ''), s.launch_date,
                    NOW(), NOW(), s.ops_status_code, s.raw_object_type, NOW(), s.decay_date
                FROM satcat_staging s
                LEFT JOIN entities e ON s.norad_id = e.norad_id
                WHERE e.norad_id IS NULL;
            """)

    return {
        "status": "success",
        "total_fetched": total_fetched,
        "update_status": update_res,
        "insert_status": insert_res,
        "stats": stats
    }


if __name__ == "__main__":
    print("=== RUNNING SATCAT_BULK.PY STANDALONE INGESTION PROBE ===", flush=True)
    records, stats = fetch_and_parse_satcat()
    
    print("\n--- INGESTION SUMMARY METRICS ---", flush=True)
    print(json.dumps(stats, indent=2), flush=True)
    
    print("\n--- 5 SAMPLE PARSED RECORDS ---", flush=True)
    for sample in records[:5]:
        print(json.dumps(sample, indent=2), flush=True)
        
    out_dump = {
        "stats": stats,
        "sample_records": records[:5]
    }
    import os
    probe_out = os.path.join(os.getenv("EPHEMERIS_LOG_DIR", "logs"), "satcat_standalone_probe.json")
    os.makedirs(os.path.dirname(probe_out), exist_ok=True)
    with open(probe_out, "w") as f:
        json.dump(out_dump, f, indent=2)

    print(f"\nSaved standalone probe to {probe_out}", flush=True)
