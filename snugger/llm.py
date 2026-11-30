"""Thin Gemini wrapper. One place for models, retries and tool declarations."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import types

from .config import Config
from .logging_setup import get_logger

log = get_logger("snugger.llm")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.1-flash-lite",
]


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str = ""
    calls: list[dict[str, Any]] = field(default_factory=list)
    content: Any = None
    model: str = ""
    error: str = ""


class GeminiLLM:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._client: genai.Client | None = None
        self._preferred: str | None = None
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._client = None
            self._preferred = None

    def _client_for_key(self) -> genai.Client:
        key = self.config.secret("gemini_api_key") or os.environ.get(
            "GEMINI_API_KEY", ""
        ).strip()
        if not key:
            raise LLMError(
                "No Gemini key is saved. Open Settings → Intelligence and paste one, "
                "or set GEMINI_API_KEY."
            )
        with self._lock:
            if self._client is None:
                # A desktop reply should fail over quickly. The SDK otherwise
                # retries a busy model for several minutes before raising.
                self._client = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(
                        timeout=10_000,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            return self._client

    def _models(self) -> list[str]:
        chosen = str(self.config.get("llm_model", DEFAULT_MODEL)).strip()
        models: list[str] = []
        candidates = ([self._preferred] if self._preferred else []) + [
            chosen
        ] + FALLBACK_MODELS
        for name in candidates:
            if name and name not in models:
                models.append(name)
        return models

    def generate(
        self,
        contents: list[Any],
        system_instruction: str,
        declarations: list[dict[str, Any]],
        temperature: float | None = None,
    ) -> LLMResult:
        try:
            client = self._client_for_key()
        except LLMError as exc:
            return LLMResult(error=str(exc))

        tools = None
        if declarations:
            declarations_obj = [
                types.FunctionDeclaration(
                    name=item["name"],
                    description=item["description"],
                    parameters_json_schema=item["parameters"],
                )
                for item in declarations
            ]
            tools = [types.Tool(function_declarations=declarations_obj)]

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=(
                float(self.config.get("temperature", 0.6))
                if temperature is None
                else temperature
            ),
            tools=tools,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
        )

        errors: list[str] = []
        for model in self._models():
            try:
                response = client.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except Exception as exc:
                message = str(exc)
                errors.append(f"{model}: {message[:300]}")
                lowered = message.lower()
                if any(
                    token in lowered
                    for token in (
                        "api key not valid",
                        "api_key_invalid",
                        "permission denied",
                        "unauthenticated",
                    )
                ):
                    return LLMResult(
                        error=(
                            "Gemini rejected the saved key. Check it in "
                            "Settings → Intelligence."
                        )
                    )
                continue

            text_parts: list[str] = []
            calls: list[dict[str, Any]] = []
            content = None
            if response.candidates:
                content = response.candidates[0].content
                for part in content.parts or []:
                    part_text = getattr(part, "text", None)
                    if part_text:
                        text_parts.append(part_text)
                    call = getattr(part, "function_call", None)
                    if call is not None:
                        calls.append(
                            {
                                "name": call.name,
                                "args": dict(call.args or {}),
                                "id": getattr(call, "id", None),
                            }
                        )
            self._preferred = model
            return LLMResult(
                text="".join(text_parts).strip(),
                calls=calls,
                content=content,
                model=model,
            )

        log.warning("All Gemini models failed: %s", " | ".join(errors))
        return LLMResult(
            error=(
                "I could not reach Gemini. Check the internet connection, then try "
                "again. If it keeps happening, check the key and model in Settings."
            )
        )
