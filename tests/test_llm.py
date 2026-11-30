from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from snugger.config import Config
from snugger.llm import DEFAULT_MODEL, FALLBACK_MODELS, GeminiLLM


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


if __name__ == "__main__":
    unittest.main()
