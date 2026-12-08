"""Settings and secrets.

Settings are readable JSON. Anything sensitive is encrypted with the Windows
Data Protection API, which ties the ciphertext to this Windows account. The
plaintext key never touches disk and is never written to a log.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .logging_setup import get_logger
from .paths import CONFIG_DIR, SECRETS_FILE, SETTINGS_FILE, ensure_dirs

log = get_logger("snugger.config")

DEFAULTS: dict[str, Any] = {
    "assistant_name": "Snugger",
    "user_name": "",
    "city": "",
    "wake_word": "hey snugger",
    "wake_enabled": True,
    # high | balanced | strict. High lowers the speech threshold.
    "wake_sensitivity": "balanced",
    # Remove steady fan/desk noise locally before speech recognition.
    "noise_suppression": True,
    # Show a partial transcript while the person is still speaking.
    "live_transcription": True,
    # After a spoken answer, listen again without the wake phrase.
    "voice_followup": False,
    "show_floating_assistant": False,
    "show_mascot": True,
    "speak_replies": True,
    "voice": "en_GB-alba-medium",
    "voice_label": "Alba",
    "voice_style": "signature",
    "voice_rate": 1.0,
    # Empty means the Windows default. Populated when the public build lists
    # the installed SAPI voices instead of Piper characters.
    "sapi_voice": "",
    "stt_model": "base.en",
    "wake_model": "base.en",
    "llm_provider": "auto",
    "llm_model": "gemini-3.5-flash-lite",
    "gemini_last_good_model": "",
    "openai_model": "gpt-4.1-mini",
    "anthropic_model": "claude-sonnet-4-20250514",
    "openrouter_model": "openai/gpt-4.1-mini",
    "xai_model": "grok-4",
    "deepseek_model": "deepseek-chat",
    "mistral_model": "mistral-large-latest",
    "groq_model": "llama-3.3-70b-versatile",
    # Empty until the person explicitly saves a local model. The default base
    # URL alone should not make an unreachable Ollama server look connected.
    "ollama_model": "",
    "custom_model": "",
    "openai_base_url": "https://api.openai.com/v1",
    "anthropic_base_url": "https://api.anthropic.com/v1",
    "openrouter_base_url": "https://openrouter.ai/api/v1",
    "xai_base_url": "https://api.x.ai/v1",
    "deepseek_base_url": "https://api.deepseek.com/v1",
    "mistral_base_url": "https://api.mistral.ai/v1",
    "groq_base_url": "https://api.groq.com/openai/v1",
    "ollama_base_url": "http://localhost:11434/v1",
    "custom_base_url": "",
    "email_address": "",
    "email_host": "imap.gmail.com",
    "email_port": 993,
    "email_folder": "INBOX",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 587,
    "allow_send_email": False,
    "allow_close_apps": False,
    "autostart": False,
    "close_to_tray": True,
    "onboarding_done": False,
    "input_device": "",
    "output_device": "",
    "theme": "paper",
    "temperature": 0.6,
    # detailed | balanced | concise | adaptive
    "answer_depth": "detailed",
    # 0 means "choose from the answer depth". A positive value is a ceiling.
    "max_output_tokens": 0,
    # auto | none | low | medium | high; only sent to models that support it.
    "reasoning_effort": "auto",
    # chat | responses. The Responses API is OpenAI's recommended endpoint.
    "openai_api": "chat",
    # Show the actual answering model, token count, latency and estimated cost.
    "show_reply_meta": True,
    "stream_replies": True,
    # Saved facts are added only when their words overlap the request. The
    # second switch keeps those facts out of every request that could reach a
    # hosted provider, even if automatic routing picks one.
    "memory_enabled": True,
    "memory_cloud_enabled": True,
    # sensitive | all — "all" asks before every tool call, including reads.
    "confirm_actions": "sensitive",
    # When off, Snugger refuses to send anything to a hosted AI provider and
    # can still work with a local model. Kept for older settings files.
    "cloud_enabled": True,
    # cloud | private | offline. Empty means "derive from cloud_enabled" so a
    # settings file written before 1.1 behaves exactly as it did.
    "network_mode": "",
    # A pinned provider is never swapped silently. This has to be turned on
    # explicitly because a fallback sends the same conversation elsewhere.
    "allow_provider_fallback": False,
    # A retry after an uncertain response must not repeat a completed action.
    "prevent_duplicate_actions": True,
    "duplicate_action_window_seconds": 300,
    # Deep tasks coordinate several specialist agents. These are hard bounds,
    # not targets: they keep a run from looping or quietly spending without end.
    "mission_max_tasks": 6,
    "mission_max_calls": 24,
    "mission_parallel": True,
}

_ENV_SECRETS = {
    "gemini_api_key": "GEMINI_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "openrouter_api_key": "OPENROUTER_API_KEY",
    "xai_api_key": "XAI_API_KEY",
    "deepseek_api_key": "DEEPSEEK_API_KEY",
    "mistral_api_key": "MISTRAL_API_KEY",
    "groq_api_key": "GROQ_API_KEY",
    "custom_api_key": "CUSTOM_API_KEY",
    "ollama_api_key": "OLLAMA_API_KEY",
    "email_password": "SNUGGER_EMAIL_PASSWORD",
    "smtp_password": "SNUGGER_SMTP_PASSWORD",
    "twilio_account_sid": "TWILIO_ACCOUNT_SID",
    "twilio_auth_token": "TWILIO_AUTH_TOKEN",
    "twilio_number": "TWILIO_NUMBER",
    "phone_number": "SNUGGER_PHONE_NUMBER",
}

_MAGIC = b"SNG1"


def _protect(raw: bytes) -> bytes:
    if sys.platform != "win32":
        raise RuntimeError("Snugger stores secrets with Windows DPAPI only.")
    import win32crypt

    return win32crypt.CryptProtectData(
        raw, "Snugger local secrets", None, None, None, 0
    )


def _unprotect(blob: bytes) -> bytes:
    import win32crypt

    return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1]


class Config:
    def __init__(
        self,
        config_dir: Path | None = None,
        data_dir: Path | None = None,
    ) -> None:
        self.config_dir = Path(config_dir) if config_dir else CONFIG_DIR
        self.data_dir = Path(data_dir) if data_dir else None
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.config_dir / SETTINGS_FILE.name
        self.secrets_path = self.config_dir / SECRETS_FILE.name
        self._lock = threading.RLock()
        self._settings: dict[str, Any] = dict(DEFAULTS)
        self._secrets: dict[str, str] = {}
        self._load_settings()
        self._load_secrets()

    # ------------------------------------------------------------------ files

    def _load_settings(self) -> None:
        if not self.settings_path.exists():
            return
        try:
            loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._settings.update(loaded)
        except Exception as exc:
            log.warning("Could not read settings (%s); starting fresh.", exc)
            try:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                self.settings_path.replace(
                    self.settings_path.with_suffix(f".broken-{stamp}.json")
                )
            except OSError:
                pass

    def _load_secrets(self) -> None:
        if not self.secrets_path.exists():
            return
        try:
            blob = self.secrets_path.read_bytes()
            if not blob.startswith(_MAGIC):
                raise ValueError("unknown secret file format")
            raw = _unprotect(blob[len(_MAGIC) :])
            loaded = json.loads(raw.decode("utf-8"))
            if isinstance(loaded, dict):
                self._secrets = {
                    str(k): str(v) for k, v in loaded.items() if v is not None
                }
        except Exception as exc:
            log.warning("Could not unlock saved secrets: %s", exc)

    def save(self) -> None:
        with self._lock:
            ensure_dirs()
            self.config_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.settings_path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(self._settings, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            tmp.replace(self.settings_path)

    def _save_secrets(self) -> None:
        if not self._secrets:
            try:
                self.secrets_path.unlink(missing_ok=True)
            except OSError:
                pass
            return
        raw = json.dumps(self._secrets, ensure_ascii=False).encode("utf-8")
        protected = _protect(raw)
        self.config_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.secrets_path.with_suffix(".dat.tmp")
        tmp.write_bytes(_MAGIC + protected)
        tmp.replace(self.secrets_path)

    # --------------------------------------------------------------- settings

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._settings.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any, save: bool = True) -> None:
        with self._lock:
            self._settings[key] = value
        if save:
            self.save()

    def update(self, values: dict[str, Any], save: bool = True) -> None:
        with self._lock:
            self._settings.update(values)
        if save:
            self.save()

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._settings)

    # ---------------------------------------------------------------- secrets

    def secret(self, name: str, default: str = "") -> str:
        env_name = _ENV_SECRETS.get(name)
        if env_name:
            env_value = os.environ.get(env_name, "").strip()
            if env_value:
                return env_value
        with self._lock:
            return self._secrets.get(name, default)

    def set_secret(self, name: str, value: str) -> None:
        value = (value or "").strip()
        with self._lock:
            if value:
                self._secrets[name] = value
            else:
                self._secrets.pop(name, None)
            self._save_secrets()

    def clear_secret(self, name: str) -> None:
        self.set_secret(name, "")

    def has_secret(self, name: str) -> bool:
        return bool(self.secret(name))

    def masked_secret(self, name: str) -> str:
        value = self.secret(name)
        if not value:
            return ""
        if len(value) <= 4:
            return "••••"
        return "••••••••" + value[-4:]

    def export_redacted(self) -> dict[str, Any]:
        data = self.as_dict()
        data["secrets"] = {name: ("set" if self.has_secret(name) else "unset") for name in _ENV_SECRETS}
        return data


def load_config() -> Config:
    return Config()
