"""Build a small, redacted support bundle.

The bundle is for troubleshooting, not for backups. It contains versions,
paths, safe settings, table counts and a short tail of the log. It never reads
the secrets file, the settings file, the database rows, mail, conversations or
saved facts. Text is redacted before it is written, and the person chooses the
file name, so nothing leaves the laptop by itself.
"""

from __future__ import annotations

import importlib.metadata
import os
import platform
import re
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .paths import (
    CRASH_FILE,
    DATABASE_FILE,
    DATA_DIR,
    IS_FROZEN,
    LOG_FILE,
    PROFILE,
)

_MAX_LOG_CHARS = 200_000
_SAFE_SETTINGS = (
    "theme",
    "answer_depth",
    "llm_provider",
    "cloud_enabled",
    "network_mode",
    "wake_enabled",
    "wake_sensitivity",
    "live_transcription",
    "voice_followup",
    "show_floating_assistant",
    "speak_replies",
    "voice",
    "voice_style",
    "stt_model",
    "memory_enabled",
    "memory_cloud_enabled",
    "confirm_actions",
    "allow_provider_fallback",
    "stream_replies",
    "show_reply_meta",
    "autostart",
    "close_to_tray",
    "onboarding_done",
)
_COUNT_TABLES = (
    "tasks",
    "events",
    "notes",
    "memories",
    "conversations",
    "messages",
    "mail",
    "activity",
    "documents",
    "document_chunks",
)
_PATTERNS = (
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), "[gemini-key]"),
    (re.compile(r"sk-or-v1-[0-9A-Za-z]{20,}"), "[openrouter-key]"),
    (re.compile(r"sk-[0-9A-Za-z_-]{20,}"), "[api-key]"),
    (re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"), "[github-token]"),
    (re.compile(r"github_pat_[0-9A-Za-z_]{20,}"), "[github-token]"),
    (re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"), "[slack-token]"),
    (re.compile(r"(?i)(authorization:\s*bearer\s+)\S+"), r"\1[token]"),
    (re.compile(r"(?i)\b(api[_-]?key|token|password)\s*[:=]\s*\S+"), r"\1=[redacted]"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "[private-key]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"(?i)([A-Z]:\\Users\\)[^\\\s]+"), r"\1<user>"),
)


def redact(text: str) -> str:
    """Remove the credential and identity patterns a log can accidentally hold."""
    cleaned = str(text or "")
    home = str(Path.home())
    if home:
        cleaned = cleaned.replace(home, "<user home>")
    for pattern, replacement in _PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _tail(path: Path, limit: int = _MAX_LOG_CHARS) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            raw = handle.read()
    except OSError as exc:
        return f"Could not read {path.name}: {exc}"
    return raw.decode("utf-8", errors="replace")


def installed_packages() -> list[tuple[str, str]]:
    packages: dict[str, str] = {}
    for distribution in importlib.metadata.distributions():
        name = str(distribution.metadata.get("Name") or "").strip()
        if not name:
            continue
        packages[name] = str(distribution.version or "")
    return sorted(packages.items(), key=lambda item: item[0].lower())


def safe_settings(config) -> dict:
    """Only the settings that describe behaviour, never identity or secrets."""
    values: dict[str, object] = {}
    if config is None:
        return values
    for key in _SAFE_SETTINGS:
        try:
            values[key] = config.get(key)
        except Exception:
            continue
    return values


def database_counts(db_path: Path = DATABASE_FILE) -> dict[str, int]:
    """Read-only counts, so a running app is not disturbed and no row leaks."""
    path = Path(db_path)
    if not path.exists():
        return {}
    counts: dict[str, int] = {}
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=2.0)
    except sqlite3.Error:
        return counts
    try:
        for table in _COUNT_TABLES:
            try:
                row = connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()
            except sqlite3.Error:
                continue
            counts[table] = int(row[0]) if row else 0
    finally:
        connection.close()
    return counts


def summary_text(
    config=None,
    *,
    db_path: Path = DATABASE_FILE,
    now: datetime | None = None,
) -> str:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    lines = [
        "Snugger diagnostics",
        "",
        f"Generated: {stamp.isoformat(timespec='seconds')}",
        f"Version: {__version__}",
        f"Build: {'installed' if IS_FROZEN else 'source'}",
        f"Profile: {PROFILE}",
        f"Executable: {sys.executable}",
        f"Python: {platform.python_version()} ({platform.python_implementation()})",
        f"Operating system: {platform.platform()}",
        f"Architecture: {platform.machine()}",
        f"Processor: {platform.processor() or 'unknown'}",
        f"Data folder: {DATA_DIR}",
        f"Database: {db_path}",
    ]
    counts = database_counts(db_path)
    if counts:
        lines.append("")
        lines.append("Local data (counts only):")
        for table, count in counts.items():
            lines.append(f"  {table}: {count}")
    values = safe_settings(config)
    if values:
        lines.append("")
        lines.append("Behaviour settings:")
        for key, value in values.items():
            lines.append(f"  {key}: {value}")
    lines.extend(
        [
            "",
            "This bundle does not include settings files, the database, mail,",
            "conversations, saved facts or encrypted secrets. Paths, names and",
            "credential-shaped text in the log are redacted. Review it before",
            "sharing; a log can still contain personal detail.",
            "",
        ]
    )
    return redact("\n".join(lines))


def packages_text(packages: list[tuple[str, str]] | None = None) -> str:
    rows = installed_packages() if packages is None else list(packages)
    return "\n".join(f"{name}=={version}" for name, version in rows) + "\n"


def write_bundle(destination: Path, members: dict[str, str]) -> Path:
    """Write a deterministic zip of text members, rejecting unsafe names."""
    target = Path(destination)
    if target.suffix.lower() != ".zip":
        target = target.with_suffix(".zip")
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name, body in members.items():
            safe = Path(name).name
            if not safe or safe in {".", ".."}:
                raise ValueError(f"unsafe diagnostics member: {name!r}")
            archive.writestr(safe, str(body))
    return target


def collect_diagnostics(
    destination: Path,
    config=None,
    *,
    db_path: Path = DATABASE_FILE,
    log_paths: list[Path] | None = None,
    packages: list[tuple[str, str]] | None = None,
    now: datetime | None = None,
) -> Path:
    paths = [LOG_FILE, CRASH_FILE] if log_paths is None else list(log_paths)
    logs = []
    for path in paths:
        candidate = Path(path)
        if not candidate.exists():
            continue
        logs.append(f"===== {candidate.name} (tail, redacted) =====\n")
        logs.append(redact(_tail(candidate)) + "\n")
    members = {
        "summary.txt": summary_text(config, db_path=db_path, now=now),
        "packages.txt": packages_text(packages),
        "log-tail.txt": "".join(logs) or "No log files were present.\n",
    }
    return write_bundle(destination, members)
