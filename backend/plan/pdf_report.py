"""
Ephemeris Plan Pillar - PDF Report Engine

Two report types, matching the Launch // Plan UI's two export buttons:

  generate_machine_pdf()  - the "Machine" PDF: vehicle/mission configuration
                             plus a summary of the whole batch run (every
                             candidate evaluated), with an optional best-hour
                             section when that scan was bundled into the run.

  generate_plan_pdf()     - the "Plan" PDF: a single-plan profile when one
                             plan_id is given, or a side-by-side comparison
                             report when multiple are given.
"""
import io
from datetime import datetime, timezone

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

from backend.pdf_text import SafeParagraph as Paragraph
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from backend.plan.models import MissionRequest, MasterBatchPlanResponse, EvaluatedPlanSummary, BestHourResult

_STYLES = getSampleStyleSheet()

TITLE_STYLE = ParagraphStyle(name="EphTitle", parent=_STYLES["Heading1"], fontSize=18, textColor=colors.HexColor("#0f172a"))
SUB_STYLE = ParagraphStyle(name="EphSub", parent=_STYLES["Normal"], fontSize=9, textColor=colors.HexColor("#475569"))
H3_STYLE = ParagraphStyle(name="EphH3", parent=_STYLES["Heading3"], fontSize=12, textColor=colors.HexColor("#0f172a"))
CELL_STYLE = ParagraphStyle(name="EphCell", parent=_STYLES["Normal"], fontSize=8, textColor=colors.HexColor("#1e293b"))
BOLD_CELL = ParagraphStyle(name="EphBoldCell", parent=_STYLES["Normal"], fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#0f172a"))

HEADER_BG = colors.HexColor("#0f172a")
SUBHEADER_BG = colors.HexColor("#334155")
GRID_COLOR = colors.HexColor("#cbd5e1")
ROW_ALT = colors.HexColor("#f8fafc")


def _doc(buffer: io.BytesIO) -> SimpleDocTemplate:
    return SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)


def _miss_text(value: float | None, precision: int = 1) -> str:
    return "Not available" if value is None else f"{value:.{precision}f} km"


def _dv_text(value: float | None) -> str:
    return "Not assessed" if value is None else f"{value:.1f}%"


def _plan_row(p: EvaluatedPlanSummary) -> list:
    return [
        f"#{p.rank}" if p.rank else "-",
        p.plan_id,
        p.candidate_launch_time.replace("T", " ")[:19],
        p.screening_outcome,
        _miss_text(p.worst_miss_distance_km),
        str(p.total_conjunctions),
        _dv_text(p.delta_v_margin_pct),
        f"{p.score_breakdown.total_score:.1f}",
    ]


def generate_machine_pdf(
    config: MissionRequest,
    machine_id: str,
    batch_result: MasterBatchPlanResponse,
    best_hour_result: BestHourResult | None = None,
) -> io.BytesIO:
    buffer = io.BytesIO()
    doc = _doc(buffer)
    story = []

    story.append(Paragraph("EPHEMERIS // MACHINE PROFILE &amp; BATCH AUDIT", TITLE_STYLE))
    story.append(
        Paragraph(
            f"Machine: <b>{machine_id}</b> | Mission: <b>{config.mission_name}</b> | "
            f"Batch: <code>{batch_result.batch_id}</code> | "
            f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            SUB_STYLE,
        )
    )
    story.append(Spacer(1, 14))

    story.append(Paragraph("1. MACHINE CONFIGURATION", H3_STYLE))
    config_rows = [
        ["Vehicle", config.vehicle_class, "Payload", f"{config.payload_name} ({config.payload_mass_kg:.0f} kg)"],
        ["Launch Site", config.launch_site_name, "Coordinates", f"{config.launch_site_lat:.3f}, {config.launch_site_lon:.3f}"],
        ["Target Altitude", f"{config.target_altitude_km:.0f} km", "Target Inclination", f"{config.target_inclination_deg:.1f}\u00b0"],
        [
            "Base Liftoff (UTC)",
            config.candidate_launch_time.isoformat(),
            "Window",
            f"{config.window_duration_hours:.1f} h / " + ("hourly + minute rescan" if config.provided_trajectory else f"{config.num_candidates} candidates"),
        ],
    ]
    t_config = Table(config_rows, colWidths=[85, 155, 95, 155])
    t_config.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (0, -1), ROW_ALT),
                ("BACKGROUND", (2, 0), (2, -1), ROW_ALT),
            ]
        )
    )
    story.append(t_config)
    story.append(Spacer(1, 16))

    story.append(Paragraph(f"2. FULL BATCH SUMMARY ({batch_result.total_simulated} candidates evaluated)", H3_STYLE))
    header = ["Rank", "Plan ID", "Liftoff (UTC)", "Screening", "Worst Miss", "Conjunctions", "\u0394V Margin", "Score"]
    all_plans = sorted(
        batch_result.top_plans + batch_result.rejection_ledger,
        key=lambda p: (p.status != "ACCEPTABLE", p.rank if p.rank else 999, p.candidate_launch_time),
    )
    rows = [header] + [_plan_row(p) for p in all_plans]
    t_all = Table(rows, colWidths=[35, 55, 120, 65, 65, 65, 65, 50], repeatRows=1)
    t_all.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [ROW_ALT, colors.white]),
            ]
        )
    )
    story.append(t_all)
    story.append(Spacer(1, 16))

    if best_hour_result is not None:
        story.append(Paragraph("3. BEST LAUNCH HOUR SCAN (24h)", H3_STYLE))
        if best_hour_result.best_entry:
            story.append(Paragraph(f"<b>{best_hour_result.summary}</b>", CELL_STYLE))
        story.append(Spacer(1, 6))
        bh_header = ["Hour", "Liftoff (UTC)", "Screening", "Risk Score", "Worst Miss", "Reasoning"]
        bh_rows = [bh_header]
        for e in best_hour_result.entries:
            bh_rows.append(
                [
                    f"T+{e.hour_offset}h",
                    e.candidate_launch_time.replace("T", " ")[:16],
                    e.screening_outcome,
                    f"{e.risk_score:.1f}",
                    _miss_text(e.worst_miss_distance_km),
                    Paragraph(e.reasoning, CELL_STYLE),
                ]
            )
        t_bh = Table(bh_rows, colWidths=[40, 95, 55, 55, 55, 240], repeatRows=1)
        t_bh.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), SUBHEADER_BG),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(t_bh)

    doc.build(story)
    buffer.seek(0)
    return buffer


def _plan_detail_block(p: EvaluatedPlanSummary) -> list:
    block = []
    block.append(Paragraph(f"{p.plan_id} \u2014 {p.screening_outcome}" + (f" (Rank #{p.rank})" if p.rank else ""), H3_STYLE))
    rows = [
        ["Liftoff (UTC)", p.candidate_launch_time.replace("T", " ")[:19]],
        ["Achieved Orbit", f"{p.achieved_perigee_km:.1f} x {p.achieved_apogee_km:.1f} km, incl {p.achieved_inclination_deg:.2f}\u00b0"],
        ["Conjunctions", f"{p.total_conjunctions} total ({p.high_risk_count} high / {p.medium_risk_count} med / {p.low_risk_count} low)"],
        ["Closest Sampled Miss Distance", _miss_text(p.worst_miss_distance_km, precision=2)],
        ["\u0394V Margin (est.)", _dv_text(p.delta_v_margin_pct)],
        ["Score (lower is better)", f"{p.score_breakdown.total_score:.2f}"],
    ]
    if p.status == "REJECTED":
        rows.append(["Rejection Reason", p.rejection_reason])
        rows.append(["Detail", p.rejection_detail])
    if p.closest_object:
        co = p.closest_object
        rows.append(
            [
                "Closest Nearby Object",
                f"{co.entity_name or 'NORAD-' + str(co.norad_id)} (NORAD {co.norad_id}) at "
                f"{co.miss_distance_km:.2f} km, {co.relative_velocity_km_s:.2f} km/s rel. velocity, risk={co.risk_level}",
            ]
        )
    if p.data_quality_warnings:
        rows.append(["Data Quality", " ".join(p.data_quality_warnings)])

    t = Table(
        [[Paragraph(f"<b>{r[0]}</b>", CELL_STYLE), Paragraph(str(r[1]), CELL_STYLE)] for r in rows],
        colWidths=[140, 380],
    )
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (0, -1), ROW_ALT),
            ]
        )
    )
    block.append(t)
    block.append(Spacer(1, 14))
    return block


def generate_plan_pdf(
    config: MissionRequest,
    machine_id: str,
    batch_result: MasterBatchPlanResponse,
    plan_ids: list[str],
) -> io.BytesIO:
    all_plans = {p.plan_id: p for p in batch_result.top_plans + batch_result.rejection_ledger}
    selected = [all_plans[pid] for pid in plan_ids if pid in all_plans]
    if not selected:
        raise ValueError(f"None of the requested plan_ids {plan_ids} were found in batch {batch_result.batch_id}")

    buffer = io.BytesIO()
    doc = _doc(buffer)
    story = []

    is_comparison = len(selected) > 1
    title = "EPHEMERIS // PLAN COMPARISON REPORT" if is_comparison else "EPHEMERIS // PLAN PROFILE"
    story.append(Paragraph(title, TITLE_STYLE))
    story.append(
        Paragraph(
            f"Machine: <b>{machine_id}</b> | Mission: <b>{config.mission_name}</b> | "
            f"Batch: <code>{batch_result.batch_id}</code> | "
            f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            SUB_STYLE,
        )
    )
    story.append(Spacer(1, 14))

    if is_comparison:
        header = ["Metric"] + [p.plan_id for p in selected]
        metric_rows = [
            ("Screening", lambda p: p.screening_outcome),
            ("Liftoff (UTC)", lambda p: p.candidate_launch_time.replace("T", " ")[:19]),
            ("Perigee (km)", lambda p: f"{p.achieved_perigee_km:.1f}"),
            ("Apogee (km)", lambda p: f"{p.achieved_apogee_km:.1f}"),
            ("Inclination (deg)", lambda p: f"{p.achieved_inclination_deg:.2f}"),
            ("Closest Sampled Miss", lambda p: _miss_text(p.worst_miss_distance_km, precision=2)),
            ("Conjunctions (H/M/L)", lambda p: f"{p.high_risk_count}/{p.medium_risk_count}/{p.low_risk_count}"),
            ("\u0394V Margin", lambda p: _dv_text(p.delta_v_margin_pct)),
            ("Score", lambda p: f"{p.score_breakdown.total_score:.2f}"),
        ]
        rows = [header] + [[label] + [fn(p) for p in selected] for label, fn in metric_rows]
        t = Table(rows, colWidths=[110] + [max(60, 340 // len(selected))] * len(selected), repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [ROW_ALT, colors.white]),
                ]
            )
        )
        story.append(Paragraph("SIDE-BY-SIDE COMPARISON", H3_STYLE))
        story.append(t)
        story.append(Spacer(1, 16))
        story.append(Paragraph("PER-PLAN DETAIL", H3_STYLE))

    for p in selected:
        story.extend(_plan_detail_block(p))

    doc.build(story)
    buffer.seek(0)
    return buffer
