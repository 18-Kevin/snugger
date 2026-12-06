"""Where Snugger keeps its files.

Source runs keep everything next to the project, which makes the app easy to
move and easy to inspect. An installed build keeps program files under
``%LOCALAPPDATA%\\Programs\\Snugger`` and user data under
``%LOCALAPPDATA%\\Snugger`` so an upgrade or uninstall never touches a task,
conversation, setting or key. Set ``SNUGGER_HOME`` to relocate the writable
folders for the current profile.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
# PyInstaller onedir puts bundled read-only resources next to the executable;
# _MEIPASS points at that folder. Source runs read them from the project root.
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
PORTABLE_ROOT_ENV = "SNUGGER_PORTABLE_ROOT"


def clean_profile_name(raw: str | None) -> str:
    """A profile is a folder name, so keep it to safe, predictable characters."""
    value = "".join(
        char for char in (raw or "main").strip().lower() if char.isalnum() or char in "-_"
    )
    return value or "main"


def local_appdata(env: dict[str, str] | None = None) -> Path:
    """The per-user local data folder, with a portable fallback."""
    values = os.environ if env is None else env
    raw = str(values.get("LOCALAPPDATA", "")).strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "AppData" / "Local"


def app_home(
    profile: str,
    *,
    frozen: bool = IS_FROZEN,
    env: dict[str, str] | None = None,
) -> Path:
    """Resolve the folder that holds ``config`` and ``data`` for a profile.

    Kept as a function (rather than module-level arithmetic only) so the
    installer, diagnostics and tests can ask the same question without
    importing the whole application.
    """
    values = os.environ if env is None else env
    profile = clean_profile_name(profile)
    raw = str(values.get("SNUGGER_HOME", "")).strip()
    if raw:
        return Path(raw).expanduser().resolve()
    root = _profile_root(frozen, values)
    return root if profile == "main" else root / "profiles" / profile


def _profile_root(frozen: bool, values: dict[str, str]) -> Path:
    portable = str(values.get(PORTABLE_ROOT_ENV, "")).strip()
    if portable:
        return Path(portable).expanduser().resolve()
    return local_appdata(values) / "Snugger" if frozen else PROJECT_ROOT


def profiles_dir(
    *,
    frozen: bool = IS_FROZEN,
    env: dict[str, str] | None = None,
) -> Path:
    """Where named profiles live.

    ``SNUGGER_HOME`` is an exact home for one profile, so the legacy
    project-relative profiles folder stays visible for source runs.
    """
    values = os.environ if env is None else env
    return _profile_root(frozen, values) / "profiles"


PROFILE = clean_profile_name(os.environ.get("SNUGGER_PROFILE", "main"))
PROFILES_DIR = profiles_dir()
_BASE = app_home(PROFILE)

CONFIG_DIR = _BASE / "config"
DATA_DIR = _BASE / "data"
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"
VOICE_CACHE_DIR = CACHE_DIR / "voice"
DRAFT_DIR = DATA_DIR / "drafts"
NOTE_DIR = DATA_DIR / "notes"

ASSETS_DIR = RESOURCE_ROOT / "assets"
# A frozen build cannot write into its own bundled resources. Piper voices
# therefore live with the rest of the per-user data when installed.
VOICE_DIR = DATA_DIR / "voices" if IS_FROZEN else ASSETS_DIR / "voices"
ICON_PATH = ASSETS_DIR / "snugger.ico"
ICON_PNG = ASSETS_DIR / "snugger.png"

SETTINGS_FILE = CONFIG_DIR / "settings.json"
SECRETS_FILE = CONFIG_DIR / "secrets.dat"
DATABASE_FILE = DATA_DIR / "snugger.db"
LOCK_FILE = DATA_DIR / "snugger.lock"
LOG_FILE = LOG_DIR / "snugger.log"
CRASH_FILE = LOG_DIR / "crash.log"


def ensure_dirs() -> None:
    writable = [
        CONFIG_DIR,
        DATA_DIR,
        LOG_DIR,
        CACHE_DIR,
        VOICE_CACHE_DIR,
        DRAFT_DIR,
        NOTE_DIR,
        VOICE_DIR,
    ]
    if not IS_FROZEN:
        # Source runs may generate or download assets into the project.
        writable.extend((ASSETS_DIR,))
    for folder in writable:
        folder.mkdir(parents=True, exist_ok=True)
