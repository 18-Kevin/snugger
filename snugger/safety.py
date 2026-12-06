"""The permission layer between the model and the laptop.

Rules, in order:
  * Some actions are always blocked (arbitrary shell commands, credential files).
  * Some actions need a visible yes from the person at the keyboard.
  * File reads stay inside the usual user folders. Writes stay in Snugger's
    own folders or Documents/Snugger.
  * Every tool call and every outcome is written to the activity log.

Security is enforced here and in the tool registry. Model instructions can
explain the rules but can never grant permission.
"""

from __future__ import annotations

import json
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

# Argument names that must never be shown in a confirmation or written to the
# activity log. Content names such as "body" are intentionally not listed: the
# person has to see the full message before allowing a send.
SENSITIVE_ARG = re.compile(
    r"(pass(word|phrase)?|secret|token|api[_-]?key|auth(?:orization)?|"
    r"credential|cookie|private[_-]?key|client[_-]?secret)",
    re.I,
)

_INLINE_SECRETS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(
        r"(?i)([?&](?:api[_-]?key|key|token|access[_-]?token|password|secret)=)"
        r"[^&\s]+"
    ),
    re.compile(
        r"(?i)([\"'](?:api[_-]?key|access[_-]?token|password|secret)[\"']\s*:\s*)"
        r"[\"'][^\"']+[\"']"
    ),
    re.compile(r"(?i)(x-api-key\s*:\s*)[^\s,;]+"),
]

_CONTENT_KEYS = {"body", "message", "content", "text", "notes", "query"}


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


def redact_text(text: str) -> str:
    """Remove key-shaped strings from free text before it is shown or logged."""
    cleaned = str(text)
    for pattern in _INLINE_SECRETS:
        cleaned = pattern.sub("••••", cleaned)
    return cleaned


def _clean_value(key: str, value: Any, max_length: int | None) -> Any:
    if SENSITIVE_ARG.search(str(key)):
        return "••••"
    if isinstance(value, dict):
        return {
            str(child_key): _clean_value(str(child_key), child, max_length)
            for child_key, child in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_clean_value(str(key), item, max_length) for item in value]
    if isinstance(value, str):
        cleaned = redact_text(value)
        if max_length is not None and len(cleaned) > max_length:
            return cleaned[:max_length] + "…"
        return cleaned
    return value


def redact_args(
    args: dict[str, Any], max_length: int | None = 240
) -> dict[str, Any]:
    """Return a log-safe copy of tool arguments.

    Secret-named values are replaced entirely. Key-shaped strings embedded in
    ordinary values are masked. ``max_length=None`` keeps full content for the
    confirmation dialog.
    """
    if not isinstance(args, dict):
        return {"value": redact_text(str(args))}
    return {
        str(key): _clean_value(str(key), value, max_length)
        for key, value in args.items()
    }


def summarize_args(args: dict[str, Any], total: int = 1100) -> str:
    """Compact, redacted arguments for the activity log."""
    clean = redact_args(args, max_length=240)
    for key, value in list(clean.items()):
        if isinstance(value, str) and key.lower() in _CONTENT_KEYS and len(value) > 140:
            original = (args or {}).get(key, value)
            clean[key] = f"{value[:140]}… ({len(str(original))} chars)"
    try:
        detail = json.dumps(clean, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        detail = repr(clean)
    if len(detail) > total:
        detail = detail[:total] + "…"
    return detail


def _format_confirmation_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, ensure_ascii=False, indent=2, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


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
                detail += (
                    "\n\nStrict confirmations are on: you see this before every "
                    "tool action, including reads."
                )
            try:
                allowed = bool(self.confirmer(title, detail))
            except Exception as exc:
                log.warning("Confirmation failed: %s", exc)
                allowed = False
            if not allowed:
                reason = "You declined the action."
                self._audit(name, args, "denied", reason)
                return Decision(False, reason)
            self._audit(name, args, "confirmed")

        return Decision(True)

    def _detail(self, spec: Any, args: dict[str, Any]) -> str:
        """Build the full, human-readable action the model proposed."""
        description = str(getattr(spec, "description", "") or "").strip()
        custom = getattr(spec, "confirm_detail", None)
        if callable(custom):
            try:
                body = str(custom(args))
            except Exception as exc:
                log.warning("Could not format confirmation: %s", exc)
                body = ""
            if body:
                lines = [description, "", redact_text(body)]
                lines.append("")
                lines.append(
                    "This exact action is enforced by Snugger and will be recorded "
                    "in the activity log."
                )
                return "\n".join(lines).strip()

        lines = [description] if description else []
        clean = redact_args(args, max_length=None)
        if clean:
            lines.append("")
            for key, value in clean.items():
                lines.append(f"{key.replace('_', ' ').capitalize()}:")
                lines.append(_format_confirmation_value(value))
                lines.append("")
        lines.append(
            "This will be recorded in the activity log. Nothing runs until you "
            "choose Allow."
        )
        return "\n".join(lines).strip()

    def record_outcome(
        self,
        spec: Any,
        args: dict[str, Any],
        status: str,
        message: str = "",
    ) -> None:
        """Log the actual result after a tool call, separate from permission."""
        name = getattr(spec, "name", "unknown_tool")
        detail = f"{name} {summarize_args(args)}"
        reason = re.sub(r"\s+", " ", redact_text(message or "")).strip()
        if reason:
            detail += f" — {reason[:240]}"
        self._audit(name, args, status, reason, include_args=False, detail=detail)

    def _audit(
        self,
        name: str,
        args: dict[str, Any],
        result: str,
        reason: str = "",
        *,
        include_args: bool = True,
        detail: str | None = None,
    ) -> None:
        if detail is None:
            detail = name
            if include_args:
                detail += f" {summarize_args(args)}"
            if reason:
                detail += f" — {redact_text(reason)}"
        try:
            self.store.log_activity("tool", detail[:1200], result)
        except Exception:
            log.debug("Could not write activity log", exc_info=True)
