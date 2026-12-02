"""The permission layer between the model and the laptop.

Rules, in order:
  * Some actions are always blocked (arbitrary shell commands, credential files).
  * Some actions need a visible yes from the person at the keyboard.
  * File reads stay inside the usual user folders. Writes stay in Snugger's
    own folders or Documents/Snugger.
  * Every tool call is written to the activity log.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any, Callable

from .config import Config
from .knownfolders import desktop, documents, downloads, music, pictures, videos
from .logging_setup import get_logger
from .paths import DATA_DIR
from .store import Store

log = get_logger("snugger.safety")


class Risk(IntEnum):
    SAFE = 0
    ASK = 1
    BLOCKED = 2


class SafetyError(PermissionError):
    pass


HOME = Path.home().resolve()
_READ_BASE = [
    documents(),
    desktop(),
    downloads(),
    pictures(),
    videos(),
    music(),
    DATA_DIR,
]
_WRITE_BASE = [
    documents() / "Snugger",
    DATA_DIR,
]
READ_ROOTS = [path.resolve() for path in _READ_BASE]
WRITE_ROOTS = [path.resolve() for path in _WRITE_BASE]
BLOCKED_PARTS = {
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".config",
    "appdata",
    "login data",
    "cookies",
    "web data",
    "ntuser.dat",
    "sam",
    "security",
    "system",
    "wallet.dat",
    "credentials",
    "client_secret",
    "token.json",
}
BLOCKED_SUFFIXES = {".pfx", ".p12", ".kdbx", ".key", ".pem", ".env"}
BLOCKED_FILES = {
    "api_keys.json",
    "secrets.json",
    "secrets.dat",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
    "cookies.sqlite",
}

SENSITIVE_ARG = re.compile(r"(pass(word)?|secret|token|api[_-]?key|auth)", re.I)


def _within(path: Path, roots: list[Path]) -> bool:
    for root in roots:
        try:
            if path == root or root in path.parents:
                return True
        except OSError:
            continue
    return False


def _check_parts(path: Path) -> None:
    lowered = [part.lower() for part in path.parts]
    for part in lowered:
        if part in BLOCKED_PARTS:
            raise SafetyError(f"That folder is off limits: {path}")
    name = path.name.lower()
    if name in BLOCKED_FILES or name == ".env" or name.startswith(".env."):
        raise SafetyError("Key and credential files cannot be opened by Snugger.")
    if path.suffix.lower() in BLOCKED_SUFFIXES:
        raise SafetyError("Key and credential files cannot be opened by Snugger.")


def resolve_read_path(raw: str | Path) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        first = path.parts[0].lower() if path.parts else ""
        known = {
            "desktop": desktop,
            "documents": documents,
            "downloads": downloads,
            "pictures": pictures,
            "music": music,
            "videos": videos,
        }
        if first in known:
            path = known[first]() / Path(*path.parts[1:])
        else:
            path = HOME / path
    path = path.resolve()
    _check_parts(path)
    if not _within(path, READ_ROOTS):
        raise SafetyError(
            "Snugger can only read from your Documents, Desktop, Downloads, "
            "Pictures, Videos, Music and its own data folder."
        )
    return path


def resolve_write_path(raw: str | Path) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = documents() / "Snugger" / path
    path = path.resolve()
    _check_parts(path)
    if not _within(path, WRITE_ROOTS):
        raise SafetyError(
            "Snugger writes only inside Documents\\Snugger and its own data folder."
        )
    return path


def redact_args(args: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in (args or {}).items():
        if SENSITIVE_ARG.search(str(key)):
            clean[key] = "••••"
        elif isinstance(value, str) and len(value) > 240:
            clean[key] = value[:240] + "…"
        else:
            clean[key] = value
    return clean


@dataclass
class Decision:
    allowed: bool
    reason: str = ""


class SafetyGate:
    def __init__(
        self,
        config: Config,
        store: Store,
        confirmer: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.confirmer = confirmer

    def set_confirmer(self, confirmer: Callable[[str, str], bool]) -> None:
        self.confirmer = confirmer

    def authorize(self, spec: Any, args: dict[str, Any]) -> Decision:
        name = getattr(spec, "name", "unknown")
        risk = getattr(spec, "risk", Risk.SAFE)

        if risk == Risk.BLOCKED:
            reason = "That action is disabled in Snugger's safety settings."
            self._audit(name, args, "blocked", reason)
            return Decision(False, reason)

        if name == "send_email" and not self.config.get("allow_send_email", False):
            reason = (
                "Sending mail is switched off. Turn it on in Settings → Permissions "
                "after checking the draft."
            )
            self._audit(name, args, "blocked", reason)
            return Decision(False, reason)

        if name == "close_window" and not self.config.get("allow_close_apps", False):
            reason = (
                "Closing windows is switched off. Turn it on in Settings → "
                "Permissions if you want me to do that."
            )
            self._audit(name, args, "blocked", reason)
            return Decision(False, reason)

        strict = str(self.config.get("confirm_actions", "sensitive")).lower() == "all"
        if risk == Risk.ASK or strict:
            if self.confirmer is None:
                reason = "This action needs confirmation, but no window is available."
                self._audit(name, args, "blocked", reason)
                return Decision(False, reason)
            action = getattr(spec, "action_label", name.replace("_", " "))
            title = f"Allow Snugger to {action}?"
            detail = self._detail(spec, args)
            if strict and risk != Risk.ASK:
                detail += "\n\nStrict confirmations are on: you will see this before every tool action."
            try:
                allowed = bool(self.confirmer(title, detail))
            except Exception as exc:
                log.warning("Confirmation failed: %s", exc)
                allowed = False
            if not allowed:
                reason = "You declined the action."
                self._audit(name, args, "denied", reason)
                return Decision(False, reason)

        self._audit(name, args, "allowed")
        return Decision(True)

    def _detail(self, spec: Any, args: dict[str, Any]) -> str:
        lines = [getattr(spec, "description", "")]
        clean = redact_args(args)
        if clean:
            lines.append("")
            for key, value in clean.items():
                text = str(value)
                if len(text) > 300:
                    text = text[:300] + "…"
                lines.append(f"{key}: {text}")
        lines.append("")
        lines.append("This will be recorded in the activity log.")
        return "\n".join(lines).strip()

    def _audit(self, name: str, args: dict[str, Any], result: str, reason: str = "") -> None:
        detail = f"{name} {redact_args(args)}"
        if reason:
            detail += f" — {reason}"
        try:
            self.store.log_activity(
                "tool", detail[:1200], "blocked" if result == "blocked" else result
            )
        except Exception:
            log.debug("Could not write activity log", exc_info=True)
