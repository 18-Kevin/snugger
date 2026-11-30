"""Searching and reading documents, and writing notes in a safe folder."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from ..knownfolders import desktop, documents, downloads
from ..safety import resolve_read_path, resolve_write_path
from .base import ToolContext, tool

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log", ".py", ".ini", ".yaml", ".yml"}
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


def _human_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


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
            size = _human_size(path.stat().st_size)
        except OSError:
            size = "?"
        lines.append(f"• {path}  ({size})")
    return "\n".join(lines)


@tool(
    "read_document",
    "Read a text, markdown, PDF, Word or Excel file from the allowed folders. "
    "Returns the first part of the content.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    },
    category="files",
)
def read_document(args: dict, ctx: ToolContext) -> str:
    path = resolve_read_path(str(args.get("path", "")))
    if not path.exists() or not path.is_file():
        return f"{path} does not exist."
    if path.stat().st_size > 12 * 1024 * 1024:
        return "That file is larger than 12 MB, so I did not open it."

    suffix = path.suffix.lower()
    text = ""
    if suffix in TEXT_SUFFIXES:
        text = path.read_text(encoding="utf-8", errors="replace")
    elif suffix == ".pdf":
        from PyPDF2 import PdfReader

        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages[:20]:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts)
    elif suffix == ".docx":
        import docx

        document = docx.Document(str(path))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    elif suffix in {".xlsx", ".xlsm"}:
        import openpyxl

        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        rows: list[str] = []
        for sheet in workbook.worksheets[:3]:
            rows.append(f"[{sheet.title}]")
            for row in sheet.iter_rows(min_row=1, max_row=80, values_only=True):
                cells = [str(cell) for cell in row if cell is not None]
                if cells:
                    rows.append(" | ".join(cells))
        text = "\n".join(rows)
    else:
        return f"I cannot read {suffix} files. I can read text, PDF, Word and Excel files."

    text = text.strip()
    if not text:
        return f"{path.name} is empty."
    if len(text) > 12000:
        text = text[:12000] + "\n… (truncated)"
    return f"{path.name}:\n\n{text}"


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
