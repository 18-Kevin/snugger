from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from snugger.config import Config
from snugger.llm import LLMClient, LLMResult


class RouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(Config, "_save_secrets"))
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config = Config(config_dir=self.root / "config")
        self.config.set_secret("gemini_api_key", "gemini-test")
        self.config.set_secret("openai_api_key", "openai-test")
        self.config.set("llm_model", "gemini-test-model")
        self.config.set("openai_model", "openai-test-model")
        self.config.set("ollama_base_url", "")
        self.config.set("custom_base_url", "")
        self.config.set("llm_provider", "auto")
        self.client = LLMClient(self.config)

    def tearDown(self) -> None:
        self.config.clear_secret("gemini_api_key")
        self.config.clear_secret("openai_api_key")
        self._tmp.cleanup()

    def test_a_pinned_provider_is_the_only_provider(self) -> None:
        self.config.set("llm_provider", "openai")
        self.client.reset()
        self.assertEqual(self.client.providers(), ["openai"])

    def test_auto_mode_keeps_working_without_pinning(self) -> None:
        self.client.reset()
        self.assertEqual(self.client.providers(), ["gemini", "openai"])

    def test_router_moves_to_the_next_provider_in_auto_mode(self) -> None:
        with patch(
            "snugger.llm.GeminiAdapter.generate", side_effect=RuntimeError("down")
        ), patch(
            "snugger.llm.OpenAIAdapter.generate",
            return_value=LLMResult(
                text="from the other provider",
                provider="openai",
                model="openai-test-model",
            ),
        ):
            result = self.client.generate(
                [{"role": "user", "text": "hello"}],
                "You are brief.",
                [],
                temperature=0.0,
            )
        self.assertEqual(result.text, "from the other provider")
        self.assertEqual(result.provider, "openai")
        self.assertTrue(result.error == "")

    def test_a_pinned_provider_does_not_fall_back_by_default(self) -> None:
        self.config.set("llm_provider", "gemini")
        self.client.reset()
        with patch(
            "snugger.llm.GeminiAdapter.generate", side_effect=RuntimeError("down")
        ), patch(
            "snugger.llm.OpenAIAdapter.generate",
            return_value=LLMResult(text="must not be used", provider="openai"),
        ) as openai:
            result = self.client.generate(
                [{"role": "user", "text": "private"}],
                "You are brief.",
                [],
            )
        self.assertFalse(openai.called)
        self.assertEqual(result.text, "")
        self.assertIn("down", result.error)
        self.assertIn("pinned", result.error)

    def test_a_pinned_provider_falls_back_only_when_opted_in(self) -> None:
        self.config.set("llm_provider", "gemini")
        self.config.set("allow_provider_fallback", True)
        self.client.reset()
        with patch(
            "snugger.llm.GeminiAdapter.generate", side_effect=RuntimeError("down")
        ), patch(
            "snugger.llm.OpenAIAdapter.generate",
            return_value=LLMResult(
                text="explicit fallback",
                provider="openai",
                model="openai-test-model",
            ),
        ):
            result = self.client.generate(
                [{"role": "user", "text": "hello"}],
                "You are brief.",
                [],
            )
        self.assertEqual(result.text, "explicit fallback")
        self.assertEqual(result.provider, "openai")

    def test_a_pinned_but_unconfigured_provider_does_not_switch(self) -> None:
        self.config.clear_secret("openai_api_key")
        self.config.set("llm_provider", "openai")
        self.client.reset()
        self.assertEqual(self.client.providers(), [])
        result = self.client.generate(
            [{"role": "user", "text": "hello"}],
            "You are brief.",
            [],
        )
        self.assertIn("ChatGPT is selected", result.error)
        self.assertIn("Automatic fallback", result.error)

    def test_cloud_switch_hides_hosted_providers(self) -> None:
        self.config.set("cloud_enabled", False)
        self.client.reset()
        self.assertEqual(self.client.providers(), [])
        result = self.client.generate(
            [{"role": "user", "text": "hello"}],
            "You are brief.",
            [],
        )
        self.assertIn("Private", result.error)
        self.assertIn("hosted providers", result.error)

    def test_local_custom_endpoint_works_without_a_key(self) -> None:
        self.config.set("cloud_enabled", False)
        self.config.set("custom_base_url", "http://localhost:1234/v1")
        self.config.set("custom_model", "local-model")
        self.assertIn("custom", self.client.providers())

    def test_remote_server_labelled_ollama_is_not_local(self) -> None:
        self.config.set("cloud_enabled", False)
        self.config.set("ollama_base_url", "https://models.example.com/v1")
        self.config.set("ollama_model", "llama3.2")
        self.client.reset()
        self.assertNotIn("ollama", self.client.providers())

    def test_a_single_provider_failure_is_reported(self) -> None:
        self.config.set("llm_provider", "gemini")
        self.config.clear_secret("openai_api_key")
        self.client.reset()
        with patch(
            "snugger.llm.GeminiAdapter.generate", side_effect=RuntimeError("down")
        ):
            result = self.client.generate(
                [{"role": "user", "text": "hello"}],
                "You are brief.",
                [],
            )
        self.assertTrue(result.error)
        self.assertIn("down", result.error or "")


if __name__ == "__main__":
    unittest.main()
