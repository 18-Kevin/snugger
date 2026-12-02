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

            self.assertEqual(window.stack.count(), 7)
            self.assertEqual(set(window.pages), {
                "home", "chat", "tasks", "mail", "calendar", "files", "settings"
            })
            for name in window.pages:
                window.show_page(name)
                self.app.processEvents()
                self.assertEqual(window.current_page, name)

            window.refresh("all")
            self.app.processEvents()
            self.assertEqual(window.pages["home"].tasks_card.value.text(), "1")

            settings = window.pages["settings"]
            self.assertEqual(settings.depth.count(), 3)
            self.assertEqual(settings.confirm_mode.count(), 2)
            settings.provider_edit.setCurrentIndex(
                settings.provider_edit.findData("openai")
            )
            self.app.processEvents()
            self.assertGreaterEqual(
                settings.model_preset.findData("gpt-6.2-astra"), 0
            )
            self.assertIn("subscription", settings.provider_note.text().lower())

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
