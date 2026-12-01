"""Desktop shortcut and Windows autostart, both undoable."""

from __future__ import annotations

import sys
from pathlib import Path

from .knownfolders import desktop
from .logging_setup import get_logger
from .paths import ICON_PATH, PROFILE, PROJECT_ROOT

log = get_logger("snugger.startup")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SnuggerAI" if PROFILE == "main" else f"SnuggerAI_{PROFILE}"
SHORTCUT_NAME = "Snugger.lnk" if PROFILE == "main" else f"Snugger - {PROFILE}.lnk"


def _pythonw() -> Path:
    executable = Path(sys.executable)
    if executable.name.lower() == "python.exe":
        candidate = executable.with_name("pythonw.exe")
        if candidate.exists():
            return candidate
    return executable


def app_command() -> str:
    profile = "" if PROFILE == "main" else f" --profile {PROFILE}"
    return f'"{_pythonw()}" "{PROJECT_ROOT / "app.py"}"{profile}'


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value).strip() == app_command()
    except OSError:
        return False


def set_autostart(enabled: bool) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Autostart is only available on Windows."
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, app_command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
    except OSError as exc:
        log.warning("Could not update autostart: %s", exc)
        return False, f"Windows would not update autostart: {exc}"
    return True, "Autostart is on." if enabled else "Autostart is off."


def desktop_shortcut_path() -> Path:
    return desktop() / SHORTCUT_NAME


def create_desktop_shortcut() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Shortcuts are only created on Windows."
    try:
        import win32com.client
    except ImportError:
        return False, "pywin32 is not installed, so the shortcut was not created."
    target = desktop_shortcut_path()
    try:
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(str(target))
        profile = "" if PROFILE == "main" else f" --profile {PROFILE}"
        shortcut.TargetPath = str(_pythonw())
        shortcut.Arguments = f'"{PROJECT_ROOT / "app.py"}"{profile}'
        shortcut.WorkingDirectory = str(PROJECT_ROOT)
        shortcut.Description = (
            "Snugger, a quiet desktop assistant"
            if PROFILE == "main"
            else f"Snugger, private profile: {PROFILE}"
        )
        if ICON_PATH.exists():
            shortcut.IconLocation = str(ICON_PATH)
        shortcut.Save()
    except Exception as exc:
        log.warning("Could not create the desktop shortcut: %s", exc)
        return False, f"The shortcut could not be created: {exc}"
    return True, f"Shortcut created on the Desktop: {target.name}"


def remove_desktop_shortcut() -> tuple[bool, str]:
    target = desktop_shortcut_path()
    try:
        target.unlink(missing_ok=True)
    except OSError as exc:
        return False, f"The shortcut could not be removed: {exc}"
    return True, "Desktop shortcut removed."
