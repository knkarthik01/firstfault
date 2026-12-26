"""Render the generated supplement with readable wide research tables.

Optional dependency: pip install reportlab. Uses a locale-independent PDF
font available in ReportLab; the source Markdown remains the authority.
"""
from __future__ import annotations

import argparse
import html
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

INK = colors.HexColor("#142538")
SLATE = colors.HexColor("#43566b")
TEAL = colors.HexColor("#146a72")
LIGHT = colors.HexColor("#eff5f6")
LINE = colors.HexColor("#d6e1e5")


def markup(s):
    s = html.escape(s.replace("–", "-").replace("—", "-"))
    s = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', s)
    return s


def styles():
    base = dict(fontName="Helvetica", fontSize=10.2, leading=14.2, textColor=INK,
                alignment=TA_LEFT, spaceAfter=7)
    return {
        "p": ParagraphStyle("p", **base),
        "li": ParagraphStyle("li", **{**base, "leftIndent": 12, "firstLineIndent": -8}),
        "h1": ParagraphStyle("h1", **{**base, "fontName": "Helvetica-Bold", "fontSize": 24,
                                     "leading": 28, "spaceAfter": 11, "keepWithNext": True}),
        "h2": ParagraphStyle("h2", **{**base, "fontName": "Helvetica-Bold", "fontSize": 15,
                                     "leading": 19, "spaceBefore": 15, "spaceAfter": 7,
                                     "textColor": TEAL, "keepWithNext": True}),
        "h3": ParagraphStyle("h3", **{**base, "fontName": "Helvetica-Bold", "fontSize": 11.5,
                                     "leading": 15, "spaceBefore": 8, "spaceAfter": 5, "keepWithNext": True}),
        "cell": ParagraphStyle("cell", **{**base, "fontSize": 8.4, "leading": 10.6, "spaceAfter": 0,
                                         "splitLongWords": True}),
        "th": ParagraphStyle("th", **{**base, "fontName": "Helvetica-Bold", "fontSize": 8.5,
                                      "leading": 10.5, "spaceAfter": 0, "textColor": colors.white}),
    }


def parse_table(lines, width, style):
    rows = [[s.strip() for s in l.strip().strip("|").split("|")] for l in lines]
    rows = [r for r in rows if not all(re.fullmatch(r"[:\-\s]+", c) for c in r)]
    cols = len(rows[0])
    if any(len(r) != cols for r in rows):
        raise ValueError("ragged markdown table")
    # Use relative text lengths with bounded weights so small result columns
    # remain compact but verdict and model columns have space to wrap.
    weights = []
    for i in range(cols):
        longest = min(50, max(len(r[i]) for r in rows))
        weights.append(max(8, longest ** 0.83))
    widths = [width * w / sum(weights) for w in weights]
    contents = [[Paragraph(markup(c), style["th" if j == 0 else "cell"])
                 for c in r] for j, r in enumerate(rows)]
    table = Table(contents, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TEAL),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, TEAL),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, LINE),
    ]))
    return table


def render(source, out):
    page = landscape(letter)
    doc = SimpleDocTemplate(str(out), pagesize=page, leftMargin=37, rightMargin=37,
                            topMargin=43, bottomMargin=36, title="FirstFault research validation supplement")
    style = styles()
    lines = source.read_text(encoding="utf-8").splitlines()
    story, i = [], 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("|"):
            table = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table.append(lines[i]); i += 1
            story.extend([parse_table(table, doc.width, style), Spacer(1, 8)])
            continue
        if line.startswith("### "):
            tag, line = "h3", line[4:]
        elif line.startswith("## "):
            tag, line = "h2", line[3:]
        elif line.startswith("# "):
            tag, line = "h1", line[2:]
        elif line.startswith("- "):
            tag, line = "li", "• " + line[2:]
        else:
            tag = "p"
        story.append(Paragraph(markup(line), style[tag]))
        i += 1

    def page_decor(canvas, d):
        w, h = d.pagesize
        canvas.setFillColor(SLATE)
        canvas.setFont("Helvetica", 8.5)
        canvas.drawString(37, h - 23, "FIRSTFAULT   /   RESEARCH V2")
        canvas.drawRightString(w - 37, h - 23, "EXPLORATORY EVIDENCE")
        canvas.setStrokeColor(LINE)
        canvas.line(37, h - 30, w - 37, h - 30)
        canvas.line(37, 29, w - 37, 29)
        canvas.drawString(37, 17, "25 December 2026  |  Frozen v1 unchanged")
        canvas.drawRightString(w - 37, 17, str(d.page))

    doc.build(story, onFirstPage=page_decor, onLaterPages=page_decor)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    render(a.source, a.out)
