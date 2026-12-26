"""Generate cleanly paginated sample college PDF documents from the Markdown sources.

Each `<!-- PAGE N -->` marker starts a real PDF page so pypdf extraction and
ChromaDB RAG citations cite genuine PDF document names, page numbers, and sections.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "documents"

SOURCES = [
    ("college_event_guidelines.md", "College_Event_Guidelines_2026_27.pdf"),
    ("venue_rules_and_capacity.md", "Venue_Rules_and_Capacity_2026_27.pdf"),
    ("event_cost_catalogue.md", "Event_Cost_Catalogue_2026_27.pdf"),
]


def _md_inline(text: str) -> str:
    text = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("₹", "INR ")
    )
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def _build_pdf(md_path: Path, pdf_path: Path) -> None:
    raw = md_path.read_text(encoding="utf-8")
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle", parent=styles["Title"], fontSize=16, spaceAfter=8, textColor=colors.HexColor("#1E3A5F")
    )
    h2_style = ParagraphStyle(
        "H2", parent=styles["Heading2"], fontSize=12.5, spaceBefore=6, spaceAfter=4, textColor=colors.HexColor("#1E3A5F")
    )
    h3_style = ParagraphStyle(
        "H3", parent=styles["Heading3"], fontSize=10.5, spaceBefore=8, spaceAfter=3, textColor=colors.HexColor("#2B547E")
    )
    body_style = ParagraphStyle(
        "Body", parent=styles["BodyText"], fontSize=9.2, leading=13, spaceAfter=3
    )
    cell_style = ParagraphStyle(
        "Cell", parent=styles["BodyText"], fontSize=8, leading=10.5
    )
    note_style = ParagraphStyle(
        "Note",
        parent=styles["BodyText"],
        fontSize=8.5,
        leading=11.5,
        backColor=colors.HexColor("#FEF3C7"),
        borderColor=colors.HexColor("#D97706"),
        borderWidth=0.6,
        borderPadding=5,
        spaceAfter=8,
    )

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
    )

    story = []
    pages = re.split(r"<!--\s*PAGE\s+\d+\s*-->", raw)
    # Header block before PAGE 1 belongs at top of page 1
    header_lines = pages[0].strip().splitlines()
    for line in header_lines:
        s = line.strip()
        if not s or s == "---":
            continue
        if s.startswith("# "):
            story.append(Paragraph(_md_inline(s[2:]), title_style))
        elif s.startswith("> "):
            story.append(Paragraph(_md_inline(s[2:]), note_style))

    for idx, page_body in enumerate(pages[1:]):
        if idx > 0:
            story.append(PageBreak())
        lines = page_body.strip().splitlines()
        table_buf: list[list[str]] = []

        def flush_table():
            if not table_buf:
                return
            cleaned = []
            for row_i, row in enumerate(table_buf):
                if all(set(c.strip()) <= set(":- ") for c in row):
                    continue
                cleaned.append([Paragraph(_md_inline(c.strip()), cell_style) for c in row])
            if cleaned:
                ncols = max(len(r) for r in cleaned)
                for r in cleaned:
                    while len(r) < ncols:
                        r.append(Paragraph("", cell_style))
                t = Table(cleaned, repeatRows=1)
                t.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94A3B8")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(Spacer(1, 4))
                story.append(t)
                story.append(Spacer(1, 6))
            table_buf.clear()

        for line in lines:
            s = line.strip()
            if s.startswith("|") and s.endswith("|"):
                table_buf.append([c for c in s.strip("|").split("|")])
                continue
            flush_table()
            if not s or s == "---":
                continue
            if s.startswith("## "):
                story.append(Paragraph(_md_inline(s[3:]), h2_style))
            elif s.startswith("### "):
                story.append(Paragraph(_md_inline(s[4:]), h3_style))
            elif s.startswith("- "):
                story.append(Paragraph("• " + _md_inline(s[2:]), body_style))
            elif re.match(r"^\d+\.\s+", s):
                story.append(Paragraph(_md_inline(s), body_style))
            else:
                story.append(Paragraph(_md_inline(s), body_style))
        flush_table()

    def _footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(1.6 * cm, 1.0 * cm, f"SAMPLE COLLEGE DOCUMENT — {pdf_path.name}")
        canvas.drawRightString(A4[0] - 1.6 * cm, 1.0 * cm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)


def main() -> None:
    for md_name, pdf_name in SOURCES:
        md_path = DOCS_DIR / md_name
        pdf_path = DOCS_DIR / pdf_name
        _build_pdf(md_path, pdf_path)
        print(f"Generated {pdf_path}")


if __name__ == "__main__":
    main()
