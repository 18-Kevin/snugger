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
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests
from google import genai
from google.genai import types

from .config import Config
from .context import context_budget as provider_context_budget
from .logging_setup import get_logger
from .network import (
    CLOUD_PROVIDERS,
    MODE_LABELS,
    NetworkPolicyError,
    check_ai_endpoint,
    check_cloud_allowed,
    effective_mode,
    endpoint_is_local,
)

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

# Output budgets are a ceiling, not a target. They scale with the answer depth
# so a concise reply does not reserve the tokens of a long report, and a long
# question gets room to finish instead of being cut off.
ANSWER_OUTPUT_BUDGETS = {
    "concise": 1024,
    "balanced": 2560,
    "detailed": 4096,
    "adaptive": 3584,
}

REASONING_EFFORTS = ("auto", "none", "low", "medium", "high")
REASONING_BUDGETS = {"low": 1024, "medium": 4096, "high": 8192}

# What each provider can actually do in this client. The Settings catalogue
# uses this so it never offers an option the adapter cannot send.
PROVIDER_CAPABILITIES = {
    "gemini": {
        "streaming": True,
        "reasoning": True,
        "tools": True,
        "search": True,
    },
    "openai": {
        "streaming": True,
        "reasoning": True,
        "tools": True,
        "responses": True,
        "search": True,
    },
    "anthropic": {
        "streaming": True,
        "reasoning": True,
        "tools": True,
        "search": True,
    },
    "openrouter": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": True,
    },
    "xai": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
    "deepseek": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
    "mistral": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
    "groq": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
    "ollama": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
    "custom": {
        "streaming": True,
        "reasoning": False,
        "tools": True,
        "search": False,
    },
}

# Estimated list prices in US dollars per million tokens, from the published
# provider price pages for these models. Unknown or newer models deliberately
# report no cost instead of inventing one.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "claude-sonnet-4-20250514": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float | None = None


@dataclass
class GenerationOptions:
    temperature: float = 0.6
    max_output_tokens: int = 4096
    reasoning_effort: str = "auto"
    depth: str = "detailed"


def estimate_cost(model: str, usage: Usage) -> float | None:
    """Return an estimated USD cost, or None when the price is not known."""
    name = (model or "").strip().lower()
    prices = MODEL_PRICES.get(name)
    if prices is None:
        # Providers often return a dated id such as gpt-4.1-mini-2025-04-14.
        # Use the longest published prefix rather than inventing a price.
        matches = [
            (key, value)
            for key, value in MODEL_PRICES.items()
            if name.startswith(key)
        ]
        if matches:
            prices = max(matches, key=lambda item: len(item[0]))[1]
    if prices is None:
        return None
    prompt_price, completion_price = prices
    return (
        usage.prompt_tokens / 1_000_000 * prompt_price
        + usage.completion_tokens / 1_000_000 * completion_price
    )


def _anthropic_version(model: str) -> tuple[int, int] | None:
    """Return a Claude model's family version, ignoring date suffixes.

    ``claude-sonnet-4-20250514`` is 4.0, while ``claude-opus-4-7`` is 4.7.
    Unknown names return None so the adapter keeps the older, documented path.
    """
    parts = (model or "").lower().split("-")
    if not parts or parts[0] != "claude":
        return None
    for index in range(1, len(parts)):
        if not parts[index].isdigit():
            continue
        major = int(parts[index])
        minor = 0
        if index + 1 < len(parts) and parts[index + 1].isdigit():
            candidate = int(parts[index + 1])
            # Eight-digit values are release dates, not minor versions.
            if candidate < 100:
                minor = candidate
        return major, minor
    return None


def _anthropic_adaptive(model: str) -> bool:
    """Adaptive thinking replaced manual budgets from Claude 4.6 onward."""
    version = _anthropic_version(model)
    if version is None:
        return False
    major, minor = version
    return major > 4 or (major == 4 and minor >= 6)


def is_reasoning_model(provider: str, model: str) -> bool:
    name = (model or "").lower()
    if provider == "openai":
        return name.startswith(("o1", "o3", "o4", "gpt-5", "gpt-6"))
    if provider == "anthropic":
        version = _anthropic_version(model)
        if version is not None:
            major, minor = version
            return major > 3 or (major == 3 and minor >= 7)
        return any(marker in name for marker in ("claude-fable", "claude-mythos"))
    if provider == "gemini":
        return any(
            marker in name for marker in ("gemini-2.5", "gemini-3", "gemini-4")
        )
    return False


def model_capabilities(provider: str, model: str) -> dict[str, bool]:
    """Describe what this client can actually send to a model.

    These are adapter capabilities, not marketing claims: if an adapter cannot
    carry a feature, the catalogue says no so Settings never offers it.
    """
    name = (model or "").lower()
    base = PROVIDER_CAPABILITIES.get(provider, {})
    vision = any(
        marker in name
        for marker in (
            "gpt-4.1",
            "gpt-4o",
            "gpt-5",
            "gpt-6",
            "claude-3",
            "claude-4",
            "claude-5",
            "claude-6",
            "claude-haiku",
            "claude-sonnet",
            "claude-opus",
            "claude-fable",
            "claude-mythos",
            "gemini-2",
            "gemini-3",
            "gemini-4",
        )
    )
    return {
        "streaming": bool(base.get("streaming")),
        "tools": bool(base.get("tools")),
        "reasoning": bool(base.get("reasoning")) and is_reasoning_model(provider, model),
        "vision": vision,
        "search": bool(base.get("search")),
    }


def capability_label(provider: str, model: str) -> str:
    caps = model_capabilities(provider, model)
    labels = [
        label
        for label, key in (
            ("Reasoning", "reasoning"),
            ("Tools", "tools"),
            ("Vision", "vision"),
            ("Search", "search"),
            ("Streaming", "streaming"),
        )
        if caps.get(key)
    ]
    return " · ".join(labels) if labels else "Basic text"

PROVIDER_LABELS = {
    "gemini": "Gemini",
    "openai": "ChatGPT",
    "anthropic": "Claude",
    "openrouter": "OpenRouter",
    "xai": "xAI",
    "deepseek": "DeepSeek",
    "mistral": "Mistral",
    "groq": "Groq",
    "ollama": "Local model",
    "custom": "Custom endpoint",
}

PROVIDER_ORDER = (
    "gemini",
    "openai",
    "anthropic",
    "openrouter",
    "xai",
    "deepseek",
    "mistral",
    "groq",
    "ollama",
    "custom",
)

DEFAULT_MODELS = {
    "gemini": DEFAULT_MODEL,
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-sonnet-4-20250514",
    "openrouter": "openai/gpt-4.1-mini",
    "xai": "grok-4",
    "deepseek": "deepseek-chat",
    "mistral": "mistral-large-latest",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "llama3.2",
    "custom": "",
}

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "xai": "https://api.x.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "groq": "https://api.groq.com/openai/v1",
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
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-haiku-4-5-20251001",
    ],
    "openrouter": [
        "openai/gpt-6.2-astra",
        "openai/gpt-4.1-mini",
        "anthropic/claude-sonnet-4",
    ],
    "xai": [
        "grok-4",
        "grok-3",
        "grok-3-mini",
    ],
    "deepseek": [
        "deepseek-chat",
        "deepseek-reasoner",
    ],
    "mistral": [
        "mistral-large-latest",
        "mistral-small-latest",
        "codestral-latest",
    ],
    "groq": [
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-120b",
        "qwen/qwen3-32b",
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
    "xai": "https://console.x.ai/",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "mistral": "https://console.mistral.ai/api-keys",
    "groq": "https://console.groq.com/keys",
    "ollama": "https://ollama.com/download",
    "custom": "",
}

SECRET_NAMES = {
    "gemini": "gemini_api_key",
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
    "openrouter": "openrouter_api_key",
    "xai": "xai_api_key",
    "deepseek": "deepseek_api_key",
    "mistral": "mistral_api_key",
    "groq": "groq_api_key",
    "ollama": "ollama_api_key",
    "custom": "custom_api_key",
}

ENV_NAMES = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "xai": "XAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "groq": "GROQ_API_KEY",
    "ollama": "OLLAMA_API_KEY",
    "custom": "CUSTOM_API_KEY",
}


class LLMError(RuntimeError):
    pass


class ProviderError(LLMError):
    """A provider failure with enough structure for the interface to act."""

    def __init__(
        self,
        message: str,
        *,
        kind: str = "provider",
        status_code: int = 0,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code
        self.retryable = retryable


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    # Gemini 3 attaches a thought signature to each function-call part. It has
    # to travel back unchanged on the next turn or the API rejects the call.
    thought_signature: bytes | None = None
    # Set when a provider returned arguments that could not be parsed. The
    # registry refuses the call instead of guessing an empty argument set.
    arg_error: str = ""


@dataclass
class LLMResult:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    provider: str = ""
    error: str = ""
    error_kind: str = ""
    status_code: int = 0
    retryable: bool = False
    cancelled: bool = False
    finish_reason: str = ""
    truncated: bool = False
    latency_ms: int = 0
    usage: Usage = field(default_factory=Usage)
    # Provider-native blocks needed to continue a reasoning turn (for example
    # Anthropic thinking blocks). They live only in the in-process history.
    raw_blocks: list[dict[str, Any]] = field(default_factory=list)

    @property
    def label(self) -> str:
        if not self.provider:
            return ""
        return f"{PROVIDER_LABELS.get(self.provider, self.provider)} · {self.model}"

    @property
    def meta_label(self) -> str:
        if not self.model:
            return ""
        parts = [self.label]
        if self.usage.total_tokens:
            parts.append(f"{self.usage.total_tokens:,} tokens")
        if self.latency_ms:
            parts.append(f"{self.latency_ms / 1000:.1f}s")
        if self.usage.cost_usd is not None:
            parts.append(f"≈${self.usage.cost_usd:.4f}")
        return " · ".join(parts)


# --------------------------------------------------------------------------- adapters


def _finish_text(value: Any) -> str:
    name = getattr(value, "name", None)
    if name:
        return str(name).lower()
    text = str(value or "")
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    return text.lower()


def _is_truncated(reason: str) -> bool:
    return reason.lower() in {
        "length",
        "max_tokens",
        "max_output_tokens",
        "incomplete",
        "max_output",
    }


def _gemini_usage(metadata: Any) -> Usage:
    if metadata is None:
        return Usage()
    prompt = int(getattr(metadata, "prompt_token_count", 0) or 0)
    completion = int(getattr(metadata, "candidates_token_count", 0) or 0)
    total = int(getattr(metadata, "total_token_count", 0) or prompt + completion)
    reasoning = int(getattr(metadata, "thoughts_token_count", 0) or 0)
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        reasoning_tokens=reasoning,
    )


def _gemini_thinking_config(
    model: str, options: GenerationOptions
) -> Any | None:
    effort = options.reasoning_effort
    if effort == "auto":
        return None
    name = (model or "").lower()
    if effort == "none":
        if (
            "pro" in name
            and "gemini-3" not in name
            and "gemini-4" not in name
        ):
            # Older Pro models cannot disable thinking.
            return None
        budget = 0
        # Gemini 3 has no zero level; "low" is its least thinking.
        level = "low"
    else:
        budget = REASONING_BUDGETS.get(effort, 0)
        level = effort
    if "gemini-3" in name or "gemini-4" in name:
        return types.ThinkingConfig(thinking_level=level)
    return types.ThinkingConfig(thinking_budget=budget)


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
        options: GenerationOptions,
        on_chunk: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> LLMResult:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=options.temperature,
            max_output_tokens=options.max_output_tokens,
            thinking_config=_gemini_thinking_config(model, options),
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
        started = time.monotonic()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        finish = ""
        usage = Usage()
        actual_model = model

        def add_parts(parts: Any) -> None:
            nonlocal finish
            for index, part in enumerate(parts or []):
                thought = bool(getattr(part, "thought", False))
                text = getattr(part, "text", None)
                if text and not thought:
                    text_parts.append(str(text))
                    if on_chunk is not None:
                        on_chunk(str(text))
                call = getattr(part, "function_call", None)
                if call is not None:
                    calls.append(
                        ToolCall(
                            id=str(
                                getattr(call, "id", "")
                                or f"{call.name}-{len(calls) + index}"
                            ),
                            name=str(call.name),
                            args=dict(call.args or {}),
                            thought_signature=getattr(part, "thought_signature", None),
                        )
                    )

        if on_chunk is not None:
            stream = self.client.models.generate_content_stream(
                model=model,
                contents=self._contents(history),
                config=config,
            )
            cancelled = False
            try:
                for chunk in stream:
                    if stop_event is not None and stop_event.is_set():
                        cancelled = True
                        break
                    actual_model = str(
                        getattr(chunk, "model_version", "") or actual_model
                    )
                    if chunk.candidates:
                        candidate = chunk.candidates[0]
                        finish = _finish_text(candidate.finish_reason) or finish
                        content = candidate.content
                        add_parts(content.parts if content else [])
                    if getattr(chunk, "usage_metadata", None):
                        usage = _gemini_usage(chunk.usage_metadata)
            finally:
                close = getattr(stream, "close", None)
                if callable(close):
                    close()
            return LLMResult(
                text="".join(text_parts).strip(),
                calls=[] if cancelled else calls,
                model=actual_model,
                provider="gemini",
                cancelled=cancelled,
                finish_reason="cancelled" if cancelled else finish,
                truncated=not cancelled and _is_truncated(finish),
                latency_ms=int((time.monotonic() - started) * 1000),
                usage=usage,
            )

        response = self.client.models.generate_content(
            model=model,
            contents=self._contents(history),
            config=config,
        )
        actual_model = str(
            getattr(response, "model_version", "") or actual_model
        )
        if response.candidates:
            candidate = response.candidates[0]
            finish = _finish_text(candidate.finish_reason)
            content = candidate.content
            add_parts(content.parts if content else [])
        usage = _gemini_usage(getattr(response, "usage_metadata", None))
        return LLMResult(
            text="".join(text_parts).strip(),
            calls=calls,
            model=actual_model,
            provider="gemini",
            finish_reason=finish,
            truncated=_is_truncated(finish),
            latency_ms=int((time.monotonic() - started) * 1000),
            usage=usage,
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


def _parse_tool_arguments(raw: Any) -> tuple[dict[str, Any], str]:
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return {}, (
            "The provider sent arguments that were not valid JSON, so "
            "nothing was done."
        )
    if not isinstance(value, dict):
        return {}, (
            "The provider sent arguments that were not an object, so "
            "nothing was done."
        )
    return dict(value), ""


def _openai_usage(data: dict[str, Any]) -> Usage:
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return Usage()
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    total = int(usage.get("total_tokens", 0) or prompt + completion)
    details = usage.get("completion_tokens_details") or {}
    reasoning = int(details.get("reasoning_tokens", 0) or 0)
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        reasoning_tokens=reasoning,
    )


def _openai_tool_calls(raw_calls: list[dict[str, Any]]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index, call in enumerate(raw_calls):
        function = call.get("function") or {}
        args, arg_error = _parse_tool_arguments(function.get("arguments") or "{}")
        calls.append(
            ToolCall(
                id=str(call.get("id") or f"{function.get('name')}-{index}"),
                name=str(function.get("name") or ""),
                args=args,
                arg_error=arg_error,
            )
        )
    return calls


class OpenAIAdapter:
    """Chat Completions, used by OpenAI-compatible providers and local servers."""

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
        options: GenerationOptions,
        on_chunk: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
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

        reasoning_model = is_reasoning_model(self.provider, model)
        payload: dict[str, Any] = {"model": model, "messages": messages}
        # Reasoning endpoints can reject an explicit temperature. Leaving it
        # out lets the provider use its documented default.
        if not (reasoning_model and self.provider == "openai"):
            payload["temperature"] = options.temperature
        if self.provider == "openai":
            payload["max_completion_tokens"] = options.max_output_tokens
        else:
            payload["max_tokens"] = options.max_output_tokens
        if options.reasoning_effort != "auto" and reasoning_model:
            payload["reasoning_effort"] = options.reasoning_effort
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

        started = time.monotonic()
        if on_chunk is not None:
            payload["stream"] = True
            if self.provider in {"openai", "openrouter", "xai", "deepseek", "groq"}:
                payload["stream_options"] = {"include_usage": True}
            response = requests.post(
                f"{self.base_url}/chat/completions",
                **_provider_request_options(self.base_url),
                headers=headers,
                json=payload,
                timeout=120,
                stream=True,
            )
            if response.status_code >= 300:
                raise _http_error(self.provider, response)
            text_parts: list[str] = []
            partial_calls: dict[int, dict[str, str]] = {}
            usage = Usage()
            finish = ""
            cancelled = False
            actual_model = model
            try:
                for raw_line in response.iter_lines(decode_unicode=True):
                    if stop_event is not None and stop_event.is_set():
                        cancelled = True
                        break
                    if not raw_line:
                        continue
                    line = raw_line.strip()
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if line == "[DONE]":
                        break
                    if not line.startswith("{"):
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    actual_model = str(event.get("model") or actual_model)
                    if event.get("error"):
                        error = event["error"]
                        detail = (
                            error.get("message")
                            if isinstance(error, dict)
                            else str(error)
                        )
                        raise ProviderError(
                            f"{PROVIDER_LABELS[self.provider]} stopped the stream: {detail}",
                            kind="provider",
                        )
                    if event.get("usage"):
                        usage = _openai_usage(event)
                    choices = event.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    finish = str(choice.get("finish_reason") or finish)
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, list):
                        content = "".join(
                            str(part.get("text") or "")
                            for part in content
                            if isinstance(part, dict)
                        )
                    if content:
                        text_parts.append(str(content))
                        on_chunk(str(content))
                    for call in delta.get("tool_calls") or []:
                        index = int(call.get("index", len(partial_calls)))
                        slot = partial_calls.setdefault(
                            index, {"id": "", "name": "", "arguments": ""}
                        )
                        if call.get("id"):
                            slot["id"] = str(call["id"])
                        function = call.get("function") or {}
                        if function.get("name") and not slot["name"]:
                            slot["name"] = str(function["name"])
                        if function.get("arguments"):
                            slot["arguments"] += str(function["arguments"])
            finally:
                response.close()
            raw_calls = [
                {
                    "id": slot["id"],
                    "function": {
                        "name": slot["name"],
                        "arguments": slot["arguments"] or "{}",
                    },
                }
                for _index, slot in sorted(partial_calls.items())
            ]
            return LLMResult(
                text="".join(text_parts).strip(),
                calls=[] if cancelled else _openai_tool_calls(raw_calls),
                model=actual_model,
                provider=self.provider,
                cancelled=cancelled,
                finish_reason="cancelled" if cancelled else finish,
                truncated=not cancelled and _is_truncated(finish),
                latency_ms=int((time.monotonic() - started) * 1000),
                usage=usage,
            )

        response = requests.post(
            f"{self.base_url}/chat/completions",
            **_provider_request_options(self.base_url),
            headers=headers,
            json=payload,
            timeout=50,
        )
        if response.status_code >= 300:
            raise _http_error(self.provider, response)
        data = response.json()
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(
                f"{PROVIDER_LABELS[self.provider]} returned no message."
            ) from exc
        text = message.get("content") or ""
        if isinstance(text, list):
            text = " ".join(
                part.get("text", "")
                for part in text
                if isinstance(part, dict)
            )
        finish = str(choice.get("finish_reason") or "")
        return LLMResult(
            text=str(text).strip(),
            calls=_openai_tool_calls(message.get("tool_calls") or []),
            model=str(data.get("model") or model),
            provider=self.provider,
            finish_reason=finish,
            truncated=_is_truncated(finish),
            latency_ms=int((time.monotonic() - started) * 1000),
            usage=_openai_usage(data),
        )


def _responses_usage(data: dict[str, Any]) -> Usage:
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return Usage()
    prompt = int(usage.get("input_tokens", 0) or 0)
    completion = int(usage.get("output_tokens", 0) or 0)
    total = int(usage.get("total_tokens", 0) or prompt + completion)
    details = usage.get("output_tokens_details") or {}
    reasoning = int(details.get("reasoning_tokens", 0) or 0)
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        reasoning_tokens=reasoning,
    )


def _responses_text(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for item in data.get("output") or []:
        if item.get("type") != "message":
            continue
        for block in item.get("content") or []:
            if block.get("type") == "output_text" and block.get("text"):
                parts.append(str(block["text"]))
    return "".join(parts).strip()


def _responses_calls(data: dict[str, Any]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index, item in enumerate(data.get("output") or []):
        if item.get("type") != "function_call":
            continue
        args, arg_error = _parse_tool_arguments(item.get("arguments") or "{}")
        calls.append(
            ToolCall(
                id=str(item.get("call_id") or item.get("id") or f"call-{index}"),
                name=str(item.get("name") or ""),
                args=args,
                arg_error=arg_error,
            )
        )
    return calls


def _responses_status(data: dict[str, Any]) -> tuple[str, bool]:
    status = str(data.get("status") or "")
    reason = str((data.get("incomplete_details") or {}).get("reason") or "")
    return status, bool(status == "incomplete" and "max" in reason)


class OpenAIResponsesAdapter:
    """OpenAI's Responses API, the recommended endpoint for new models.

    It carries the same conversation and tool calls as Chat Completions, but
    uses a flat tool schema, ``input`` items and typed output blocks.
    """

    def __init__(
        self,
        base_url: str,
        key: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.key = key
        self.extra_headers = extra_headers or {}

    def _input(self, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for message in history:
            role = message.get("role")
            if role == "tool":
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(message.get("call_id") or ""),
                        "output": str(message.get("text") or "")[:14000],
                    }
                )
            elif role == "assistant":
                text = str(message.get("text") or "")
                if text:
                    items.append(
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [
                                {"type": "output_text", "text": text}
                            ],
                        }
                    )
                for call in message.get("calls") or []:
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": str(call.get("id") or ""),
                            "name": str(call.get("name") or ""),
                            "arguments": json.dumps(
                                call.get("args") or {}, ensure_ascii=False
                            ),
                        }
                    )
            else:
                items.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": str(message.get("text") or ""),
                            }
                        ],
                    }
                )
        return items

    def _payload(
        self,
        model: str,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        options: GenerationOptions,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "instructions": system,
            "input": self._input(history),
            "max_output_tokens": options.max_output_tokens,
            "store": False,
        }
        if stream:
            payload["stream"] = True
        if not is_reasoning_model("openai", model):
            payload["temperature"] = options.temperature
        elif options.reasoning_effort != "auto":
            payload["reasoning"] = {"effort": options.reasoning_effort}
        if declarations:
            payload["tools"] = [
                {
                    "type": "function",
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": item["parameters"],
                }
                for item in declarations
            ]
            payload["tool_choice"] = "auto"
        return payload

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        return headers

    def generate(
        self,
        model: str,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        options: GenerationOptions,
        on_chunk: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> LLMResult:
        started = time.monotonic()
        if on_chunk is None:
            response = requests.post(
                f"{self.base_url}/responses",
                **_provider_request_options(self.base_url),
                headers=self._headers(),
                json=self._payload(
                    model, history, system, declarations, options, False
                ),
                timeout=60,
            )
            if response.status_code >= 300:
                raise _http_error("openai", response)
            data = response.json()
            status, truncated = _responses_status(data)
            return LLMResult(
                text=_responses_text(data),
                calls=_responses_calls(data),
                model=str(data.get("model") or model),
                provider="openai",
                finish_reason=status,
                truncated=truncated,
                latency_ms=int((time.monotonic() - started) * 1000),
                usage=_responses_usage(data),
            )

        payload = self._payload(
            model, history, system, declarations, options, True
        )
        response = requests.post(
            f"{self.base_url}/responses",
            **_provider_request_options(self.base_url),
            headers=self._headers(),
            json=payload,
            timeout=120,
            stream=True,
        )
        if response.status_code >= 300:
            raise _http_error("openai", response)
        text_parts: list[str] = []
        calls: dict[int, dict[str, str]] = {}
        usage = Usage()
        finish = ""
        truncated = False
        cancelled = False
        final: dict[str, Any] = {}
        try:
            for raw_line in response.iter_lines(decode_unicode=True):
                if stop_event is not None and stop_event.is_set():
                    cancelled = True
                    break
                if not raw_line:
                    continue
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                line = line[5:].strip()
                if line == "[DONE]":
                    break
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind = str(event.get("type") or "")
                if kind == "response.output_text.delta":
                    text = str(event.get("delta") or "")
                    if text:
                        text_parts.append(text)
                        on_chunk(text)
                elif kind == "response.output_item.added":
                    item = event.get("item") or {}
                    if item.get("type") == "function_call":
                        index = int(event.get("output_index", len(calls)))
                        calls[index] = {
                            "id": str(item.get("call_id") or item.get("id") or ""),
                            "name": str(item.get("name") or ""),
                            "arguments": str(item.get("arguments") or ""),
                        }
                elif kind == "response.function_call_arguments.delta":
                    index = int(event.get("output_index", 0))
                    slot = calls.setdefault(
                        index, {"id": "", "name": "", "arguments": ""}
                    )
                    slot["arguments"] += str(event.get("delta") or "")
                elif kind == "response.output_item.done":
                    item = event.get("item") or {}
                    if item.get("type") == "function_call":
                        index = int(event.get("output_index", len(calls)))
                        calls[index] = {
                            "id": str(item.get("call_id") or item.get("id") or ""),
                            "name": str(item.get("name") or ""),
                            "arguments": str(
                                item.get("arguments") or "{}"
                            ),
                        }
                elif kind in (
                    "response.completed",
                    "response.incomplete",
                    "response.failed",
                ):
                    final = event.get("response") or {}
                    status, truncated = _responses_status(final)
                    finish = status
                    usage = _responses_usage(final)
                    if kind == "response.failed":
                        error = final.get("error") or {}
                        raise ProviderError(
                            "ChatGPT failed the response: "
                            + str(error.get("message") or "unknown error")[:300],
                            kind="provider",
                        )
                elif kind == "error":
                    error = event.get("error") or event
                    raise ProviderError(
                        "ChatGPT stopped the stream: "
                        + str(error.get("message") or error)[:300],
                        kind="provider",
                    )
        finally:
            response.close()

        if final:
            if not text_parts:
                text_parts.append(_responses_text(final))
            if not calls:
                for index, call in enumerate(_responses_calls(final)):
                    calls[index] = {
                        "id": call.id,
                        "name": call.name,
                        "arguments": json.dumps(call.args, ensure_ascii=False),
                    }
        raw_calls = [
            {
                "id": slot["id"],
                "function": {
                    "name": slot["name"],
                    "arguments": slot["arguments"] or "{}",
                },
            }
            for _index, slot in sorted(calls.items())
        ]
        return LLMResult(
            text="".join(text_parts).strip(),
            calls=[] if cancelled else _openai_tool_calls(raw_calls),
            model=str(final.get("model") or model),
            provider="openai",
            cancelled=cancelled,
            finish_reason="cancelled" if cancelled else finish,
            truncated=not cancelled and truncated,
            latency_ms=int((time.monotonic() - started) * 1000),
            usage=usage,
        )


def _anthropic_usage(data: dict[str, Any]) -> Usage:
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return Usage()
    prompt = int(usage.get("input_tokens", 0) or 0)
    completion = int(usage.get("output_tokens", 0) or 0)
    details = usage.get("output_tokens_details") or {}
    reasoning = int(details.get("thinking_tokens", 0) or 0)
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        reasoning_tokens=reasoning,
    )


def _anthropic_calls(blocks: list[dict[str, Any]]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index, block in enumerate(blocks):
        if block.get("type") != "tool_use":
            continue
        raw = block.get("input")
        args, arg_error = _parse_tool_arguments(raw if raw is not None else {})
        calls.append(
            ToolCall(
                id=str(block.get("id") or f"tool-{index}"),
                name=str(block.get("name") or ""),
                args=args,
                arg_error=arg_error,
            )
        )
    return calls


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
        options: GenerationOptions,
        on_chunk: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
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
                # Extended thinking requires the original thinking blocks to be
                # sent back unchanged during a tool loop.
                blocks = list(message.get("raw_blocks") or [])
                if not blocks:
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

        reasoning_model = is_reasoning_model("anthropic", model)
        effort = options.reasoning_effort
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": options.max_output_tokens,
            "system": system,
            "messages": messages,
            "temperature": options.temperature,
        }
        if effort != "auto" and reasoning_model and _anthropic_adaptive(model):
            version = _anthropic_version(model) or (0, 0)
            if effort == "none" and version[0] < 5:
                # Claude 4.6-4.8 accept an explicit off switch. Claude 5
                # models reject it, so they fall through to the lowest effort.
                payload["thinking"] = {"type": "disabled"}
            else:
                payload["thinking"] = {
                    "type": "adaptive",
                    # Snugger does not show chain-of-thought, so omitted cuts
                    # the time spent streaming thinking text to the client.
                    "display": "omitted",
                }
                level = "low" if effort == "none" else effort
                payload["output_config"] = {"effort": level}
                # Thinking is active; do not send a competing temperature.
                payload.pop("temperature", None)
        elif effort == "auto" and reasoning_model and _anthropic_adaptive(model):
            # Let newer models decide, but skip thinking text we never render.
            payload["thinking"] = {"type": "adaptive", "display": "omitted"}
            payload.pop("temperature", None)
        elif effort != "auto" and reasoning_model:
            # Claude 4.5 and earlier use the original extended-thinking shape.
            if effort == "none":
                payload["thinking"] = {"type": "disabled"}
            else:
                budget = REASONING_BUDGETS.get(effort, 4096)
                payload["thinking"] = {
                    "type": "enabled",
                    "budget_tokens": budget,
                }
                # Thinking tokens count against max_tokens, and Anthropic
                # requires temperature 1 while extended thinking is on.
                payload["max_tokens"] = max(
                    options.max_output_tokens, budget + 1024
                )
                payload.pop("temperature", None)
        if declarations:
            payload["tools"] = [
                {
                    "name": item["name"],
                    "description": item["description"],
                    "input_schema": item["parameters"],
                }
                for item in declarations
            ]
        headers = {
            "x-api-key": self.key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        started = time.monotonic()
        actual_model = model

        if on_chunk is not None:
            payload["stream"] = True
            response = requests.post(
                f"{self.base_url}/messages",
                **_provider_request_options(self.base_url),
                headers=headers,
                json=payload,
                timeout=120,
                stream=True,
            )
            if response.status_code >= 300:
                raise _http_error("anthropic", response)
            blocks: dict[int, dict[str, Any]] = {}
            usage = Usage()
            finish = ""
            cancelled = False
            try:
                for raw_line in response.iter_lines(decode_unicode=True):
                    if stop_event is not None and stop_event.is_set():
                        cancelled = True
                        break
                    if not raw_line:
                        continue
                    line = raw_line.strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    kind = str(event.get("type") or "")
                    if kind == "message_start":
                        message = event.get("message") or {}
                        usage = _anthropic_usage(message)
                        actual_model = str(
                            message.get("model") or actual_model
                        )
                    elif kind == "content_block_start":
                        index = int(event.get("index", len(blocks)))
                        blocks[index] = dict(event.get("content_block") or {})
                        blocks[index]["_partial_json"] = ""
                    elif kind == "content_block_delta":
                        index = int(event.get("index", 0))
                        block = blocks.setdefault(
                            index, {"type": "text", "text": ""}
                        )
                        delta = event.get("delta") or {}
                        delta_type = str(delta.get("type") or "")
                        if delta_type == "text_delta":
                            text = str(delta.get("text") or "")
                            block["text"] = str(block.get("text") or "") + text
                            if text:
                                on_chunk(text)
                        elif delta_type == "thinking_delta":
                            block["thinking"] = str(
                                block.get("thinking") or ""
                            ) + str(delta.get("thinking") or "")
                        elif delta_type == "signature_delta":
                            block["signature"] = str(
                                block.get("signature") or ""
                            ) + str(delta.get("signature") or "")
                        elif delta_type == "input_json_delta":
                            block["_partial_json"] = str(
                                block.get("_partial_json") or ""
                            ) + str(delta.get("partial_json") or "")
                    elif kind == "message_delta":
                        finish = str(
                            (event.get("delta") or {}).get("stop_reason")
                            or finish
                        )
                        delta_usage = _anthropic_usage(event)
                        usage.completion_tokens = delta_usage.completion_tokens
                        usage.reasoning_tokens = delta_usage.reasoning_tokens
                        usage.total_tokens = (
                            usage.prompt_tokens + usage.completion_tokens
                        )
                    elif kind == "message_stop":
                        break
                    elif kind == "error":
                        detail = event.get("error") or {}
                        raise ProviderError(
                            "Claude stopped the stream: "
                            + str(detail.get("message") or detail)[:300],
                            kind="provider",
                        )
            finally:
                response.close()

            raw_blocks: list[dict[str, Any]] = []
            for _index, block in sorted(blocks.items()):
                block_type = str(block.get("type") or "")
                if block_type == "tool_use":
                    raw = block.get("input")
                    if block.get("_partial_json"):
                        args, arg_error = _parse_tool_arguments(
                            block["_partial_json"]
                        )
                        block["input"] = args
                        block["arg_error"] = arg_error
                    elif raw is None:
                        block["input"] = {}
                block.pop("_partial_json", None)
                raw_blocks.append(block)
            calls = _anthropic_calls(raw_blocks)
            for call, block in zip(
                calls,
                [b for b in raw_blocks if b.get("type") == "tool_use"],
            ):
                call.arg_error = call.arg_error or str(
                    block.get("arg_error") or ""
                )
                # Provider blocks are sent back verbatim on the next tool
                # turn. Remove our internal marker or Anthropic rejects it.
                block.pop("arg_error", None)
            return LLMResult(
                text="".join(
                    str(block.get("text") or "")
                    for block in raw_blocks
                    if block.get("type") == "text"
                ).strip(),
                calls=[] if cancelled else calls,
                model=actual_model,
                provider="anthropic",
                cancelled=cancelled,
                finish_reason="cancelled" if cancelled else finish,
                truncated=not cancelled and finish == "max_tokens",
                latency_ms=int((time.monotonic() - started) * 1000),
                usage=usage,
                raw_blocks=[] if cancelled else raw_blocks,
            )

        response = requests.post(
            f"{self.base_url}/messages",
            **_provider_request_options(self.base_url),
            headers=headers,
            json=payload,
            timeout=50,
        )
        if response.status_code >= 300:
            raise _http_error("anthropic", response)
        data = response.json()
        blocks = [dict(block) for block in (data.get("content") or [])]
        finish = str(data.get("stop_reason") or "")
        return LLMResult(
            text="".join(
                str(block.get("text") or "")
                for block in blocks
                if block.get("type") == "text"
            ).strip(),
            calls=_anthropic_calls(blocks),
            model=str(data.get("model") or model),
            provider="anthropic",
            finish_reason=finish,
            truncated=finish == "max_tokens",
            latency_ms=int((time.monotonic() - started) * 1000),
            usage=_anthropic_usage(data),
            raw_blocks=blocks,
        )


def _provider_request_options(base_url: str) -> dict[str, Any]:
    options: dict[str, Any] = {"allow_redirects": False}
    if endpoint_is_local(base_url):
        options["proxies"] = {"http": "", "https": "", "all": ""}
    return options


def _http_error(provider: str, response: requests.Response) -> ProviderError:
    label = PROVIDER_LABELS.get(provider, provider)
    status = int(response.status_code)
    if 300 <= status < 400:
        response.close()
        return ProviderError(
            f"{label} redirected the request. Enter the final endpoint in Settings → Intelligence.",
            kind="redirect",
            status_code=status,
        )
    detail = ""
    try:
        data = response.json()
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            detail = str(error.get("message") or error.get("type") or "")
        if not detail and isinstance(data, dict):
            detail = str(data.get("message") or data.get("detail") or "")
    except Exception:
        detail = response.text[:300]
    lowered = detail.lower()
    if status in (401, 403):
        return ProviderError(
            f"{label} rejected the saved key. Check it in Settings → Intelligence.",
            kind="auth",
            status_code=status,
        )
    if status == 404:
        return ProviderError(
            f"{label} does not offer that model. Pick another model in Settings → Intelligence.",
            kind="model_not_found",
            status_code=status,
        )
    if status == 429:
        return ProviderError(
            f"{label} is rate-limiting right now. Try again in a moment.",
            kind="rate_limit",
            status_code=status,
            retryable=True,
        )
    if status == 400 and any(
        marker in lowered
        for marker in ("context length", "too many tokens", "maximum context", "token limit")
    ):
        return ProviderError(
            f"{label} says the conversation is too long for this model. Start a new "
            "chat or shorten the question.",
            kind="context_length",
            status_code=status,
        )
    if status in (400, 413, 422):
        return ProviderError(
            f"{label} refused the request: {detail[:300] or 'the parameters were not accepted.'}",
            kind="invalid_request",
            status_code=status,
        )
    if status >= 500:
        return ProviderError(
            f"{label} is busy right now. Try again, or choose another model.",
            kind="server",
            status_code=status,
            retryable=True,
        )
    return ProviderError(
        f"{label} returned {status}: {detail[:300]}",
        kind="provider",
        status_code=status,
        retryable=status >= 500,
    )


def fetch_models(
    provider: str,
    key: str,
    base_url: str = "",
    timeout: int = 20,
    config: Config | None = None,
) -> list[str]:
    """Return the model IDs this key can see, without spending tokens.

    Gemini uses its native model list. Everything else uses the provider's
    OpenAI-compatible ``/models`` endpoint (Anthropic has its own headers). This
    is deliberately read-only: it verifies the key and fills the model picker.
    When ``config`` is supplied, the same network policy that guards chat also
    guards this request.
    """

    provider = provider if provider in DEFAULT_MODELS else "custom"
    if provider == "gemini":
        if config is not None:
            check_cloud_allowed(config, "Gemini")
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
    if config is not None:
        check_ai_endpoint(config, provider, base)
    if provider == "anthropic":
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
    else:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
    response = requests.get(
        f"{base}/models", headers=headers, timeout=timeout,
        **_provider_request_options(base),
    )
    if response.status_code >= 300:
        raise _http_error(provider, response)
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

    def _validate_provider_endpoint(self, provider: str) -> None:
        """Apply the central network policy immediately before a request."""
        if provider == "gemini":
            check_cloud_allowed(self.config, "Gemini")
            return
        check_ai_endpoint(self.config, provider, self._base_url(provider))

    def _provider_allowed(self, provider: str) -> bool:
        try:
            self._validate_provider_endpoint(provider)
            return True
        except NetworkPolicyError:
            return False

    def cloud_allowed(self) -> bool:
        return effective_mode(self.config) == "cloud"

    def will_use_cloud(self) -> bool:
        """Whether any provider this request may reach is actually hosted.

        A provider label is not proof of locality. The configured base URL is
        classified the same way the network gate classifies it, so a custom or
        OpenAI-compatible server on another machine counts as cloud traffic even
        though its provider name says "custom".
        """
        for provider in self.providers():
            if provider == "gemini":
                return True
            if provider not in CLOUD_PROVIDERS and provider not in {
                "ollama",
                "custom",
            }:
                return True
            if not endpoint_is_local(self._base_url(provider)):
                return True
        return False

    def context_token_budget(self) -> int:
        """Smallest safe input budget across every provider this turn may use."""
        providers = self.providers()
        if not providers:
            return 24_000
        budgets: list[int] = []
        for provider in providers:
            model = (
                self._models()[0]
                if provider == "gemini"
                else self._model(provider)
            )
            options = self.generation_options(provider, model)
            budgets.append(
                provider_context_budget(
                    provider, model, options.max_output_tokens
                )
            )
        return min(budgets) if budgets else 24_000

    def configured_models(self) -> list[tuple[str, str]]:
        """Models the user can select without changing the current privacy policy."""
        order = PROVIDER_ORDER
        return [
            (provider, self._model(provider))
            for provider in order
            if self._configured(provider) and self._provider_allowed(provider)
        ]

    def providers(self) -> list[str]:
        """Return the providers a request may use, in order.

        A pinned provider is the only provider tried unless the person has
        explicitly enabled cross-provider fallback. An unconfigured or
        policy-blocked pinned provider yields an empty list; it never causes a
        silent switch to a different cloud.
        """
        chosen = str(
            self.config.get("llm_provider", DEFAULT_PROVIDER) or "auto"
        ).lower()
        available = [provider for provider, _ in self.configured_models()]
        if chosen in PROVIDER_LABELS and chosen != "auto":
            if chosen not in available:
                return []
            if bool(self.config.get("allow_provider_fallback", False)):
                return [chosen] + [name for name in available if name != chosen]
            return [chosen]
        return available

    def has_any_provider(self) -> bool:
        return bool(self.providers())

    def label(self) -> str:
        providers = self.providers()
        if not providers:
            mode = effective_mode(self.config)
            if mode == "offline":
                return "Offline mode · no local model"
            if mode == "private":
                return "Private mode · no local model"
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

    def generation_options(
        self,
        provider: str,
        model: str,
        history: list[dict[str, Any]] | None = None,
    ) -> GenerationOptions:
        """Choose sensible per-turn limits without asking the person."""
        depth = str(self.config.get("answer_depth", "detailed") or "detailed").lower()
        budget = ANSWER_OUTPUT_BUDGETS.get(depth, ANSWER_OUTPUT_BUDGETS["detailed"])
        if history:
            last_user = ""
            for item in reversed(history):
                if item.get("role") == "user":
                    last_user = str(item.get("text") or "")
                    break
            if len(last_user) > 1800:
                budget = min(8192, budget + 1024)
        override = 0
        try:
            override = int(self.config.get("max_output_tokens", 0) or 0)
        except (TypeError, ValueError):
            override = 0
        if override > 0:
            budget = min(budget, override)
        effort = str(self.config.get("reasoning_effort", "auto") or "auto").lower()
        if effort not in REASONING_EFFORTS:
            effort = "auto"
        if effort != "auto" and not is_reasoning_model(provider, model):
            effort = "auto"
        try:
            temperature = float(self.config.get("temperature", 0.6))
        except (TypeError, ValueError):
            temperature = 0.6
        return GenerationOptions(
            temperature=temperature,
            max_output_tokens=max(512, budget),
            reasoning_effort=effort,
            depth=depth,
        )

    def _unavailable_error(self) -> str:
        """Explain precisely why no provider may receive this conversation."""
        chosen = str(
            self.config.get("llm_provider", DEFAULT_PROVIDER) or "auto"
        ).lower()
        mode = effective_mode(self.config)
        if chosen in PROVIDER_LABELS and chosen != "auto":
            label = PROVIDER_LABELS[chosen]
            if not self._configured(chosen):
                return (
                    f"{label} is selected in Settings → Intelligence, but no key or "
                    "model is saved for it. Automatic fallback is never used for a "
                    "pinned provider unless you turn it on."
                )
            try:
                self._validate_provider_endpoint(chosen)
            except NetworkPolicyError as exc:
                return str(exc)
            return (
                f"{label} is selected, but Snugger could not prepare it. "
                "Check its base URL and model in Settings → Intelligence."
            )
        configured = [
            name
            for name in PROVIDER_ORDER
            if self._configured(name)
        ]
        if configured and mode != "cloud":
            return (
                f"{MODE_LABELS[mode]} is on, so hosted providers and remote "
                "endpoints are not allowed. Add or start a model on this PC, or "
                "switch the network mode in Settings → Permissions."
            )
        return (
            "No AI provider is connected. Open Settings → Intelligence and add "
            "a Gemini, OpenAI, Claude, OpenRouter, or local model key."
        )

    def _adapter_for(self, provider: str) -> Any:
        if provider == "gemini":
            return self._gemini_adapter()
        if provider == "anthropic":
            return AnthropicAdapter(
                self._base_url("anthropic"), self._key("anthropic")
            )
        headers = {"X-Title": "Snugger"} if provider == "openrouter" else None
        if provider == "openai" and str(
            self.config.get("openai_api", "chat") or "chat"
        ).lower() == "responses":
            return OpenAIResponsesAdapter(
                self._base_url(provider), self._key(provider), headers
            )
        return OpenAIAdapter(
            provider,
            self._base_url(provider),
            self._key(provider),
            headers,
        )

    def generate(
        self,
        history: list[dict[str, Any]],
        system: str,
        declarations: list[dict[str, Any]],
        temperature: float | None = None,
        on_chunk: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
        *,
        prefer_reasoning: bool = False,
        output_limit: int | None = None,
        different_from: str = "",
        attempt_limit: int | None = None,
    ) -> LLMResult:
        if stop_event is not None and stop_event.is_set():
            return LLMResult(cancelled=True, finish_reason="cancelled")
        providers = self.providers()
        if not providers:
            return LLMResult(error=self._unavailable_error())
        auto = str(self.config.get("llm_provider", DEFAULT_PROVIDER) or "auto").lower() == "auto"
        if auto and (prefer_reasoning or different_from):
            providers = sorted(
                providers,
                key=lambda provider: (
                    provider == different_from,
                    prefer_reasoning and not is_reasoning_model(provider, self._model(provider)),
                ),
            )
        errors: list[str] = []
        last_error: ProviderError | None = None
        emitted = False
        attempts = 0

        def emit(chunk: str) -> None:
            nonlocal emitted
            emitted = True
            if on_chunk is not None:
                on_chunk(chunk)

        for provider in providers:
            if attempt_limit is not None and attempts >= attempt_limit:
                break
            try:
                self._validate_provider_endpoint(provider)
            except NetworkPolicyError as exc:
                errors.append(str(exc)[:300])
                last_error = ProviderError(str(exc), kind="network")
                continue
            models = (
                self._models()
                if provider == "gemini" and attempt_limit is None
                else [self._model(provider)]
            )
            for model in models:
                if attempt_limit is not None and attempts >= attempt_limit:
                    break
                if stop_event is not None and stop_event.is_set():
                    return LLMResult(cancelled=True, finish_reason="cancelled")
                attempts += 1
                options = self.generation_options(provider, model, history)
                if output_limit is not None:
                    options.max_output_tokens = min(options.max_output_tokens, output_limit)
                if temperature is not None:
                    options.temperature = float(temperature)
                try:
                    result = self._adapter_for(provider).generate(
                        model,
                        history,
                        system,
                        declarations,
                        options,
                        on_chunk=emit if on_chunk is not None else None,
                        stop_event=stop_event,
                    )
                except requests.exceptions.Timeout:
                    errors.append(f"{PROVIDER_LABELS[provider]} timed out")
                    last_error = ProviderError(
                        f"{PROVIDER_LABELS[provider]} timed out",
                        kind="timeout",
                        retryable=True,
                    )
                    if emitted:
                        break
                    continue
                except requests.exceptions.ConnectionError:
                    errors.append(
                        f"{PROVIDER_LABELS[provider]} could not be reached"
                    )
                    last_error = ProviderError(
                        f"{PROVIDER_LABELS[provider]} could not be reached",
                        kind="network",
                        retryable=True,
                    )
                    if emitted:
                        break
                    continue
                except ProviderError as exc:
                    errors.append(str(exc)[:300])
                    last_error = exc
                    if emitted:
                        break
                    continue
                except Exception as exc:
                    errors.append(str(exc)[:300])
                    last_error = ProviderError(str(exc)[:300], kind="provider")
                    if emitted:
                        break
                    continue
                if result.cancelled:
                    return result
                if result.usage.cost_usd is None:
                    result.usage.cost_usd = estimate_cost(
                        result.model, result.usage
                    )
                with self._lock:
                    self._preferred = model
                    self._preferred_provider = provider
                if (
                    provider == "gemini"
                    and str(self.config.get("gemini_last_good_model", "")) != model
                ):
                    self.config.set("gemini_last_good_model", model)
                return result
            if emitted:
                break

        log.warning("All AI providers failed: %s", " | ".join(errors))
        chosen = str(
            self.config.get("llm_provider", DEFAULT_PROVIDER) or "auto"
        ).lower()
        pinned_note = ""
        if (
            chosen in PROVIDER_LABELS
            and chosen != "auto"
            and not bool(self.config.get("allow_provider_fallback", False))
        ):
            pinned_note = (
                f" {PROVIDER_LABELS[chosen]} is pinned, and automatic fallback "
                "is off."
            )
        detail = " | ".join(errors[-2:])
        if last_error is not None and not detail:
            detail = str(last_error)
        return LLMResult(
            error=(
                "I could not reach an AI provider. Check the internet connection and "
                "the keys in Settings → Intelligence."
                + pinned_note
                + (" " + detail if detail else "")
            ).strip(),
            error_kind=last_error.kind if last_error else "provider",
            status_code=last_error.status_code if last_error else 0,
            retryable=last_error.retryable if last_error else False,
        )

    def compare(
        self,
        history: list[dict[str, Any]],
        system: str,
        temperature: float | None = None,
        stop_event: threading.Event | None = None,
    ) -> list[LLMResult]:
        """Ask each configured provider the same thing, without tools."""
        results: list[LLMResult] = []
        for provider in self.providers():
            if stop_event is not None and stop_event.is_set():
                results.append(
                    LLMResult(
                        provider=provider,
                        model=self._model(provider),
                        cancelled=True,
                        finish_reason="cancelled",
                    )
                )
                break
            model = (
                self._models()[0]
                if provider == "gemini"
                else self._model(provider)
            )
            options = self.generation_options(provider, model, history)
            if temperature is not None:
                options.temperature = float(temperature)
            try:
                result = self._adapter_for(provider).generate(
                    model, history, system, [], options, stop_event=stop_event
                )
            except Exception as exc:
                results.append(
                    LLMResult(
                        provider=provider,
                        model=model,
                        error=str(exc)[:300],
                        error_kind=(
                            exc.kind if isinstance(exc, ProviderError) else "provider"
                        ),
                    )
                )
                continue
            if result.usage.cost_usd is None:
                result.usage.cost_usd = estimate_cost(
                    result.model, result.usage
                )
            results.append(result)
        return results


# The old name is still useful in a few places and keeps imports friendly.
GeminiLLM = LLMClient
