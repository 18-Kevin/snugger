"""Token-aware conversation context.

The assistant used to send a fixed number of messages. That is both too much
for long technical chats and too little for short ones. These helpers estimate
size, choose a conservative window for the provider, and keep the newest turns
that fit. A stored summary stands in for anything older that was dropped.
"""

from __future__ import annotations

import re
from typing import Any

from .research import REPORT_MARKER

DEFAULT_CONTEXT_WINDOW = 32_000
MAX_CONTEXT_BUDGET = 100_000

# Conservative input limits. Local servers can be smaller than their model;
# OpenRouter routes to many models, so both use a safe default until the person
# chooses a larger context deliberately.
_CONTEXT_WINDOWS = (
    ("gemini", None, 1_048_576),
    ("anthropic", None, 200_000),
    ("openai", "gpt-4.1", 1_047_576),
    ("openai", "gpt-4o", 128_000),
    ("openai", "gpt-5", 400_000),
    ("openai", "gpt-6", 400_000),
    ("openai", None, 128_000),
    ("openrouter", None, 128_000),
    ("ollama", None, 32_768),
    ("custom", None, 32_768),
)


def estimate_tokens(text: str) -> int:
    """A cheap, deliberately cautious estimate for budgeting only.

    English averages roughly four characters per token. Non-ASCII text is
    counted closer to one token per character so Chinese, Japanese, Arabic and
    emoji do not silently overflow a provider's context.
    """
    value = str(text or "")
    ascii_count = sum(1 for char in value if ord(char) < 128)
    non_ascii = len(value) - ascii_count
    return max(1, (ascii_count + 3) // 4 + non_ascii)


def context_window(provider: str, model: str) -> int:
    name = (model or "").lower()
    for known_provider, prefix, window in _CONTEXT_WINDOWS:
        if provider != known_provider:
            continue
        if prefix is None or name.startswith(prefix):
            return window
    return DEFAULT_CONTEXT_WINDOW


def context_budget(provider: str, model: str, output_tokens: int = 4096) -> int:
    window = context_window(provider, model)
    reserve = max(2048, int(output_tokens)) + 4096
    return max(4096, min(window - reserve, MAX_CONTEXT_BUDGET))


def select_rows(
    rows: list[dict[str, Any]], max_tokens: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (newest rows that fit, older rows that were dropped)."""
    if max_tokens <= 0:
        return [], list(rows)
    selected: list[dict[str, Any]] = []
    used = 0
    index = len(rows) - 1
    while index >= 0:
        row = rows[index]
        cost = estimate_tokens(str(row.get("content") or "")) + 6
        if selected and used + cost > max_tokens:
            break
        selected.append(row)
        used += cost
        index -= 1
    selected.reverse()
    return selected, list(rows[: index + 1])


def select_history(
    history: list[dict[str, Any]], max_tokens: int
) -> list[dict[str, Any]]:
    if max_tokens <= 0:
        return []
    selected: list[dict[str, Any]] = []
    used = 0
    for item in reversed(history):
        cost = estimate_tokens(str(item.get("text") or "")) + 6
        if selected and used + cost > max_tokens:
            break
        selected.append(item)
        used += cost
    selected.reverse()
    return selected


def condensed_summary(rows: list[dict[str, Any]], limit: int = 1400) -> str:
    """A deterministic stand-in when the person has not asked for a summary.

    It is clearly labelled as condensed context rather than presented as a
    model-written summary. Only short excerpts are kept so the result stays
    cheap and cannot itself flood the context window.
    """
    lines: list[str] = []
    for row in rows[-10:]:
        content = str(row.get("content") or "")
        if content.startswith(REPORT_MARKER):
            continue
        text = re.sub(r"\s+", " ", content).strip()
        if not text:
            continue
        speaker = "You" if row.get("role") == "user" else "Snugger"
        lines.append(f"- {speaker}: {text[:220]}")
    if not lines:
        return ""
    joined = "\n".join(lines)
    if len(joined) > limit:
        joined = joined[-limit:]
    return joined
