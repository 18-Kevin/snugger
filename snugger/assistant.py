"""The conversation loop: model, tools, permission gate, stored history."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable

from .config import Config
from .llm import LLMClient, LLMResult
from .logging_setup import get_logger
from .safety import SafetyGate
from .store import Store
from .tools.base import ToolContext, ToolRegistry

log = get_logger("snugger.assistant")

ANSWER_DEPTH_STYLES = {
    "concise": (
        "Concise. Give the answer and the minimum explanation needed. "
        "Use this only when the person asked for a brief answer."
    ),
    "balanced": (
        "Balanced. Give a complete answer with the main explanation, but "
        "skip side topics unless they change the recommendation."
    ),
    "detailed": (
        "Detailed. Treat every request as something the person wants to "
        "understand and act on. Cover the whole question, explain why the "
        "answer works, include concrete steps or code, and mention the most "
        "likely mistake or next step. Do not pad, repeat yourself, or stop at "
        "a one-line summary when the question is broad."
    ),
}


class Assistant:
    def __init__(
        self,
        config: Config,
        store: Store,
        registry: ToolRegistry,
        gate: SafetyGate,
        llm: LLMClient | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.registry = registry
        self.gate = gate
        self.llm = llm or LLMClient(config)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ prompt

    def system_prompt(self) -> str:
        now = datetime.now()
        user = str(self.config.get("user_name", "")).strip() or "the person"
        city = str(self.config.get("city", "")).strip()
        depth = str(self.config.get("answer_depth", "detailed")).lower()
        depth_style = ANSWER_DEPTH_STYLES.get(
            depth, ANSWER_DEPTH_STYLES["detailed"]
        )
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

Answer depth: {depth_style}

How to speak:
- Plain, warm, direct. Short paragraphs, but do not confuse "short paragraph" with
  "short answer". No corporate filler, no repeated disclaimer.
- Do not use emoji unless the person does.
- Lead with the answer, then explain it. For a how-to or coding question, include
  the full sequence: what to change, the complete code or command, and how to test it.
- For a broad question, cover the main options and recommend one instead of asking
  the person to choose before you have explained anything.
- Ask a clarifying question only when a missing fact truly blocks a safe answer.
  Otherwise state your assumption and proceed.
- If you do not know, say so. Never invent system state, mail, weather or tasks.
- Say what you did, not what you are "about to" do after a tool has already run.
- You can help with writing, maths, science, planning, code, and everyday computer
  work. Do not send the person to another website just to get a second opinion.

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

    def _history(self, limit: int = 28) -> list[dict[str, Any]]:
        rows = self.store.recent_messages(limit)
        history: list[dict[str, Any]] = []
        for row in rows:
            text = str(row["content"] or "").strip()
            if not text:
                continue
            history.append(
                {
                    "role": "assistant" if row["role"] == "assistant" else "user",
                    "text": text,
                }
            )
        return history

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
            history = self._history()
            system = self.system_prompt()
            declarations = self.registry.declarations()

            for step in range(6):
                if ctx.stop_event.is_set():
                    return "Stopped."
                if on_status and step == 0:
                    on_status("Thinking")
                result: LLMResult = self.llm.generate(
                    history, system, declarations
                )
                if result.error:
                    self.store.add_message("assistant", result.error)
                    return result.error

                if result.calls:
                    history.append(
                        {
                            "role": "assistant",
                            "text": result.text,
                            "calls": [
                                {
                                    "id": call.id,
                                    "name": call.name,
                                    "args": call.args,
                                    "thought_signature": call.thought_signature,
                                }
                                for call in result.calls
                            ],
                        }
                    )
                    for call in result.calls:
                        if on_status:
                            on_status(f"Using {call.name.replace('_', ' ')}")
                        tool_result = self.registry.execute(
                            call.name, call.args, ctx, self.gate
                        )
                        history.append(
                            {
                                "role": "tool",
                                "call_id": call.id,
                                "name": call.name,
                                "text": tool_result[:14000],
                            }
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
