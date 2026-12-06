"""Desktop shortcut and Windows autostart, both undoable.

Source runs start ``pythonw app.py``. An installed build starts the executable
directly, so the shortcut and the Run entry keep working without Python.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .knownfolders import desktop
from .logging_setup import get_logger
from .paths import ICON_PATH, IS_FROZEN, PORTABLE_ROOT_ENV, PROFILE, PROJECT_ROOT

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


def launch_command(
    profile: str = PROFILE,
    *,
    frozen: bool = IS_FROZEN,
    executable: Path | None = None,
    project_root: Path = PROJECT_ROOT,
    portable: bool | None = None,
) -> tuple[str, str, str]:
    """Return ``(target, arguments, working directory)`` for a launch.

    Kept free of registry/Qt calls so the installer and tests can verify the
    command on a machine that never runs it.
    """
    profile = profile or "main"
    if portable is None:
        portable = bool(os.environ.get(PORTABLE_ROOT_ENV))
    arguments: list[str] = []
    if not frozen:
        arguments.append(f'"{project_root / "app.py"}"')
    if portable:
        arguments.append("--portable")
    if profile != "main":
        arguments.append(f"--profile {profile}")
    if frozen:
        target = Path(executable) if executable else Path(sys.executable)
        return str(target), " ".join(arguments), str(target.parent)
    target = Path(executable) if executable else _pythonw()
    return str(target), " ".join(arguments), str(project_root)


def app_command() -> str:
    target, arguments, _ = launch_command()
    return f'"{target}" {arguments}'.rstrip()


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
    executable, arguments, working_directory = launch_command()
    try:
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(str(target))
        shortcut.TargetPath = executable
        shortcut.Arguments = arguments
        shortcut.WorkingDirectory = working_directory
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
