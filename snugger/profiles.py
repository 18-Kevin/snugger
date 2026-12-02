"""Separate, private data folders for different people using one install.

The owner keeps the original ``config`` and ``data`` folders. Another person
runs with ``--profile second`` and gets ``profiles/second/config`` and
``profiles/second/data`` instead, so nothing is shared by accident.
"""

from __future__ import annotations

import re
from pathlib import Path

from .paths import PROFILE, PROFILES_DIR, clean_profile_name


def profile_name() -> str:
    return PROFILE


def list_profiles() -> list[str]:
    names = {"main", PROFILE}
    if PROFILES_DIR.exists():
        for path in PROFILES_DIR.iterdir():
            if path.is_dir() and re.fullmatch(r"[a-z0-9_-]+", path.name):
                names.add(path.name)
    return sorted(names)


def create_profile(name: str) -> str:
    clean = clean_profile_name(name)
    if clean == "main":
        return clean
    target = PROFILES_DIR / clean
    for folder in ("config", "data/logs", "data/cache", "data/drafts", "data/notes"):
        (target / folder).mkdir(parents=True, exist_ok=True)
    return clean


def profile_label(name: str) -> str:
    return "Owner" if name == "main" else name.replace("_", " ").replace("-", " ").title()


def profile_path(name: str) -> Path:
    return PROFILES_DIR / clean_profile_name(name)
