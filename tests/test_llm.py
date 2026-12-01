from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from snugger.config import Config
from snugger.llm import DEFAULT_MODEL, FALLBACK_MODELS, GeminiAdapter, GeminiLLM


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


if __name__ == "__main__":
    unittest.main()
