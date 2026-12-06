"""Start Snugger.

    python app.py                 open the assistant
    python app.py --shortcut      create (or refresh) the Desktop shortcut
    python app.py --no-onboarding skip the welcome wizard this time
    python app.py --profile second use a separate config and data folder
    python app.py --portable      keep config and data next to the executable
    python app.py --diagnostics   write a redacted support bundle and exit
    python app.py --show          wake the copy that is already running
    python app.py --version       print the version and exit
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_MUTEX_HANDLE = None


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


def _apply_portable(argv: list[str]) -> list[str]:
    """Keep config and data beside the program when explicitly requested."""
    if "--portable" not in argv:
        return argv
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = PROJECT_ROOT
    os.environ["SNUGGER_PORTABLE_ROOT"] = str(base)
    return [item for item in argv if item != "--portable"]


def _extract_diagnostics(argv: list[str]) -> tuple[list[str], str | None]:
    """Take an optional output path after --diagnostics."""
    rest: list[str] = []
    output: str | None = None
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--diagnostics":
            if index + 1 < len(argv) and not argv[index + 1].startswith("--"):
                output = argv[index + 1]
                index += 2
            else:
                output = ""
                index += 1
            continue
        rest.append(item)
        index += 1
    return rest, output


def _hold_instance_mutex() -> None:
    """Let the Windows installer detect a running copy before replacing files."""
    global _MUTEX_HANDLE
    if sys.platform != "win32" or _MUTEX_HANDLE:
        return
    try:
        _MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(
            None, False, "Snugger.DesktopAssistant"
        )
    except Exception:
        _MUTEX_HANDLE = None


def _diagnostics_path(raw: str) -> Path:
    from datetime import datetime

    if raw:
        return Path(raw).expanduser()
    from snugger.knownfolders import documents

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return documents() / "Snugger" / f"Snugger-diagnostics-{stamp}.zip"


def _attach_console() -> None:
    """Open CLI streams for a windowed build, retaining redirected handles."""
    if sys.platform != "win32" or sys.stdout is not None:
        return
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFileType.restype = wintypes.DWORD
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.DuplicateHandle.argtypes = [
        wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
        ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel.DuplicateHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.AttachConsole.argtypes = [wintypes.DWORD]
    kernel.AttachConsole.restype = wintypes.BOOL
    process = kernel.GetCurrentProcess()

    def redirected(number: int):
        handle = kernel.GetStdHandle(number)
        if not handle or kernel.GetFileType(handle) not in (1, 3):
            return None
        copy = wintypes.HANDLE()
        if not kernel.DuplicateHandle(
            process, handle, process, ctypes.byref(copy), 0, False, 2
        ):
            return None
        try:
            fd = msvcrt.open_osfhandle(copy.value, os.O_WRONLY | os.O_BINARY)
        except OSError:
            kernel.CloseHandle(copy)
            return None
        return os.fdopen(fd, "w", encoding="utf-8", buffering=1)

    sys.stdout = redirected(-11)  # STD_OUTPUT_HANDLE
    sys.stderr = redirected(-12)  # STD_ERROR_HANDLE
    if sys.stdout is not None and sys.stderr is not None:
        return
    kernel.AttachConsole(-1)  # ATTACH_PARENT_PROCESS
    try:
        if sys.stdout is None:
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
        if sys.stderr is None:
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except OSError:
        pass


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
    argv = _apply_portable(argv)
    argv, diagnostics_output = _extract_diagnostics(argv)

    if diagnostics_output is not None or any(
        flag in argv for flag in ("--version", "--shortcut")
    ):
        _attach_console()

    if "--version" in argv:
        from snugger import __version__

        if sys.stdout is not None:
            print(f"Snugger {__version__}")
        return 0

    from snugger.logging_setup import setup_logging

    log = setup_logging()

    if diagnostics_output is not None:
        from snugger.config import Config
        from snugger.diagnostics import collect_diagnostics
        from snugger.paths import ensure_dirs

        ensure_dirs()
        config = None
        try:
            config = Config()
            target = collect_diagnostics(
                _diagnostics_path(diagnostics_output), config
            )
        except Exception as exc:
            log.exception("Could not write diagnostics")
            if sys.stderr is not None:
                print(f"Could not write diagnostics: {exc}", file=sys.stderr)
            return 1
        log.info("Diagnostics written to %s", target)
        if sys.stdout is not None:
            print(f"Diagnostics written to {target}")
        return 0

    if "--shortcut" in argv:
        from snugger.startup import create_desktop_shortcut

        ok, message = create_desktop_shortcut()
        if sys.stdout is not None:
            print(message)
        return 0 if ok else 1

    _set_app_id()

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication

    from snugger import __version__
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
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Snugger")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    icons.ensure_app_icon_loaded()

    instance = SingleInstance(instance_key(PROFILE, LOCK_FILE.parent), app)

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

    _hold_instance_mutex()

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
