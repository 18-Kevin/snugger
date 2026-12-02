from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import (
    DEFAULT_MODEL,
    FALLBACK_MODELS,
    GeminiAdapter,
    GeminiLLM,
    fetch_models,
)
from snugger.store import Store


class ModelChoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.config = Config(config_dir=Path(self._tmp.name))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_default_is_tried_first(self) -> None:
        llm = GeminiLLM(self.config)
        self.assertEqual(llm._models()[0], DEFAULT_MODEL)

    def test_a_working_model_is_remembered(self) -> None:
        llm = GeminiLLM(self.config)
        llm._preferred = "gemini-3.8-flash"
        self.assertEqual(llm._models()[0], "gemini-3.8-flash")

    def test_the_last_good_model_survives_a_restart(self) -> None:
        self.config.set("gemini_last_good_model", "gemini-3.5-flash-lite")
        self.assertEqual(
            GeminiLLM(self.config)._models()[0], "gemini-3.5-flash-lite"
        )

    def test_fallbacks_are_unique_and_include_the_default(self) -> None:
        self.assertEqual(len(FALLBACK_MODELS), len(set(FALLBACK_MODELS)))
        self.assertIn(DEFAULT_MODEL, FALLBACK_MODELS)

    def test_gemini_keeps_the_thought_signature_on_a_tool_round_trip(self) -> None:
        history = [
            {
                "role": "assistant",
                "text": "",
                "calls": [
                    {
                        "id": "call-1",
                        "name": "current_time",
                        "args": {},
                        "thought_signature": b"signature-bytes",
                    }
                ],
            },
            {
                "role": "tool",
                "call_id": "call-1",
                "name": "current_time",
                "text": "noon",
            },
        ]
        contents = GeminiAdapter._contents(history)
        self.assertEqual(contents[0].parts[0].thought_signature, b"signature-bytes")
        self.assertEqual(contents[0].parts[0].function_call.id, "call-1")
        self.assertEqual(contents[1].parts[0].function_response.id, "call-1")

    def test_answer_depth_changes_the_prompt(self) -> None:
        store = Store(Path(self._tmp.name) / "prompt.db")
        try:
            assistant = Assistant(self.config, store, None, None)  # type: ignore[arg-type]
            self.config.set("answer_depth", "detailed")
            detailed = assistant.system_prompt()
            self.assertIn("Detailed.", detailed)
            self.assertIn("one-line summary", detailed)
            self.config.set("answer_depth", "concise")
            concise = assistant.system_prompt()
            self.assertIn("Concise.", concise)
            self.assertNotEqual(detailed, concise)
            self.config.set("answer_depth", "not-a-real-depth")
            self.assertIn("Detailed.", assistant.system_prompt())
        finally:
            store.close()

    def test_fetch_models_reads_an_openai_compatible_catalog(self) -> None:
        response = Mock(status_code=200)
        response.json.return_value = {
            "data": [{"id": "openai/gpt-6.2-astra"}, {"id": "openai/gpt-4.1-mini"}]
        }
        with patch("snugger.llm.requests.get", return_value=response) as request:
            models = fetch_models(
                "openrouter",
                "test-key",
                "https://openrouter.ai/api/v1",
            )
        self.assertEqual(models, ["openai/gpt-4.1-mini", "openai/gpt-6.2-astra"])
        self.assertIn("Bearer test-key", request.call_args.kwargs["headers"]["Authorization"])


if __name__ == "__main__":
    unittest.main()
