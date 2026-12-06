"""Opening apps, windows and links without exposing a shell."""

from __future__ import annotations

import os
import re
import subprocess
import webbrowser
from pathlib import Path

from ..safety import Risk, resolve_read_path
from .base import ToolContext, ToolError, tool

APP_ALIASES = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
    "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:",
    "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:",
    "clock": "ms-clock:",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "firefox": "firefox.exe",
    "spotify": "spotify:",
    "discord": "discord:",
    "telegram": "telegram:",
    "whatsapp": "whatsapp:",
    "steam": "steam:",
    "vscode": "code",
    "visual studio code": "code",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "outlook": "outlook.exe",
    "teams": "msteams:",
}

START_MENU_DIRS = [
    Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    / "Microsoft"
    / "Windows"
    / "Start Menu"
    / "Programs",
    Path(os.environ.get("APPDATA", ""))
    / "Microsoft"
    / "Windows"
    / "Start Menu"
    / "Programs",
]


def _start_menu_match(name: str) -> Path | None:
    wanted = [token for token in re.split(r"\W+", name.lower()) if token]
    if not wanted:
        return None
    candidates: list[tuple[int, Path]] = []
    for folder in START_MENU_DIRS:
        if not folder.exists():
            continue
        for path in folder.rglob("*.lnk"):
            stem = path.stem.lower()
            if all(token in stem for token in wanted):
                candidates.append((len(stem), path))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


@tool(
    "open_app",
    "Open a desktop app by name, such as Notepad, Calculator, Spotify, Chrome, "
    "Word or Settings. Searches the Start Menu if the name is not a built-in.",
    {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "App name, e.g. 'Spotify'."}
        },
        "required": ["name"],
    },
    category="apps",
)
def open_app(args: dict, ctx: ToolContext) -> str:
    name = str(args.get("name", "")).strip()
    if not name:
        return "Tell me which app to open."
    key = name.lower()
    target = APP_ALIASES.get(key)
    if target:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened {name}."
        except OSError:
            pass
    shortcut = _start_menu_match(name)
    if shortcut:
        os.startfile(str(shortcut))  # type: ignore[attr-defined]
        return f"Opened {name}."
    raise ToolError(
        f"I could not find {name} in the Start Menu. Try the exact name shown "
        "in the Start Menu, or open it yourself once so I can learn the window."
    )


@tool(
    "list_windows",
    "List the visible windows currently open on the desktop.",
    {"type": "object", "properties": {}, "required": []},
    category="apps",
)
def list_windows(args: dict, ctx: ToolContext) -> str:
    import win32gui

    titles: list[str] = []

    def visit(hwnd, _extra):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd).strip()
        if title and title not in titles:
            titles.append(title)
        return True

    win32gui.EnumWindows(visit, None)
    if not titles:
        return "No visible windows."
    return "Open windows:\n" + "\n".join(f"• {title}" for title in titles[:25])


@tool(
    "focus_window",
    "Bring an open window to the front by part of its title.",
    {
        "type": "object",
        "properties": {"title": {"type": "string"}},
        "required": ["title"],
    },
    category="apps",
)
def focus_window(args: dict, ctx: ToolContext) -> str:
    import win32con
    import win32gui

    wanted = str(args.get("title", "")).lower().strip()
    matches: list[tuple[int, str]] = []

    def visit(hwnd, _extra):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd).strip()
            if wanted and wanted in title.lower():
                matches.append((hwnd, title))
        return True

    win32gui.EnumWindows(visit, None)
    if not matches:
        raise ToolError(f"No open window matches {wanted!r}.")
    hwnd, title = matches[0]
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    return f"Brought {title} to the front."


@tool(
    "close_window",
    "Close a window gracefully by part of its title. Unsaved work may prompt.",
    {
        "type": "object",
        "properties": {"title": {"type": "string"}},
        "required": ["title"],
    },
    risk=Risk.ASK,
    category="apps",
    action_label="close a window",
    repeatable=False,
)
def close_window(args: dict, ctx: ToolContext) -> str:
    if not ctx.config.get("allow_close_apps", False):
        return (
            "Closing windows is switched off. Turn it on in Settings → Permissions "
            "if you want me to do that."
        )
    import win32con
    import win32gui

    wanted = str(args.get("title", "")).lower().strip()
    matches: list[tuple[int, str]] = []

    def visit(hwnd, _extra):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd).strip()
            if wanted and wanted in title.lower():
                matches.append((hwnd, title))
        return True

    win32gui.EnumWindows(visit, None)
    if not matches:
        raise ToolError(f"No open window matches {wanted!r}.")
    hwnd, title = matches[0]
    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
    return f"Asked {title} to close."


@tool(
    "open_url",
    "Open an http or https link in the default browser.",
    {
        "type": "object",
        "properties": {"url": {"type": "string"}},
        "required": ["url"],
    },
    category="apps",
)
def open_url(args: dict, ctx: ToolContext) -> str:
    from ..network import NetworkPolicyError, check_online_feature

    try:
        check_online_feature(ctx.config, "Opening a web link")
    except NetworkPolicyError as exc:
        return str(exc)
    url = str(args.get("url", "")).strip()
    if not re.match(r"^https?://", url, re.I):
        return "I can only open http or https links."
    webbrowser.open(url)
    return f"Opened {url}."


@tool(
    "open_folder",
    "Open a folder from Documents, Desktop, Downloads, Pictures, Videos or Music.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    category="apps",
)
def open_folder(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists():
        raise ToolError(f"{path} does not exist.")
    os.startfile(str(path))  # type: ignore[attr-defined]
    return f"Opened {path}."
