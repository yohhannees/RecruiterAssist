from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any

from recruiterassist.domain.schemas import (
    CoverageLabel,
    EvidenceCard,
    JobDescription,
    Requirement,
    TranscriptLocator,
)

_COVERAGE_LABEL = {
    CoverageLabel.STRONG: "Strong",
    CoverageLabel.WEAK: "Weak",
    CoverageLabel.NONE: "No Evidence",
    CoverageLabel.CONTRADICTING: "Contradicting",
}
_COVERAGE_ICON = {
    CoverageLabel.STRONG: "✓",
    CoverageLabel.WEAK: "~",
    CoverageLabel.NONE: "—",
    CoverageLabel.CONTRADICTING: "✗",
}

# RGB colour tuples for ReportLab
_COVERAGE_RGB = {
    CoverageLabel.STRONG: (0.086, 0.639, 0.290),       # #16a34a
    CoverageLabel.WEAK: (0.851, 0.604, 0.027),          # #d97706
    CoverageLabel.NONE: (0.420, 0.447, 0.502),          # #6b7280
    CoverageLabel.CONTRADICTING: (0.863, 0.157, 0.157), # #dc2626
}


def generate_pdf(
    jd: JobDescription,
    cards: list[EvidenceCard],
    req_map: dict[str, Requirement],
    candidate_id: str,
    questions: list[dict[str, str]] | None = None,
) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            HRFlowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:
        raise RuntimeError("reportlab is required for PDF export. Run: pip install reportlab") from exc

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )

    base = getSampleStyleSheet()

    h1 = ParagraphStyle("H1", parent=base["Title"], fontSize=22, spaceAfter=4, textColor=colors.HexColor("#0f172a"))
    h2 = ParagraphStyle("H2", parent=base["Heading2"], fontSize=14, spaceBefore=14, spaceAfter=6, textColor=colors.HexColor("#1e293b"))
    h3 = ParagraphStyle("H3", parent=base["Heading3"], fontSize=11, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#334155"))
    body = ParagraphStyle("Body", parent=base["Normal"], fontSize=10, spaceAfter=4, textColor=colors.HexColor("#374151"))
    meta = ParagraphStyle("Meta", parent=base["Normal"], fontSize=9, textColor=colors.HexColor("#6b7280"), spaceAfter=2)
    quote_style = ParagraphStyle(
        "Quote", parent=base["Normal"], fontSize=9,
        leftIndent=12, textColor=colors.HexColor("#374151"),
        borderPad=4, backColor=colors.HexColor("#f8fafc"),
        spaceAfter=4,
    )

    story: list[Any] = []

    # ── Header ──────────────────────────────────────────────────────────
    story.append(Paragraph("RecruiterAssist", meta))
    story.append(Paragraph(jd.title, h1))
    company_str = jd.company or "—"
    story.append(Paragraph(f"Company: {company_str}  ·  Candidate: {candidate_id}  ·  Date: {date.today()}", meta))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e2e8f0"), spaceAfter=12))

    # ── Coverage summary ─────────────────────────────────────────────────
    story.append(Paragraph("Coverage Summary", h2))

    counts = {label: 0 for label in _COVERAGE_LABEL}
    for card in cards:
        if card.coverage_label in counts:
            counts[card.coverage_label] += 1

    summary_data = [["Coverage", "Count"]]
    for label, text in _COVERAGE_LABEL.items():
        summary_data.append([f"{_COVERAGE_ICON[label]}  {text}", str(counts[label])])

    summary_table = Table(summary_data, colWidths=[2.5 * inch, 0.8 * inch])
    summary_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, 0), 10),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f8fafc"), colors.white]),
            ("FONTSIZE", (0, 1), (-1, -1), 10),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
            ("ALIGN", (1, 0), (1, -1), "CENTER"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(summary_table)
    story.append(Spacer(1, 14))

    # ── Requirement index table ──────────────────────────────────────────
    story.append(Paragraph("Requirement Checklist", h2))
    table_data = [["#", "Requirement", "Type", "Coverage"]]
    for i, card in enumerate(cards, 1):
        req = req_map.get(card.requirement_id)
        req_text = req.text if req else card.requirement_id
        req_type = str(req.type).replace("-", " ").title() if req else "—"
        label = f"{_COVERAGE_ICON[card.coverage_label]}  {_COVERAGE_LABEL[card.coverage_label]}"
        table_data.append([str(i), req_text, req_type, label])

    col_w = [0.3 * inch, 3.4 * inch, 1.3 * inch, 1.2 * inch]
    req_table = Table(table_data, colWidths=col_w, repeatRows=1)

    row_styles: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f8fafc"), colors.white]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    for i, card in enumerate(cards, 1):
        rgb = _COVERAGE_RGB.get(card.coverage_label, (0.5, 0.5, 0.5))
        rl_color = colors.Color(*rgb)
        row_styles.append(("TEXTCOLOR", (3, i), (3, i), rl_color))
        row_styles.append(("FONTNAME", (3, i), (3, i), "Helvetica-Bold"))

    req_table.setStyle(TableStyle(row_styles))
    story.append(req_table)
    story.append(Spacer(1, 18))

    # ── Detailed evidence ────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e2e8f0"), spaceAfter=10))
    story.append(Paragraph("Detailed Evidence", h2))

    for i, card in enumerate(cards, 1):
        req = req_map.get(card.requirement_id)
        req_text = req.text if req else card.requirement_id
        req_type = str(req.type).replace("-", " ").title() if req else "—"
        req_imp = str(req.importance).title() if req else "—"

        rgb = _COVERAGE_RGB.get(card.coverage_label, (0.5, 0.5, 0.5))
        label = f"{_COVERAGE_ICON[card.coverage_label]}  {_COVERAGE_LABEL[card.coverage_label]}"

        story.append(Paragraph(f"{i}. {req_text}", h3))
        story.append(Paragraph(f"{req_type}  ·  {req_imp}  ·  <b>{label}</b>", meta))
        story.append(Paragraph(card.rationale, body))

        if card.quotes:
            for q in card.quotes:
                locator = q.locator
                source = ""
                if isinstance(locator, TranscriptLocator):
                    ts = f" · {locator.timestamp_start}" if locator.timestamp_start else ""
                    source = f"  — Turn {locator.turn_index}{ts}, {locator.speaker}"
                story.append(Paragraph(f'"{q.quote}"{source}', quote_style))

        story.append(Spacer(1, 6))

    # ── Follow-up questions ──────────────────────────────────────────────
    if questions:
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e2e8f0"), spaceAfter=10))
        story.append(Paragraph("Suggested Follow-up Questions", h2))
        for j, q in enumerate(questions, 1):
            story.append(Paragraph(f"{j}. {q['question']}", body))
            story.append(Paragraph(f"Targets: {q['requirement']}  ·  {q.get('rationale', '')}", meta))
            story.append(Spacer(1, 4))

    doc.build(story)
    return buffer.getvalue()
