"""Ask every configured provider the same question, visibly and honestly.

This is a comparison, not a vote. Each answer keeps its provider and model
label, failures stay visible, and Snugger never invents a consensus that the
models did not produce. No conversation history or tools are sent.
"""

from __future__ import annotations

from threading import Event
from typing import Callable

from .llm import LLMClient, LLMResult
from .research import report_content

SECOND_OPINION_PREFIX = "Second opinion:"
SYSTEM = (
    "You are giving one independent answer as part of a side-by-side model "
    "comparison. Answer the question directly and completely. You have no tools "
    "and no conversation history. Do not mention the comparison, do not guess "
    "what another model would say, and do not invent facts, sources or actions. "
    "If the question lacks a fact you need, state the assumption. Use Markdown."
)


def second_opinion_request(text: str) -> str | None:
    """Return the question after the explicit prefix, if present."""
    cleaned = str(text or "").strip()
    prefix, colon, remainder = cleaned.partition(":")
    if not colon or (prefix + colon).casefold() != SECOND_OPINION_PREFIX.casefold():
        return None
    return remainder.strip()


def run_second_opinion(
    text: str,
    llm: LLMClient,
    stop: Event,
    on_status: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    question = second_opinion_request(text)
    if question is None:
        return f"Write a question after **{SECOND_OPINION_PREFIX}**.", ""
    if not question:
        return "Write a question to compare across your connected providers.", ""
    if len(question) > 4_000:
        return "Keep the comparison question under 4,000 characters.", ""
    providers = llm.providers()
    if not providers:
        return llm._unavailable_error(), ""
    if len(providers) < 2:
        return (
            "A second opinion needs at least two connected providers. Add another "
            "key in Settings → Intelligence, or turn off provider pinning and "
            "enable fallback only if you are comfortable sending the question to "
            "more than one provider.",
            "",
        )
    if on_status:
        on_status("Asking each connected provider")
    results = llm.compare(
        [{"role": "user", "text": question}],
        SYSTEM,
        stop_event=stop,
    )
    if stop.is_set() or any(result.cancelled for result in results):
        return "Stopped.", ""
    return _render(results), _meta(results)


def _render(results: list[LLMResult]) -> str:
    lines = [
        "## Second opinion",
        "",
        "_Each provider answered independently. No answer was merged or voted on._",
        "",
    ]
    for result in results:
        label = result.label or result.provider or "Provider"
        lines.append(f"### {label}")
        lines.append("")
        if result.cancelled:
            lines.append("_Stopped._")
        elif result.error:
            lines.append(f"_Unavailable: {result.error.strip()[:500]}_")
        else:
            text = report_content(result.text.strip()) or "_The provider returned an empty answer._"
            if result.truncated:
                text += "\n\n_[This answer reached the model's output limit.]_"
            lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip()


def _meta(results: list[LLMResult]) -> str:
    labels = [
        result.meta_label or result.label
        for result in results
        if result.meta_label or result.label
    ]
    return "  |  ".join(dict.fromkeys(labels))[:500]
