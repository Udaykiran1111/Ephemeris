import urllib.request
import json
import csv
import io
import time

def fetch_json_onorbit():
    url = "https://celestrak.org/satcat/records.php?ONORBIT=1&FORMAT=JSON"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    print(f"Fetching {url}...", flush=True)
    req = urllib.request.Request(url, headers=headers)
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode('utf-8', errors='ignore'))
        dt = time.time() - t0
        print(f"Done JSON ONORBIT: status={resp.status}, count={len(data)}, time={dt:.2f}s", flush=True)
        return data

def fetch_csv_bulk():
    url = "https://celestrak.org/pub/satcat.csv"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    print(f"Fetching {url}...", flush=True)
    req = urllib.request.Request(url, headers=headers)
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode('utf-8', errors='ignore')
        dt = time.time() - t0
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
        print(f"Done CSV BULK: status={resp.status}, count={len(rows)}, time={dt:.2f}s", flush=True)
        return rows

if __name__ == "__main__":
    out = {}
    try:
        jdata = fetch_json_onorbit()
        norads = [x.get("NORAD_CAT_ID") for x in jdata if isinstance(x.get("NORAD_CAT_ID"), int)]
        out["json_onorbit"] = {
            "count": len(jdata),
            "max_norad": max(norads) if norads else None,
            "ge_60k": len([n for n in norads if n >= 60000]),
            "ge_100k": len([n for n in norads if n >= 100000]),
            "fields": list(jdata[0].keys()) if jdata else [],
            "newest_5": sorted(jdata, key=lambda x: x.get("NORAD_CAT_ID", 0), reverse=True)[:5]
        }
    except Exception as e:
        out["json_onorbit"] = {"error": str(e)}

    try:
        cdata = fetch_csv_bulk()
        norads = [int(x["NORAD_CAT_ID"]) for x in cdata if x.get("NORAD_CAT_ID", "").isdigit()]
        out["csv_bulk"] = {
            "count": len(cdata),
            "max_norad": max(norads) if norads else None,
            "ge_60k": len([n for n in norads if n >= 60000]),
            "ge_100k": len([n for n in norads if n >= 100000]),
            "fields": list(cdata[0].keys()) if cdata else [],
            "newest_5": sorted(cdata, key=lambda x: int(x.get("NORAD_CAT_ID", 0) if x.get("NORAD_CAT_ID", "").isdigit() else 0), reverse=True)[:5]
        }
    except Exception as e:
        out["csv_bulk"] = {"error": str(e)}

    with open("d:/Downloads/ephemeris1/tmp/task1_final_metrics.json", "w") as f:
        json.dump(out, f, indent=2)

    print("ALL DONE. Saved to d:/Downloads/ephemeris1/tmp/task1_final_metrics.json", flush=True)
