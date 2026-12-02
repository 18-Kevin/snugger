"""One conversation layer, several model providers.

Snugger should not make the person choose a website before they can think. The
router below tries the provider they picked, then the other keys they have
saved. Every adapter speaks the same small history format, so tools behave the
same whether the answer comes from Gemini, ChatGPT, Claude, OpenRouter, a local
Ollama model, or a compatible endpoint.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import requests
from google import genai
from google.genai import types

from .config import Config
from .logging_setup import get_logger

log = get_logger("snugger.llm")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_PROVIDER = "auto"
# Gemini capacity changes during the day. Keep a short list and remember the
# model that last answered, so a busy model does not cost time on every launch.
FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
]

PROVIDER_LABELS = {
    "gemini": "Gemini",
    "openai": "ChatGPT",
    "anthropic": "Claude",
    "openrouter": "OpenRouter",
    "ollama": "Local model",
    "custom": "Custom endpoint",
}

DEFAULT_MODELS = {
    "gemini": DEFAULT_MODEL,
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-sonnet-4-20250514",
    "openrouter": "openai/gpt-4.1-mini",
    "ollama": "llama3.2",
    "custom": "",
}

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
    "custom": "",
}

# A short, curated list for the Settings preset menu. The model field stays
# editable, and "Fetch models" asks the provider for the authoritative list.
MODEL_PRESETS = {
    "gemini": [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
    ],
    "openai": [
        "gpt-6.2-astra",
        "gpt-4.1-mini",
        "gpt-4.1",
    ],
    "anthropic": [
        "claude-sonnet-4-20250514",
        "claude-3-5-haiku-latest",
    ],
    "openrouter": [
        "openai/gpt-6.2-astra",
        "openai/gpt-4.1-mini",
        "anthropic/claude-sonnet-4",
    ],
    "ollama": [
        "llama3.2",
        "qwen3",
        "mistral",
    ],
    "custom": [],
}

PROVIDER_KEY_URLS = {
    "gemini": "https://aistudio.google.com/apikey",
    "openai": "https://platform.openai.com/api-keys",
    "anthropic": "https://console.anthropic.com/settings/keys",
    "openrouter": "https://openrouter.ai/keys",
    "ollama": "https://ollama.com/download",
    "custom": "",
}

SECRET_NAMES = {
    "gemini": "gemini_api_key",
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
    "openrouter": "openrouter_api_key",
    "ollama": "ollama_api_key",
    "custom": "custom_api_key",
}

ENV_NAMES = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "ollama": "OLLAMA_API_KEY",
    "custom": "CUSTOM_API_KEY",
}


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    # Gemini 3 attaches a thought signature to each function-call part. It has
    # to travel back unchanged on the next turn or the API rejects the call.
    thought_signature: bytes | None = None


@dataclass
class LLMResult:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    provider: str = ""
    error: str = ""

    @property
    def label(self) -> str:
        if not self.provider:
            return ""
        return f"{PROVIDER_LABELS.get(self.provider, self.provider)} · {self.model}"


# --------------------------------------------------------------------------- adapters


class GeminiAdapter:
    def __init__(self, key: str) -> None:
        self.client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=30_000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def generate(
        self,
        model: str,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        temperature: float,
    ) -> LLMResult:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            tools=(
                [
                    types.Tool(
                        function_declarations=[
                            types.FunctionDeclaration(
                                name=item["name"],
                                description=item["description"],
                                parameters_json_schema=item["parameters"],
                            )
                            for item in declarations
                        ]
                    )
                ]
                if declarations
                else None
            ),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
        )
        response = self.client.models.generate_content(
            model=model,
            contents=self._contents(history),
            config=config,
        )
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        if response.candidates:
            content = response.candidates[0].content
            for index, part in enumerate(content.parts or []):
                if getattr(part, "text", None):
                    text_parts.append(part.text)
                call = getattr(part, "function_call", None)
                if call is not None:
                    calls.append(
                        ToolCall(
                            id=str(getattr(call, "id", "") or f"{call.name}-{index}"),
                            name=str(call.name),
                            args=dict(call.args or {}),
                            thought_signature=getattr(part, "thought_signature", None),
                        )
                    )
        return LLMResult(
            text="".join(text_parts).strip(),
            calls=calls,
            model=model,
            provider="gemini",
        )

    @staticmethod
    def _contents(history: list[dict[str, Any]]) -> list[types.Content]:
        contents: list[types.Content] = []
        pending_tools: list[types.Part] = []

        def flush_tools() -> None:
            if pending_tools:
                contents.append(
                    types.Content(parts=list(pending_tools), role="user")
                )
                pending_tools.clear()

        for message in history:
            role = message.get("role")
            if role == "tool":
                pending_tools.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=str(message.get("call_id") or "") or None,
                            name=str(message.get("name") or "tool"),
                            response={
                                "result": str(message.get("text") or "")[:14000]
                            },
                        )
                    )
                )
                continue
            flush_tools()
            if role == "user":
                text = str(message.get("text") or "")
                if text:
                    contents.append(
                        types.Content(parts=[types.Part(text=text)], role="user")
                    )
            elif role == "assistant":
                parts: list[types.Part] = []
                text = str(message.get("text") or "")
                if text:
                    parts.append(types.Part(text=text))
                for call in message.get("calls") or []:
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                id=str(call.get("id") or "") or None,
                                name=str(call.get("name") or ""),
                                args=dict(call.get("args") or {}),
                            ),
                            thought_signature=call.get("thought_signature"),
                        )
                    )
                if parts:
                    contents.append(types.Content(parts=parts, role="model"))
        flush_tools()
        return contents


class OpenAIAdapter:
    """Chat Completions, used by OpenAI, OpenRouter, Ollama and custom servers."""

    def __init__(
        self,
        provider: str,
        base_url: str,
        key: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.key = key
        self.extra_headers = extra_headers or {}

    def generate(
        self,
        model: str,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        temperature: float,
    ) -> LLMResult:
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for message in history:
            role = message.get("role")
            if role == "tool":
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(message.get("call_id") or ""),
                        "content": str(message.get("text") or "")[:14000],
                    }
                )
            elif role == "assistant":
                item: dict[str, Any] = {
                    "role": "assistant",
                    "content": str(message.get("text") or "") or None,
                }
                calls = message.get("calls") or []
                if calls:
                    item["tool_calls"] = [
                        {
                            "id": str(call.get("id") or ""),
                            "type": "function",
                            "function": {
                                "name": str(call.get("name") or ""),
                                "arguments": json.dumps(
                                    call.get("args") or {}, ensure_ascii=False
                                ),
                            },
                        }
                        for call in calls
                    ]
                messages.append(item)
            else:
                messages.append(
                    {
                        "role": "user",
                        "content": str(message.get("text") or ""),
                    }
                )

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if declarations:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": item["name"],
                        "description": item["description"],
                        "parameters": item["parameters"],
                    },
                }
                for item in declarations
            ]
            payload["tool_choice"] = "auto"
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=35,
        )
        if response.status_code >= 400:
            raise LLMError(_http_error(self.provider, response))
        data = response.json()
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{PROVIDER_LABELS[self.provider]} returned no message.") from exc
        text = message.get("content") or ""
        if isinstance(text, list):
            text = " ".join(
                part.get("text", "")
                for part in text
                if isinstance(part, dict)
            )
        calls: list[ToolCall] = []
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            raw_args = function.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                args = {}
            calls.append(
                ToolCall(
                    id=str(call.get("id") or f"{function.get('name')}-{index}"),
                    name=str(function.get("name") or ""),
                    args=dict(args or {}),
                )
            )
        return LLMResult(
            text=str(text).strip(),
            calls=calls,
            model=model,
            provider=self.provider,
        )


class AnthropicAdapter:
    def __init__(self, base_url: str, key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.key = key

    def generate(
        self,
        model: str,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        temperature: float,
    ) -> LLMResult:
        messages: list[dict[str, Any]] = []
        pending_results: list[dict[str, Any]] = []

        def flush_results() -> None:
            if pending_results:
                messages.append(
                    {"role": "user", "content": list(pending_results)}
                )
                pending_results.clear()

        for message in history:
            role = message.get("role")
            if role == "tool":
                pending_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": str(message.get("call_id") or ""),
                        "content": str(message.get("text") or "")[:14000],
                    }
                )
                continue
            flush_results()
            if role == "assistant":
                blocks: list[dict[str, Any]] = []
                text = str(message.get("text") or "")
                if text:
                    blocks.append({"type": "text", "text": text})
                for call in message.get("calls") or []:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(call.get("id") or ""),
                            "name": str(call.get("name") or ""),
                            "input": dict(call.get("args") or {}),
                        }
                    )
                if blocks:
                    messages.append({"role": "assistant", "content": blocks})
            else:
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": str(message.get("text") or "")}
                        ],
                    }
                )
        flush_results()

        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "system": system,
            "messages": messages,
            "temperature": temperature,
        }
        if declarations:
            payload["tools"] = [
                {
                    "name": item["name"],
                    "description": item["description"],
                    "input_schema": item["parameters"],
                }
                for item in declarations
            ]
        response = requests.post(
            f"{self.base_url}/messages",
            headers={
                "x-api-key": self.key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=payload,
            timeout=50,
        )
        if response.status_code >= 400:
            raise LLMError(_http_error("anthropic", response))
        data = response.json()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in data.get("content") or []:
            if block.get("type") == "text":
                text_parts.append(block.get("text") or "")
            elif block.get("type") == "tool_use":
                calls.append(
                    ToolCall(
                        id=str(block.get("id") or ""),
                        name=str(block.get("name") or ""),
                        args=dict(block.get("input") or {}),
                    )
                )
        return LLMResult(
            text="".join(text_parts).strip(),
            calls=calls,
            model=model,
            provider="anthropic",
        )


def _http_error(provider: str, response: requests.Response) -> str:
    label = PROVIDER_LABELS.get(provider, provider)
    detail = ""
    try:
        data = response.json()
        detail = str(
            data.get("error", {}).get("message")
            or data.get("message")
            or data.get("detail")
            or ""
        )
    except Exception:
        detail = response.text[:300]
    if response.status_code in (401, 403):
        return f"{label} rejected the saved key. Check it in Settings → Intelligence."
    if response.status_code == 429:
        return f"{label} is rate-limiting right now. Try again in a moment."
    if response.status_code >= 500:
        return f"{label} is busy right now. Try another model or provider."
    return f"{label} returned {response.status_code}: {detail[:300]}"


def fetch_models(
    provider: str,
    key: str,
    base_url: str = "",
    timeout: int = 20,
) -> list[str]:
    """Return the model IDs this key can see, without spending tokens.

    Gemini uses its native model list. Everything else uses the provider's
    OpenAI-compatible ``/models`` endpoint (Anthropic has its own headers). This
    is deliberately read-only: it verifies the key and fills the model picker.
    """

    provider = provider if provider in DEFAULT_MODELS else "custom"
    if provider == "gemini":
        if not key:
            raise LLMError("Paste a Gemini API key first.")
        client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=timeout * 1000),
        )
        names: list[str] = []
        for model in client.models.list():
            name = str(getattr(model, "name", "") or "").removeprefix("models/")
            if not name:
                continue
            actions = getattr(model, "supported_actions", None)
            if actions and "generateContent" not in actions:
                continue
            names.append(name)
        return sorted(set(names))

    base = (base_url or DEFAULT_BASE_URLS.get(provider, "")).rstrip("/")
    if not base:
        raise LLMError("This provider needs a base URL before its models can be listed.")
    if provider == "anthropic":
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
    else:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
    response = requests.get(f"{base}/models", headers=headers, timeout=timeout)
    if response.status_code >= 400:
        raise LLMError(_http_error(provider, response))
    try:
        payload = response.json()
    except Exception as exc:
        raise LLMError(f"{PROVIDER_LABELS.get(provider, provider)} returned no model list.") from exc
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise LLMError(f"{PROVIDER_LABELS.get(provider, provider)} returned no model list.")
    names = []
    for row in rows:
        if isinstance(row, dict):
            name = row.get("id") or row.get("name") or ""
        else:
            name = row
        name = str(name).removeprefix("models/")
        if name:
            names.append(name)
    if not names:
        raise LLMError(
            f"{PROVIDER_LABELS.get(provider, provider)} returned an empty model list."
        )
    return sorted(set(names))


# --------------------------------------------------------------------------- router


class LLMClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._gemini: GeminiAdapter | None = None
        self._gemini_key = ""
        self._preferred: str | None = None
        self._preferred_provider: str | None = None
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._gemini = None
            self._gemini_key = ""
            self._preferred = None
            self._preferred_provider = None

    # ------------------------------------------------------------- configuration

    def _key(self, provider: str) -> str:
        return (
            self.config.secret(SECRET_NAMES[provider])
            or os.environ.get(ENV_NAMES[provider], "")
            or ""
        ).strip()

    def _model(self, provider: str) -> str:
        name = "llm_model" if provider == "gemini" else f"{provider}_model"
        return str(self.config.get(name, DEFAULT_MODELS[provider]) or "").strip()

    def _base_url(self, provider: str) -> str:
        name = "anthropic_base_url" if provider == "anthropic" else f"{provider}_base_url"
        return str(
            self.config.get(name, DEFAULT_BASE_URLS.get(provider, "")) or ""
        ).strip()

    def _configured(self, provider: str) -> bool:
        if provider == "gemini":
            return bool(self._key("gemini"))
        if provider == "ollama":
            return bool(self._base_url("ollama") and self._model("ollama"))
        if provider == "custom":
            # Local OpenAI-compatible servers (LM Studio, vLLM) often need no
            # key. A key is optional and is sent only when one is saved.
            return bool(self._base_url("custom") and self._model("custom"))
        return bool(self._key(provider) and self._model(provider))

    def _local_endpoint(self, provider: str) -> bool:
        if provider == "ollama":
            return True
        if provider != "custom":
            return False
        host = (urlparse(self._base_url("custom")).hostname or "").lower()
        return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local")

    def cloud_allowed(self) -> bool:
        return bool(self.config.get("cloud_enabled", True))

    def providers(self) -> list[str]:
        chosen = str(self.config.get("llm_provider", DEFAULT_PROVIDER) or "auto").lower()
        order: list[str] = []
        if chosen in PROVIDER_LABELS and chosen != "auto":
            order.append(chosen)
        for name in ("gemini", "openai", "anthropic", "openrouter", "ollama", "custom"):
            if name not in order:
                order.append(name)
        cloud_ok = self.cloud_allowed()
        return [
            name
            for name in order
            if self._configured(name)
            and (cloud_ok or name == "ollama" or self._local_endpoint(name))
        ]

    def has_any_provider(self) -> bool:
        return bool(self.providers())

    def label(self) -> str:
        providers = self.providers()
        if not providers:
            return "No AI key saved"
        provider = providers[0]
        return f"{PROVIDER_LABELS[provider]} · {self._model(provider)}"

    def available_models(self) -> list[tuple[str, str, str]]:
        """(provider, model, label) for the Settings picker."""
        rows: list[tuple[str, str, str]] = []
        for provider in self.providers():
            rows.append(
                (
                    provider,
                    self._model(provider),
                    f"{PROVIDER_LABELS[provider]} · {self._model(provider)}",
                )
            )
        return rows

    # ------------------------------------------------------------------- Gemini

    def _gemini_adapter(self) -> GeminiAdapter:
        key = self._key("gemini")
        if not key:
            raise LLMError(
                "No Gemini key is saved. Open Settings → Intelligence and paste one, "
                "or set GEMINI_API_KEY."
            )
        with self._lock:
            if self._gemini is None or self._gemini_key != key:
                self._gemini = GeminiAdapter(key)
                self._gemini_key = key
            return self._gemini

    def _models(self) -> list[str]:
        """Gemini's fallback list, with the last working model first."""
        chosen = str(self.config.get("llm_model", DEFAULT_MODEL)).strip()
        last_good = str(self.config.get("gemini_last_good_model", "")).strip()
        models: list[str] = []
        preferred = (
            self._preferred
            if self._preferred_provider in (None, "gemini")
            else None
        )
        for name in (
            [preferred] if preferred else []
        ) + ([last_good] if last_good else []) + [chosen] + FALLBACK_MODELS:
            if name and name not in models:
                models.append(name)
        return models

    # ------------------------------------------------------------------ routing

    def generate(
        self,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        temperature: float | None = None,
    ) -> LLMResult:
        providers = self.providers()
        if not providers:
            cloud_configured = any(
                self._configured(name)
                for name in ("gemini", "openai", "anthropic", "openrouter")
            )
            if cloud_configured and not self.cloud_allowed():
                return LLMResult(
                    error=(
                        "Cloud AI is switched off in Settings → Permissions. Turn it on, "
                        "or use a local Ollama or custom endpoint."
                    )
                )
            return LLMResult(
                error=(
                    "No AI provider is connected. Open Settings → Intelligence and add "
                    "a Gemini, OpenAI, Claude, OpenRouter, or local model key."
                )
            )
        temp = (
            float(self.config.get("temperature", 0.6))
            if temperature is None
            else float(temperature)
        )
        errors: list[str] = []

        for provider in providers:
            models = (
                self._models()
                if provider == "gemini"
                else [self._model(provider)]
            )
            for model in models:
                try:
                    if provider == "gemini":
                        result = self._gemini_adapter().generate(
                            model, history, system, declarations, temp
                        )
                    elif provider == "anthropic":
                        result = AnthropicAdapter(
                            self._base_url("anthropic"), self._key("anthropic")
                        ).generate(model, history, system, declarations, temp)
                    else:
                        headers = (
                            {"X-Title": "Snugger"}
                            if provider == "openrouter"
                            else None
                        )
                        result = OpenAIAdapter(
                            provider,
                            self._base_url(provider),
                            self._key(provider),
                            headers,
                        ).generate(model, history, system, declarations, temp)
                except requests.exceptions.Timeout:
                    errors.append(f"{PROVIDER_LABELS[provider]} timed out")
                    continue
                except requests.exceptions.ConnectionError:
                    errors.append(f"{PROVIDER_LABELS[provider]} could not be reached")
                    continue
                except Exception as exc:
                    errors.append(str(exc)[:300])
                    continue
                with self._lock:
                    self._preferred = model
                    self._preferred_provider = provider
                if (
                    provider == "gemini"
                    and str(self.config.get("gemini_last_good_model", "")) != model
                ):
                    self.config.set("gemini_last_good_model", model)
                return result

        log.warning("All AI providers failed: %s", " | ".join(errors))
        return LLMResult(
            error=(
                "I could not reach an AI provider. Check the internet connection and "
                "the keys in Settings → Intelligence. " + " | ".join(errors[-2:])
            ).strip()
        )

    def compare(
        self,
        history: list[dict[str, Any]],
        system: str,
        temperature: float | None = None,
    ) -> list[LLMResult]:
        """Ask each configured provider the same thing, without tools."""
        temp = (
            float(self.config.get("temperature", 0.6))
            if temperature is None
            else float(temperature)
        )
        results: list[LLMResult] = []
        for provider in self.providers():
            model = (
                self._models()[0]
                if provider == "gemini"
                else self._model(provider)
            )
            try:
                if provider == "gemini":
                    result = self._gemini_adapter().generate(
                        model, history, system, [], temp
                    )
                elif provider == "anthropic":
                    result = AnthropicAdapter(
                        self._base_url("anthropic"), self._key("anthropic")
                    ).generate(model, history, system, [], temp)
                else:
                    result = OpenAIAdapter(
                        provider,
                        self._base_url(provider),
                        self._key(provider),
                        {"X-Title": "Snugger"} if provider == "openrouter" else None,
                    ).generate(model, history, system, [], temp)
            except Exception as exc:
                results.append(
                    LLMResult(
                        provider=provider,
                        model=model,
                        error=str(exc)[:300],
                    )
                )
                continue
            results.append(result)
        return results


# The old name is still useful in a few places and keeps imports friendly.
GeminiLLM = LLMClient
