"""The conversation loop: model, tools, permission gate, stored history."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable

from google.genai import types

from .config import Config
from .llm import GeminiLLM, LLMResult
from .logging_setup import get_logger
from .safety import SafetyGate
from .store import Store
from .tools.base import ToolContext, ToolRegistry

log = get_logger("snugger.assistant")


class Assistant:
    def __init__(
        self,
        config: Config,
        store: Store,
        registry: ToolRegistry,
        gate: SafetyGate,
        llm: GeminiLLM | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.registry = registry
        self.gate = gate
        self.llm = llm or GeminiLLM(config)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ prompt

    def system_prompt(self) -> str:
        now = datetime.now()
        user = str(self.config.get("user_name", "")).strip() or "the person"
        city = str(self.config.get("city", "")).strip()
        facts = self.store.recall()
        fact_lines = (
            "\n".join(f"- {row['key']}: {row['value']}" for row in facts[:25])
            if facts
            else "- (nothing saved yet)"
        )
        return f"""You are Snugger, a calm and capable assistant that lives on {user}'s Windows laptop.
You are not a website chatbot. You can actually do things through tools.

Today is {now.strftime('%A, %B %d, %Y')}. The local time is {now.strftime('%I:%M %p').lstrip('0')}.
{f'The person is in {city}.' if city else ''}

How to speak:
- Plain, warm, direct. Short paragraphs. No corporate filler.
- Do not use emoji unless the person does.
- Say what you did, not what you are "about to" do after a tool has already run.
- If you do not know, say so. Never invent system state, mail, weather or tasks.

How to act:
- Use tools for facts and actions. A tool result is the only proof something happened.
- Ask before anything irreversible. The app also shows a confirmation, so wait for it.
- Keep private data private. Do not open credential files, browser databases or keys.
- When planning a day, look at tasks and events first, then give a short ordered plan.
- For mail, lead with what matters: who wrote, what they need, and any deadline. Do not send without explicit approval.
- When the person asks for several things, do them in a sensible order and report only the useful results.
- If a tool fails, explain the failure in one sentence and offer the next step.

Things you already know about the person:
{fact_lines}
"""

    # -------------------------------------------------------------- conversation

    def _contents(self, limit: int = 28) -> list[Any]:
        rows = self.store.recent_messages(limit)
        contents: list[Any] = []
        for row in rows:
            role = "model" if row["role"] == "assistant" else "user"
            text = row["content"].strip()
            if text:
                contents.append(
                    types.Content(role=role, parts=[types.Part(text=text)])
                )
        return contents

    def respond(
        self,
        text: str,
        ctx: ToolContext,
        on_status: Callable[[str], None] | None = None,
    ) -> str:
        text = (text or "").strip()
        if not text:
            return "I didn't catch that."
        with self._lock:
            self.store.add_message("user", text)
            contents = self._contents()
            system = self.system_prompt()
            declarations = self.registry.declarations()

            for step in range(6):
                if ctx.stop_event.is_set():
                    return "Stopped."
                if on_status and step == 0:
                    on_status("Thinking")
                result: LLMResult = self.llm.generate(
                    contents, system, declarations
                )
                if result.error:
                    self.store.add_message("assistant", result.error)
                    return result.error

                if result.calls:
                    if result.content is not None:
                        contents.append(result.content)
                    for call in result.calls:
                        name = str(call.get("name") or "")
                        args = call.get("args") or {}
                        if on_status:
                            on_status(f"Using {name.replace('_', ' ')}")
                        tool_result = self.registry.execute(
                            name, args, ctx, self.gate
                        )
                        contents.append(
                            types.Content(
                                role="user",
                                parts=[
                                    types.Part.from_function_response(
                                        name=name,
                                        response={"result": tool_result[:14000]},
                                    )
                                ],
                            )
                        )
                    continue

                reply = result.text.strip()
                if not reply:
                    reply = "I don't have an answer for that one."
                self.store.add_message("assistant", reply)
                return reply

            reply = (
                "I stopped after several tool steps to avoid going in circles. "
                "Tell me the next step and I'll continue."
            )
            self.store.add_message("assistant", reply)
            return reply

    def clear(self) -> None:
        self.store.clear_messages()
