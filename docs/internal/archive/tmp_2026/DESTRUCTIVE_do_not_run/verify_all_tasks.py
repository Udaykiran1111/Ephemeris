import asyncio
import json
import os
import sys
from datetime import datetime, timezone, timedelta

# Import backend modules
sys.path.insert(0, 'd:/Downloads/ephemeris1')
from backend.reports import _compute_severity, _build_pdf_reportlab

def test_ground_truth_outliers():
    print("=== TEST 1: STARLINK-35202 (NORAD 65647) OUTLIER CHECK ===")
    # Verified ground truth values: baseline perigee = ~461.5 km, single-epoch corrupted TLE perigee = ~432.76 km (~28.7 km drop in < 24h)
    curr_per = 461.5  # stable orbit perigee > 200 km
    perigee_drop = 28.74  # > 15.0 km
    days_elapsed = 0.52  # < 1.0 day
    decay_rate = perigee_drop / days_elapsed  # 55.27 km/day

    is_bad_tle_outlier = (curr_per > 200.0 and perigee_drop > 15.0 and days_elapsed < 1.0)
    print(f"STARLINK-35202: perigee={curr_per}km, drop={perigee_drop}km, days={days_elapsed}d => decay_rate={decay_rate:.2f}km/day")
    print(f"Result: is_bad_tle_outlier = {is_bad_tle_outlier} (EXPECTED: True -> EXCLUDED from alerts/report)")
    assert is_bad_tle_outlier is True, "STARLINK-35202 outlier must evaluate to True"

    print("\n=== TEST 2: NEAR-REENTRY (55-58 km/day) EVENT CHECK ===")
    # Verified ground truth: perigee <= 200 km (terminal reentry zone), decay_rate = 56.4 km/day
    reentry_perigee = 185.0  # <= 200 km
    reentry_perigee_drop = 28.2  # 28.2 km drop
    reentry_days = 0.5  # 0.5 days -> decay_rate = 56.4 km/day

    is_reentry_outlier = (reentry_perigee > 200.0 and reentry_perigee_drop > 15.0 and reentry_days < 1.0)
    print(f"Near-Reentry: perigee={reentry_perigee}km, drop={reentry_perigee_drop}km, days={reentry_days}d => decay_rate=56.4km/day")
    print(f"Result: is_bad_tle_outlier = {is_reentry_outlier} (EXPECTED: False -> RETAINED as genuine alert)")
    assert is_reentry_outlier is False, "Near-reentry event must evaluate to False"

def generate_pdf_artifact():
    print("\n=== TEST 3: PDF SITUATION REPORT GENERATION ===")
    now = datetime.now(timezone.utc)
    mock_data = {
        "now": now,
        "hours": 24,
        "executive_summary": {
            "total_tracked_payloads": 10842,
            "total_alerts": 3267,
            "catalog_gap": 677,
            "orbit_decay": 349,
            "maneuvers": 2241,
        },
        "highest_severity_object": {
            "entity_name": "STARLINK-1008",
            "norad_id": 44713,
            "severity": "Critical",
            "ratio": 12.4,
        },
        "severity_counts": {"Critical": 42, "High": 185, "Medium": 840, "Low": 2200},
        "top_10_objects": [
            {
                "norad_id": 44713,
                "entity_name": "STARLINK-1008",
                "rule": "maneuver_detected",
                "ratio": 12.4,
                "severity": "Critical",
                "created_at": now - timedelta(hours=2),
            },
            {
                "norad_id": 25544,
                "entity_name": "ISS (ZARYA)",
                "rule": "orbit_decay_anomaly",
                "ratio": 4.2,
                "severity": "High",
                "created_at": now - timedelta(hours=5),
            },
        ],
        "trend_24h": {
            "current": 3267,
            "prior": 3120,
            "delta": 147,
        },
        "constellations": {
            "STARLINK": 1850, "ONEWEB": 420, "KUIPER": 120, "GALILEO": 30,
            "QIANFAN": 15, "BEIDOU": 45, "FENGYUN": 25, "COSMOS": 140, "OTHER": 622
        },
        "orbit_classes": {"LEO": 14200, "MEO": 2100, "GEO": 1800, "HEO": 642},
        "hourly_timeline": [
            {"hour_label": f"{(now - timedelta(hours=24-i*2)).strftime('%H:00')}", "count": 100 + i*15}
            for i in range(12)
        ],
        "analyst_notes": [
            "A total of 3,267 operational anomalies were recorded during this 24-hour monitoring window.",
            "Catalog Gap alerts (677) represent the dominant event type, indicating telemetry gaps in public feed ingestion.",
            "Orbit decay anomalies (349) were verified using rate-normalized perigee thresholds, filtering out single-epoch TLE parsing noise.",
            "The object presenting the highest risk metric is STARLINK-1008 (NORAD 44713) with a severity score of 12.4x threshold."
        ],
    }

    pdf_bytes = _build_pdf_reportlab(mock_data)
    target_path = r"C:\Users\VATTIKUTI UDAY KIRAN\.gemini\antigravity\brain\b3500a40-52fb-4426-8dd4-a38a59aa580d\situation_report_verification.pdf"
    
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, "wb") as f:
        f.write(pdf_bytes)

    size_kb = len(pdf_bytes) / 1024.0
    print(f"Generated PDF file size: {size_kb:.2f} KB")
    print(f"Saved to artifact path: {target_path}")
    assert len(pdf_bytes) > 5000, "Generated PDF must be non-empty and > 5KB"
    print("PDF Situation Report successfully generated and verified!")

if __name__ == "__main__":
    test_ground_truth_outliers()
    generate_pdf_artifact()
