"""One QApplication for every test module in this process.

Qt only allows one application object. Keeping the Python wrapper in a shared
module means a test class finishing cannot let it be collected while another
test still needs it.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SNUGGER_NO_HOTKEY", "1")

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
