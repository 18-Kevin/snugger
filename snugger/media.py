"""Recent photos, videos and documents, without opening a file browser.

The Files screen is a view over the folders a person already uses. Nothing is
copied or uploaded. The same small scanner is used by local search, so both
surfaces always agree on what is on disk.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .knownfolders import desktop, documents, downloads, pictures, videos

PHOTO_SUFFIXES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".webp",
    ".tif",
    ".tiff",
    ".heic",
    ".heif",
}
VIDEO_SUFFIXES = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".wmv",
    ".webm",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".3gp",
}
SKIP_FOLDERS = {
    "appdata",
    "application data",
    "local settings",
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "windows",
    "program files",
    "program files (x86)",
    "$recycle.bin",
    "system volume information",
}


@dataclass(frozen=True)
class MediaItem:
    path: Path
    kind: str
    size: int
    modified: float

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def modified_label(self) -> str:
        return datetime.fromtimestamp(self.modified).strftime("%b %d, %I:%M %p").replace(
            " 0", " "
        )

    @property
    def size_label(self) -> str:
        return human_size(self.size)


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    units = ("KB", "MB", "GB", "TB")
    value = float(size) / 1024.0
    index = 0
    while value >= 1024.0 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    return f"{value:.1f} {units[index]}"


def kind_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in PHOTO_SUFFIXES:
        return "photo"
    if suffix in VIDEO_SUFFIXES:
        return "video"
    return "file"


def roots_for(kind: str) -> list[Path]:
    if kind == "photo":
        return [pictures(), downloads(), desktop(), documents()]
    if kind == "video":
        return [videos(), downloads(), desktop(), documents()]
    if kind == "file":
        return [documents(), downloads(), desktop(), pictures(), videos()]
    return [pictures(), videos(), downloads(), desktop(), documents()]


def _walk(root: Path, *, max_depth: int, max_folders: int) -> list[Path]:
    found: list[Path] = []
    if not root.exists():
        return found
    base_depth = len(root.parts)
    folders = 0
    for folder, dirs, files in os.walk(root):
        folders += 1
        if folders > max_folders:
            break
        depth = len(Path(folder).parts) - base_depth
        if depth >= max_depth:
            dirs[:] = []
        dirs[:] = [
            name
            for name in dirs
            if name.lower() not in SKIP_FOLDERS and not name.startswith(".")
        ]
        for name in files:
            if name.startswith("~$"):
                continue
            found.append(Path(folder) / name)
    return found


def recent_media(
    kind: str = "all",
    limit: int = 60,
    query: str = "",
    *,
    max_depth: int = 4,
    max_folders: int = 900,
) -> list[MediaItem]:
    """Newest first items of one kind, optionally filtered by words in the name."""
    kind = kind if kind in {"all", "photo", "video", "file"} else "all"
    tokens = [token for token in re.split(r"\W+", query.lower()) if token]
    seen: set[str] = set()
    items: list[MediaItem] = []
    for root in roots_for(kind):
        for path in _walk(root, max_depth=max_depth, max_folders=max_folders):
            item_kind = kind_for(path)
            if kind != "all" and item_kind != kind:
                continue
            name = path.name.lower()
            if tokens and not all(token in name for token in tokens):
                continue
            key = str(path).lower()
            if key in seen:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size <= 0:
                continue
            seen.add(key)
            items.append(
                MediaItem(
                    path=path,
                    kind=item_kind,
                    size=stat.st_size,
                    modified=stat.st_mtime,
                )
            )
    items.sort(key=lambda item: item.modified, reverse=True)
    return items[: max(1, limit)]


def counts(items: list[MediaItem]) -> dict[str, int]:
    totals = {"photo": 0, "video": 0, "file": 0}
    for item in items:
        totals[item.kind] = totals.get(item.kind, 0) + 1
    return totals
