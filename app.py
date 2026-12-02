"""Start Snugger.

    python app.py                 open the assistant
    python app.py --shortcut      create (or refresh) the Desktop shortcut
    python app.py --no-onboarding skip the welcome wizard this time
    python app.py --profile second use a separate config and data folder
    python app.py --show          wake the copy that is already running
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _extract_profile(argv: list[str]) -> list[str]:
    """Read --profile before any snugger module freezes the paths."""
    rest: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--profile" and index + 1 < len(argv):
            os.environ["SNUGGER_PROFILE"] = argv[index + 1]
            index += 2
            continue
        if item.startswith("--profile="):
            os.environ["SNUGGER_PROFILE"] = item.split("=", 1)[1]
            index += 1
            continue
        rest.append(item)
        index += 1
    return rest


def _set_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Snugger.DesktopAssistant.1"
        )
    except Exception:
        pass


def _already_running_message(instance) -> None:
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle("Snugger")
    box.setText("Snugger is running, but its window did not answer.")
    box.setInformativeText(
        "Look for the s icon in the system tray. If it is not there, quit "
        "Snugger from Task Manager and start it again."
    )
    retry = box.addButton("Try to open it", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() is retry:
        instance.notify_existing(1_200)


def main(argv: list[str] | None = None) -> int:
    argv = _extract_profile(list(sys.argv if argv is None else argv))

    from snugger.logging_setup import setup_logging

    log = setup_logging()

    if "--shortcut" in argv:
        from snugger.startup import create_desktop_shortcut

        ok, message = create_desktop_shortcut()
        print(message)
        return 0 if ok else 1

    _set_app_id()

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication

    from snugger.config import Config
    from snugger.paths import LOCK_FILE, PROFILE, ensure_dirs
    from snugger.single_instance import SingleInstance, instance_key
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

    instance = SingleInstance(instance_key(PROFILE), app)

    if "--show" in argv:
        return 0 if instance.notify_existing(1_200) else 1

    # The normal path for a second launch: ask the first copy to come forward.
    if instance.notify_existing(450):
        return 0

    lock = QLockFile(str(LOCK_FILE))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(150):
        if instance.notify_existing(900):
            return 0
        # No one answered. The lock is probably left over from a crash.
        lock.removeStaleLockFile()
        if not lock.tryLock(150):
            _already_running_message(instance)
            return 0

    try:
        if not instance.listen():
            log.warning("The single-instance channel is unavailable.")
        config = Config()
        if "--no-onboarding" in argv:
            config.set("onboarding_done", True, save=False)
        store = Store()
        registry = build_registry()
        window = MainWindow(config, store, registry)
        instance.show_requested.connect(window.bring_forward)
        window.show()
        window.begin()
        code = app.exec()
    except Exception as exc:
        log.exception("Snugger stopped unexpectedly")
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(
            None,
            "Snugger could not start",
            f"{exc}\n\nThe log is at data\\logs\\snugger.log.",
        )
        code = 1
    finally:
        try:
            instance.close()
        except Exception:
            pass
        try:
            lock.unlock()
        except Exception:
            pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())
