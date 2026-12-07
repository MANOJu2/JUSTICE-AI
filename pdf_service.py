"""
pdf_service.py
---------------
Builds a concise, shareable PDF report from the analysis results already
sitting in the user's session -- no re-running AI calls at export time, so
the PDF always matches exactly what's on screen.

Uses reportlab's Platypus layer (Paragraph/Table flowables) rather than
raw canvas drawing, since the report has variable-length sections (a case
with 3 profiles vs. 12 shouldn't require different layout code).
"""
import os
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, HRFlowable
)


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle(name="FIRTitle", fontSize=20, leading=24, spaceAfter=6,
                           textColor=colors.HexColor("#1a2332"), fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle(name="FIRSubtitle", fontSize=10, leading=14,
                           textColor=colors.HexColor("#6b7280")))
    ss.add(ParagraphStyle(name="SectionHeading", fontSize=13, leading=16, spaceBefore=14,
                           spaceAfter=6, textColor=colors.HexColor("#1e3a8a"), fontName="Helvetica-Bold"))
    ss.add(ParagraphStyle(name="Body", fontSize=9.5, leading=13.5, spaceAfter=4))
    ss.add(ParagraphStyle(name="Small", fontSize=8, leading=11, textColor=colors.HexColor("#6b7280")))
    return ss


def _priority_color(priority):
    return {
        "high": colors.HexColor("#dc2626"),
        "medium": colors.HexColor("#d97706"),
        "low": colors.HexColor("#65a30d"),
    }.get((priority or "").lower(), colors.HexColor("#6b7280"))


def build_report(output_path: str, case_ref: str, fir_text: str, analysis: dict) -> str:
    """
    analysis expects keys: questions, profiles, roadmap, locations
    (same shape produced by fir_analyzer.full_analysis).
    Returns output_path for convenience.
    """
    styles = _styles()
    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
        title=f"JUSTICE AI Report - {case_ref}",
    )
    story = []

    # --- Header ---
    story.append(Paragraph("JUSTICE AI &mdash; Investigation Support Report", styles["FIRTitle"]))
    story.append(Paragraph(
        f"Case reference: {case_ref or 'N/A'} &nbsp;|&nbsp; Generated: "
        f"{datetime.now().strftime('%d %b %Y, %H:%M')}",
        styles["FIRSubtitle"],
    ))
    story.append(HRFlowable(width="100%", color=colors.HexColor("#e5e7eb"), spaceBefore=8, spaceAfter=12))

    # --- FIR text (cleaned) ---
    story.append(Paragraph("FIR Text (Cleaned)", styles["SectionHeading"]))
    for para in (fir_text or "").split("\n"):
        if para.strip():
            story.append(Paragraph(para.strip(), styles["Body"]))
    story.append(Spacer(1, 6))

    # --- Questions ---
    questions = analysis.get("questions", [])
    if questions:
        story.append(Paragraph("Investigative Questions", styles["SectionHeading"]))
        rows = [["#", "Question", "Category", "Priority"]]
        for i, q in enumerate(questions, 1):
            rows.append([str(i), Paragraph(q.get("question", ""), styles["Body"]),
                         q.get("category", ""), q.get("priority", "")])
        table = Table(rows, colWidths=[10 * mm, 105 * mm, 25 * mm, 20 * mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ]))
        story.append(table)
        story.append(Spacer(1, 10))

    # --- Profiles ---
    profiles = analysis.get("profiles", [])
    if profiles:
        story.append(Paragraph("Character / Entity Profiles", styles["SectionHeading"]))
        for p in profiles:
            story.append(Paragraph(f"<b>{p.get('name', 'Unknown')}</b> &mdash; {p.get('role', '')}", styles["Body"]))
            if p.get("description"):
                story.append(Paragraph(p["description"], styles["Body"]))
            details = p.get("known_details") or []
            if details:
                story.append(Paragraph("Known: " + "; ".join(details), styles["Small"]))
            gaps = p.get("gaps") or []
            if gaps:
                story.append(Paragraph("Gaps to verify: " + "; ".join(gaps), styles["Small"]))
            story.append(Spacer(1, 6))

    # --- Roadmap ---
    roadmap = analysis.get("roadmap", [])
    if roadmap:
        story.append(Paragraph("Investigation Roadmap", styles["SectionHeading"]))
        rows = [["#", "Step", "Timeframe", "Details"]]
        for step in roadmap:
            rows.append([
                str(step.get("step", "")),
                Paragraph(f"<b>{step.get('title', '')}</b>", styles["Body"]),
                step.get("timeframe", ""),
                Paragraph(step.get("description", ""), styles["Body"]),
            ])
        table = Table(rows, colWidths=[10 * mm, 35 * mm, 25 * mm, 90 * mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ]))
        story.append(table)
        story.append(Spacer(1, 10))

    # --- Locations ---
    locations = analysis.get("locations", [])
    if locations:
        story.append(Paragraph("Locations Referenced", styles["SectionHeading"]))
        for loc in locations:
            story.append(Paragraph(f"&bull; <b>{loc.get('name', '')}</b> &mdash; {loc.get('context', '')}", styles["Body"]))

    story.append(Spacer(1, 14))
    story.append(HRFlowable(width="100%", color=colors.HexColor("#e5e7eb")))
    story.append(Paragraph(
        "Generated by JUSTICE AI. AI-generated content is investigative support "
        "only and must be independently verified by the investigating officer.",
        styles["Small"],
    ))

    doc.build(story)
    return output_path
