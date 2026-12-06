"""Editable Office exports from local, plain-text artifact content."""

from __future__ import annotations

import csv
import io
import re


def office_bytes(source: str, extension: str) -> bytes:
    """Convert Markdown text or CSV to an editable Office document."""
    outputs = {"docx": _document, "pptx": _presentation, "xlsx": _spreadsheet}
    stream = io.BytesIO()
    outputs[extension](source).save(stream)
    return stream.getvalue()


def _document(source: str):
    from docx import Document

    document = Document()
    in_code = False
    for line in source.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            document.add_paragraph(style="No Spacing").add_run(line).font.name = "Consolas"
        elif heading := re.fullmatch(r"(#{1,6})\s+(.+)", line):
            document.add_heading(heading[2], level=len(heading[1]))
        elif bullet := re.fullmatch(r"\s*[-*+]\s+(.+)", line):
            document.add_paragraph(bullet[1], style="List Bullet")
        elif number := re.fullmatch(r"\s*\d+[.)]\s+(.+)", line):
            document.add_paragraph(number[1], style="List Number")
        elif line.strip():
            document.add_paragraph(line)
    return document


def _presentation(source: str):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width = Inches(13.333)
    deck.slide_height = Inches(7.5)
    sections = re.split(r"(?m)^\s*---\s*$", source.strip())
    if len(sections) > 100:
        raise ValueError("Use at most 100 slides per presentation.")
    for index, section in enumerate(sections, 1):
        lines = [line.strip() for line in section.splitlines() if line.strip()]
        title = re.sub(r"^#+\s*", "", lines[0]) if lines else f"Slide {index}"
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string("F6F1E8")

        heading = slide.shapes.add_textbox(Inches(0.8), Inches(0.55), Inches(11.7), Inches(1.4))
        heading.text_frame.word_wrap = True
        heading.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
        paragraph = heading.text_frame.paragraphs[0]
        paragraph.text = title
        paragraph.font.name = "Georgia"
        paragraph.font.size = Pt(32)
        paragraph.font.color.rgb = RGBColor.from_string("A44932")

        body = slide.shapes.add_textbox(Inches(0.8), Inches(2.1), Inches(11.7), Inches(4.8))
        body.text_frame.word_wrap = True
        body.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
        for position, line in enumerate(lines[1:]):
            paragraph = body.text_frame.add_paragraph() if position else body.text_frame.paragraphs[0]
            paragraph.text = re.sub(r"^[-*+]\s+", "• ", line)
            paragraph.font.name = "Aptos"
            paragraph.font.size = Pt(22)
            paragraph.font.color.rgb = RGBColor.from_string("302922")
            paragraph.space_after = Pt(14)
    return deck


def _spreadsheet(source: str):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Data"
    for index, row in enumerate(csv.reader(io.StringIO(source), strict=True), 1):
        if index > 10000 or len(row) > 128:
            raise ValueError("Use at most 10,000 rows and 128 columns in a spreadsheet export.")
        for col, value in enumerate(row, 1):
            cell = sheet.cell(index, col, value)
            # CSV may contain formulas supplied by an untrusted model or file.
            # Preserve source values literally when the workbook opens.
            cell.data_type = "s"
    return book
