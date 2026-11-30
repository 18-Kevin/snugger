"""The real user folders, including OneDrive-redirected ones.

Windows lets people move Desktop, Documents and Pictures into OneDrive. Reading
``Path.home() / "Desktop"`` then quietly points at a folder that does not exist.
The shell knows the real locations, so ask it once and cache the answers.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def _known(name: str, fallback: Path) -> Path:
    if sys.platform == "win32":
        try:
            from win32com.shell import shell

            guid = getattr(shell, f"FOLDERID_{name}")
            value = shell.SHGetKnownFolderPath(guid, 0, None)
            if value:
                return Path(value).resolve()
        except Exception:
            pass
    return fallback.resolve()


def desktop() -> Path:
    return _known("Desktop", Path.home() / "Desktop")


def documents() -> Path:
    return _known("Documents", Path.home() / "Documents")


def downloads() -> Path:
    return _known("Downloads", Path.home() / "Downloads")


def pictures() -> Path:
    return _known("Pictures", Path.home() / "Pictures")


def music() -> Path:
    return _known("Music", Path.home() / "Music")


def videos() -> Path:
    return _known("Videos", Path.home() / "Videos")


def by_name(name: str) -> Path:
    return {
        "desktop": desktop,
        "documents": documents,
        "downloads": downloads,
        "pictures": pictures,
        "music": music,
        "videos": videos,
    }.get(name.lower(), lambda: Path.home() / name)()
