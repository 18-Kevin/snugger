from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SNUGGER_NO_HOTKEY", "1")

from snugger.config import Config
from snugger.documents import DocumentError, extract, extract_text, index_document, parse_pages
from snugger.localsearch import SearchEngine
from snugger.mailtasks import deadline_phrase, extract_task_candidates
from snugger.store import Store, next_recurrence, today_key
from snugger.tools import build_registry
from snugger.ui.pages.files import DocumentDialog
from snugger.ui.pages.mail import DraftsDialog
from snugger.window import MainWindow
from tests.qtapp import APP

from PySide6.QtWidgets import QLabel


def write_test_pdf(path: Path, text: str) -> None:
    """Create a tiny PDF with one page of selectable text, without extra deps."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    stream = ("BT /F1 18 Tf 20 100 Td (%s) Tj ET" % text).encode("latin-1")
    content = add(
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    )
    page = add(
        b"<< /Type /Page /Parent 4 0 R /MediaBox [0 0 300 200] "
        b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>"
        % (content, font)
    )
    pages = add(b"<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % index + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        catalog,
        xref,
    )
    path.write_bytes(bytes(out))



class RecurrenceTests(unittest.TestCase):
    def test_daily_recurrence_skips_past_dates(self) -> None:
        old = (datetime.now() - timedelta(days=3)).replace(microsecond=0)
        following = next_recurrence(old, "daily")
        self.assertIsNotNone(following)
        self.assertGreater(following, datetime.now())

    def test_monthly_recurrence_clamps_short_months(self) -> None:
        following = next_recurrence(
            datetime(2026, 1, 31, 9, 0),
            "monthly",
            now=datetime(2026, 2, 1, 9, 0),
        )
        self.assertEqual((following.month, following.day), (2, 28))

    def test_weekdays_skip_the_weekend(self) -> None:
        friday = datetime(2026, 6, 5, 9, 0)
        following = next_recurrence(friday, "weekdays", now=friday)
        self.assertEqual(following.weekday(), 0)
        self.assertEqual(following.day, 8)


class TaskFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "tasks.db")
        self.base = datetime(2026, 6, 1, 9, 0)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_subtasks_tags_and_snooze_are_kept_together(self) -> None:
        parent = self.store.add_task(
            "Move house",
            due_at=self.base.isoformat(),
            tags=["Home", "errand"],
        )
        child = self.store.add_task(
            "Pack the books",
            parent_id=parent,
            tags="home",
        )
        self.assertEqual(
            [row["id"] for row in self.store.subtasks(parent)], [child]
        )
        self.assertEqual(
            [row["id"] for row in self.store.list_tasks("all")], [parent]
        )
        self.assertIn(
            child,
            [
                row["id"]
                for row in self.store.list_tasks("all", include_subtasks=True)
            ],
        )
        self.assertEqual(
            [row["id"] for row in self.store.list_tasks("all", tag="home")],
            [parent],
        )
        tags = self.store.task_tags()
        self.assertIn("home", [tag.lower() for tag in tags])
        self.assertIn("errand", [tag.lower() for tag in tags])

        snoozed_until = (self.base + timedelta(hours=1)).isoformat()
        self.assertTrue(self.store.snooze_task(parent, snoozed_until))
        self.assertEqual(
            self.store.get_task(parent)["snoozed_until"], snoozed_until
        )
        self.assertEqual(
            self.store.due_reminders(now=self.base.isoformat()), []
        )
        self.assertEqual(
            [
                row["id"]
                for row in self.store.due_reminders(
                    now=(self.base + timedelta(hours=2)).isoformat()
                )
            ],
            [parent],
        )

    def test_completing_a_recurring_task_creates_the_next_one(self) -> None:
        due = (datetime.now() - timedelta(days=2)).replace(microsecond=0)
        task_id = self.store.add_task(
            "Water the plants",
            due_at=due.isoformat(),
            recurrence="daily",
            tags=["home"],
        )
        completed, next_task = self.store.complete_task_and_schedule(task_id)
        self.assertTrue(completed)
        self.assertIsNotNone(next_task)
        self.assertTrue(self.store.get_task(task_id)["done"])
        self.assertFalse(next_task["done"])
        self.assertEqual(next_task["recurrence"], "daily")
        self.assertEqual(next_task["tags"], "home")
        self.assertGreater(next_task["due_at"], datetime.now().isoformat())

    def test_a_plain_task_has_no_next_occurrence(self) -> None:
        task_id = self.store.add_task("Post the letter")
        completed, next_task = self.store.complete_task_and_schedule(task_id)
        self.assertTrue(completed)
        self.assertIsNone(next_task)

    def test_completing_twice_does_not_spawn_a_duplicate(self) -> None:
        due = (datetime.now() - timedelta(days=1)).replace(microsecond=0)
        task_id = self.store.add_task(
            "Take vitamins", due_at=due.isoformat(), recurrence="daily"
        )
        first_done, first_next = self.store.complete_task_and_schedule(task_id)
        second_done, second_next = self.store.complete_task_and_schedule(task_id)
        self.assertTrue(first_done)
        self.assertTrue(second_done)
        self.assertIsNotNone(first_next)
        self.assertIsNone(second_next)
        self.assertEqual(len(self.store.list_tasks("all")), 1)

    def test_done_view_leaves_subtasks_with_their_parent(self) -> None:
        parent = self.store.add_task("Sort the loft")
        child = self.store.add_task("Label the boxes", parent_id=parent)
        self.store.complete_task(parent)
        self.store.complete_task(child)
        self.assertEqual(
            [row["id"] for row in self.store.list_tasks("done")], [parent]
        )


class MailFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "mail.db")
        self.store.upsert_mail(
            "INBOX",
            "1",
            "Ada <ada@example.com>",
            "Invoice",
            "2026-06-01T09:00:00",
            "Here is the invoice",
            body="The invoice is attached.",
            attachments=[
                {
                    "filename": "invoice.pdf",
                    "content_type": "application/pdf",
                    "size": 2048,
                }
            ],
        )
        self.store.upsert_mail(
            "INBOX",
            "2",
            "Ada <ada@example.com>",
            "Re: Invoice",
            "2026-06-01T10:00:00",
            "The total is 42 pounds",
            body="The invoice total is 42 pounds.",
        )
        self.store.upsert_mail(
            "INBOX",
            "3",
            "Bob",
            "Lunch",
            "2026-06-02T10:00:00",
            "Are you free?",
            body="Are you free for lunch?",
        )

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_threads_group_replies_and_keep_the_latest(self) -> None:
        self.assertEqual(
            self.store.mail_thread_key("Re: Invoice"), "invoice"
        )
        threads = self.store.mail_threads(10)
        invoice = next(
            row for row in threads if row.get("thread_key") == "invoice"
        )
        self.assertEqual(invoice["thread_count"], 2)
        self.assertEqual(invoice["sender"], "Ada <ada@example.com>")
        self.assertEqual(invoice["received_at"], "2026-06-01T10:00:00")
        messages = self.store.thread_messages("invoice")
        self.assertEqual(
            [row["uid"] for row in messages], ["1", "2"]
        )

    def test_cached_search_and_attachments(self) -> None:
        self.assertEqual(len(self.store.search_mail("invoice")), 2)
        self.assertEqual(len(self.store.search_mail("42 pounds")), 1)
        hits = SearchEngine(self.store).search("42 pounds", 20)
        self.assertTrue(any(hit.category == "Inbox" for hit in hits))
        first = self.store.get_mail(1)
        self.assertEqual(
            self.store.mail_attachments(int(first["id"]))[0]["filename"],
            "invoice.pdf",
        )
        self.store.mark_mail_seen(int(first["id"]))
        self.assertEqual(self.store.get_mail(1)["seen"], 1)
        self.assertEqual(self.store.unread_mail_count(), 2)


class DocumentFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = Store(self.root / "documents.db")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_page_selection_is_bounded_by_the_real_pages(self) -> None:
        self.assertEqual(parse_pages("2-3, 5", [1, 2, 3, 4, 5]), [2, 3, 5])
        self.assertEqual(parse_pages("", [1, 2]), [1, 2])
        self.assertEqual(parse_pages("9", [1, 2]), [])

    def test_a_text_document_is_indexed_and_searchable(self) -> None:
        path = self.root / "notes.txt"
        path.write_text(
            "Project notes\n\nThe launch checklist has a needle in it.\n",
            encoding="utf-8",
        )
        document = extract(path)
        self.assertEqual(document.page_count, 1)
        self.assertIn("needle", extract_text(path))

        result = index_document(self.store, path, allow_ocr=False)
        self.assertGreaterEqual(result["chunks"], 1)
        hits = self.store.search_documents("needle", 10)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["title"], "notes")
        self.assertEqual(hits[0]["page"], 1)
        self.assertIn("needle", hits[0]["snippet"])

        path.write_text("The checklist now contains a replacement.\n", encoding="utf-8")
        index_document(self.store, path, allow_ocr=False)
        self.assertEqual(len(self.store.list_documents()), 1)
        self.assertEqual(self.store.search_documents("needle", 10), [])
        self.assertEqual(len(self.store.search_documents("replacement", 10)), 1)

        self.assertTrue(self.store.delete_document(result["id"]))
        self.assertEqual(self.store.list_documents(), [])

    def test_unsupported_files_get_a_clear_message(self) -> None:
        path = self.root / "archive.xyz"
        path.write_text("?", encoding="utf-8")
        with self.assertRaises(DocumentError):
            extract(path)

    def test_pdf_pages_are_kept_and_searchable_by_name(self) -> None:
        path = self.root / "quarterly report.pdf"
        write_test_pdf(path, "The PDF contains a hidden needle")
        document = extract(path)
        self.assertEqual(document.page_count, 1)
        self.assertIn("needle", document.text)
        index_document(self.store, path, allow_ocr=False)
        self.assertEqual(
            self.store.search_documents("needle", 10)[0]["page"], 1
        )
        self.assertGreaterEqual(len(self.store.search_documents("quarterly", 10)), 1)

    def test_word_paragraphs_and_tables_are_indexed(self) -> None:
        try:
            import docx
        except Exception:
            self.skipTest("python-docx is not installed")
        path = self.root / "brief.docx"
        document = docx.Document()
        document.add_heading("Project Brief", level=1)
        document.add_paragraph("The launch checklist contains a needle.")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Owner"
        table.cell(0, 1).text = "Sam"
        document.save(path)

        extracted = extract(path)
        self.assertIn("Project Brief", extracted.text)
        self.assertIn("needle", extracted.text)
        self.assertIn("Owner | Sam", extracted.text)
        result = index_document(self.store, path, allow_ocr=False)
        self.assertEqual(result["pages"], 1)

    def test_images_need_explicit_ocr(self) -> None:
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow is not installed")
        path = self.root / "scan.png"
        Image.new("RGB", (60, 30), "white").save(path)
        document = extract(path, allow_ocr=False)
        self.assertFalse(document.ocr_used)
        self.assertEqual(document.text, "")
        self.assertTrue(document.warning)


class MailTaskTests(unittest.TestCase):
    def test_action_lines_become_task_suggestions(self) -> None:
        body = (
            "Hi Sam,\n\n"
            "Please send the signed contract by Friday.\n"
            "Could you review the draft before Monday?\n\n"
            "Thanks"
        )
        suggestions = extract_task_candidates(subject="Contract", body=body)
        lowered = " ".join(suggestions).lower()
        self.assertIn("send the signed contract", lowered)
        self.assertIn("review the draft", lowered)
        self.assertEqual(deadline_phrase(body), "by Friday")

    def test_information_does_not_become_a_task(self) -> None:
        self.assertEqual(
            extract_task_candidates(
                subject="Newsletter",
                body="The office closes at 5pm on Fridays.",
            ),
            [],
        )


class Phase4UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = APP

    def test_phase_four_controls_are_wired_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp) / "phase4.db")) as store:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            parent = store.add_task(
                "Tax return",
                due_at=f"{today_key()}T23:59:00",
                recurrence="yearly",
                tags="finance",
            )
            store.add_task("Collect receipts", parent_id=parent, tags="finance")
            store.add_event("Call the accountant", f"{today_key()}T12:00:00")
            store.upsert_mail(
                "INBOX",
                "1",
                "Ada <ada@example.com>",
                "Report",
                "2026-06-01T09:00:00",
                "The report is ready",
                body="The report is ready to review.",
                attachments=[
                    {
                        "filename": "report.txt",
                        "content_type": "text/plain",
                        "size": 40,
                    }
                ],
            )
            report = root / "report.txt"
            report.write_text("The report has a searchable needle.", encoding="utf-8")
            (root / "subfolder").mkdir()
            indexed = index_document(store, root / "subfolder" / ".." / report.name, allow_ocr=False)
            reindexed = index_document(store, report.resolve(), allow_ocr=False)
            self.assertEqual(indexed["id"], reindexed["id"])
            self.assertEqual(len(store.list_documents()), 1)

            window = MainWindow(config, store, build_registry())
            window.show()
            self.app.processEvents()

            tasks = window.pages["tasks"]
            tasks.refresh()
            self.app.processEvents()
            self.assertGreaterEqual(tasks.tag_filter.findText("finance"), 0)
            self.assertEqual(tasks.tag_filter.findText("finance") >= 0, True)
            self.assertGreaterEqual(tasks.list_layout.count(), 2)

            calendar = window.pages["calendar"]
            calendar.set_view("week")
            self.assertTrue(calendar.month_label.text())
            calendar.set_view("agenda")
            self.assertTrue(calendar.weekdays.isHidden())
            self.assertTrue(calendar.month_label.text())
            calendar.set_view("month")
            self.assertFalse(calendar.weekdays.isHidden())

            files = window.pages["files"]
            files._render_documents()
            self.assertGreaterEqual(files.doc_list.count(), 1)
            files.doc_search.setText("needle")
            self.app.processEvents()
            self.assertGreaterEqual(files.doc_list.count(), 1)
            files.doc_search.clear()
            document = store.get_document_by_path(str(report.resolve()))
            dialog = DocumentDialog(window, document)
            self.assertIn("needle", dialog.text.toPlainText())
            dialog.close()
            dialog.deleteLater()

            mail = window.pages["mail"]
            mail.reload_cache()
            self.app.processEvents()
            self.assertGreaterEqual(len(mail._rows), 1)
            self.assertEqual(len(mail._attachment_refs), 1)
            self.assertIn("Report", mail.subject.text())
            self.assertTrue(mail.thread_summary_button.text())
            self.assertTrue(mail.draft_button.text())
            self.assertTrue(mail.drafts_button.text())

            draft_id = store.add_draft(
                "ada@example.com", "Re: Report", "Thanks, I will review it."
            )
            drafts = DraftsDialog(window)
            self.assertTrue(
                any(
                    "Re: Report" in label.text()
                    for label in drafts.findChildren(QLabel)
                )
            )
            drafts._choose(store.list_drafts()[0])
            self.assertEqual(drafts.chosen["id"], draft_id)
            drafts.close()
            drafts.deleteLater()

            hits = window.search.search("needle", 20)
            self.assertTrue(
                any(hit.category == "Document" for hit in hits)
            )

            window.quit()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
