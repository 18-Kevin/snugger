from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.context import (
    condensed_summary,
    context_budget,
    context_window,
    estimate_tokens,
    select_history,
    select_rows,
)
from snugger.llm import LLMResult
from snugger.store import Store
from snugger.tools.base import ToolContext, ToolError
from snugger.tools.memory import remember


class ContextTests(unittest.TestCase):
    def test_token_estimates_are_cautious_for_wide_text(self) -> None:
        self.assertGreaterEqual(estimate_tokens("hello world"), 1)
        self.assertGreater(
            estimate_tokens("你好世界你好世界"),
            estimate_tokens("hello world"),
        )

    def test_context_windows_and_budgets_are_bounded(self) -> None:
        self.assertEqual(context_window("gemini", "gemini-3-flash"), 1_048_576)
        self.assertEqual(context_window("ollama", "llama3"), 32_768)
        self.assertEqual(context_window("unknown", "model"), 32_000)
        budget = context_budget("custom", "local", 4096)
        self.assertGreaterEqual(budget, 4096)
        self.assertLess(budget, 32_768)

    def test_history_selection_keeps_the_newest_rows(self) -> None:
        rows = [
            {"role": "user", "content": "old " * 400},
            {"role": "assistant", "content": "middle " * 400},
            {"role": "user", "content": "newest"},
        ]
        selected, dropped = select_rows(rows, 30)
        self.assertEqual(selected[-1]["content"], "newest")
        self.assertTrue(dropped)
        history = [
            {"role": "user", "text": "old " * 10},
            {"role": "assistant", "text": "recent"},
        ]
        self.assertEqual(select_history(history, 20)[-1]["text"], "recent")
        self.assertEqual(select_history(history, 0), [])

    def test_condensed_summary_is_short_and_labelled_by_speaker(self) -> None:
        rows = [
            {"role": "user", "content": "I prefer tea."},
            {"role": "assistant", "content": "Noted."},
        ]
        summary = condensed_summary(rows)
        self.assertIn("You: I prefer tea.", summary)
        self.assertIn("Snugger: Noted.", summary)


class AssistantContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config = Config(config_dir=self.root / "config")
        self.store = Store(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _assistant(self, result: LLMResult, budget: int = 10_000):
        class CapturingLLM:
            def __init__(self) -> None:
                self.history: list[dict] = []
                self.system = ""

            def context_token_budget(self) -> int:
                return budget

            def will_use_cloud(self) -> bool:
                return False

            def generate(self, history, system, declarations, **kwargs):
                self.history = list(history)
                self.system = system
                return result

        llm = CapturingLLM()
        return Assistant(
            self.config,
            self.store,
            Mock(declarations=lambda: []),
            None,
            llm,
        ), llm  # type: ignore[arg-type]

    def test_long_conversations_are_budgeted_and_condensed(self) -> None:
        conversation = self.store.active_conversation_id()
        for index in range(80):
            self.store.add_message(
                "user" if index % 2 == 0 else "assistant",
                f"Turn {index}. " + ("context " * 150),
                conversation,
            )
        assistant, llm = self._assistant(
            LLMResult(text="answer", model="m", provider="custom")
        )
        reply = assistant.respond(
            "What did we decide at the end?",
            ToolContext(config=self.config, store=self.store),
        )
        self.assertEqual(reply, "answer")
        self.assertLess(len(llm.history), 80)
        self.assertEqual(llm.history[-1]["text"], "What did we decide at the end?")
        self.assertIn("Condensed earlier turns", llm.system)

    def test_a_summary_stands_in_for_older_messages(self) -> None:
        conversation = self.store.active_conversation_id()
        for index in range(50):
            self.store.add_message(
                "user" if index % 2 == 0 else "assistant",
                f"Turn {index}. " + ("detail " * 180),
                conversation,
            )
        self.store.set_conversation_summary(
            conversation, "We agreed to keep the garden plan simple."
        )
        assistant, llm = self._assistant(
            LLMResult(text="answer", model="m", provider="custom")
        )
        assistant.respond(
            "Where did we land?",
            ToolContext(config=self.config, store=self.store),
        )
        self.assertIn("Conversation summary so far", llm.system)
        self.assertIn("keep the garden plan simple", llm.system)

    def test_only_relevant_facts_enter_the_prompt(self) -> None:
        self.store.remember("coffee order", "Black, one sugar")
        self.store.remember("dentist", "Friday at nine")
        assistant = Assistant(
            self.config, self.store, None, None  # type: ignore[arg-type]
        )
        prompt = assistant.system_prompt("What coffee should I order?")
        self.assertIn("coffee order", prompt)
        self.assertNotIn("dentist", prompt)
        self.assertIn("nothing relevant saved", assistant.system_prompt("weather"))

    def test_cloud_memory_can_be_switched_off(self) -> None:
        self.store.remember("coffee order", "Black, one sugar")
        self.config.set("memory_cloud_enabled", False, save=False)

        class CloudLLM:
            def will_use_cloud(self) -> bool:
                return True

            def context_token_budget(self) -> int:
                return 10_000

        assistant = Assistant(
            self.config, self.store, None, None, CloudLLM()  # type: ignore[arg-type]
        )
        prompt = assistant.system_prompt("What coffee should I order?")
        self.assertIn("withheld", prompt)
        self.assertNotIn("Black, one sugar", prompt)

    def test_temporary_conversations_do_not_reach_the_database(self) -> None:
        assistant, _llm = self._assistant(
            LLMResult(text="temporary answer", model="m", provider="custom")
        )
        assistant.respond(
            "A private question",
            ToolContext(config=self.config, store=self.store),
            persist=False,
        )
        self.assertEqual(self.store.conversation_messages(), [])
        self.assertEqual(
            [row["role"] for row in assistant.ephemeral_messages()],
            ["user", "assistant"],
        )
        assistant.drop_last_ephemeral_assistant()
        self.assertEqual(
            [row["role"] for row in assistant.ephemeral_messages()], ["user"]
        )
        assistant.clear_ephemeral()
        self.assertEqual(assistant.ephemeral_messages(), [])

    def test_memory_tools_respect_a_temporary_conversation(self) -> None:
        ctx = ToolContext(
            config=self.config,
            store=self.store,
            allow_memory_write=False,
        )
        with self.assertRaises(ToolError):
            remember({"key": "coffee", "value": "Black"}, ctx)
        self.assertEqual(self.store.recall("coffee"), [])


if __name__ == "__main__":
    unittest.main()
