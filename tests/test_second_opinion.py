"""Side-by-side provider answers stay labelled and failures stay visible."""

from __future__ import annotations

import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import LLMClient, LLMResult
from snugger.safety import SafetyGate
from snugger.second_opinion import (
    SECOND_OPINION_PREFIX,
    run_second_opinion,
    second_opinion_request,
)
from snugger.store import Store
from snugger.tools import build_registry
from snugger.tools.base import ToolContext


class SecondOpinionTests(unittest.TestCase):
    def test_prefix_is_explicit_and_bounded(self) -> None:
        self.assertEqual(
            second_opinion_request("Second opinion: Is this a good plan?"),
            "Is this a good plan?",
        )
        self.assertIsNone(second_opinion_request("What do you think?"))
        self.assertEqual(second_opinion_request("second opinion:"), "")

    def test_needs_two_providers_and_never_invents_a_comparison(self) -> None:
        llm = Mock()
        llm.providers.return_value = ["gemini"]
        reply, meta = run_second_opinion(
            f"{SECOND_OPINION_PREFIX} Is this a good plan?",
            llm,
            threading.Event(),
        )
        self.assertIn("at least two connected providers", reply)
        self.assertEqual(meta, "")
        llm.compare.assert_not_called()

    def test_each_answer_keeps_its_provider_and_failures_are_visible(self) -> None:
        llm = Mock()
        llm.providers.return_value = ["gemini", "openai"]
        llm.compare.return_value = [
            LLMResult(text="A clear answer.", provider="gemini", model="gemini-test"),
            LLMResult(error="OpenAI timed out", provider="openai", model="gpt-test"),
        ]
        reply, meta = run_second_opinion(
            f"{SECOND_OPINION_PREFIX} Is this a good plan?",
            llm,
            threading.Event(),
        )
        self.assertIn("## Second opinion", reply)
        self.assertIn("Gemini · gemini-test", reply)
        self.assertIn("A clear answer.", reply)
        self.assertIn("ChatGPT · gpt-test", reply)
        self.assertIn("Unavailable: OpenAI timed out", reply)
        self.assertIn("No answer was merged", reply)
        self.assertIn("Gemini", meta)
        self.assertIn("ChatGPT", meta)
        compare_args = llm.compare.call_args
        self.assertEqual(compare_args.args[0][0]["role"], "user")
        self.assertEqual(compare_args.args[0][0]["text"], "Is this a good plan?")
        self.assertEqual(compare_args.kwargs["stop_event"].is_set(), False)

    def test_stop_prevents_a_comparison_from_being_presented(self) -> None:
        stop = threading.Event()
        stop.set()
        llm = Mock()
        llm.providers.return_value = ["gemini", "openai"]
        llm.compare.return_value = [
            LLMResult(cancelled=True, provider="gemini", model="gemini-test")
        ]
        reply, meta = run_second_opinion(
            f"{SECOND_OPINION_PREFIX} Is this a good plan?", llm, stop
        )
        self.assertEqual(reply, "Stopped.")
        self.assertEqual(meta, "")

    def test_compare_reports_cancellation_without_calling_an_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            config = Config(config_dir=Path(folder) / "config")
            llm = LLMClient(config)
            stop = threading.Event()
            stop.set()
            with (
                patch.object(llm, "providers", return_value=["gemini", "openai"]),
                patch.object(llm, "_adapter_for") as adapter,
            ):
                results = llm.compare(
                    [{"role": "user", "text": "Question"}], "System", stop_event=stop
                )
            adapter.assert_not_called()
            self.assertTrue(results[0].cancelled)

    def test_assistant_routes_a_second_opinion_before_generic_chat(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = Config(config_dir=root / "config")
            with closing(Store(root / "snugger.db")) as store:
                llm = Mock()
                llm.providers.return_value = ["gemini", "openai"]
                llm.compare.return_value = [
                    LLMResult(text="Yes, with a caveat.", provider="gemini", model="g"),
                    LLMResult(text="No, for a different reason.", provider="openai", model="o"),
                ]
                assistant = Assistant(
                    config, store, build_registry(),
                    SafetyGate(config, store), llm=llm,
                )
                reply = assistant.respond(
                    f"{SECOND_OPINION_PREFIX} Is a hot dog a sandwich?",
                    ToolContext(config=config, store=store),
                )
                llm.compare.assert_called_once()
                self.assertIn("Yes, with a caveat.", reply)
                self.assertIn("No, for a different reason.", reply)
                self.assertIn(
                    "Is a hot dog a sandwich?",
                    store.conversation_messages(store.active_conversation_id())[0]["content"],
                )


if __name__ == "__main__":
    unittest.main()
