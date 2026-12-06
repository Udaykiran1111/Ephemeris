"""
Ephemeris Case Report PDF engine.

Generates a downloadable per-case PDF containing:
  - Case header (title, status, created by, created at, last updated)
  - Investigation notes (full text)
  - Linked alerts table (entity name, NORAD ID, rule, severity, trigger, timestamp)
  - Entity orbital summary for each entity involved (TLE elements, orbit class, latest perigee/apogee)
  - Timeline section (linked alert events in chronological order)
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List

import asyncpg
from fastapi import HTTPException
from backend.data_scope import SHARED, scoped


def _compute_severity(trigger: float, threshold: float) -> tuple[str, float]:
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


async def _fetch_case_data(conn: asyncpg.Connection, case_id: int) -> dict:
    case_row = await conn.fetchrow(
        "SELECT id, title, status, created_by, created_at, updated_at, notes FROM cases WHERE id = $1",
        case_id,
    )
    if not case_row:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found")

    # Linked alerts with entity details
    alert_rows = await conn.fetch(
        """
        SELECT
            a.id, a.rule, a.trigger_value, a.threshold_value, a.detail,
            a.status, a.created_at,
            e.name AS entity_name, e.norad_id,
            re.name AS related_name, re.norad_id AS related_norad_id
        FROM alerts a
        JOIN case_alerts ca ON ca.alert_id = a.id
        JOIN entities e ON e.id = a.entity_id
        LEFT JOIN entities re ON re.id = a.related_entity_id
        WHERE ca.case_id = $1
        ORDER BY a.created_at ASC
        """,
        case_id,
    )

    RULE_LABELS = {
        "catalog_gap":         "Catalog Gap",
        "orbit_decay_anomaly": "Orbit Decay",
        "maneuver_detected":   "Maneuver Detected",
        "conjunction_risk":    "Conjunction Risk",
        "co_orbital_proximity":"Co-orbital Proximity",
    }

    alerts = []
    entity_ids_seen = set()
    for r in alert_rows:
        trigger   = float(r["trigger_value"])   if r["trigger_value"]   is not None else 0.0
        threshold = float(r["threshold_value"]) if r["threshold_value"] is not None else 1.0
        detail = r["detail"] or {}
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except Exception:
                detail = {}
        severity, ratio = _compute_severity(trigger, threshold)
        alerts.append({
            "id":           r["id"],
            "rule":         r["rule"],
            "rule_label":   RULE_LABELS.get(r["rule"], r["rule"]),
            "entity_name":  r["entity_name"],
            "norad_id":     r["norad_id"],
            "related_name": r["related_name"],
            "related_norad_id": r["related_norad_id"],
            "trigger":      trigger,
            "threshold":    threshold,
            "ratio":        ratio,
            "severity":     severity,
            "status":       r["status"],
            "created_at":   r["created_at"],
            "detail":       detail,
        })
        entity_ids_seen.add(r["norad_id"])

    # Orbital summary for each unique entity
    entity_summaries = []
    if entity_ids_seen:
        ent_rows = await scoped(conn, SHARED).fetch(
            """
            SELECT
                e.id, e.norad_id, e.name, e.object_type, e.country, e.launch_date,
                e.ops_status_code,
                t.epoch, t.inclination_deg, t.eccentricity, t.perigee_km, t.apogee_km,
                t.mean_motion_rev_per_day
            FROM entities e
            LEFT JOIN LATERAL (
                SELECT * FROM __ELEMENTS__
                WHERE entity_id = e.id
                ORDER BY epoch DESC LIMIT 1
            ) t ON true
            WHERE e.norad_id = ANY($1)
            """,
            list(entity_ids_seen),
        )
        for r in ent_rows:
            perigee = float(r["perigee_km"]) if r["perigee_km"] else None
            apogee  = float(r["apogee_km"])  if r["apogee_km"]  else None
            eccentricity = float(r["eccentricity"]) if r["eccentricity"] else None
            orbit_class = "Unknown"
            if perigee is not None and apogee is not None and eccentricity is not None:
                if eccentricity > 0.2:
                    orbit_class = "HEO"
                elif perigee >= 35000:
                    orbit_class = "GEO"
                elif apogee > 2000:
                    orbit_class = "MEO"
                else:
                    orbit_class = "LEO"
            entity_summaries.append({
                "norad_id":    r["norad_id"],
                "name":        r["name"],
                "object_type": r["object_type"],
                "country":     r["country"] or "—",
                "launch_date": str(r["launch_date"]) if r["launch_date"] else "—",
                "ops_status":  r["ops_status_code"] or "—",
                "tle_epoch":   r["epoch"].isoformat() if r["epoch"] else "—",
                "inclination": f"{float(r['inclination_deg']):.3f}°" if r["inclination_deg"] else "—",
                "eccentricity": f"{eccentricity:.6f}" if eccentricity is not None else "—",
                "perigee_km":  f"{perigee:.1f}" if perigee is not None else "—",
                "apogee_km":   f"{apogee:.1f}"  if apogee  is not None else "—",
                "mean_motion": f"{float(r['mean_motion_rev_per_day']):.5f} rev/day" if r["mean_motion_rev_per_day"] else "—",
                "orbit_class": orbit_class,
            })

    return {
        "case": dict(case_row),
        "alerts": alerts,
        "entity_summaries": entity_summaries,
    }


def _build_case_report_pdf(data: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Spacer, Table, TableStyle, HRFlowable,
    )
    from backend.pdf_text import SafeParagraph as Paragraph, esc

    case        = data["case"]
    alerts      = data["alerts"]
    ent_summaries = data["entity_summaries"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm,
        topMargin=15*mm, bottomMargin=15*mm,
    )

    C_HEADER = colors.HexColor("#0f172a")
    C_TEXT   = colors.HexColor("#f3f4f6")
    C_MUTED  = colors.HexColor("#64748b")
    C_CRIT   = colors.HexColor("#ef4444")
    C_HIGH   = colors.HexColor("#f97316")
    C_MED    = colors.HexColor("#eab308")
    C_LOW    = colors.HexColor("#10b981")
    SEV_COLORS = {"Critical": C_CRIT, "High": C_HIGH, "Medium": C_MED, "Low": C_LOW}

    STATUS_COLORS = {
        "open":         colors.HexColor("#3b82f6"),
        "under_review": colors.HexColor("#f97316"),
        "escalated":    colors.HexColor("#ef4444"),
        "closed":       colors.HexColor("#6b7280"),
    }

    H1   = ParagraphStyle("H1",  fontSize=16, fontName="Helvetica-Bold",
                          textColor=C_HEADER, leading=20, spaceAfter=3)
    H2   = ParagraphStyle("H2",  fontSize=11, fontName="Helvetica-Bold",
                          textColor=C_HEADER, spaceBefore=8, spaceAfter=3)
    META = ParagraphStyle("META", fontSize=8,  textColor=C_MUTED, spaceAfter=4)
    BODY = ParagraphStyle("BODY", fontSize=8.5, fontName="Helvetica",
                          textColor=colors.HexColor("#1e293b"), leading=12)
    NOTES = ParagraphStyle("NOTES", fontSize=8.5, fontName="Helvetica-Oblique",
                           textColor=colors.HexColor("#0f172a"), leading=13)

    now = datetime.now(timezone.utc)
    story = []

    # ── Title ─────────────────────────────────────────────────────────────────
    story.append(Paragraph(f"Case #{case['id']}: Investigation Report", H1))
    story.append(Paragraph(
        f"Generated: {now.strftime('%Y-%m-%d %H:%M UTC')} | "
        f"Status: {case['status'].replace('_', ' ').title()} | "
        f"Created by: {esc(case['created_by'])}",
        META,
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=C_HEADER, spaceAfter=5))

    # ── Case header card ──────────────────────────────────────────────────────
    created_at  = case["created_at"].strftime("%Y-%m-%d %H:%M UTC")
    updated_at  = case["updated_at"].strftime("%Y-%m-%d %H:%M UTC")
    status_col  = STATUS_COLORS.get(case["status"], colors.HexColor("#3b82f6"))

    header_data = [
        ["Title",      case["title"]],
        ["Status",     case["status"].replace("_", " ").title()],
        ["Created by", case["created_by"]],
        ["Created at", created_at],
        ["Updated at", updated_at],
        ["Linked Alerts", str(len(alerts))],
    ]
    header_tbl = Table(header_data, colWidths=[40*mm, 140*mm])
    header_ts = TableStyle([
        ("FONTNAME",  (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE",  (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor("#1e293b")),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#f8fafc"), colors.white]),
        ("GRID",  (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
        ("LEFTPADDING",   (0, 0), (-1, -1), 5),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 5),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ])
    # Status row colored
    header_ts.add("TEXTCOLOR", (1, 1), (1, 1), status_col)
    header_ts.add("FONTNAME",  (1, 1), (1, 1), "Helvetica-Bold")
    header_tbl.setStyle(header_ts)
    story.append(header_tbl)
    story.append(Spacer(1, 5*mm))

    # ── Investigation notes ───────────────────────────────────────────────────
    story.append(Paragraph("Investigation Notes", H2))
    notes_text = esc(case["notes"] or "(No notes recorded)").replace("\n", "<br/>")   # user text: escaped
    notes_tbl = Table(
        [[Paragraph(notes_text, NOTES)]],
        colWidths=[180*mm],
    )
    notes_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("BOX",        (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING",    (0, 0), (-1, -1), 8),
    ]))
    story.append(notes_tbl)
    story.append(Spacer(1, 5*mm))

    # ── Linked alerts table ───────────────────────────────────────────────────
    story.append(Paragraph(f"Linked Alerts ({len(alerts)})", H2))
    if alerts:
        alert_data = [["Alert ID", "NORAD", "Entity", "Rule", "Trigger", "Severity", "Status", "Detected (UTC)"]]
        for a in alerts:
            alert_data.append([
                str(a["id"]),
                str(a["norad_id"]),
                (a["entity_name"] or "")[:32],
                a["rule_label"],
                f"{a['trigger']:.4f}",
                a["severity"],
                a["status"],
                a["created_at"].strftime("%Y-%m-%d %H:%M"),
            ])
        at = Table(alert_data, colWidths=[18*mm, 16*mm, 50*mm, 40*mm, 18*mm, 18*mm, 16*mm, 24*mm], repeatRows=1)
        at_ts = TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0),  C_HEADER),
            ("TEXTCOLOR",     (0, 0), (-1, 0),  C_TEXT),
            ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",      (0, 0), (-1, 0),  7.5),
            ("FONTSIZE",      (0, 1), (-1, -1), 7),
            ("TEXTCOLOR",     (0, 1), (-1, -1), colors.HexColor("#1e293b")),
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("GRID",          (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
            ("LEFTPADDING",   (0, 0), (-1, -1), 3),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 3),
            ("TOPPADDING",    (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ])
        for i, a in enumerate(alerts, start=1):
            col = SEV_COLORS.get(a["severity"], colors.black)
            at_ts.add("TEXTCOLOR", (5, i), (5, i), col)
            at_ts.add("FONTNAME",  (5, i), (5, i), "Helvetica-Bold")
        at.setStyle(at_ts)
        story.append(at)
    else:
        story.append(Paragraph("No alerts linked to this case.", BODY))
    story.append(Spacer(1, 5*mm))

    # ── Entity orbital summaries ───────────────────────────────────────────────
    story.append(Paragraph(f"Entity Orbital Summaries ({len(ent_summaries)})", H2))
    if ent_summaries:
        for ent in ent_summaries:
            ent_data = [
                ["NORAD ID",    str(ent["norad_id"]),       "Object Type", ent["object_type"]],
                ["Name",        ent["name"],                "Country",     ent["country"]],
                ["Orbit Class", ent["orbit_class"],         "Launch Date", ent["launch_date"]],
                ["Perigee",     f"{ent['perigee_km']} km",  "Apogee",      f"{ent['apogee_km']} km"],
                ["Inclination", ent["inclination"],         "Eccentricity",ent["eccentricity"]],
                ["Mean Motion", ent["mean_motion"],         "TLE Epoch",   ent["tle_epoch"][:19] if ent["tle_epoch"] != "—" else "—"],
                ["Ops Status",  ent["ops_status"],          "", ""],
            ]
            ent_tbl = Table(ent_data, colWidths=[30*mm, 58*mm, 30*mm, 62*mm])
            ent_tbl.setStyle(TableStyle([
                ("FONTNAME",  (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME",  (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE",  (0, 0), (-1, -1), 7.5),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1e293b")),
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#f1f5f9"), colors.white]),
                ("GRID",      (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("LEFTPADDING",   (0, 0), (-1, -1), 4),
                ("RIGHTPADDING",  (0, 0), (-1, -1), 4),
                ("TOPPADDING",    (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]))
            story.append(ent_tbl)
            story.append(Spacer(1, 3*mm))
    else:
        story.append(Paragraph("No entity details available.", BODY))
    story.append(Spacer(1, 5*mm))

    # ── Alert timeline ─────────────────────────────────────────────────────────
    if alerts:
        story.append(Paragraph("Event Timeline", H2))
        timeline_data = [["Time (UTC)", "Alert ID", "Entity", "Rule", "Severity"]]
        for a in sorted(alerts, key=lambda x: x["created_at"]):
            timeline_data.append([
                a["created_at"].strftime("%Y-%m-%d %H:%M"),
                str(a["id"]),
                (a["entity_name"] or "")[:35],
                a["rule_label"],
                a["severity"],
            ])
        tl_tbl = Table(timeline_data, colWidths=[35*mm, 18*mm, 60*mm, 42*mm, 25*mm], repeatRows=1)
        tl_ts = TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0),  C_HEADER),
            ("TEXTCOLOR",     (0, 0), (-1, 0),  C_TEXT),
            ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",      (0, 0), (-1, 0),  7.5),
            ("FONTSIZE",      (0, 1), (-1, -1), 7),
            ("TEXTCOLOR",     (0, 1), (-1, -1), colors.HexColor("#1e293b")),
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("GRID",          (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
            ("LEFTPADDING",   (0, 0), (-1, -1), 3),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 3),
            ("TOPPADDING",    (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])
        for i, a in enumerate(sorted(alerts, key=lambda x: x["created_at"]), start=1):
            col = SEV_COLORS.get(a["severity"], colors.black)
            tl_ts.add("TEXTCOLOR", (4, i), (4, i), col)
            tl_ts.add("FONTNAME",  (4, i), (4, i), "Helvetica-Bold")
        tl_tbl.setStyle(tl_ts)
        story.append(tl_tbl)
        story.append(Spacer(1, 5*mm))

    # ── Footer ────────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=0.4, color=C_MUTED))
    story.append(Paragraph(
        "EPHEMERIS | Case Investigation Report | Public Orbital Data Only | CelesTrak (TLE / SATCAT)",
        ParagraphStyle("FTR", fontSize=6.5, textColor=C_MUTED, spaceBefore=3),
    ))

    doc.build(story)
    return buf.getvalue()


async def build_case_report(conn: asyncpg.Connection, case_id: int) -> bytes:
    data = await _fetch_case_data(conn, case_id)
    return _build_case_report_pdf(data)
