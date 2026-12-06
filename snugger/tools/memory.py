"""Long-term facts and notes the person wants Snugger to keep."""

from __future__ import annotations

from ..safety import Risk
from .base import ToolContext, ToolError, tool


def _memory_writes_allowed(ctx: ToolContext) -> None:
    if not getattr(ctx, "allow_memory_write", True):
        raise ToolError(
            "Memory is off for this conversation, so nothing was saved or deleted."
        )


@tool(
    "remember",
    "Remember a durable fact about the person, such as a preference, a name or a "
    "recurring detail. Keep it short.",
    {
        "type": "object",
        "properties": {
            "key": {"type": "string", "description": "Short label, e.g. 'coffee order'."},
            "value": {"type": "string"},
        },
        "required": ["key", "value"],
    },
    category="memory",
    repeatable=False,
)
def remember(args: dict, ctx: ToolContext) -> str:
    key = str(args.get("key", "")).strip()
    value = str(args.get("value", "")).strip()
    if not key or not value:
        return "I need both a label and the fact to remember."
    _memory_writes_allowed(ctx)
    ctx.store.remember(key, value)
    ctx.refresh("memory")
    return f"Remembered: {key} — {value}."


@tool(
    "recall",
    "Look up saved facts. Leave the query empty to see everything Snugger remembers.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": [],
    },
    category="memory",
)
def recall(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    rows = ctx.store.recall(query or None)
    if not rows:
        return "I do not have anything saved about that."
    return "\n".join(f"• {row['key']}: {row['value']}" for row in rows)


@tool(
    "forget",
    "Delete a saved fact by its label.",
    {
        "type": "object",
        "properties": {"key": {"type": "string"}},
        "required": ["key"],
    },
    risk=Risk.ASK,
    category="memory",
    action_label="forget a saved fact",
    repeatable=False,
)
def forget(args: dict, ctx: ToolContext) -> str:
    key = str(args.get("key", "")).strip()
    if not key:
        return "Which fact should I forget?"
    _memory_writes_allowed(ctx)
    if ctx.store.forget(key):
        ctx.refresh("memory")
        return f"Forgot {key}."
    return f"I did not have anything saved under {key!r}."


@tool(
    "list_notes",
    "List notes saved in Snugger.",
    {"type": "object", "properties": {}, "required": []},
    category="memory",
)
def list_notes(args: dict, ctx: ToolContext) -> str:
    notes = ctx.store.list_notes(20)
    if not notes:
        return "No notes yet."
    return "\n".join(
        f"• #{note['id']} {note['title']} — {note['updated_at'][:10]}" for note in notes
    )
