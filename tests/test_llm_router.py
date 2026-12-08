from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from snugger.config import Config
from snugger.llm import LLMClient, LLMResult, OpenAIAdapter, fetch_models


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


class DirectProviderTests(unittest.TestCase):
    """xAI, DeepSeek, Mistral and Groq talk directly, not only via OpenRouter."""

    def setUp(self) -> None:
        self.enterContext(patch.object(Config, "_save_secrets"))
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config = Config(config_dir=self.root / "config")
        self.config.set_secret("gemini_api_key", "gemini-test")
        self.config.set_secret("openai_api_key", "openai-test")
        self.config.set_secret("xai_api_key", "xai-test")
        self.config.set_secret("deepseek_api_key", "deepseek-test")
        self.config.set_secret("mistral_api_key", "mistral-test")
        self.config.set_secret("groq_api_key", "groq-test")
        self.config.set("llm_model", "gemini-test-model")
        self.config.set("openai_model", "openai-test-model")
        self.config.set("ollama_base_url", "")
        self.config.set("custom_base_url", "")
        self.config.set("llm_provider", "auto")
        self.client = LLMClient(self.config)

    def tearDown(self) -> None:
        for provider in ("gemini", "openai", "xai", "deepseek", "mistral", "groq"):
            self.config.clear_secret(f"{provider}_api_key")
        self._tmp.cleanup()

    def test_direct_providers_keep_a_stable_order(self) -> None:
        self.client.reset()
        self.assertEqual(
            self.client.providers(),
            ["gemini", "openai", "xai", "deepseek", "mistral", "groq"],
        )

    def test_private_mode_hides_every_new_hosted_provider(self) -> None:
        self.config.set("cloud_enabled", False)
        self.client.reset()
        self.assertEqual(self.client.providers(), [])

    def test_mistral_uses_the_openai_compatible_adapter_with_its_own_url(self) -> None:
        adapter = self.client._adapter_for("mistral")
        self.assertIsInstance(adapter, OpenAIAdapter)
        self.assertEqual(adapter.provider, "mistral")
        self.assertEqual(adapter.base_url, "https://api.mistral.ai/v1")
        self.assertEqual(adapter.key, "mistral-test")

    def test_groq_catalogue_uses_its_own_endpoint_and_key(self) -> None:
        response = Mock(status_code=200)
        response.json.return_value = {
            "data": [{"id": "llama-3.3-70b-versatile"}, {"id": "qwen/qwen3-32b"}]
        }
        with patch("snugger.llm.requests.get", return_value=response) as request:
            models = fetch_models("groq", "groq-test", config=self.config)
        self.assertEqual(models, ["llama-3.3-70b-versatile", "qwen/qwen3-32b"])
        self.assertEqual(
            request.call_args.args[0], "https://api.groq.com/openai/v1/models"
        )
        self.assertIn(
            "Bearer groq-test", request.call_args.kwargs["headers"]["Authorization"]
        )


if __name__ == "__main__":
    unittest.main()
