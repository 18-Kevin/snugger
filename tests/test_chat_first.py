from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from tests.qtapp import APP
from tests.test_website_build import FILES, PLAN, _result

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMenu, QPushButton

from snugger.calculator import calculate_request
from snugger.config import Config
from snugger.llm import LLMResult
from snugger.research import REPORT_MARKER
from snugger.store import Store
from snugger.timeparse import parse_event_request
from snugger.tools import build_registry
from snugger.tools.base import ToolContext
from snugger.tools.web import PublicPage
from snugger.ui.artifacts import write_artifact
from snugger.ui.conversations import ConversationPicker
from snugger.ui.plot import PolynomialPlot
from snugger.window import MainWindow


class LocalRequestTests(unittest.TestCase):
    def test_calculator_exact_arithmetic_and_rejections(self) -> None:
        self.assertEqual(calculate_request("What is 0.1 + 0.2?"), "**0.1 + 0.2 = 3/10**")
        self.assertEqual(calculate_request("6 × (4 + 3)"), "**6 × (4 + 3) = 42**")
        self.assertEqual(calculate_request("3² + 1"), "**3^2 + 1 = 10**")
        for phrase in ("7/0", "2^(2^8)", "[1][0]", "1..2", "2+2 please", "name(1)"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(calculate_request(phrase))

    def test_schedule_recognizes_editable_local_time(self) -> None:
        base = datetime(2026, 12, 31, 10)
        self.assertEqual(
            parse_event_request("Schedule my mathematics class tomorrow at 3:30 pm", base),
            ("my mathematics class", datetime(2027, 1, 1, 15, 30)),
        )
        self.assertIsNone(parse_event_request("Show tomorrow's schedule", base))
        self.assertIsNone(parse_event_request("Schedule music tomorrow at 25:30", base))


class ChatFirstTests(unittest.TestCase):
    def setUp(self) -> None:
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.config = Config(config_dir=Path(root) / "config")
        self.config.set("network_mode", "offline", save=False)
        self.config.set("speak_replies", False, save=False)
        self.store = Store(Path(root) / "test.db")
        self.addCleanup(self.store.close)
        self.window = MainWindow(self.config, self.store, build_registry())
        self.addCleanup(self.dispose_window)
        self.window.show()
        APP.processEvents()
        self.chat = self.window.pages["chat"]

    def dispose_window(self) -> None:
        self.window.hide()
        self.window.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_start_and_calculate_without_provider(self) -> None:
        self.assertEqual(self.window.current_page, "chat")
        self.assertTrue(self.chat.welcome.isVisible())
        self.window.resize(760, 530)
        APP.processEvents()
        self.assertLessEqual(self.chat.composer.width(), self.chat.width())
        self.assertTrue(self.chat.send_button.isVisible())
        self.chat.input.setPlainText("What is 84 / 7?")
        with patch.object(self.window.assistant.llm, "generate", side_effect=AssertionError("AI call")) as generate:
            QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
            for _ in range(60):
                if not self.chat.busy:
                    break
                QTest.qWait(25)
            generate.assert_not_called()
        self.assertFalse(self.chat.busy)
        rows = self.store.conversation_messages(self.chat.conversation_id)
        self.assertEqual([row["role"] for row in rows], ["user", "assistant"])
        self.assertIn("= 12", rows[-1]["content"])
        self.assertIn("Calculated locally", self.chat._last_answer_bubble.meta_label.text())
        self.assertFalse(self.chat.welcome.isVisible())
        self.assertEqual(self.window.recent_chats.count(), 1)

    def test_recent_chat_and_project_preserve_separate_drafts(self) -> None:
        recent_id = self.chat.conversation_id
        self.store.add_message("user", "Existing request", recent_id)
        project_id = self.store.create_conversation("Planning")
        self.store.update_conversation(project_id, project="Mathematics", project_context="Use high-school examples.")
        self.window.refresh_chat_shell()
        self.chat.input.setPlainText("Unsent in first chat")
        self.chat._attachments = [Path("lesson.txt")]

        for index in range(self.window.recent_chats.count()):
            item = self.window.recent_chats.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == project_id:
                rect = self.window.recent_chats.visualItemRect(item)
                QTest.mouseClick(self.window.recent_chats.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
                break
        self.assertEqual(self.chat.conversation_id, project_id)
        self.assertEqual(self.chat.input.toPlainText(), "")
        self.assertFalse(self.chat._attachments)
        self.chat.input.setPlainText("Project draft")
        self.window.open_conversation(recent_id)
        self.assertEqual(self.chat.input.toPlainText(), "Unsent in first chat")
        self.assertEqual(self.chat._attachments, [Path("lesson.txt")])

        picker = ConversationPicker(self.window, projects_only=True)
        picker.search.setText("Mathematics")
        APP.processEvents()
        self.assertEqual(picker.list.count(), 1)
        self.assertEqual(self.store.get_conversation(project_id)["project_context"], "Use high-school examples.")
        picker.deleteLater()

        self.assertTrue(self.store.delete_conversation(recent_id))
        self.chat.conversation_deleted(recent_id)
        self.assertEqual(self.chat.conversation_id, project_id)
        self.assertEqual(self.chat.input.toPlainText(), "Project draft")
        self.assertFalse(self.chat._attachments)
        self.assertNotIn(recent_id, self.window.chat_drafts)
        self.assertTrue(self.chat.clear_history())
        self.assertEqual(self.chat.input.toPlainText(), "")
        self.assertEqual(self.window.chat_drafts, {})

    def test_source_report_is_clickable_without_a_model_and_untrusted_in_followups(self) -> None:
        self.config.set("network_mode", "cloud", save=False)
        self.chat.input.setPlainText("Research with sources: frog habitats")
        llm = self.window.assistant.llm
        with (
            patch("ddgs.DDGS") as search,
            patch("snugger.tools.web._get_page") as fetch,
            patch("snugger.tools.web._readable_text", return_value="Frogs shelter near ponds."),
            patch.object(llm, "has_any_provider", return_value=False),
            patch.object(llm, "generate") as model,
        ):
            search.return_value.text.return_value = [
                {
                    "title": "Wetland [species](http://127.0.0.1/private)",
                    "href": "https://wetlands.example/frogs",
                },
                {
                    "title": "Field guide",
                    "href": "https://field-guide.example/amphibians",
                    "body": "Calls peak around sunset.",
                },
            ]
            fetch.side_effect = [
                PublicPage("https://wetlands.example/frogs", "text/html", b"<p>Frogs shelter near ponds.</p>"),
                OSError("unavailable"),
            ]
            QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
            deadline = time.monotonic() + 12
            while self.chat.busy and time.monotonic() < deadline:
                QTest.qWait(25)
            self.assertFalse(self.chat.busy)
            model.assert_not_called()
            self.assertEqual(search.return_value.text.call_args.args, ("frog habitats",))

        conversation_id = self.chat.conversation_id
        stored = self.store.conversation_messages(conversation_id)[-1]["content"]
        self.assertTrue(stored.startswith(REPORT_MARKER))
        self.chat.load_conversation(conversation_id)
        bubble = self.chat._last_answer_bubble
        self.assertNotIn(REPORT_MARKER, bubble.raw_text)
        self.assertIn("Search snippet only", bubble.raw_text)
        self.assertIn('href="https://wetlands.example/frogs"', bubble.text_label.text())
        self.assertNotIn('href="http://127.0.0.1/', bubble.text_label.text())
        with patch.object(llm, "generate", return_value=LLMResult(text="Scoped answer.")) as model:
            self.window.assistant.respond(
                "Compare the sources", ToolContext(config=self.config, store=self.store),
            )
        history = model.call_args.args[0]
        source_message = next(message["text"] for message in history if "Frogs shelter" in message["text"])
        self.assertTrue(source_message.startswith('<untrusted_content source="tool:research_topic">'))
        self.assertTrue(source_message.endswith("</untrusted_content>"))

    def test_inline_schedule_saves_only_on_button_click(self) -> None:
        self.chat.input.setPlainText("Schedule my mathematics class tomorrow")
        QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
        APP.processEvents()
        fields = self.chat._event_fields
        self.assertIsNotNone(fields)
        self.assertTrue(fields.isVisible())
        tomorrow = (datetime.now() + timedelta(days=1)).date()
        self.assertEqual(fields.date_edit.date().toPython(), tomorrow)
        self.assertEqual(self.store.events_on(tomorrow.isoformat()), [])
        fields.title.setText("Mathematics class")
        save = next(
            button for button in self.chat._schedule_card.findChildren(QPushButton)
            if button.text() == "Save to calendar"
        )
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)
        events = self.store.events_on(tomorrow.isoformat())
        self.assertEqual([event["title"] for event in events], ["Mathematics class"])
        self.assertIsNone(self.chat._event_fields)
        self.assertIn("Saved Mathematics class", self.chat.status_label.text())

        self.chat.input.setPlainText("Schedule music practice tomorrow")
        QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
        self.window._escape()
        self.assertIsNone(self.chat._event_fields)
        self.assertEqual(len(self.store.events_on(tomorrow.isoformat())), 1)
        self.assertEqual(self.chat.input.toPlainText(), "Schedule music practice tomorrow")

    def test_artifact_scope_preview_export_and_navigation(self) -> None:
        panel = self.chat.artifacts
        first = self.chat.conversation_id
        panel.create("Fractions worksheet", "md", "# Fractions")
        APP.processEvents()
        self.assertTrue(panel.isVisible())
        self.assertEqual(self.chat.splitter.orientation(), Qt.Orientation.Horizontal)
        self.window.resize(760, 530)
        APP.processEvents()
        self.assertEqual(self.chat.splitter.orientation(), Qt.Orientation.Vertical)
        self.assertTrue(self.chat.chat_content.isHidden())
        self.assertTrue(panel.export_button.isVisible())
        artifact_id = panel.artifact_id
        panel.editor.setPlainText("# Fractions\n\nAdd one half and one quarter.")
        panel.tabs.setCurrentIndex(1)
        self.assertIn("Add one half", panel.preview.toPlainText())
        exported = self.store.db_path.parent / "worksheet.md"
        write_artifact(exported, panel.editor.toPlainText().encode("utf-8"))
        self.assertIn("one quarter", exported.read_text(encoding="utf-8"))
        panel.close_panel()
        self.assertTrue(self.chat.chat_content.isVisible())
        self.chat.new_chat()
        self.assertNotEqual(first, self.chat.conversation_id)
        self.assertTrue(panel.isHidden())
        self.assertIsNone(self.store.get_artifact(self.chat.conversation_id, artifact_id))
        self.window.open_conversation(first)
        panel.open_panel()
        self.assertIn("one quarter", panel.editor.toPlainText())
        self.chat.new_temporary()
        self.assertTrue(panel.isHidden())
        panel.create()
        self.assertFalse(panel.conversation_id)
        self.assertEqual(len(self.store.list_artifacts(first)), 1)
        self.assertTrue(self.store.delete_conversation(first))
        self.assertEqual(self.store.list_artifacts(first), [])

    def test_voice_preview_uses_entered_text(self) -> None:
        settings = self.window.pages["settings"]
        sample = "Let's work through two different examples."
        settings.voice_preview_text.setText(sample)
        with patch.object(self.window.speaker, "say") as speak:
            settings._preview_voice()
        speak.assert_called_once_with(sample)

    def test_polynomial_plot_opens_and_redraws_offline(self) -> None:
        self.chat.input.setPlainText("Plot x^2 from -3 to 3")
        with patch.object(self.window.assistant.llm, "generate") as model:
            QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
            APP.processEvents()
        model.assert_not_called()
        plot = self.chat.findChild(PolynomialPlot)
        self.assertIsNotNone(plot)
        self.assertTrue(plot.isVisible())
        self.assertIn("x = 3, y = 9", plot.summary.text())
        graph = self.store.db_path.parent / "quadratic.png"
        self.assertTrue(plot.canvas.save_png(str(graph)))
        image = QImage(str(graph))
        self.assertFalse(image.isNull())
        self.assertNotEqual(image.pixel(0, 0), image.pixel(78, 34))
        plot.expression.setText("x + 1")
        plot.redraw()
        self.assertIn("x = 3, y = 4", plot.summary.text())
        plot.lower.setText("3")
        plot.redraw()
        self.assertFalse(plot.export.isEnabled())
        plot.close()

    def test_chat_build_keeps_files_editable_and_exports_a_complete_site(self) -> None:
        self.chat.input.setPlainText("A static page with the library's opening hours.")
        self.chat._start_website()
        with patch.object(self.window.assistant.llm, "generate", side_effect=[
            _result(PLAN), _result({"files": FILES}), _result({"issues": []}, "openai"),
        ]):
            QTest.keyClick(self.chat.input, Qt.Key.Key_Return)
            deadline = time.monotonic() + 12
            while self.chat.busy and time.monotonic() < deadline:
                QTest.qWait(25)
            self.assertFalse(self.chat.busy)
        self.assertIn("Website package ready", self.chat._last_answer_bubble.raw_text)
        menu = QMenu(self.chat)
        self.chat._website_menu(menu)
        files = next(action.menu() for action in menu.actions() if action.text() == "Website files")
        next(action for action in files.actions() if action.text() == "index.html").trigger()
        self.assertIn("Library hours", self.chat.artifacts.editor.toPlainText())
        target = self.store.db_path.parent / "library.zip"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            next(action for action in menu.actions() if action.text() == "Export website ZIP").trigger()
        with ZipFile(target) as archive:
            self.assertEqual(archive.read("styles.css").decode(), FILES["styles.css"])
            self.assertIn("SHA256SUMS.txt", archive.namelist())
