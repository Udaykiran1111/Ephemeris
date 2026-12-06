"""
Ephemeris alerts report (PDF).

Layout (remediation Step 8a):
  Page 1  title and scope · ingestion-status banner · summary tiles ·
          chart 1 Critical/High alerts per day (stacked, labelled) ·
          chart 2 alerts by rule (direct labels)
  Then    one table per rule, capped at TABLE_CAP rows ("+N more" noted)
  Appendix  experimental maneuver alerts (labelled; capped)
  Every page  methods & limitations footer with suppression counts

Scope: the default analyst view — Critical and High severity, unsuppressed
(same-assembly / synthetic / per-object catalog gaps excluded). Severity is the
stored value from backend.alerting.severity (never a trigger/threshold ratio).

Colour: severity uses the fixed status palette (critical #d03b3b, serious
#ec835a for High), validated as a pair for colour-vision deficiency
(deutan dE 13.9, normal-vision dE 15.7); High sits below 3:1 on white, so every
bar carries a visible count label and a legend (relief rule). Single-measure
charts use one colour. Text always uses text inks, never series colours.
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    import asyncpg
except ImportError:
    asyncpg = None

from backend.alerting.severity import (
    DEFAULT_VISIBLE, EXPERIMENTAL_MANEUVER_LABEL, MANEUVER_LABEL, SCREENING_LABEL, SEVERITY_MODEL_VERSION,
)

TABLE_CAP = 25
APPENDIX_CAP = 15

RULE_LABELS = {
    "conjunction_risk": "Conjunction",
    "co_orbital_proximity": "Co-orbital proximity",
    "orbit_decay_anomaly": "Orbit decay",
    "maneuver_detected": "Maneuver (experimental)",
    "catalog_gap": "Catalog gap",
}
RULE_ORDER = ["conjunction_risk", "co_orbital_proximity", "orbit_decay_anomaly"]

# Fixed status palette (validated pair) + text inks + one series colour.
HEX = {
    "critical": "#d03b3b",
    "high": "#ec835a",
    "good": "#0ca30c",
    "warning": "#fab219",
    "ink": "#0b0b0b",
    "ink2": "#52514e",
    "muted": "#8a8984",
    "rule": "#d9d8d3",
    "panel": "#f4f4f1",
    "series": "#2a78d6",
}
STATE_STYLE = {
    "OK": ("good", "OK", "Ingestion current"),
    "DEGRADED": ("warning", "DEGRADED", "Ingestion degraded"),
    "STALE": ("critical", "STALE", "Ingestion stale"),
}


# ─── Data ──────────────────────────────────────────────────────────────────────

def _detail(v: Any) -> dict:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return {}
    return v or {}


async def gather(conn: Any, hours: int, status_filter: str | None) -> dict:
    """Everything the report shows, read in one place."""
    from backend.catalog_stats import get_catalog_counts
    from pipeline.status import get_ingestion_status

    common = """
        SELECT a.id, a.rule, a.trigger_value, a.detail, a.status, a.created_at,
               a.severity, a.severity_reason, a.acknowledged_by, a.closed_by, a.close_reason,
               e.name AS entity_name, e.norad_id, re.name AS related_name, re.norad_id AS related_norad_id
        FROM alerts a
        JOIN entities e ON e.id = a.entity_id
        LEFT JOIN entities re ON re.id = a.related_entity_id
        WHERE a.created_at > now() - ($1 * interval '1 hour')
          AND ($2::text IS NULL OR a.status = $2)
          AND a.suppressed_reason IS NULL
    """
    main = await conn.fetch(
        common + " AND a.rule <> 'catalog_gap' AND a.severity = ANY($3::text[]) ORDER BY a.created_at DESC",
        hours, status_filter, list(DEFAULT_VISIBLE),
    )
    experimental = await conn.fetch(
        common + " AND a.rule = 'maneuver_detected' ORDER BY a.created_at DESC",
        hours, status_filter,
    )
    suppressed = await conn.fetch(
        """
        SELECT suppressed_reason, count(*) AS n FROM alerts
        WHERE created_at > now() - ($1 * interval '1 hour') AND suppressed_reason IS NOT NULL
        GROUP BY suppressed_reason
        """,
        hours,
    )
    rows = lambda rs: [{**dict(r), "detail": _detail(r["detail"])} for r in rs]  # noqa: E731
    return {
        "alerts": rows(main),
        "experimental": rows(experimental),
        "suppressed": {r["suppressed_reason"]: r["n"] for r in suppressed},
        "ingestion": await get_ingestion_status(conn),
        "catalog": await get_catalog_counts(conn),
    }


# ─── Formatting helpers (pure) ─────────────────────────────────────────────────

def value_text(a: dict) -> str:
    v, d, rule = a.get("trigger_value"), a.get("detail") or {}, a.get("rule")
    if v is None:
        return "—"
    if rule in ("conjunction_risk", "co_orbital_proximity"):
        return f"{v:.3f} km miss"
    if rule == "orbit_decay_anomaly":
        per = d.get("curr_perigee_km")
        return f"{v:.2f} km/day" + (f"; perigee {float(per):.0f} km" if per is not None else "")
    if rule == "maneuver_detected":
        return f"{v:.3f} deg/day"
    return f"{v:.3f}"


def age_text(a: dict) -> str:
    age = (a.get("detail") or {}).get("max_element_age_days")
    return "—" if age is None else f"{float(age):.1f} d"


def status_text(a: dict) -> str:
    s = a.get("status") or ""
    if s == "acknowledged" and a.get("acknowledged_by"):
        return f"acknowledged ({a['acknowledged_by']})"
    if s == "closed":
        return f"closed ({a.get('closed_by') or '?'}): {(a.get('close_reason') or '')[:40]}"
    return s


def object_text(name: str | None, norad: int | None) -> str:
    return f"{(name or '?')[:26]} ({norad})" if norad is not None else (name or "—")


def per_day(alerts: list[dict], hours: int, now: datetime) -> tuple[list[str], list[int], list[int], int]:
    """Counts per bucket: daily up to 31 days, weekly beyond (bars stay readable).
    Returns (labels, critical, high, bucket_days)."""
    days = max(1, -(-hours // 24))
    bucket = 1 if days <= 31 else 7
    n = -(-days // bucket)
    start = (now - timedelta(days=n * bucket - 1)).date()
    labels = [(start + timedelta(days=i * bucket)).strftime("%m-%d") for i in range(n)]
    crit, high = [0] * n, [0] * n
    for a in alerts:
        i = (a["created_at"].astimezone(timezone.utc).date() - start).days // bucket
        if 0 <= i < n:
            (crit if a["severity"] == "critical" else high)[i] += 1
    return labels, crit, high, bucket


def nice_step(maximum: int) -> int:
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if maximum / step <= 6:
            return step
    return max(1, maximum // 5)


# ─── Rendering (pure: data in, bytes out) ──────────────────────────────────────

def render(data: dict, hours: int, now: datetime | None = None) -> bytes:
    from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
    from reportlab.graphics.charts.legends import Legend
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, SimpleDocTemplate, Spacer, Table, TableStyle

    from backend.pdf_text import SafeParagraph as Paragraph

    now = now or datetime.now(timezone.utc)
    C = {k: colors.HexColor(v) for k, v in HEX.items()}
    alerts, experimental = data["alerts"], data["experimental"]
    ing, cat, sup = data["ingestion"], data["catalog"], data["suppressed"]

    H1 = ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=C["ink"])
    H2 = ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=11.5, leading=14, textColor=C["ink"],
                        spaceBefore=6, spaceAfter=4)
    META = ParagraphStyle("META", fontName="Helvetica", fontSize=8.5, leading=11, textColor=C["ink2"])
    BODY = ParagraphStyle("BODY", fontName="Helvetica", fontSize=8.5, leading=11, textColor=C["ink"])
    SMALL = ParagraphStyle("SMALL", fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=C["ink2"])
    CELL = ParagraphStyle("CELL", fontName="Helvetica", fontSize=7.5, leading=9, textColor=C["ink"])

    page_w, _ = landscape(A4)
    content_w = page_w - 24 * mm

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(C["rule"])
        canvas.line(12 * mm, 15 * mm, page_w - 12 * mm, 15 * mm)
        canvas.setFont("Helvetica", 6.8)
        canvas.setFillColor(C["ink2"])
        same = sum(v for k, v in sup.items() if k.startswith("same_assembly"))
        lines = [
            f"Methods & limitations: severity model {SEVERITY_MODEL_VERSION} — conjunction Critical < 1 km, High 1–5 km; "
            "Medium when an element set is > 3 d old or the pair is a co-deployed cluster.",
            "Conjunctions are TLE-based screening, not operational: sampled 5-min steps over 24 h, no covariance, "
            "no probability of collision. Source: public CelesTrak TLE/OMM and SATCAT.",
            f"Excluded in this window: same-assembly {same:,} · synthetic test data {sup.get('synthetic_test_data', 0):,} · "
            f"invalid element sets {sup.get('invalid_elements', 0):,} · "
            f"per-object catalog gaps {sup.get('superseded_by_ingestion_status', 0):,} (reported as the ingestion status). "
            f"Generated by Ephemeris {now:%Y-%m-%d %H:%M} UTC.",
        ]
        for i, line in enumerate(lines):
            canvas.drawString(12 * mm, (11.0 - 3.4 * i) * mm, line)
        canvas.drawRightString(page_w - 12 * mm, 17 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=11 * mm, bottomMargin=22 * mm,
                            title="Ephemeris alerts report", author="Ephemeris")
    story: list = []

    # ── Title ──
    story.append(Paragraph("Ephemeris — Alerts report", H1))
    story.append(Paragraph(
        f"Window: last {hours / 24:g} days ({hours} h, to {now:%Y-%m-%d %H:%M} UTC) · Scope: Critical and High alerts, unsuppressed "
        "(the default analyst view). Severity is stored per alert; see the footer for methods.", META))
    story.append(Spacer(1, 3 * mm))

    # ── Ingestion banner (icon-word + colour bar + reasons; never colour alone) ──
    key, word, label = STATE_STYLE.get(ing.get("state"), ("warning", "UNKNOWN", "Ingestion status unknown"))
    last = ing.get("last_success_at")
    reasons = "; ".join(ing.get("reasons") or []) or "Required feed group fresh."
    banner = Table([[
        "",
        Paragraph(f"<b>{label} ({word})</b> — last recorded successful ingestion: "
                  f"{last:%Y-%m-%d %H:%M} UTC" if last else f"<b>{label} ({word})</b> — no successful ingestion recorded", BODY),
        Paragraph(reasons, SMALL),
    ]], colWidths=[3 * mm, 120 * mm, content_w - 123 * mm])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), C[key]),
        ("BACKGROUND", (1, 0), (-1, 0), C["panel"]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (1, 0), (-1, 0), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(banner)
    story.append(Spacer(1, 3 * mm))

    # ── Summary tiles ──
    n_crit = sum(1 for a in alerts if a["severity"] == "critical")
    n_high = sum(1 for a in alerts if a["severity"] == "high")
    by_status: dict[str, int] = {}
    for a in alerts:
        by_status[a["status"]] = by_status.get(a["status"], 0) + 1
    t_in = cat["tiers"]["in_orbit"]
    as_of = cat.get("as_of")

    def tile(big: str, small: str) -> Table:
        t = Table([[Paragraph(f"<font size=16><b>{big}</b></font>", BODY)], [Paragraph(small, SMALL)]],
                  colWidths=[(content_w - 9 * mm) / 4])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C["panel"]), ("LEFTPADDING", (0, 0), (-1, -1), 7),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return t

    status_line = " · ".join(f"{k} {v}" for k, v in sorted(by_status.items())) or "none"
    tiles = Table([[
        tile(f"{n_crit:,}", f"<font color='{HEX['critical']}'>■</font> Critical alerts (miss < 1 km, current data)"),
        tile(f"{n_high:,}", f"<font color='{HEX['high']}'>■</font> High alerts"),
        tile(f"{len(alerts):,}", f"Total in view · {status_line}"),
        tile(f"{t_in['with_current_elements']:,}",
             f"In-orbit objects with element sets ≤ 3 d old (of {t_in['total']:,})"
             + (f" · as of {as_of:%m-%d %H:%M} UTC" if as_of else "")),
    ]], colWidths=[(content_w - 9 * mm) / 4 + 3 * mm] * 4)
    tiles.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(tiles)
    story.append(Spacer(1, 4 * mm))

    # ── Chart 1: per day, stacked Critical/High, count labels + legend ──
    labels, crit, high, bucket = per_day(alerts, hours, now)
    every = max(1, -(-len(labels) // 10))          # at most ~10 x labels
    shown_labels = [l if i % every == 0 else "" for i, l in enumerate(labels)]
    # Layout (bottom up): x labels, plot 12-48 mm, column totals in the headroom, legend row 54 mm,
    # title 60 mm. The value axis keeps >= 15 % headroom so a total never touches the legend/title.
    d1 = Drawing(150 * mm, 66 * mm)
    c1 = VerticalBarChart()
    c1.x, c1.y, c1.width, c1.height = 16 * mm, 12 * mm, 128 * mm, 36 * mm
    c1.data = [crit, high]
    c1.categoryAxis.style = "stacked"
    c1.categoryAxis.categoryNames = shown_labels
    c1.categoryAxis.labels.fontName = "Helvetica"
    c1.categoryAxis.labels.fontSize = 7.5
    c1.categoryAxis.labels.fillColor = C["ink2"]
    c1.categoryAxis.strokeColor = C["rule"]
    top = max([a + b for a, b in zip(crit, high)] + [1])
    step = nice_step(top)
    c1.valueAxis.valueMin, c1.valueAxis.valueStep = 0, step
    c1.valueAxis.valueMax = step * int(-(-(top * 1.15) // step))      # >= 15 % headroom, whole steps
    c1.valueAxis.labels.fontSize = 7.5
    c1.valueAxis.labels.fontName = "Helvetica"
    c1.valueAxis.labels.fillColor = C["ink2"]
    c1.valueAxis.labelTextFormat = "%d"
    c1.valueAxis.strokeColor = C["rule"]
    c1.valueAxis.visibleGrid = True
    c1.valueAxis.gridStrokeColor = C["rule"]
    c1.valueAxis.gridStrokeWidth = 0.4
    c1.bars[0].fillColor, c1.bars[1].fillColor = C["critical"], C["high"]
    c1.bars.strokeColor = colors.white
    c1.bars.strokeWidth = 0.8
    c1.barSpacing = 1
    d1.add(c1)
    # Totals above each column (relief rule: visible labels; per-segment labels collide on thin bars)
    col_w = c1.width / max(1, len(labels))
    for i, (a_, b_) in enumerate(zip(crit, high)):
        tot = a_ + b_
        if tot:
            y = c1.y + c1.height * tot / c1.valueAxis.valueMax + 1.5
            d1.add(String(c1.x + (i + 0.5) * col_w, y, str(tot), fontName="Helvetica", fontSize=7,
                          fillColor=C["ink"], textAnchor="middle"))
    unit = "day" if bucket == 1 else "week"
    d1.add(String(16 * mm, 60 * mm, f"Critical and High alerts per {unit} (UTC)", fontName="Helvetica-Bold",
                  fontSize=9, fillColor=C["ink"]))
    d1.add(String(c1.x + c1.width, 5 * mm, f"{unit} starting", fontName="Helvetica", fontSize=7,
                  fillColor=C["ink2"], textAnchor="end"))
    d1.add(String(2 * mm, 30 * mm, "alerts", fontName="Helvetica", fontSize=7.5, fillColor=C["ink2"]))
    # Legend lists only series present in the window; an absent series is stated in words, not as an
    # empty swatch.
    present = [(C["critical"], "Critical"), (C["high"], "High")]
    present = [p for p, vals in zip(present, (crit, high)) if sum(vals)]
    lg = Legend()
    lg.x, lg.y = 16 * mm, 55.5 * mm
    lg.fontName, lg.fontSize = "Helvetica", 7.5
    lg.alignment = "right"
    lg.columnMaximum = 1
    lg.deltax = 22 * mm
    lg.dx = lg.dy = 7
    lg.colorNamePairs = present
    d1.add(lg)
    missing = [name for name, vals in (("Critical", crit), ("High", high)) if not sum(vals)]
    if missing:
        d1.add(String(16 * mm + 24 * mm * len(present), 53.5 * mm,
                      " and ".join(missing) + ": none in this window", fontName="Helvetica", fontSize=7.5,
                      fillColor=C["ink2"]))

    # ── Chart 2: by rule, single colour, direct labels ──
    counts = [(RULE_LABELS.get(r, r), sum(1 for a in alerts if a["rule"] == r)) for r in RULE_ORDER]
    counts = [c for c in counts if c[1] > 0] or [("No alerts in view", 0)]
    d2 = Drawing(110 * mm, 66 * mm)
    c2 = HorizontalBarChart()
    # Bars hang from the top under the title (no floating block in the middle of the drawing).
    c2.width, c2.height = 62 * mm, 10 * mm * len(counts)
    c2.x, c2.y = 36 * mm, 54 * mm - c2.height
    c2.data = [[c[1] for c in counts]]
    c2.categoryAxis.categoryNames = [c[0] for c in counts]
    c2.categoryAxis.labels.fontSize = 7.5
    c2.categoryAxis.labels.fontName = "Helvetica"
    c2.categoryAxis.labels.fillColor = C["ink"]
    c2.categoryAxis.strokeColor = C["rule"]
    c2.valueAxis.visible = False
    c2.valueAxis.valueMin = 0
    c2.valueAxis.valueMax = max([c[1] for c in counts] + [1]) * 1.25
    c2.bars[0].fillColor = C["series"]
    c2.bars.strokeColor = None
    c2.barLabelFormat = "%d"
    c2.barLabels.fontSize = 7.5
    c2.barLabels.fontName = "Helvetica"
    c2.barLabels.fillColor = C["ink"]
    c2.barLabels.boxAnchor = "w"
    c2.barLabels.dx = 3
    d2.add(c2)
    d2.add(String(36 * mm, 60 * mm, "Alerts in view by rule", fontName="Helvetica-Bold", fontSize=9, fillColor=C["ink"]))

    if alerts:
        charts = Table([[d1, d2]], colWidths=[155 * mm, content_w - 155 * mm])
        charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(charts)
    else:
        # No empty axes: an empty chart reads as broken. State the fact instead.
        empty = Table([[Paragraph(
            "<b>No Critical or High alerts in this window.</b> Charts are omitted. Alerts are only written while the "
            "anomaly and conjunction monitors run; check the newest alert date in the app before reading this as "
            "\"nothing happened\".", BODY)]], colWidths=[content_w])
        empty.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), C["panel"]), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        story.append(empty)

    # ── Tables per rule (capped) ──
    def alert_table(rows: list[dict], with_age: bool) -> Table:
        head = ["ID", "Object", "Related", "Value", "Severity", "Reason", "Data age", "Status", "Created (UTC)"]
        body = [head]
        for a in rows:
            body.append([
                str(a["id"]),
                Paragraph(object_text(a.get("entity_name"), a.get("norad_id")), CELL),
                Paragraph(object_text(a.get("related_name"), a.get("related_norad_id")) if a.get("related_norad_id") else "—", CELL),
                Paragraph(value_text(a), CELL),
                ("■ " + (a.get("severity") or "").upper()),
                Paragraph((a.get("severity_reason") or "")[:120], CELL),
                age_text(a) if with_age else "—",
                Paragraph(status_text(a), CELL),
                a["created_at"].astimezone(timezone.utc).strftime("%m-%d %H:%M"),
            ])
        widths = [14, 44, 38, 46, 20, 56, 15, 30, 20]
        scale = min(1.0, (content_w - 12) / (sum(widths) * mm))    # frame padding 6 pt each side
        t = Table(body, colWidths=[w * mm * scale for w in widths], repeatRows=1, hAlign="LEFT")
        ts = TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("TEXTCOLOR", (0, 0), (-1, 0), C["ink2"]), ("TEXTCOLOR", (0, 1), (-1, -1), C["ink"]),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, C["ink2"]), ("LINEBELOW", (0, 1), (-1, -1), 0.3, C["rule"]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])
        for i, a in enumerate(rows, start=1):   # coloured square glyph + text word: never colour alone
            ts.add("TEXTCOLOR", (4, i), (4, i), C["critical"] if a.get("severity") == "critical" else C["high"])
            ts.add("FONTNAME", (4, i), (4, i), "Helvetica-Bold")
        t.setStyle(ts)
        return t

    # No forced page break: tables flow on directly under the charts (headings keep with their table).
    story.append(Spacer(1, 2 * mm))
    for rule in RULE_ORDER:
        rows = [a for a in alerts if a["rule"] == rule]
        if not rows:
            continue
        rows.sort(key=lambda a: (a["severity"] != "critical", -a["created_at"].timestamp()))
        shown = rows[:TABLE_CAP]
        block = [Paragraph(f"{RULE_LABELS[rule]} — {len(rows):,} alert(s)"
                           + (f", showing {len(shown)}" if len(rows) > len(shown) else ""), H2)]
        if rule in ("conjunction_risk", "co_orbital_proximity"):
            block.append(Paragraph(SCREENING_LABEL + ". Data age = older of the two objects' element sets at alert time.", SMALL))
        elif rule == "orbit_decay_anomaly":
            block.append(Paragraph(SCREENING_LABEL + ". Perigee change between two element sets at least 12 h apart; "
                                   "constellations, decayed objects and perigees above 1,000 km are not checked.", SMALL))
        block.append(alert_table(shown, rule in ("conjunction_risk", "co_orbital_proximity")))
        if len(rows) > len(shown):
            block.append(Paragraph(f"+{len(rows) - len(shown):,} more {RULE_LABELS[rule].lower()} alerts not listed "
                                   f"(GET /alerts?rule={rule}).", SMALL))
        # Break only when < 35 mm remain (heading + a few rows); otherwise the table starts here and
        # splits across pages with its header row repeated.
        story.append(CondPageBreak(35 * mm))
        story.extend(block)
        story.append(Spacer(1, 3 * mm))

    # ── Appendix: experimental maneuver alerts ──
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(f"Appendix — Experimental maneuver alerts ({len(experimental):,} in window)", H2))
    story.append(Paragraph(
        MANEUVER_LABEL + ". Two-element-set inclination-rate heuristic (≥ 0.1 deg/day); no validated "
        "precision or recall; an alert is not a confirmed maneuver. Constellations and decayed objects are not checked. Severity is capped at Medium, so these are not "
        "in the main view.", SMALL))
    if experimental:
        shown = experimental[:APPENDIX_CAP]
        body = [["ID", "Object", "Inclination rate", "Status", "Created (UTC)"]]
        for a in shown:
            body.append([str(a["id"]), object_text(a.get("entity_name"), a.get("norad_id")), value_text(a),
                         a.get("status") or "", a["created_at"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")])
        t = Table(body, colWidths=[16 * mm, 70 * mm, 32 * mm, 30 * mm, 34 * mm], repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("TEXTCOLOR", (0, 0), (-1, 0), C["ink2"]), ("LINEBELOW", (0, 0), (-1, 0), 0.6, C["ink2"]),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, C["rule"]),
        ]))
        story.append(Spacer(1, 2 * mm))
        story.append(t)
        if len(experimental) > len(shown):
            story.append(Paragraph(f"+{len(experimental) - len(shown):,} more not listed "
                                   "(GET /alerts?rule=maneuver_detected&amp;min_severity=medium).", SMALL))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ─── Public entry point (signature unchanged) ─────────────────────────────────

async def build_alert_report(conn: Any, hours: int = 24, status_filter: str | None = None) -> bytes:
    data = await gather(conn, hours, status_filter)
    return render(data, hours)
