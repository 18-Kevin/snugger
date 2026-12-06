from __future__ import annotations

import io
import unittest

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from snugger.artifact_export import office_bytes


class OfficeArtifactTests(unittest.TestCase):
    def test_word_document_keeps_editable_paragraphs(self) -> None:
        source = "# Fractions\n\n- Add like denominators.\n\n```text\n1/4 + 1/4\n\n```"
        document = Document(io.BytesIO(office_bytes(source, "docx")))
        self.assertEqual(document.paragraphs[0].style.name, "Heading 1")
        self.assertEqual([p.text for p in document.paragraphs][:3], [
            "Fractions", "Add like denominators.", "1/4 + 1/4",
        ])

    def test_powerpoint_contains_separate_editable_slides(self) -> None:
        source = "# First lesson\n- Example one\n\n---\n\n# Second lesson\n- Example two"
        deck = Presentation(io.BytesIO(office_bytes(source, "pptx")))
        self.assertEqual(len(deck.slides), 2)
        self.assertEqual(deck.slides[0].shapes[0].text, "First lesson")
        self.assertIn("Example two", deck.slides[1].shapes[1].text)

    def test_spreadsheet_treats_formula_shaped_input_as_literal(self) -> None:
        source = "Name,Value\nTotal,=1+2\n"
        workbook = load_workbook(io.BytesIO(office_bytes(source, "xlsx")))
        cell = workbook.active["B2"]
        self.assertEqual(cell.value, "=1+2")
        self.assertEqual(cell.data_type, "s")
