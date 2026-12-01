"""Where Snugger keeps its files.

Everything lives next to the project by default, which makes the app easy to
move and easy to inspect. Set SNUGGER_HOME to relocate the writable folders.
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
PROFILES_DIR = PROJECT_ROOT / "profiles"


def clean_profile_name(raw: str | None) -> str:
    """A profile is a folder name, so keep it to safe, predictable characters."""
    value = "".join(
        char for char in (raw or "main").strip().lower() if char.isalnum() or char in "-_"
    )
    return value or "main"


PROFILE = clean_profile_name(os.environ.get("SNUGGER_PROFILE", "main"))
_HOME = os.environ.get("SNUGGER_HOME")
if _HOME:
    _BASE = Path(_HOME).expanduser().resolve()
elif PROFILE == "main":
    _BASE = PROJECT_ROOT
else:
    _BASE = PROFILES_DIR / PROFILE

CONFIG_DIR = _BASE / "config"
DATA_DIR = _BASE / "data"
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"
VOICE_CACHE_DIR = CACHE_DIR / "voice"
DRAFT_DIR = DATA_DIR / "drafts"
NOTE_DIR = DATA_DIR / "notes"

ASSETS_DIR = PROJECT_ROOT / "assets"
VOICE_DIR = ASSETS_DIR / "voices"
ICON_PATH = ASSETS_DIR / "snugger.ico"
ICON_PNG = ASSETS_DIR / "snugger.png"

SETTINGS_FILE = CONFIG_DIR / "settings.json"
SECRETS_FILE = CONFIG_DIR / "secrets.dat"
DATABASE_FILE = DATA_DIR / "snugger.db"
LOCK_FILE = DATA_DIR / "snugger.lock"
LOG_FILE = LOG_DIR / "snugger.log"


def ensure_dirs() -> None:
    for folder in (
        CONFIG_DIR,
        DATA_DIR,
        LOG_DIR,
        CACHE_DIR,
        VOICE_CACHE_DIR,
        DRAFT_DIR,
        NOTE_DIR,
        ASSETS_DIR,
        VOICE_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)
