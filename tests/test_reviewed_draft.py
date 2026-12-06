from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from snugger.assistant import Assistant
from snugger.config import Config
from snugger.llm import LLMResult, ToolCall
from snugger.reviewed_draft import DRAFT_PREFIX, RESUME_REQUEST
from snugger.safety import SafetyGate
from snugger.store import Store
from snugger.tools import build_registry
from snugger.tools.base import ToolContext


class ReviewedDraftTests(unittest.TestCase):
    def test_stop_during_review_preserves_the_finished_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp) / "test.db")) as store:
            config = Config(config_dir=Path(tmp) / "config")
            assistant = Assistant(config, store, build_registry(), SafetyGate(config, store))
            context = ToolContext(config=config, store=store)
            conversation_id = store.active_conversation_id()

            save_checkpoint = store.checkpoint_reviewed_draft

            def stop_after_draft(draft_id: int, steps: list[dict[str, str]]) -> bool:
                saved = save_checkpoint(draft_id, steps)
                if len(steps) == 2:
                    context.stop_event.set()
                return saved

            with patch.object(assistant.llm, "generate", side_effect=[
                LLMResult(text="Plan the worksheet"),
                LLMResult(text="Draft the worksheet"),
            ]) as model, patch.object(store, "checkpoint_reviewed_draft", side_effect=stop_after_draft):
                reply = assistant.respond(f"{DRAFT_PREFIX} Make a worksheet.", context)
            self.assertTrue(reply.startswith("Stopped."))
            self.assertEqual(model.call_count, 2)
            self.assertEqual(len(store.get_reviewed_draft(conversation_id)["steps"]), 2)

    def test_completed_stage_survives_reopen_and_fallback_respects_routing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Config(config_dir=root / "config")
            settings = {
                "network_mode": "cloud",
                "llm_provider": "auto",
                "llm_model": "gemini-2.0-flash",
                "openai_model": "gpt-5-mini",
            }
            for key, value in settings.items():
                config.set(key, value, save=False)
            with patch.object(Config, "_save_secrets"):
                config.set_secret("gemini_api_key", "test-gemini")
                config.set_secret("openai_api_key", "test-openai")
            registry = build_registry()
            db_path = root / "test.db"
            store = Store(db_path)
            try:
                conversation_id = store.active_conversation_id()
                store.add_message("user", "Unrelated private conversation text")
                assistant = Assistant(config, store, registry, SafetyGate(config, store))
                context = ToolContext(config=config, store=store)
                plan = LLMResult(text="Plan learning goals", model="gpt-5-mini", provider="openai")
                with patch("snugger.llm.OpenAIAdapter.generate", side_effect=[plan, RuntimeError("offline")]) as openai, patch(
                    "snugger.llm.GeminiAdapter.generate", side_effect=RuntimeError("offline")
                ):
                    reply = assistant.respond(f"{DRAFT_PREFIX} A worksheet about fractions", context)
                self.assertIn(RESUME_REQUEST, reply)
                self.assertEqual(openai.call_args_list[0].args[4].max_output_tokens, 900)
                self.assertEqual(store.get_reviewed_draft(conversation_id)["steps"][0]["text"], "Plan learning goals")
            finally:
                store.close()

            store = Store(db_path)
            try:
                assistant = Assistant(config, store, registry, SafetyGate(config, store))
                context = ToolContext(config=config, store=store)
                draft = LLMResult(text="Worksheet draft", model="gemini-2.0-flash", provider="gemini")
                final = LLMResult(text="# Fractions\nTry 1/2 + 1/4.", model="gpt-5-mini", provider="openai")
                with patch("snugger.llm.GeminiAdapter.generate", return_value=draft) as gemini, patch(
                    "snugger.llm.OpenAIAdapter.generate", return_value=final
                ) as openai, patch.object(registry, "execute_result") as run_tool:
                    reply = assistant.respond(RESUME_REQUEST, context, conversation_id=conversation_id)
                self.assertEqual(reply, final.text)
                self.assertEqual(gemini.call_count, 1)
                self.assertEqual(openai.call_count, 1)
                run_tool.assert_not_called()
                for adapter in (gemini, openai):
                    args = adapter.call_args.args
                    self.assertEqual(args[3], [])
                    self.assertNotIn("Unrelated private", str(args[1]))
                    self.assertIn("Plan learning goals", str(args[1]))
                self.assertEqual(len(store.get_reviewed_draft(conversation_id)["steps"]), 3)
                self.assertTrue(store.delete_conversation(conversation_id))
                self.assertIsNone(store.get_reviewed_draft(conversation_id))
            finally:
                store.close()

    def test_private_request_with_tool_response_creates_no_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp) / "test.db")) as store:
            config = Config(config_dir=Path(tmp) / "config")
            registry = build_registry()
            assistant = Assistant(config, store, registry, SafetyGate(config, store))
            call = ToolCall("1", "create_calendar_event", {})
            with patch.object(assistant.llm, "generate", return_value=LLMResult(calls=[call])), patch.object(
                registry, "execute_result"
            ) as execute:
                reply = assistant.respond(
                    f"{DRAFT_PREFIX} Draft a lesson", ToolContext(config=config, store=store),
                    persist=False,
                )
            execute.assert_not_called()
            self.assertIn("did not return a complete draft", reply)
            self.assertIsNone(store.get_reviewed_draft(store.active_conversation_id()))
            self.assertEqual(store.conversation_messages(), [])
