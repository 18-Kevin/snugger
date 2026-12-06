from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SNUGGER_NO_HOTKEY", "1")

from PySide6.QtCore import Qt  # noqa: E402

from snugger.ui.widgets import ConfirmDialog  # noqa: E402
from tests.qtapp import APP  # noqa: E402


class ConfirmDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = APP

    def test_detail_is_plain_text_and_complete(self) -> None:
        body = "<b>not bold</b>\n" + ("A long message line.\n" * 80) + "END OF MESSAGE"
        dialog = ConfirmDialog("Allow Snugger to send this email?", body)
        try:
            self.assertEqual(
                dialog.body_label.textFormat(), Qt.TextFormat.PlainText
            )
            self.assertEqual(dialog.body_label.text(), body)
            self.assertIs(dialog.detail_scroll.widget(), dialog.body_label)
            self.assertTrue(dialog.detail_scroll.widgetResizable())
        finally:
            dialog.close()


if __name__ == "__main__":
    unittest.main()
