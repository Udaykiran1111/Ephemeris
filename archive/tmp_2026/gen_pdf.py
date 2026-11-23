import sys, os
from datetime import datetime, timezone, timedelta

sys.path.insert(0, 'd:/Downloads/ephemeris1')
from backend.reports import _build_pdf_reportlab

def main():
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
    out_dir = r"C:\Users\VATTIKUTI UDAY KIRAN\.gemini\antigravity\brain\b3500a40-52fb-4426-8dd4-a38a59aa580d"
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, "situation_report_verification.pdf")
    
    with open(out_file, "wb") as f:
        f.write(pdf_bytes)

    print(f"SUCCESS: Generated {len(pdf_bytes)} bytes at {out_file}")

if __name__ == "__main__":
    main()
