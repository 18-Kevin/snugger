from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import (
    AnthropicAdapter,
    GenerationOptions,
    GeminiAdapter,
    LLMClient,
    LLMResult,
    OpenAIAdapter,
    OpenAIResponsesAdapter,
    ProviderError,
    Usage,
    _anthropic_adaptive,
    _anthropic_version,
    _gemini_thinking_config,
    capability_label,
    estimate_cost,
    is_reasoning_model,
)
from snugger.store import Store
from snugger.tools.base import ToolContext


class FakeResponse:
    def __init__(
        self,
        payload: dict[str, Any] | None = None,
        lines: list[str] | None = None,
        status_code: int = 200,
    ) -> None:
        self.payload = payload or {}
        self.lines = lines or []
        self.status_code = status_code
        self.text = json.dumps(self.payload)

    def json(self) -> dict[str, Any]:
        return self.payload

    def iter_lines(self, decode_unicode: bool = True):
        return iter(self.lines)

    def close(self) -> None:
        pass


def _sse(*events: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for event in events:
        lines.append("data: " + json.dumps(event))
        lines.append("")
    return lines


def _options(**overrides: Any) -> GenerationOptions:
    values = {
        "temperature": 0.6,
        "max_output_tokens": 4096,
        "reasoning_effort": "auto",
        "depth": "detailed",
    }
    values.update(overrides)
    return GenerationOptions(**values)


class FakePart:
    def __init__(
        self,
        text: str | None = None,
        *,
        thought: bool = False,
        function_call: Any = None,
        thought_signature: bytes | None = None,
    ) -> None:
        self.text = text
        self.thought = thought
        self.function_call = function_call
        self.thought_signature = thought_signature


class FakeCall:
    def __init__(self, name: str, args: dict[str, Any], id: str = "") -> None:
        self.name = name
        self.args = args
        self.id = id


class FakeContent:
    def __init__(self, parts: list[FakePart]) -> None:
        self.parts = parts


class FakeCandidate:
    def __init__(self, parts: list[FakePart], finish_reason: str = "STOP") -> None:
        self.content = FakeContent(parts)
        self.finish_reason = finish_reason


class FakeUsage:
    def __init__(self, prompt: int, completion: int) -> None:
        self.prompt_token_count = prompt
        self.candidates_token_count = completion
        self.total_token_count = prompt + completion
        self.thoughts_token_count = 0


class FakeChunk:
    def __init__(self, candidate: FakeCandidate, usage: FakeUsage | None = None) -> None:
        self.candidates = [candidate]
        self.usage_metadata = usage
        self.model_version = "gemini-test-2026"


class FakeStream:
    def __init__(self, chunks: list[FakeChunk]) -> None:
        self.chunks = chunks

    def __iter__(self):
        return iter(self.chunks)

    def close(self) -> None:
        pass


class FakeModels:
    def __init__(self, stream: FakeStream) -> None:
        self.stream = stream

    def generate_content_stream(self, **_kwargs) -> FakeStream:
        return self.stream


class FakeGeminiClient:
    def __init__(self, stream: FakeStream) -> None:
        self.models = FakeModels(stream)


class GeminiStreamingTests(unittest.TestCase):
    def test_streamed_text_tool_call_and_usage_are_assembled(self) -> None:
        stream = FakeStream(
            [
                FakeChunk(
                    FakeCandidate(
                        [
                            FakePart("thinking out loud", thought=True),
                            FakePart("Hel"),
                        ]
                    )
                ),
                FakeChunk(FakeCandidate([FakePart("lo")])),
                FakeChunk(
                    FakeCandidate(
                        [
                            FakePart(
                                function_call=FakeCall(
                                    "current_time", {"city": "Paris"}, "call-g"
                                ),
                                thought_signature=b"sig",
                            )
                        ],
                        finish_reason="STOP",
                    ),
                    FakeUsage(10, 4),
                ),
            ]
        )
        adapter = GeminiAdapter.__new__(GeminiAdapter)
        adapter.client = FakeGeminiClient(stream)
        chunks: list[str] = []
        result = adapter.generate(
            "gemini-3.5-flash-lite",
            [{"role": "user", "text": "time?"}],
            "system",
            [],
            _options(),
            on_chunk=chunks.append,
        )
        self.assertEqual(chunks, ["Hel", "lo"])
        self.assertEqual(result.text, "Hello")
        self.assertNotIn("thinking out loud", result.text)
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.calls[0].thought_signature, b"sig")
        self.assertEqual(result.model, "gemini-test-2026")
        self.assertEqual(result.usage.total_tokens, 14)

    def test_gemini_thinking_levels_respect_the_model_family(self) -> None:
        high = _gemini_thinking_config(
            "gemini-3.5-flash-lite", _options(reasoning_effort="high")
        )
        self.assertEqual(getattr(high.thinking_level, "value", ""), "HIGH")
        lowest = _gemini_thinking_config(
            "gemini-3.5-flash-lite", _options(reasoning_effort="none")
        )
        self.assertEqual(getattr(lowest.thinking_level, "value", ""), "LOW")
        budget = _gemini_thinking_config(
            "gemini-2.5-flash", _options(reasoning_effort="high")
        )
        self.assertEqual(budget.thinking_budget, 8192)
        self.assertIsNone(
            _gemini_thinking_config(
                "gemini-2.5-pro", _options(reasoning_effort="none")
            )
        )
        self.assertIsNone(
            _gemini_thinking_config(
                "gemini-3.5-flash-lite", _options(reasoning_effort="auto")
            )
        )


class ChatCompletionsStreamingTests(unittest.TestCase):
    def test_local_provider_redirects_are_refused_without_using_proxy_settings(self) -> None:
        adapter = OpenAIAdapter("custom", "http://localhost:1234/v1", "")
        response = FakeResponse(status_code=307)
        with patch("snugger.llm.requests.post", return_value=response) as post:
            with self.assertRaisesRegex(ProviderError, "redirected"):
                adapter.generate("local", [{"role": "user", "text": "hello"}], "", [], _options())
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(post.call_args.kwargs["proxies"]["all"], "")

    def test_text_tool_calls_usage_and_model_are_assembled(self) -> None:
        response = FakeResponse(
            lines=_sse(
                {
                    "model": "openai-test-2026",
                    "choices": [{"delta": {"content": "Hel"}}],
                },
                {"choices": [{"delta": {"content": "lo"}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call-1",
                                        "function": {
                                            "name": "current_time",
                                            "arguments": '{"city":',
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "function": {
                                            "arguments": '"Paris"}'
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {"delta": {}, "finish_reason": "tool_calls"}
                    ],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 8,
                        "total_tokens": 20,
                        "completion_tokens_details": {"reasoning_tokens": 2},
                    },
                },
            )
        )
        adapter = OpenAIAdapter(
            "openai", "https://api.openai.com/v1", "key"
        )
        chunks: list[str] = []
        with patch("snugger.llm.requests.post", return_value=response) as post:
            result = adapter.generate(
                "gpt-4.1-mini",
                [{"role": "user", "text": "hello"}],
                "system",
                [],
                _options(),
                on_chunk=chunks.append,
            )
        self.assertEqual(chunks, ["Hel", "lo"])
        self.assertEqual(result.text, "Hello")
        self.assertEqual(result.model, "openai-test-2026")
        self.assertEqual(result.calls[0].id, "call-1")
        self.assertEqual(result.calls[0].name, "current_time")
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.usage.total_tokens, 20)
        self.assertEqual(result.usage.reasoning_tokens, 2)
        self.assertEqual(result.finish_reason, "tool_calls")
        self.assertFalse(result.cancelled)
        self.assertTrue(post.call_args.kwargs["stream"])

    def test_a_stop_request_cancels_without_returning_tool_calls(self) -> None:
        response = FakeResponse(
            lines=_sse(
                {"choices": [{"delta": {"content": "part"}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call-1",
                                        "function": {"name": "danger"},
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        )
        stop = threading.Event()
        chunks: list[str] = []

        def on_chunk(text: str) -> None:
            chunks.append(text)
            stop.set()

        with patch("snugger.llm.requests.post", return_value=response):
            result = OpenAIAdapter(
                "openai", "https://api.openai.com/v1", "key"
            ).generate(
                "gpt-4.1-mini",
                [{"role": "user", "text": "hello"}],
                "system",
                [],
                _options(),
                on_chunk=on_chunk,
                stop_event=stop,
            )
        self.assertTrue(result.cancelled)
        self.assertEqual(result.text, "part")
        self.assertEqual(result.calls, [])
        self.assertEqual(result.finish_reason, "cancelled")


class ResponsesAdapterTests(unittest.TestCase):
    def test_non_stream_response_keeps_text_calls_and_usage(self) -> None:
        response = FakeResponse(
            payload={
                "model": "gpt-6.2-astra-2026",
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": "The time is noon."}
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call-a",
                        "name": "current_time",
                        "arguments": '{"city": "Paris"}',
                    },
                ],
                "usage": {
                    "input_tokens": 30,
                    "output_tokens": 10,
                    "total_tokens": 40,
                    "output_tokens_details": {"reasoning_tokens": 4},
                },
            }
        )
        with patch("snugger.llm.requests.post", return_value=response) as post:
            result = OpenAIResponsesAdapter(
                "https://api.openai.com/v1", "key"
            ).generate(
                "gpt-6.2-astra",
                [{"role": "user", "text": "time?"}],
                "system",
                [],
                _options(),
            )
        self.assertEqual(result.text, "The time is noon.")
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.model, "gpt-6.2-astra-2026")
        self.assertEqual(result.usage.total_tokens, 40)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["instructions"], "system")
        self.assertEqual(payload["input"][0]["role"], "user")
        self.assertFalse(payload["store"])

    def test_reasoning_effort_and_tools_use_the_responses_schema(self) -> None:
        adapter = OpenAIResponsesAdapter(
            "https://api.openai.com/v1", "key"
        )
        payload = adapter._payload(
            "gpt-6.2-astra",
            [{"role": "user", "text": "hello"}],
            "system",
            [
                {
                    "name": "current_time",
                    "description": "clock",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
            _options(reasoning_effort="high"),
            False,
        )
        self.assertEqual(payload["reasoning"], {"effort": "high"})
        self.assertNotIn("temperature", payload)
        self.assertEqual(payload["tools"][0]["name"], "current_time")
        self.assertEqual(payload["tools"][0]["type"], "function")

    def test_streamed_responses_handle_text_and_tool_arguments(self) -> None:
        response = FakeResponse(
            lines=_sse(
                {
                    "type": "response.output_text.delta",
                    "delta": "Hi ",
                },
                {
                    "type": "response.output_text.delta",
                    "delta": "there",
                },
                {
                    "type": "response.output_item.added",
                    "output_index": 1,
                    "item": {
                        "type": "function_call",
                        "call_id": "call-b",
                        "name": "current_time",
                        "arguments": "",
                    },
                },
                {
                    "type": "response.function_call_arguments.delta",
                    "output_index": 1,
                    "delta": '{"city":',
                },
                {
                    "type": "response.function_call_arguments.delta",
                    "output_index": 1,
                    "delta": '"Paris"}',
                },
                {
                    "type": "response.output_item.done",
                    "output_index": 1,
                    "item": {
                        "type": "function_call",
                        "call_id": "call-b",
                        "name": "current_time",
                        "arguments": '{"city": "Paris"}',
                    },
                },
                {
                    "type": "response.completed",
                    "response": {
                        "status": "completed",
                        "model": "gpt-6.2-astra-2026",
                        "usage": {
                            "input_tokens": 50,
                            "output_tokens": 20,
                            "total_tokens": 70,
                        },
                    },
                },
            )
        )
        chunks: list[str] = []
        with patch("snugger.llm.requests.post", return_value=response):
            result = OpenAIResponsesAdapter(
                "https://api.openai.com/v1", "key"
            ).generate(
                "gpt-6.2-astra",
                [{"role": "user", "text": "time?"}],
                "system",
                [],
                _options(),
                on_chunk=chunks.append,
            )
        self.assertEqual(chunks, ["Hi ", "there"])
        self.assertEqual(result.text, "Hi there")
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.model, "gpt-6.2-astra-2026")
        self.assertEqual(result.usage.total_tokens, 70)

    def test_an_incomplete_response_is_marked_as_truncated(self) -> None:
        response = FakeResponse(
            payload={
                "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"},
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": "cut off"}
                        ],
                    }
                ],
            }
        )
        with patch("snugger.llm.requests.post", return_value=response):
            result = OpenAIResponsesAdapter(
                "https://api.openai.com/v1", "key"
            ).generate(
                "gpt-4.1",
                [{"role": "user", "text": "long"}],
                "system",
                [],
                _options(),
            )
        self.assertTrue(result.truncated)
        self.assertEqual(result.text, "cut off")


class AnthropicAdapterTests(unittest.TestCase):
    def test_thinking_blocks_are_preserved_for_the_next_tool_turn(self) -> None:
        response = FakeResponse(
            payload={
                "model": "claude-sonnet-4-20250514",
                "stop_reason": "tool_use",
                "content": [
                    {
                        "type": "thinking",
                        "thinking": "I should check the clock.",
                        "signature": "sig",
                    },
                    {"type": "text", "text": "Checking."},
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "current_time",
                        "input": {"city": "Paris"},
                    },
                ],
                "usage": {
                    "input_tokens": 20,
                    "output_tokens": 12,
                    "output_tokens_details": {"thinking_tokens": 5},
                },
            }
        )
        with patch("snugger.llm.requests.post", return_value=response):
            result = AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-sonnet-4-20250514",
                [{"role": "user", "text": "time?"}],
                "system",
                [],
                _options(),
            )
        self.assertEqual(result.text, "Checking.")
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.raw_blocks[0]["type"], "thinking")
        self.assertEqual(result.raw_blocks[0]["signature"], "sig")
        self.assertEqual(result.usage.reasoning_tokens, 5)
        self.assertEqual(result.finish_reason, "tool_use")

    def test_high_reasoning_uses_a_thinking_budget_and_no_temperature(self) -> None:
        response = FakeResponse(
            payload={
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "done"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )
        with patch("snugger.llm.requests.post", return_value=response) as post:
            AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-sonnet-4-20250514",
                [{"role": "user", "text": "think"}],
                "system",
                [],
                _options(reasoning_effort="high"),
            )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(
            payload["thinking"], {"type": "enabled", "budget_tokens": 8192}
        )
        self.assertGreaterEqual(payload["max_tokens"], 9216)
        self.assertNotIn("temperature", payload)

    def test_modern_claude_uses_adaptive_thinking_and_effort(self) -> None:
        response = FakeResponse(
            payload={
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "done"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )
        with patch("snugger.llm.requests.post", return_value=response) as post:
            AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-opus-4-7",
                [{"role": "user", "text": "think"}],
                "system",
                [],
                _options(reasoning_effort="high"),
            )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(
            payload["thinking"], {"type": "adaptive", "display": "omitted"}
        )
        self.assertEqual(payload["output_config"], {"effort": "high"})
        self.assertNotIn("temperature", payload)
        self.assertNotIn("budget_tokens", payload["thinking"])

    def test_claude_five_maps_off_to_lowest_effort_instead_of_disabled(self) -> None:
        response = FakeResponse(
            payload={
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "done"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )
        with patch("snugger.llm.requests.post", return_value=response) as post:
            AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-sonnet-5-5",
                [{"role": "user", "text": "quick"}],
                "system",
                [],
                _options(reasoning_effort="none"),
            )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["output_config"], {"effort": "low"})
        self.assertEqual(payload["thinking"]["type"], "adaptive")
        self.assertNotIn("temperature", payload)

    def test_claude_46_can_disable_thinking_but_keeps_temperature(self) -> None:
        response = FakeResponse(
            payload={
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "done"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )
        with patch("snugger.llm.requests.post", return_value=response) as post:
            AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-sonnet-4-6",
                [{"role": "user", "text": "quick"}],
                "system",
                [],
                _options(reasoning_effort="none"),
            )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertEqual(payload["temperature"], 0.6)

    def test_claude_versions_and_reasoning_support_are_detected(self) -> None:
        self.assertEqual(_anthropic_version("claude-sonnet-4-20250514"), (4, 0))
        self.assertEqual(_anthropic_version("claude-opus-4-7"), (4, 7))
        self.assertEqual(_anthropic_version("claude-sonnet-5-5"), (5, 5))
        self.assertFalse(_anthropic_adaptive("claude-sonnet-4-20250514"))
        self.assertFalse(_anthropic_adaptive("claude-3-5-haiku-latest"))
        self.assertTrue(_anthropic_adaptive("claude-sonnet-4-6"))
        self.assertTrue(_anthropic_adaptive("claude-opus-5-5"))
        self.assertFalse(is_reasoning_model("anthropic", "claude-3-5-haiku-latest"))
        self.assertTrue(is_reasoning_model("anthropic", "claude-3-7-sonnet-latest"))
        self.assertTrue(is_reasoning_model("anthropic", "claude-haiku-5-5"))
        self.assertIn(
            "Vision", capability_label("anthropic", "claude-haiku-5-5")
        )
        self.assertIn(
            "Reasoning", capability_label("anthropic", "claude-haiku-5-5")
        )

    def test_streamed_text_and_tool_input_are_assembled(self) -> None:
        response = FakeResponse(
            lines=_sse(
                {
                    "type": "message_start",
                    "message": {
                        "model": "claude-test-2026",
                        "usage": {"input_tokens": 10, "output_tokens": 1},
                    },
                },
                {
                    "type": "content_block_start",
                    "index": 0,
                    "content_block": {"type": "text", "text": ""},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": "Hi"},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": " there"},
                },
                {"type": "content_block_stop", "index": 0},
                {
                    "type": "content_block_start",
                    "index": 1,
                    "content_block": {
                        "type": "tool_use",
                        "id": "toolu_2",
                        "name": "current_time",
                        "input": {},
                    },
                },
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": '{"city": "Paris"}',
                    },
                },
                {"type": "content_block_stop", "index": 1},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "tool_use"},
                    "usage": {"output_tokens": 25},
                },
                {"type": "message_stop"},
            )
        )
        chunks: list[str] = []
        with patch("snugger.llm.requests.post", return_value=response):
            result = AnthropicAdapter(
                "https://api.anthropic.com/v1", "key"
            ).generate(
                "claude-sonnet-4-20250514",
                [{"role": "user", "text": "time?"}],
                "system",
                [],
                _options(),
                on_chunk=chunks.append,
            )
        self.assertEqual(chunks, ["Hi", " there"])
        self.assertEqual(result.text, "Hi there")
        self.assertEqual(result.calls[0].args, {"city": "Paris"})
        self.assertEqual(result.model, "claude-test-2026")
        self.assertEqual(result.usage.prompt_tokens, 10)
        self.assertEqual(result.usage.completion_tokens, 25)
        self.assertEqual(result.usage.total_tokens, 35)
        self.assertNotIn("arg_error", result.raw_blocks[-1])


class ErrorAndCostTests(unittest.TestCase):
    def test_rate_limits_are_structured_and_retryable(self) -> None:
        response = FakeResponse(
            payload={"error": {"message": "slow down"}}, status_code=429
        )
        with patch("snugger.llm.requests.post", return_value=response):
            with self.assertRaises(ProviderError) as caught:
                OpenAIAdapter(
                    "openai", "https://api.openai.com/v1", "key"
                ).generate(
                    "gpt-4.1-mini",
                    [{"role": "user", "text": "hello"}],
                    "system",
                    [],
                    _options(),
                )
        self.assertEqual(caught.exception.kind, "rate_limit")
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(caught.exception.status_code, 429)

    def test_known_prices_are_estimated_and_unknown_prices_are_not(self) -> None:
        usage = Usage(
            prompt_tokens=1_000_000,
            completion_tokens=1_000_000,
            total_tokens=2_000_000,
        )
        self.assertEqual(estimate_cost("gpt-4.1", usage), 10.0)
        self.assertEqual(
            estimate_cost("gpt-4.1-mini-2025-04-14", usage), 2.0
        )
        self.assertIsNone(estimate_cost("some-new-model", usage))

    def test_meta_label_names_the_answering_model_and_usage(self) -> None:
        result = LLMResult(
            model="gpt-4.1-mini",
            provider="openai",
            latency_ms=1200,
            usage=Usage(total_tokens=1500, cost_usd=0.0012),
        )
        self.assertIn("ChatGPT · gpt-4.1-mini", result.meta_label)
        self.assertIn("1,500 tokens", result.meta_label)
        self.assertIn("1.2s", result.meta_label)
        self.assertIn("$0.0012", result.meta_label)

    def test_capability_labels_reflect_the_adapter(self) -> None:
        label = capability_label("openai", "gpt-6.2-astra")
        self.assertIn("Reasoning", label)
        self.assertIn("Tools", label)
        self.assertIn("Vision", label)
        self.assertIn("Streaming", label)


class GenerationOptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(Config, "_save_secrets"))
        self._tmp = tempfile.TemporaryDirectory()
        self.config = Config(config_dir=Path(self._tmp.name))
        self.config.set_secret("openai_api_key", "test")
        self.config.set("openai_model", "gpt-6.2-astra")
        self.client = LLMClient(self.config)

    def tearDown(self) -> None:
        self.config.clear_secret("openai_api_key")
        self._tmp.cleanup()

    def test_depth_sets_the_output_budget(self) -> None:
        self.config.set("answer_depth", "concise")
        self.assertEqual(
            self.client.generation_options(
                "openai", "gpt-4.1-mini"
            ).max_output_tokens,
            1024,
        )
        self.config.set("answer_depth", "detailed")
        self.assertEqual(
            self.client.generation_options(
                "openai", "gpt-4.1-mini"
            ).max_output_tokens,
            4096,
        )

    def test_a_long_question_widens_the_budget_and_an_override_caps_it(self) -> None:
        self.config.set("answer_depth", "concise")
        options = self.client.generation_options(
            "openai",
            "gpt-4.1-mini",
            [{"role": "user", "text": "x" * 2000}],
        )
        self.assertEqual(options.max_output_tokens, 2048)
        self.config.set("max_output_tokens", 1500)
        options = self.client.generation_options(
            "openai",
            "gpt-4.1-mini",
            [{"role": "user", "text": "x" * 2000}],
        )
        self.assertEqual(options.max_output_tokens, 1500)

    def test_reasoning_effort_is_only_kept_for_reasoning_models(self) -> None:
        self.config.set("reasoning_effort", "high")
        self.assertEqual(
            self.client.generation_options("openai", "gpt-4.1-mini")
            .reasoning_effort,
            "auto",
        )
        self.assertEqual(
            self.client.generation_options("openai", "gpt-6.2-astra")
            .reasoning_effort,
            "high",
        )

    def test_responses_api_is_used_when_selected(self) -> None:
        self.config.set("llm_provider", "openai")
        self.config.set("openai_api", "responses")
        self.client.reset()
        with patch(
            "snugger.llm.OpenAIResponsesAdapter.generate",
            return_value=LLMResult(
                text="from responses",
                provider="openai",
                model="gpt-6.2-astra",
            ),
        ) as responses, patch(
            "snugger.llm.OpenAIAdapter.generate"
        ) as chat:
            result = self.client.generate(
                [{"role": "user", "text": "hello"}],
                "system",
                [],
            )
        self.assertEqual(result.text, "from responses")
        self.assertTrue(responses.called)
        self.assertFalse(chat.called)

    def test_a_failure_after_streaming_does_not_fall_back_and_duplicate_text(self) -> None:
        self.config.set_secret("gemini_api_key", "gemini-test")
        self.config.set("llm_model", "gemini-test-model")
        self.client.reset()
        chunks: list[str] = []

        def fail(*_args, on_chunk=None, **_kwargs):
            if on_chunk:
                on_chunk("partial")
            raise ProviderError("stream broke", kind="server")

        with patch("snugger.llm.GeminiAdapter.generate", side_effect=fail), patch(
            "snugger.llm.OpenAIAdapter.generate"
        ) as chat:
            result = self.client.generate(
                [{"role": "user", "text": "hello"}],
                "system",
                [],
                on_chunk=chunks.append,
            )
        self.assertEqual(chunks, ["partial"])
        self.assertTrue(result.error)
        self.assertFalse(chat.called)


class DummyLLM:
    def __init__(self, result: LLMResult) -> None:
        self.result = result
        self.seen: dict[str, Any] = {}

    def generate(
        self,
        history,
        system,
        declarations,
        on_chunk=None,
        stop_event=None,
        **_kwargs,
    ):
        self.seen = {"on_chunk": on_chunk, "stop_event": stop_event}
        if on_chunk is not None:
            on_chunk("streamed")
        return self.result


class AssistantStreamingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config = Config(config_dir=self.root / "config")
        self.store = Store(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_a_truncated_reply_offers_a_next_step_and_reports_meta(self) -> None:
        result = LLMResult(
            text="A long answer",
            model="gpt-4.1-mini",
            provider="openai",
            truncated=True,
            latency_ms=900,
            usage=Usage(total_tokens=500, cost_usd=0.0002),
        )
        llm = DummyLLM(result)
        assistant = Assistant(
            self.config, self.store, Mock(declarations=lambda: []), None, llm
        )
        chunks: list[str] = []
        meta: list[tuple[str, bool]] = []
        resets: list[bool] = []
        reply = assistant.respond(
            "a long question",
            ToolContext(config=self.config, store=self.store),
            on_chunk=chunks.append,
            on_stream_reset=lambda: resets.append(True),
            on_meta=lambda label, truncated: meta.append((label, truncated)),
        )
        self.assertEqual(chunks, ["streamed"])
        self.assertIn("output limit", reply)
        self.assertIn("Continue", reply)
        self.assertTrue(meta and meta[0][1])
        self.assertIn("gpt-4.1-mini", meta[0][0])
        self.assertIn("500 tokens", meta[0][0])

    def test_a_regenerated_request_is_not_stored_twice(self) -> None:
        result = LLMResult(text="fresh", model="m", provider="openai")
        assistant = Assistant(
            self.config,
            self.store,
            Mock(declarations=lambda: []),
            None,
            DummyLLM(result),
        )
        assistant.respond(
            "same question",
            ToolContext(config=self.config, store=self.store),
        )
        assistant.respond(
            "same question",
            ToolContext(config=self.config, store=self.store),
            remember_user=False,
        )
        users = [
            row
            for row in self.store.recent_messages(10)
            if row["role"] == "user"
        ]
        self.assertEqual(len(users), 1)


if __name__ == "__main__":
    unittest.main()
