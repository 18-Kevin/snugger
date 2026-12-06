"""Searching and reading documents, and writing notes in a safe folder."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from ..knownfolders import desktop, documents, downloads
from ..documents import DocumentError, extract_text, index_document as index_local_document
from ..media import human_size, recent_media
from ..safety import Risk, resolve_read_path, resolve_write_path
from .base import ToolContext, ToolError, tool


def _describe_note(args: dict) -> str:
    title = str(args.get("title", "")).strip() or "Note"
    body = str(args.get("body", ""))
    safe_title = re.sub(r'[<>:"/\\|?*]+', "-", title).strip(" .-") or "Note"
    stamp = datetime.now().strftime("%Y-%m-%d")
    destination = documents() / "Snugger" / "Notes" / f"{stamp} {safe_title}.md"
    return (
        f"Title: {title}\n"
        f"File: {destination}\n\n"
        f"Contents:\n{body}\n\n"
        "The note is also added to Snugger's notes."
    )


def _share_folder(args: dict) -> str:
    folder = str(args.get("folder", "")).strip().strip("\\/")
    if folder:
        folder = re.sub(r'[<>:"/\\|?*]+', "-", folder)[:60].strip(" .-")
    return folder


def _describe_share(args: dict) -> str:
    source = str(args.get("path", "")).strip()
    folder = _share_folder(args)
    destination = documents() / "Snugger" / "Shared"
    if folder:
        destination = destination / folder
    return (
        f"Source file: {source}\n"
        f"Destination folder: {destination}\n\n"
        "Snugger never overwrites an existing copy; it adds a timestamped name "
        "if needed. The file is not uploaded anywhere."
    )

EXECUTABLE_SUFFIXES = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".reg", ".scr", ".lnk"}
SEARCH_ROOTS = [documents(), desktop(), downloads()]
SKIP_DIRS = {
    "appdata",
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "windows",
    "program files",
    "program files (x86)",
}


@tool(
    "search_files",
    "Find files by name in Documents, Desktop and Downloads. Returns paths and sizes.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Part of the file name."},
            "limit": {"type": "integer", "description": "Maximum results, default 20."},
        },
        "required": ["query"],
    },
    category="files",
    untrusted_output=True,
)
def search_files(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip().lower()
    if not query:
        return "What file name should I look for?"
    limit = max(1, min(50, int(args.get("limit", 20) or 20)))
    tokens = [token for token in re.split(r"\W+", query) if token]
    found: list[tuple[float, Path]] = []
    scanned = 0

    for root in SEARCH_ROOTS:
        if not root.exists():
            continue
        for folder, dirs, files in os.walk(root):  # type: ignore[name-defined]
            dirs[:] = [
                name
                for name in dirs
                if name.lower() not in SKIP_DIRS and not name.startswith(".")
            ]
            scanned += 1
            if scanned > 6000:
                break
            for name in files:
                lower = name.lower()
                if all(token in lower for token in tokens):
                    path = Path(folder) / name
                    try:
                        found.append((path.stat().st_mtime, path))
                    except OSError:
                        continue
        if len(found) >= limit * 4:
            break

    if not found:
        return f"No files matching {query!r} in Documents, Desktop or Downloads."
    found.sort(reverse=True)
    lines = [f"Found {min(len(found), limit)} file(s):"]
    for _mtime, path in found[:limit]:
        try:
            size = human_size(path.stat().st_size)
        except OSError:
            size = "?"
        lines.append(f"• {path}  ({size})")
    return "\n".join(lines)


@tool(
    "read_document",
    "Read a text, Markdown, PDF, Word, Excel, PowerPoint or image file from the "
    "allowed folders. PDF pages can be selected, and local OCR can be requested "
    "for images or scanned PDF pages.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "pages": {
                "type": "string",
                "description": "Optional pages such as '1-3' or '5'. Default all.",
            },
            "ocr": {
                "type": "boolean",
                "description": "Opt in to local OCR for pages without selectable text.",
            },
        },
        "required": ["path"],
    },
    category="files",
    untrusted_output=True,
)
def read_document(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists() or not path.is_file():
        return f"{path} does not exist."
    try:
        text = extract_text(
            path,
            pages=str(args.get("pages", "") or ""),
            allow_ocr=bool(args.get("ocr", False)),
        )
    except DocumentError as exc:
        return str(exc)
    except Exception as exc:
        return f"I could not read {path.name}: {exc}"
    text = text.strip()
    if len(text) > 20000:
        text = text[:20000] + "\n… (truncated)"
    return f"{path.name}:\n\n{text}"


@tool(
    "index_document",
    "Read a supported document and add its pages to the local searchable index. "
    "Runs entirely on this laptop. Local OCR is opt-in.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "ocr": {
                "type": "boolean",
                "description": "Opt in to local OCR for scanned pages.",
            },
        },
        "required": ["path"],
    },
    category="files",
    repeatable=False,
)
def index_document(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    try:
        result = index_local_document(
            ctx.store, path, allow_ocr=bool(args.get("ocr", False))
        )
    except DocumentError as exc:
        raise ToolError(str(exc)) from exc
    except Exception as exc:
        raise ToolError(f"I could not index {path.name}: {exc}") from exc
    ctx.refresh("files")
    note = f" Note: {result['warning']}" if result.get("warning") else ""
    return (
        f"Indexed {result['title']}: {result['pages']} page(s), "
        f"{result['chunks']} searchable section(s).{note}"
    )


@tool(
    "search_documents",
    "Search the local document index by words. Returns document names, page "
    "numbers and short excerpts.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        },
        "required": ["query"],
    },
    category="files",
    untrusted_output=True,
)
def search_documents(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "What words should I look for in the indexed documents?"
    limit = max(1, min(20, int(args.get("limit", 10) or 10)))
    rows = ctx.store.search_documents(query, limit)
    if not rows:
        return (
            "No indexed document matches those words. Index a document on the "
            "Files screen first."
        )
    return "\n\n".join(
        f"• {row['title']} — page {row['page']}\n  {row['snippet']}\n  {row['path']}"
        for row in rows
    )


@tool(
    "list_documents",
    "List documents that have been indexed for local search.",
    {"type": "object", "properties": {}, "required": []},
    category="files",
)
def list_documents(args: dict, ctx: ToolContext) -> str:
    rows = ctx.store.list_documents(50)
    if not rows:
        return "No documents are indexed yet."
    return "\n".join(
        f"• {row['title']} — {row['pages']} page(s), "
        f"{row['chunk_count']} section(s) — {row['path']}"
        for row in rows
    )


@tool(
    "recent_files",
    "List the most recently changed files in Downloads, Desktop or Documents.",
    {
        "type": "object",
        "properties": {
            "folder": {
                "type": "string",
                "enum": ["Downloads", "Desktop", "Documents"],
            },
            "limit": {"type": "integer"},
        },
        "required": [],
    },
    category="files",
    untrusted_output=True,
)
def recent_files(args: dict, ctx: ToolContext) -> str:
    folder_name = str(args.get("folder", "Downloads")).title()
    limit = max(1, min(30, int(args.get("limit", 10) or 10)))
    root = {
        "Downloads": downloads(),
        "Desktop": desktop(),
        "Documents": documents(),
    }.get(folder_name, downloads())
    if not root.exists():
        return f"{root} does not exist."
    files = []
    for path in root.iterdir():
        if path.is_file():
            try:
                files.append((path.stat().st_mtime, path))
            except OSError:
                continue
    files.sort(reverse=True)
    if not files:
        return f"{folder_name} is empty."
    lines = [f"Recent files in {folder_name}:"]
    for mtime, path in files[:limit]:
        stamp = datetime.fromtimestamp(mtime).strftime("%b %d, %H:%M")
        lines.append(f"• {path.name}  ({stamp})")
    return "\n".join(lines)


@tool(
    "write_note",
    "Save a note as a markdown file in Documents\\Snugger\\Notes and in Snugger's notes.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "body": {"type": "string"},
        },
        "required": ["title", "body"],
    },
    category="files",
    confirm_detail=_describe_note,
    repeatable=False,
)
def write_note(args: dict, ctx: ToolContext) -> str:
    title = str(args.get("title", "Note")).strip() or "Note"
    body = str(args.get("body", "")).strip()
    safe_title = re.sub(r'[<>:"/\\|?*]+', "-", title).strip(" .-") or "Note"
    stamp = datetime.now().strftime("%Y-%m-%d")
    path = resolve_write_path(f"Notes/{stamp} {safe_title}.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
    ctx.store.add_note(title, body)
    ctx.refresh("notes")
    return f"Saved the note to {path}."


def _copy_text(text: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32clipboard

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


@tool(
    "open_file",
    "Open a photo, video, document or other file in its normal Windows app. "
    "Programs and scripts ask for permission first.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    risk=Risk.SAFE,
    category="files",
)
def open_file(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists() or not path.is_file():
        raise ToolError(f"{path} does not exist, so nothing was opened.")
    if path.suffix.lower() in EXECUTABLE_SUFFIXES and not ctx.config.get(
        "allow_open_programs", False
    ):
        raise ToolError(
            "I did not open that program. You can open it yourself from the Files "
            "screen or File Explorer."
        )
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except OSError as exc:
        raise ToolError(f"Windows could not open {path.name}: {exc}") from exc
    return f"Opened {path.name}."


@tool(
    "show_in_folder",
    "Show a file in Windows File Explorer with the file selected.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    category="files",
)
def show_in_folder(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists():
        raise ToolError(f"{path} does not exist.")
    try:
        subprocess.Popen(["explorer.exe", f"/select,{path}"])
    except OSError as exc:
        raise ToolError(f"File Explorer did not open: {exc}") from exc
    return f"Showing {path.name} in File Explorer."


@tool(
    "copy_file_path",
    "Copy a file's full path to the Windows clipboard so it can be pasted into "
    "a message, email or form.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    category="files",
    action_label="copy a file path to the clipboard",
)
def copy_file_path(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists():
        raise ToolError(f"{path} does not exist.")
    if _copy_text(str(path)):
        return f"Copied the path for {path.name} to the clipboard."
    return f"The clipboard was unavailable. The path is {path}."


def _describe_organise(args: dict) -> str:
    source = str(args.get("path", "")).strip()
    folder = _share_folder(args)
    destination = documents() / "Snugger" / "Organised"
    if folder:
        destination = destination / folder
    return (
        f"Move:\n{source}\n\nTo:\n{destination}\n\n"
        "Snugger never overwrites an existing file; it adds a timestamped name if "
        "needed. The original location will no longer contain the file."
    )


@tool(
    "organise_file",
    "Move one file into Documents\\Snugger\\Organised, optionally inside a named "
    "subfolder. Never overwrites an existing file and asks first.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "folder": {
                "type": "string",
                "description": "Optional subfolder, such as Receipts or Work.",
            },
        },
        "required": ["path"],
    },
    risk=Risk.ASK,
    category="files",
    action_label="move a file into the Organised folder",
    confirm_detail=_describe_organise,
    repeatable=False,
)
def organise_file(args: dict, ctx: ToolContext) -> str:
    source = resolve_read_path(str(args.get("path", "")))
    if not source.exists() or not source.is_file():
        raise ToolError(f"{source} does not exist, so nothing was moved.")
    folder = _share_folder(args)
    target_dir = resolve_write_path(
        Path("Organised") / folder if folder else "Organised"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / source.name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = target_dir / f"{source.stem} ({stamp}){source.suffix}"
    try:
        shutil.move(str(source), str(target))
    except OSError as exc:
        raise ToolError(f"I could not move that file: {exc}") from exc
    return f"Moved {source.name} to {target}."


@tool(
    "prepare_share_copy",
    "Put a copy of a file in Documents\\Snugger\\Shared, ready to hand to someone "
    "or attach to a message. Never overwrites an existing copy.",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "folder": {
                "type": "string",
                "description": "Optional subfolder inside the Shared folder.",
            },
        },
        "required": ["path"],
    },
    category="files",
    action_label="make a shareable copy of a file",
    confirm_detail=_describe_share,
    repeatable=False,
)
def prepare_share_copy(args: dict, ctx: ToolContext) -> str:
    source = resolve_read_path(str(args.get("path", "")))
    if not source.exists() or not source.is_file():
        raise ToolError(f"{source} does not exist, so no copy was made.")
    folder = _share_folder(args)
    target_dir = resolve_write_path(Path("Shared") / folder if folder else "Shared")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / source.name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = target_dir / f"{source.stem} ({stamp}){source.suffix}"
    try:
        shutil.copy2(source, target)
    except OSError as exc:
        raise ToolError(f"I could not copy that file: {exc}") from exc
    return (
        f"Made a shareable copy at {target}. Open the Files screen to show it, "
        "copy its path, or paste it into a message."
    )


@tool(
    "recent_media",
    "List recent photos, videos or documents from Pictures, Videos, Downloads, "
    "Desktop and Documents.",
    {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": ["photo", "video", "file", "all"],
                "description": "What to list. Default all.",
            },
            "query": {"type": "string", "description": "Words in the file name."},
            "limit": {"type": "integer"},
        },
        "required": [],
    },
    category="files",
)
def recent_media_tool(args: dict, ctx: ToolContext) -> str:
    kind = str(args.get("kind", "all")).lower()
    query = str(args.get("query", "")).strip()
    limit = max(1, min(40, int(args.get("limit", 12) or 12)))
    items = recent_media(kind, limit, query)
    if not items:
        if query:
            return f"No {kind} files matching {query!r}."
        return f"No {kind} files found in the usual folders."
    lines = [f"Recent {kind} files:"]
    for item in items:
        lines.append(
            f"• {item.name} — {human_size(item.size)}, modified "
            f"{item.modified_label} — {item.path}"
        )
    return "\n".join(lines)

