"""
Ephemeris Alert Report PDF engine.

Generates a downloadable PDF summarising all alerts in a given time window:
  - Summary card (total, rule breakdown, severity counts)
  - Full alert table: NORAD ID, entity name, rule, severity, trigger, status, timestamp
  - Rule breakdown bar chart
  - Severity distribution bar chart
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

try:
    import asyncpg
except ImportError:
    asyncpg = None


# ─── Severity helper (same thresholds as reports.py) ─────────────────────────

from backend.alerting.severity import DEFAULT_VISIBLE, display_severity  # noqa: E402


def _compute_severity(trigger: float, threshold: float) -> tuple[str, float]:
    """DEPRECATED for severity (inverts conjunctions). Only the ratio is still shown."""
    if not threshold or threshold <= 0:
        return ("Low", 1.0)
    ratio = trigger / threshold
    if ratio >= 5.0:
        return ("Critical", ratio)
    elif ratio >= 3.0:
        return ("High", ratio)
    elif ratio >= 1.5:
        return ("Medium", ratio)
    return ("Low", ratio)


# ─── Data fetch ───────────────────────────────────────────────────────────────

async def _fetch_alerts(
    conn: asyncpg.Connection, hours: int, status_filter: str | None
) -> List[Dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            a.id, a.rule, a.trigger_value, a.threshold_value,
            a.detail, a.status, a.created_at,
            a.related_entity_id,
            e.name        AS entity_name,
            e.norad_id    AS norad_id,
            re.name       AS related_name,
            re.norad_id   AS related_norad_id,
            a.severity    AS stored_severity
        FROM alerts a
        JOIN entities e ON e.id = a.entity_id
        LEFT JOIN entities re ON re.id = a.related_entity_id
        WHERE a.created_at > now() - ($1 * interval '1 hour')
          AND ($2::text IS NULL OR a.status = $2)
          AND a.suppressed_reason IS NULL AND a.rule <> 'catalog_gap'
        ORDER BY a.created_at DESC
        """,
        hours, status_filter,
    )

    result = []
    for r in rows:
        trigger   = float(r["trigger_value"])   if r["trigger_value"]   is not None else 0.0
        threshold = float(r["threshold_value"]) if r["threshold_value"] is not None else 1.0
        detail = r["detail"] or {}
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except Exception:
                detail = {}
        _legacy, ratio = _compute_severity(trigger, threshold)  # ratio kept for display only
        severity = display_severity(r["rule"], trigger, detail, r["stored_severity"])
        if severity.lower() not in DEFAULT_VISIBLE:
            continue  # alerts PDF shows Critical and High only
        result.append({
            "id":               r["id"],
            "rule":             r["rule"],
            "entity_name":      r["entity_name"],
            "norad_id":         r["norad_id"],
            "related_name":     r["related_name"],
            "related_norad_id": r["related_norad_id"],
            "trigger":          trigger,
            "threshold":        threshold,
            "ratio":            ratio,
            "severity":         severity,
            "status":           r["status"],
            "created_at":       r["created_at"],
            "detail":           detail,
        })
    return result


# ─── PDF builder ─────────────────────────────────────────────────────────────

def _build_alert_report_pdf(alerts: List[Dict[str, Any]], hours: int) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
    )
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.charts.barcharts import VerticalBarChart, HorizontalBarChart

    now = datetime.now(timezone.utc)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4),
        leftMargin=12*mm, rightMargin=12*mm,
        topMargin=12*mm, bottomMargin=12*mm,
    )

    # ── Palette ──────────────────────────────────────────────────────────────
    C_BG      = colors.HexColor("#0b0f19")
    C_HEADER  = colors.HexColor("#0f172a")
    C_TEXT    = colors.HexColor("#f3f4f6")
    C_MUTED   = colors.HexColor("#64748b")
    C_CRIT    = colors.HexColor("#ef4444")
    C_HIGH    = colors.HexColor("#f97316")
    C_MED     = colors.HexColor("#eab308")
    C_LOW     = colors.HexColor("#10b981")
    C_BLUE    = colors.HexColor("#3b82f6")

    SEV_COLORS = {"Critical": C_CRIT, "High": C_HIGH, "Medium": C_MED, "Low": C_LOW}

    H1  = ParagraphStyle("H1",  fontSize=16, fontName="Helvetica-Bold",
                         textColor=colors.HexColor("#0f172a"), leading=20, spaceAfter=4)
    H2  = ParagraphStyle("H2",  fontSize=11, fontName="Helvetica-Bold",
                         textColor=colors.HexColor("#1e293b"), spaceBefore=8, spaceAfter=3)
    META = ParagraphStyle("META", fontSize=8, textColor=C_MUTED, spaceAfter=6)
    BODY = ParagraphStyle("BODY", fontSize=8, fontName="Helvetica",
                          textColor=colors.HexColor("#1e293b"), leading=10)

    story = []

    # ── Title ─────────────────────────────────────────────────────────────────
    story.append(Paragraph("Ephemeris — Alerts Report", H1))
    story.append(Paragraph(
        f"Generated: {now.strftime('%Y-%m-%d %H:%M UTC')} | Window: Last {hours} hours | "
        f"Total Alerts: {len(alerts)}",
        META,
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0f172a"), spaceAfter=5))

    # ── Summary card ──────────────────────────────────────────────────────────
    rule_counts: Dict[str, int] = {}
    sev_counts  = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    status_counts: Dict[str, int] = {}
    for a in alerts:
        rule_counts[a["rule"]] = rule_counts.get(a["rule"], 0) + 1
        sev_counts[a["severity"]] += 1
        status_counts[a["status"]] = status_counts.get(a["status"], 0) + 1

    RULE_LABELS = {
        "catalog_gap":         "Catalog Gap",
        "orbit_decay_anomaly": "Orbit Decay",
        "maneuver_detected":   "Maneuver",
        "conjunction_risk":    "Conjunction Risk",
        "co_orbital_proximity":"Co-orbital Proximity",
    }

    rule_lines = " | ".join(
        f"<b>{RULE_LABELS.get(r, r)}:</b> {c}"
        for r, c in sorted(rule_counts.items(), key=lambda x: -x[1])
    ) or "None"
    status_lines = " | ".join(
        f"<b>{s.title()}:</b> {c}" for s, c in sorted(status_counts.items())
    ) or "None"
    sev_lines = (
        f"<b>Critical:</b> {sev_counts['Critical']} | "
        f"<b>High:</b> {sev_counts['High']} | "
        f"<b>Medium:</b> {sev_counts['Medium']} | "
        f"<b>Low:</b> {sev_counts['Low']}"
    )

    summary_html = (
        f"<b>RULE BREAKDOWN</b><br/>{rule_lines}<br/><br/>"
        f"<b>SEVERITY BREAKDOWN</b><br/>{sev_lines}<br/><br/>"
        f"<b>STATUS BREAKDOWN</b><br/>{status_lines}"
    )
    summary_tbl = Table(
        [[Paragraph(summary_html, BODY)]],
        colWidths=[270 * mm],
    )
    summary_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
        ("BOX",        (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING",    (0, 0), (-1, -1), 8),
    ]))
    story.append(summary_tbl)
    story.append(Spacer(1, 4 * mm))

    # ── Charts ────────────────────────────────────────────────────────────────
    story.append(Paragraph("Rule & Severity Distribution", H2))

    rule_keys   = list(rule_counts.keys())
    rule_values = [rule_counts[k] for k in rule_keys]
    rule_labels = [RULE_LABELS.get(k, k) for k in rule_keys]

    if rule_values:
        d1 = Drawing(340, 80)
        c1 = VerticalBarChart()
        c1.x, c1.y, c1.height, c1.width = 40, 10, 55, 290
        c1.data = [rule_values]
        c1.categoryAxis.categoryNames = rule_labels
        c1.categoryAxis.labels.fontSize = 6
        c1.bars[0].fillColor = C_BLUE
        d1.add(c1)

        sev_vals = [sev_counts["Low"], sev_counts["Medium"], sev_counts["High"], sev_counts["Critical"]]
        d2 = Drawing(240, 80)
        c2 = HorizontalBarChart()
        c2.x, c2.y, c2.height, c2.width = 50, 10, 55, 175
        c2.data = [sev_vals]
        c2.categoryAxis.categoryNames = ["Low", "Medium", "High", "Critical"]
        c2.categoryAxis.labels.fontSize = 6
        c2.bars[0].fillColor = C_HIGH
        d2.add(c2)

        chart_tbl = Table([[d1, d2]], colWidths=[145 * mm, 125 * mm])
        chart_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(chart_tbl)
    story.append(Spacer(1, 4 * mm))

    # ── Full alert table ──────────────────────────────────────────────────────
    story.append(Paragraph(f"All Alerts ({len(alerts)} entries)", H2))

    table_data = [[
        "ID", "NORAD", "Entity", "Related", "Rule", "Trigger", "Threshold", "Severity", "Status", "Detected (UTC)",
    ]]
    for a in alerts:
        table_data.append([
            str(a["id"]),
            str(a["norad_id"]),
            (a["entity_name"] or "")[:28],
            (a["related_name"] or "—")[:20],
            RULE_LABELS.get(a["rule"], a["rule"]),
            f"{a['trigger']:.3f}",
            f"{a['threshold']:.3f}",
            a["severity"],
            a["status"],
            a["created_at"].strftime("%Y-%m-%d %H:%M"),
        ])

    col_widths = [14*mm, 16*mm, 48*mm, 36*mm, 38*mm, 18*mm, 22*mm, 18*mm, 18*mm, 34*mm]
    alert_tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    ts = TableStyle([
        # Header row
        ("BACKGROUND",    (0, 0), (-1, 0),  C_HEADER),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  C_TEXT),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0),  7),
        # Body rows
        ("FONTSIZE",      (0, 1), (-1, -1), 6.5),
        ("TEXTCOLOR",     (0, 1), (-1, -1), colors.HexColor("#1e293b")),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID",          (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("LEFTPADDING",   (0, 0), (-1, -1), 3),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 3),
        ("TOPPADDING",    (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ])
    # Color severity column per value
    for i, a in enumerate(alerts, start=1):
        col = SEV_COLORS.get(a["severity"], colors.black)
        ts.add("TEXTCOLOR",  (7, i), (7, i), col)
        ts.add("FONTNAME",   (7, i), (7, i), "Helvetica-Bold")

    alert_tbl.setStyle(ts)
    story.append(alert_tbl)

    # ── Footer ────────────────────────────────────────────────────────────────
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", thickness=0.4, color=C_MUTED))
    story.append(Paragraph(
        "EPHEMERIS | Alert Report | Data Source: CelesTrak (TLE / SATCAT) | Public Orbital Data Only",
        ParagraphStyle("FTR", fontSize=6.5, textColor=C_MUTED, spaceBefore=3),
    ))

    doc.build(story)
    return buf.getvalue()


# ─── Public entry point ───────────────────────────────────────────────────────

async def build_alert_report(
    conn: asyncpg.Connection,
    hours: int = 24,
    status_filter: str | None = None,
) -> bytes:
    alerts = await _fetch_alerts(conn, hours, status_filter)
    return _build_alert_report_pdf(alerts, hours)
