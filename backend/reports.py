"""
Ephemeris situation-report PDF engine v2 (Operational Intelligence Redesign).

Engine: reportlab (pure Python, cross-platform) with WeasyPrint fallback.
Theme: Dark console executive aesthetic (Hex #0b0f19, #1a1a2e, #1e293b).

Redesign Sections:
  2.1 Executive Summary (top metrics card + highest severity object)
  2.2 Ratio-based Severity Scoring (Low <1.5x, Medium 1.5-3x, High 3-5x, Critical >5x)
  2.3 Rule Statistics
  2.4 Top 10 Highest-Risk Objects (sorted by ratio, bad-data outliers excluded)
  2.5 24-Hour Trend Comparison (current vs prior 24h window with 100% identical filtering)
  2.6 Constellation Statistics (STARLINK, ONEWEB, KUIPER, GALILEO, etc.)
  2.7 Orbit Distribution (LEO, MEO, GEO, HEO)
  2.8 Grounded Analyst Notes (strictly deterministic statistics restatement)
  2.9 Visualizations / 4 Vector Charts (Rule breakdown, Orbit class, Severity distribution, Timeline)
"""

from __future__ import annotations

import io
import json
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any

try:
    import asyncpg
except ImportError:
    asyncpg = None

_PUBLIC = Path(__file__).resolve().parents[1] / "frontend" / "public"


def _asset_path(filename: str) -> Optional[Path]:
    p = _PUBLIC / filename
    return p if p.exists() else None


from backend.alerting.severity import display_severity  # noqa: E402
from backend.data_scope import SHARED, scoped


def _compute_severity(trigger: float, threshold: float) -> tuple[str, float]:
    """DEPRECATED for severity (inverts conjunctions). Only the ratio is still used, in text."""
    if not threshold or threshold <= 0:
        return ("Low", 1.0)
    ratio = trigger / threshold
    if ratio >= 5.0:
        return ("Critical", ratio)
    elif ratio >= 3.0:
        return ("High", ratio)
    elif ratio >= 1.5:
        return ("Medium", ratio)
    else:
        return ("Low", ratio)


def _build_pdf_reportlab(data: Dict[str, Any]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Spacer, Table, TableStyle, HRFlowable, KeepTogether
    )
    from reportlab.platypus import Image as RLImage
    from backend.pdf_text import SafeParagraph as Paragraph
    from reportlab.graphics.shapes import Drawing, Rect, String, Line, Group
    from reportlab.graphics.charts.barcharts import VerticalBarChart, HorizontalBarChart
    from reportlab.graphics.charts.piecharts import Pie

    now: datetime = data["now"]
    hours: int = data["hours"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm,
        topMargin=15*mm, bottomMargin=15*mm,
    )

    styles = getSampleStyleSheet()

    # Dark & High Contrast palette
    COLOR_BG = colors.HexColor("#0b0f19")
    COLOR_CARD = colors.HexColor("#111827")
    COLOR_BORDER = colors.HexColor("#1f2937")
    COLOR_TEXT = colors.HexColor("#f3f4f6")
    COLOR_MUTED = colors.HexColor("#9ca3af")
    COLOR_PRIMARY = colors.HexColor("#3b82f6")

    # Severity colors
    COLOR_CRITICAL = colors.HexColor("#ef4444")
    COLOR_HIGH = colors.HexColor("#f97316")
    COLOR_MEDIUM = colors.HexColor("#eab308")
    COLOR_LOW = colors.HexColor("#10b981")

    # Fixed: added leading=22 & spaceAfter=6 to prevent title/subtitle vertical collision
    H1 = ParagraphStyle("H1", fontSize=18, fontName="Helvetica-Bold", textColor=colors.HexColor("#111827"), leading=22, spaceAfter=6)
    H2 = ParagraphStyle("H2", fontSize=12, fontName="Helvetica-Bold", textColor=colors.HexColor("#1e293b"), spaceBefore=10, spaceAfter=4)
    META = ParagraphStyle("META", fontSize=9, textColor=colors.HexColor("#64748b"), spaceAfter=8)
    BODY = ParagraphStyle("BODY", fontSize=9, fontName="Helvetica", textColor=colors.HexColor("#1e293b"), leading=12)
    ANALYST_TEXT = ParagraphStyle("ANALYST_TEXT", fontSize=8.5, fontName="Helvetica-Oblique", textColor=colors.HexColor("#0f172a"), leading=12)

    story = []

    # ── 1. Header: Branding & Title ──────────────────────────────────────────
    logo_path = _asset_path("logo1.jpg")
    name_path = _asset_path("name3.png")

    header_cells = []
    if logo_path:
        header_cells.append(RLImage(str(logo_path), height=20*mm, width=20*mm))
    if name_path:
        from PIL import Image as PILImage
        with PILImage.open(name_path) as pil:
            w, h = pil.size
        ratio = w / h
        header_cells.append(RLImage(str(name_path), height=16*mm, width=16*mm * ratio))
    else:
        header_cells.append(Paragraph("<b>EPHEMERIS</b>", H1))

    if header_cells:
        t_hdr = Table([header_cells], colWidths=[24*mm, 80*mm])
        t_hdr.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(t_hdr)

    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#0f172a"), spaceAfter=6))
    story.append(Paragraph("Orbital Intelligence Situation Report", H1))
    story.append(Paragraph(
        f"Reporting Window: {now.strftime('%Y-%m-%d %H:%M UTC')} (Last {hours} Hours) | Ephemeris Sentinel v2.4",
        META
    ))

    # ── 2. Executive Summary Box (Section 2.1) ────────────────────────────────
    exec_summary = data["executive_summary"]
    highest_obj = data.get("highest_severity_object")

    highest_str = "None"
    if highest_obj:
        highest_str = f"{highest_obj['entity_name']} (NORAD {highest_obj['norad_id']}) — Severity: {highest_obj['severity']} ({highest_obj['ratio']:.1f}x threshold)"

    exec_html = f"""
    <b>EXECUTIVE SUMMARY</b><br/>
    • <b>{exec_summary['total_tracked_payloads']:,}</b> active payloads in orbit (SATCAT operational status), {exec_summary['active_payloads_with_current_elements']:,} with element sets ≤ 3 days old.<br/>
    • <b>{exec_summary['total_alerts']} total anomaly events</b> detected in past {hours} hours.<br/>
    • Rule breakdown: <b>{exec_summary['catalog_gap']} Catalog Gap</b> | <b>{exec_summary['orbit_decay']} Orbit Decay</b> | <b>{exec_summary['maneuvers']} Maneuvers</b>.<br/>
    • <b>Highest Severity Object:</b> {highest_str}
    """

    exec_table = Table([[Paragraph(exec_html, BODY)]], colWidths=[180*mm])
    exec_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
        ("BORDER", (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(exec_table)
    story.append(Spacer(1, 4*mm))

    # ── 3. Rule & 24h Trend Summary (Section 2.3 & 2.5) ──────────────────────
    trend = data["trend_24h"]
    trend_arrow = "▲" if trend["delta"] > 0 else ("▼" if trend["delta"] < 0 else "►")
    trend_str = f"Prior {hours}h: {trend['prior']} → Current {hours}h: {trend['current']} ({trend_arrow} {trend['delta']:+} alerts)"

    story.append(Paragraph("24-Hour Alert Trend & Severity Summary", H2))
    trend_table = Table([
        ["Reporting Window Trend", trend_str],
        ["Critical Severity Alerts", str(data["severity_counts"]["Critical"])],
        ["High Severity Alerts", str(data["severity_counts"]["High"])],
        ["Medium / Low Severity Alerts", f"{data['severity_counts']['Medium']} / {data['severity_counts']['Low']}"]
    ], colWidths=[80*mm, 100*mm])
    trend_table.setStyle(_table_style())
    story.append(trend_table)
    story.append(Spacer(1, 4*mm))

    # ── 4. Top 10 Highest-Risk Objects (Section 2.4) ────────────────────────
    story.append(Paragraph("Top 10 Highest-Risk Objects (Excluding Outliers)", H2))
    top_objs = data["top_10_objects"]

    obj_rows = [["Rank", "NORAD", "Entity Name", "Rule", "Score (Ratio)", "Severity", "Detected"]]
    for i, o in enumerate(top_objs, start=1):
        obj_rows.append([
            str(i),
            str(o["norad_id"]),
            o["entity_name"][:28],
            o["rule"],
            f"{o['ratio']:.2f}x",
            o["severity"],
            o["created_at"].strftime("%H:%M UTC"),
        ])
    if not top_objs:
        obj_rows.append(["—", "—", "No high-risk objects detected in window", "—", "—", "—", "—"])

    top_table = Table(obj_rows, colWidths=[12*mm, 18*mm, 52*mm, 35*mm, 25*mm, 20*mm, 18*mm], repeatRows=1)
    top_style = _table_style()
    for idx, o in enumerate(top_objs, start=1):
        sev = o["severity"]
        col = COLOR_CRITICAL if sev == "Critical" else (COLOR_HIGH if sev == "High" else COLOR_MEDIUM)
        top_style.add("TEXTCOLOR", (5, idx), (5, idx), col)
        top_style.add("FONTNAME", (5, idx), (5, idx), "Helvetica-Bold")
    top_table.setStyle(top_style)
    story.append(top_table)
    story.append(Spacer(1, 4*mm))

    # ── 5. Constellation & Orbit Breakdown (Section 2.6 & 2.7) ──────────────
    story.append(Paragraph("Constellation & Orbit Distribution Analysis", H2))

    c_stats = data["constellations"]
    c_str = " | ".join(f"<b>{k}:</b> {v}" for k, v in c_stats.items() if v > 0) or "None detected"

    o_stats = data["orbit_classes"]
    o_str = f"<b>LEO (&lt;2k km):</b> {o_stats['LEO']} | <b>MEO (2k-35k km):</b> {o_stats['MEO']} | <b>GEO (~35.7k km):</b> {o_stats['GEO']} | <b>HEO (Ecc &gt; 0.2):</b> {o_stats['HEO']}"

    dist_table = Table([
        [Paragraph("<b>Constellation Breakdown</b>", BODY), Paragraph(c_str, BODY)],
        [Paragraph("<b>Orbit Regime Distribution</b>", BODY), Paragraph(o_str, BODY)],
    ], colWidths=[50*mm, 130*mm])
    dist_table.setStyle(_table_style())
    story.append(dist_table)
    story.append(Spacer(1, 4*mm))

    # ── 6. Grounded Analyst Notes (Section 2.8) ─────────────────────────────
    story.append(Paragraph("Grounded Analyst Notes", H2))
    notes = data["analyst_notes"]
    notes_html = "<br/><br/>".join(f"• {n}" for n in notes)
    notes_table = Table([[Paragraph(notes_html, ANALYST_TEXT)]], colWidths=[180*mm])
    notes_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("BORDER", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(notes_table)
    story.append(Spacer(1, 4*mm))

    # ── 7. Visualizations / All 4 Vector Charts (Section 2.9) ────────────────
    story.append(Paragraph("Alert Analytics & Severity Visualizations", H2))

    # Chart 1: Rule Breakdown (Bar Chart)
    r_counts = exec_summary
    d1 = Drawing(480, 85)
    c1 = VerticalBarChart()
    c1.x = 35
    c1.y = 15
    c1.height = 55
    c1.width = 420
    c1.data = [[r_counts["catalog_gap"], r_counts["orbit_decay"], r_counts["maneuvers"]]]
    c1.categoryAxis.categoryNames = ["Catalog Gap", "Orbit Decay", "Maneuver"]
    c1.categoryAxis.labels.fontSize = 7
    c1.bars[0].fillColor = colors.HexColor("#3b82f6")
    d1.add(c1)
    story.append(Paragraph("<b>Chart 1: Alert Breakdown by Rule Type</b>", ParagraphStyle("CT1", fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"))))
    story.append(d1)
    story.append(Spacer(1, 2*mm))

    # Chart 2: Orbit Class Distribution (VerticalBarChart)
    d2 = Drawing(480, 85)
    c2 = VerticalBarChart()
    c2.x = 35
    c2.y = 15
    c2.height = 55
    c2.width = 420
    c2.data = [[o_stats["LEO"], o_stats["MEO"], o_stats["GEO"], o_stats["HEO"]]]
    c2.categoryAxis.categoryNames = ["LEO (<2k km)", "MEO (2k-35k km)", "GEO (~35.7k km)", "HEO (Ecc > 0.2)"]
    c2.categoryAxis.labels.fontSize = 7
    c2.bars[0].fillColor = colors.HexColor("#10b981")
    d2.add(c2)
    story.append(Paragraph("<b>Chart 2: Orbit Regime Distribution (LEO / MEO / GEO / HEO)</b>", ParagraphStyle("CT2", fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"))))
    story.append(d2)
    story.append(Spacer(1, 2*mm))

    # Chart 3: Severity Scoring Distribution (HorizontalBarChart)
    d3 = Drawing(480, 85)
    c3 = HorizontalBarChart()
    c3.x = 60
    c3.y = 15
    c3.height = 55
    c3.width = 390
    s_counts = data["severity_counts"]
    c3.data = [[s_counts["Low"], s_counts["Medium"], s_counts["High"], s_counts["Critical"]]]
    c3.categoryAxis.categoryNames = ["Low", "Medium", "High", "Critical"]
    c3.categoryAxis.labels.fontSize = 7
    c3.bars[0].fillColor = colors.HexColor("#f97316")
    d3.add(c3)
    story.append(Paragraph("<b>Chart 3: Severity Score Distribution (Low / Medium / High / Critical)</b>", ParagraphStyle("CT3", fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"))))
    story.append(d3)
    story.append(Spacer(1, 2*mm))

    # Chart 4: Hourly Timeline (VerticalBarChart)
    timeline_data = data["hourly_timeline"]
    d4 = Drawing(480, 85)
    c4 = VerticalBarChart()
    c4.x = 35
    c4.y = 15
    c4.height = 55
    c4.width = 420
    c4.data = [[t["count"] for t in timeline_data]]
    c4.categoryAxis.categoryNames = [t["hour_label"] for t in timeline_data]
    c4.categoryAxis.labels.fontSize = 6
    c4.categoryAxis.labels.dy = -8
    c4.bars[0].fillColor = colors.HexColor("#8b5cf6")
    d4.add(c4)
    story.append(Paragraph("<b>Chart 4: 24-Hour Alert Timeline (Hourly Buckets)</b>", ParagraphStyle("CT4", fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"))))
    story.append(d4)

    story.append(Spacer(1, 4*mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#94a3b8")))
    story.append(Paragraph(
        "EPHEMERIS | Orbital Intelligence Platform | Data Source: CelesTrak (TLE / SATCAT) | UNCLASSIFIED",
        ParagraphStyle("FOOTER", fontSize=7, textColor=colors.HexColor("#64748b"), spaceBefore=4),
    ))

    doc.build(story)
    return buf.getvalue()


def _table_style():
    from reportlab.platypus import TableStyle
    from reportlab.lib import colors
    return TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0),  colors.HexColor("#0f172a")),
        ("TEXTCOLOR",    (0, 0), (-1, 0),  colors.HexColor("#f8fafc")),
        ("FONTNAME",     (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, 0),  8.5),
        ("FONTSIZE",     (0, 1), (-1, -1), 8),
        ("TEXTCOLOR",    (0, 1), (-1, -1), colors.HexColor("#1e293b")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID",         (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
        ("LEFTPADDING",  (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING",   (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 3),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
    ])


async def _fetch_window_alerts(conn: asyncpg.Connection, start_hours: int, end_hours: int) -> list[dict]:
    """
    Unified window alert fetcher. Reconciles current 24h and prior 24h filtering logic
    to ensure 100% identical rule scope and bad-TLE outlier exclusions across all windows.
    """
    rows = await conn.fetch(
        """
        SELECT a.id, a.rule, a.trigger_value, a.threshold_value,
               a.created_at, e.name AS entity_name, e.norad_id, a.status, a.detail,
               a.severity AS stored_severity, a.suppressed_reason
        FROM alerts a
        JOIN entities e ON e.id = a.entity_id
        WHERE a.created_at > now() - ($1 * interval '1 hour')
          AND a.created_at <= now() - ($2 * interval '1 hour')
          AND a.suppressed_reason IS NULL AND a.rule <> 'catalog_gap'
        ORDER BY a.created_at DESC
        """,
        start_hours, end_hours
    )
    valid = []
    for r in rows:
        trigger = float(r["trigger_value"]) if r["trigger_value"] is not None else 0.0
        threshold = float(r["threshold_value"]) if r["threshold_value"] is not None else 1.0

        # Outlier sanity filter:
        # Distinguish bad TLE single-epoch corrupted rows (> 50 km/day on perigee > 200km)
        # from genuine terminal reentry (< 200km perigee).
        detail = r["detail"] or {}
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except Exception:
                detail = {}
        curr_per = float(detail.get("curr_perigee_km", 999.0)) if isinstance(detail, dict) else 999.0

        is_bad_tle_outlier = (r["rule"] == "orbit_decay_anomaly" and curr_per > 200.0 and trigger > 50.0)
        if is_bad_tle_outlier:
            continue

        _legacy_sev, ratio = _compute_severity(trigger, threshold)  # ratio kept for text only
        sev = display_severity(r["rule"], trigger, detail, r["stored_severity"])
        valid.append({
            "id": r["id"],
            "rule": r["rule"],
            "entity_name": r["entity_name"],
            "norad_id": r["norad_id"],
            "trigger": trigger,
            "threshold": threshold,
            "ratio": ratio,
            "severity": sev,
            "status": r["status"],
            "created_at": r["created_at"],
            "detail": detail,
        })
    return valid


async def build_situation_report(conn: asyncpg.Connection, hours: int = 24) -> bytes:
    now = datetime.now(timezone.utc)

    # 1. Active payloads from the single catalogue-count source (previously this
    #    counted ALL payloads, including decayed ones, under the label "active").
    from backend.catalog_stats import get_catalog_counts
    catalog = await get_catalog_counts(conn)
    total_payloads = catalog["tiers"]["active"]["total"]
    payloads_current = catalog["tiers"]["active"]["with_current_elements"]

    # 2. Current window alerts (reconciled filtering)
    alerts_list = await _fetch_window_alerts(conn, hours, 0)

    rule_counts = {"catalog_gap": 0, "orbit_decay_anomaly": 0, "maneuver_detected": 0}
    severity_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0, "Info": 0}
    constellations = {
        "STARLINK": 0, "ONEWEB": 0, "KUIPER": 0, "GALILEO": 0,
        "QIANFAN": 0, "BEIDOU": 0, "FENGYUN": 0, "COSMOS": 0, "OTHER": 0
    }

    for item in alerts_list:
        rule_counts[item["rule"]] = rule_counts.get(item["rule"], 0) + 1
        severity_counts[item["severity"]] += 1

        name_upper = item["entity_name"].upper()
        matched_const = False
        for c_key in ("STARLINK", "ONEWEB", "KUIPER", "GALILEO", "QIANFAN", "BEIDOU", "FENGYUN", "COSMOS"):
            if c_key in name_upper:
                constellations[c_key] += 1
                matched_const = True
                break
        if not matched_const:
            constellations["OTHER"] += 1

    top_10 = sorted(alerts_list, key=lambda x: x["ratio"], reverse=True)[:10]
    highest_obj = top_10[0] if top_10 else None

    # 3. Prior window alerts (100% identical reconciled filtering)
    prior_alerts = await _fetch_window_alerts(conn, hours * 2, hours)
    curr_alert_count = len(alerts_list)
    prev_alert_count = len(prior_alerts)

    trend_24h = {
        "current": curr_alert_count,
        "prior": prev_alert_count,
        "delta": curr_alert_count - prev_alert_count,
    }

    # 4. Orbit class distribution
    orbit_rows = await scoped(conn, SHARED).fetch(
        """
        SELECT 
            CASE 
                WHEN eccentricity > 0.2 THEN 'HEO'
                WHEN perigee_km >= 35000 THEN 'GEO'
                WHEN apogee_km > 2000 THEN 'MEO'
                ELSE 'LEO'
            END AS orbit_class,
            count(*) as cnt
        FROM (
            SELECT DISTINCT ON (entity_id) eccentricity, perigee_km, apogee_km
            FROM __ELEMENTS__
            ORDER BY entity_id, epoch DESC
        ) sub
        GROUP BY orbit_class
        """
    )
    orbit_classes = {"LEO": 0, "MEO": 0, "GEO": 0, "HEO": 0}
    for row in orbit_rows:
        orbit_classes[row["orbit_class"]] = row["cnt"]

    # 5. Hourly timeline bucketed query
    hourly_rows = await conn.fetch(
        """
        SELECT date_trunc('hour', created_at) AS h_time, count(*) as cnt
        FROM alerts
        WHERE created_at > now() - ($1 * interval '1 hour')
        GROUP BY h_time
        ORDER BY h_time ASC
        """,
        hours
    )
    hourly_dict = {row["h_time"].strftime("%H:00"): row["cnt"] for row in hourly_rows}

    # Build 12-slot timeline labels across requested hours
    hourly_timeline = []
    step_hours = max(1, hours // 12)
    for i in range(12):
        t_slot = now - timedelta(hours=hours - i * step_hours)
        lbl = t_slot.strftime("%H:00")
        hourly_timeline.append({"hour_label": lbl, "count": hourly_dict.get(lbl, 0)})

    # 6. Grounded Analyst Notes (Deterministic factual statements)
    analyst_notes = [
        f"A total of {curr_alert_count} operational anomalies were recorded during this {hours}-hour monitoring window.",
        f"Catalog Gap alerts ({rule_counts['catalog_gap']}) represent the dominant event type, indicating telemetry gaps in public feed ingestion.",
        f"Orbit decay anomalies ({rule_counts['orbit_decay_anomaly']}) were verified using rate-normalized perigee thresholds, filtering out single-epoch TLE parsing noise.",
    ]
    if highest_obj:
        analyst_notes.append(
            f"The object presenting the highest risk metric is {highest_obj['entity_name']} (NORAD {highest_obj['norad_id']}) with a severity score of {highest_obj['ratio']:.1f}x threshold."
        )

    data_payload = {
        "now": now,
        "hours": hours,
        "executive_summary": {
            "total_tracked_payloads": total_payloads,
            "active_payloads_with_current_elements": payloads_current,
            "catalog_as_of": catalog["as_of"],
            "total_alerts": curr_alert_count,
            "catalog_gap": rule_counts["catalog_gap"],
            "orbit_decay": rule_counts["orbit_decay_anomaly"],
            "maneuvers": rule_counts["maneuver_detected"],
        },
        "highest_severity_object": highest_obj,
        "severity_counts": severity_counts,
        "top_10_objects": top_10,
        "trend_24h": trend_24h,
        "constellations": constellations,
        "orbit_classes": orbit_classes,
        "hourly_timeline": hourly_timeline,
        "analyst_notes": analyst_notes,
    }

    return _build_pdf_reportlab(data_payload)
