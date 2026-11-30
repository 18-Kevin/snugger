"""Start Snugger.

    python app.py                 open the assistant
    python app.py --shortcut      create (or refresh) the Desktop shortcut
    python app.py --no-onboarding skip the welcome wizard this time
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _set_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Snugger.DesktopAssistant.1"
        )
    except Exception:
        pass


def _already_running_message() -> None:
    from PyQt6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication(sys.argv)
    QMessageBox.information(
        None,
        "Snugger",
        "Snugger is already running.\n\nLook for the s icon in the system tray.",
    )
    app.quit()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)

    from snugger.logging_setup import setup_logging

    log = setup_logging()

    if "--shortcut" in argv:
        from snugger.startup import create_desktop_shortcut

        ok, message = create_desktop_shortcut()
        print(message)
        return 0 if ok else 1

    _set_app_id()

    from PyQt6.QtCore import QLockFile
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from snugger.config import Config
    from snugger.paths import LOCK_FILE, ensure_dirs
    from snugger.store import Store
    from snugger.tools import build_registry
    from snugger.ui import icons
    from snugger.window import MainWindow

    ensure_dirs()
    app = QApplication(argv)
    app.setApplicationName("Snugger")
    app.setApplicationDisplayName("Snugger")
    app.setOrganizationName("Snugger")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    icons.ensure_app_icon_loaded()

    lock = QLockFile(str(LOCK_FILE))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(120):
        _already_running_message()
        return 0

    try:
        config = Config()
        if "--no-onboarding" in argv:
            config.set("onboarding_done", True, save=False)
        store = Store()
        registry = build_registry()
        window = MainWindow(config, store, registry)
        window.show()
        window.begin()
        code = app.exec()
    except Exception as exc:
        log.exception("Snugger stopped unexpectedly")
        QMessageBox.critical(
            None,
            "Snugger could not start",
            f"{exc}\n\nThe log is at data\\logs\\snugger.log.",
        )
        code = 1
    finally:
        try:
            lock.unlock()
        except Exception:
            pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())
