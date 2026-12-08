from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SNUGGER_NO_HOTKEY", "1")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from snugger.config import Config  # noqa: E402
from snugger.store import Store, today_key  # noqa: E402
from snugger.tools import build_registry  # noqa: E402
from snugger.ui.conversations import ConversationPicker  # noqa: E402
from snugger.ui.onboarding import Onboarding  # noqa: E402
from snugger.ui.search_palette import SearchPalette  # noqa: E402
from snugger.window import MainWindow  # noqa: E402
from tests.qtapp import APP  # noqa: E402


class UiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = APP

    def test_window_pages_and_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            store = Store(root / "test.db")
            store.add_task(
                "Visible on home",
                due_at=f"{today_key()}T23:59:00",
            )
            store.add_event("Visible on calendar", f"{today_key()}T12:00:00")
            for index in range(14):
                store.add_message("user", f"Question number {index}")
                store.add_message(
                    "assistant",
                    "A longer answer that wraps across several lines so the "
                    "conversation is taller than the window. " * 3,
                )
            window = MainWindow(config, store, build_registry())
            window.show()
            self.app.processEvents()

            self.assertEqual(window.stack.count(), 8)
            self.assertEqual(set(window.pages), {
                "home", "chat", "tasks", "mail", "calendar", "files",
                "activity", "settings",
            })
            for name in window.pages:
                window.show_page(name)
                self.app.processEvents()
                self.assertEqual(window.current_page, name)

            window.refresh("all")
            self.app.processEvents()
            self.assertEqual(window.pages["home"].tasks_card.value.text(), "1")

            settings = window.pages["settings"]
            self.assertEqual(settings.depth.count(), 4)
            self.assertEqual(settings.confirm_mode.count(), 2)
            self.assertGreaterEqual(settings.model_catalogue.count(), 1)
            self.assertEqual(settings.temperature.count(), 5)
            settings.provider_edit.setCurrentIndex(
                settings.provider_edit.findData("openai")
            )
            self.app.processEvents()
            self.assertGreaterEqual(
                settings.model_preset.findData("gpt-6.2-astra"), 0
            )
            self.assertIn("subscription", settings.provider_note.text().lower())
            self.assertFalse(settings.openai_api_wrap.isHidden())

            settings.temperature.setCurrentIndex(
                settings.temperature.findData("0.4")
            )
            settings.reasoning.setCurrentIndex(
                settings.reasoning.findData("medium")
            )
            settings.max_tokens.setText("2048")
            settings._save_generation()
            self.assertEqual(config.get("temperature"), 0.4)
            self.assertEqual(config.get("reasoning_effort"), "medium")
            self.assertEqual(config.get("max_output_tokens"), 2048)
            self.assertEqual(settings.mission_tasks.value(), 6)
            self.assertEqual(settings.mission_calls.value(), 24)
            settings.mission_tasks.setValue(8)
            settings._save_mission_budgets()
            self.assertEqual(config.get("mission_max_tasks"), 8)
            settings.meta_toggle.setChecked(False)
            self.app.processEvents()
            self.assertFalse(config.get("show_reply_meta"))
            settings.model_search.setText("astra")
            self.app.processEvents()
            visible = [
                settings.model_catalogue.item(index)
                for index in range(settings.model_catalogue.count())
                if not settings.model_catalogue.item(index).isHidden()
            ]
            self.assertTrue(visible)
            self.assertTrue(
                all("astra" in item.text().lower() for item in visible)
            )

            window.show_page("chat")
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            chat = window.pages["chat"]
            bar = chat.scroll.verticalScrollBar()
            last = chat.messages.itemAt(chat.messages.count() - 1).widget()
            self.assertIsNotNone(last)
            self.assertGreater(bar.maximum(), 0)
            self.assertLessEqual(
                last.geometry().bottom(), bar.value() + chat.scroll.viewport().height()
            )
            # No dead space after the final message: the scroll range should end
            # at the real content height, not at the layout's inflated minimum.
            self.assertLessEqual(
                bar.maximum(),
                chat.messages_host.sizeHint().height()
                - chat.scroll.viewport().height()
                + 2,
            )

            config.set("speak_replies", False, save=False)
            config.set("show_reply_meta", True, save=False)
            chat._set_busy(True)
            self.assertEqual(chat.send_button.text(), "Stop")
            chat._send_or_stop()
            self.assertTrue(chat._stop_event.is_set())
            self.assertEqual(chat.status_label.text(), "Stopping…")
            self.assertFalse(chat.send_button.isEnabled())
            chat._stop_event.clear()
            chat._on_stream_chunk("Half ")
            chat._on_stream_chunk("an answer")
            self.assertIsNotNone(chat._stream_bubble)
            self.assertEqual(chat._stream_bubble.raw_text, "Half an answer")
            self.assertIn(
                "Half an answer", chat._stream_bubble.text_label.text()
            )
            bar.setValue(bar.maximum())
            chat._on_stream_chunk(" again")
            self.assertEqual(chat.status_label.text(), "Writing reply…")
            chat._on_meta("Gemini · test-model · 20 tokens · 0.4s", True)
            chat._on_reply(
                "Half an answer\n\nThis answer reached the model's output limit."
            )
            self.assertFalse(chat._busy)
            self.assertIsNotNone(chat._last_answer_bubble)
            self.assertTrue(
                chat._last_answer_bubble.raw_text.startswith("Half an answer")
            )
            self.assertIn("test-model", chat._last_answer_bubble.meta_label.text())
            self.assertGreater(chat._last_answer_bubble.message_id, 0)
            self.assertFalse(chat._last_answer_bubble._actions_widget.isHidden())
            self.assertIsNotNone(chat._followup_row)
            chat._remove_followups()
            self.app.processEvents()

            first_conversation = chat.conversation_id
            first_rows = len(store.conversation_messages(first_conversation))
            chat.new_chat()
            self.app.processEvents()
            self.assertNotEqual(chat.conversation_id, first_conversation)
            self.assertEqual(
                len(store.conversation_messages(first_conversation)), first_rows
            )
            self.assertGreaterEqual(
                len(store.list_conversations(include_archived=True)), 2
            )

            chat.load_conversation(first_conversation)
            first_message = store.conversation_messages(first_conversation)[0]
            branches_before = len(store.list_conversations(include_archived=True))
            chat._branch_message(int(first_message["id"]))
            self.app.processEvents()
            self.assertNotEqual(chat.conversation_id, first_conversation)
            self.assertEqual(
                len(store.list_conversations(include_archived=True)),
                branches_before + 1,
            )
            chat.load_conversation(first_conversation)

            picker = ConversationPicker(window)
            self.assertGreaterEqual(picker.list.count(), 2)
            picker.search.setText("Question number")
            picker._refresh()
            self.app.processEvents()
            self.assertGreaterEqual(picker.list.count(), 1)
            picker.close()
            picker.deleteLater()

            chat.new_temporary()
            self.app.processEvents()
            self.assertTrue(chat._temporary)
            self.assertFalse(chat.temp_banner.isHidden())
            chat.discard_temporary()
            self.app.processEvents()
            self.assertFalse(chat._temporary)
            self.assertTrue(chat.temp_banner.isHidden())
            self.assertGreaterEqual(chat.conversation_id, 1)
            self.assertEqual(len(store.conversation_messages(first_conversation)), first_rows)

            store.remember("tea order", "Green tea")
            settings._refresh_memory()
            self.app.processEvents()
            self.assertGreaterEqual(settings.memory_layout.count(), 1)
            settings.memory_toggle.setChecked(False)
            self.app.processEvents()
            self.assertFalse(config.get("memory_enabled"))
            self.assertFalse(settings.memory_cloud_toggle.isEnabled())
            settings.memory_toggle.setChecked(True)
            self.app.processEvents()
            self.assertTrue(config.get("memory_enabled"))

            palette = SearchPalette(window)
            self.assertGreater(palette.list.count(), 0)
            palette.input.setText("Visible on home")
            palette._populate()
            self.app.processEvents()
            self.assertGreater(palette.list.count(), 0)
            palette.close()
            palette.deleteLater()
            self.app.processEvents()

            opened: list[str] = []

            def close_palette() -> None:
                dialog = QApplication.activeModalWidget()
                if dialog is not None:
                    opened.append(type(dialog).__name__)
                    dialog.close()

            QTimer.singleShot(50, close_palette)
            window.open_search()
            self.app.processEvents()
            self.assertEqual(opened, ["SearchPalette"])
            self.assertFalse(window._search_open)

            onboarding = Onboarding(window)
            self.assertEqual(onboarding.stack.count(), 4)
            onboarding.reject()
            self.assertTrue(config.get("onboarding_done"))
            onboarding.deleteLater()
            self.app.processEvents()

            window.quit()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
