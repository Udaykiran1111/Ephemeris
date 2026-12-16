import subprocess
import json
import csv
import io
import time
from datetime import datetime

out_path = "d:/Downloads/ephemeris1/tmp/task1_proof_out.txt"
with open(out_path, "w") as out:
    out.write("=== TASK 1 EXACT VERIFICATION PROOF ===\n\n")

    # --- REQUIREMENT 2: RAW HTTP RESPONSE FOR SPECIAL=all JSON ---
    out.write("--- REQUIREMENT 2: RAW HTTP RESPONSE (HEADERS + BODY) FOR SPECIAL=all JSON ---\n")
    url_json = "https://celestrak.org/satcat/records.php?SPECIAL=all&FORMAT=JSON"
    cmd_json = [
        "curl.exe", "-i", "-s", "-m", "15",
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        url_json
    ]
    proc_json = subprocess.run(cmd_json, capture_output=True, text=True)
    out.write(f"Command: {' '.join(cmd_json)}\n")
    out.write(f"Exit Code: {proc_json.returncode}\n")
    out.write("Raw HTTP Output:\n")
    out.write(proc_json.stdout[:2000] if proc_json.stdout else "[NO STDOUT - STDERR: " + proc_json.stderr + "]\n")
    out.write("\n\n")

    # --- REQUIREMENT 1 & 3: RAW CSV FETCH & PARSING ---
    out.write("--- FETCHING PUB/SATCAT.CSV FOR REQS 1 & 3 ---\n")
    url_csv = "https://celestrak.org/pub/satcat.csv"
    cmd_csv = [
        "curl.exe", "-s", "-m", "45",
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        url_csv
    ]
    proc_csv = subprocess.run(cmd_csv, capture_output=True, text=True)
    csv_raw_text = proc_csv.stdout
    lines = csv_raw_text.splitlines()
    out.write(f"Total raw CSV lines: {len(lines):,}\n\n")

    # --- REQUIREMENT 1: RECENT LAUNCH IN LAST 30 DAYS ---
    out.write("--- REQUIREMENT 1: RECENT SATELLITE LAUNCHED IN LAST 30 DAYS (MATCHING RAW CSV LINE) ---\n")
    reader = list(csv.DictReader(io.StringIO(csv_raw_text)))
    recent_objs = []
    for r in reader:
        ldate = r.get("LAUNCH_DATE", "")
        if ldate and ldate >= "2026-07-01": # launched in recent weeks
            recent_objs.append(r)

    recent_objs.sort(key=lambda x: x.get("LAUNCH_DATE", ""), reverse=True)
    if recent_objs:
        target = recent_objs[0]
        norad_id = target["NORAD_CAT_ID"]
        obj_name = target["OBJECT_NAME"]
        launch_date = target["LAUNCH_DATE"]
        out.write(f"Selected Recent Object: NORAD {norad_id} | Name: {obj_name} | Launch Date: {launch_date}\n")
        out.write("Exact Raw CSV Line from pub/satcat.csv:\n")
        matching_lines = [line for line in lines if f",{norad_id}," in line or line.startswith(f"{norad_id},") or line.endswith(f",{norad_id}")]
        if matching_lines:
            out.write(matching_lines[0] + "\n")
        else:
            out.write(f"Raw Dict: {json.dumps(target)}\n")
    else:
        out.write("No objects found with launch_date >= 2026-07-01. Searching for newest launch dates in catalog...\n")
        sorted_by_launch = [r for r in reader if r.get("LAUNCH_DATE")]
        sorted_by_launch.sort(key=lambda x: x["LAUNCH_DATE"], reverse=True)
        top5 = sorted_by_launch[:5]
        for t in top5:
            norad_id = t["NORAD_CAT_ID"]
            out.write(f"NORAD {norad_id} | Name: {t['OBJECT_NAME']} | Launch: {t['LAUNCH_DATE']}\n")
            matching_lines = [line for line in lines if f",{norad_id}," in line or line.startswith(f"{norad_id},")]
            if matching_lines:
                out.write("  Raw Line: " + matching_lines[0] + "\n")

    out.write("\n\n")

    # --- REQUIREMENT 3: 3 REAL SAMPLE ROWS WITH 6-DIGIT NORAD IDs DIRECTLY FROM RAW CSV TEXT ---
    out.write("--- REQUIREMENT 3: 3 REAL SAMPLE ROWS WITH 6-DIGIT NORAD IDs DIRECTLY FROM RAW CSV TEXT ---\n")
    rows_6digit = []
    for line in lines[1:]: # skip header
        parts = line.split(",")
        # Check NORAD_CAT_ID column (index 2 based on header OBJECT_NAME,OBJECT_ID,NORAD_CAT_ID,...)
        if len(parts) >= 3:
            cat_id = parts[2].strip()
            if cat_id.isdigit() and len(cat_id) >= 6:
                rows_6digit.append((cat_id, line))

    out.write(f"Found {len(rows_6digit):,} lines with NORAD_CAT_ID >= 100,000 (6 digits).\n")
    out.write("Header Line:\n" + lines[0] + "\n\n")
    out.write("3 Sample 6-digit NORAD ID Raw CSV Lines:\n")
    for cat_id, raw_line in rows_6digit[:5]:
        out.write(f"NORAD {cat_id}:\n{raw_line}\n\n")

print("TASK 1 PROOF GENERATION COMPLETE.", flush=True)
