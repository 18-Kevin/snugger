"""Tasks and reminders."""

from __future__ import annotations

from ..safety import Risk
from ..timeparse import human_when, iso, parse_when
from .base import ToolContext, tool

PRIORITIES = {"low": 0, "normal": 1, "medium": 1, "high": 2}


def _priority(value: str) -> int:
    return PRIORITIES.get(str(value or "normal").lower(), 1)


@tool(
    "add_task",
    "Add a task or to-do. The due date can be natural language such as "
    "'tomorrow at 5pm' or 'friday 9am'.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "due": {"type": "string", "description": "Optional natural-language date."},
            "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            "notes": {"type": "string"},
        },
        "required": ["title"],
    },
    category="tasks",
)
def add_task(args: dict, ctx: ToolContext) -> str:
    title = str(args.get("title", "")).strip()
    if not title:
        return "What is the task?"
    due_text = str(args.get("due", "")).strip()
    due = parse_when(due_text) if due_text else None
    if due_text and not due:
        return f"I could not understand the date {due_text!r}. Try 'tomorrow at 5pm'."
    task_id = ctx.store.add_task(
        title,
        notes=str(args.get("notes", "")),
        due_at=iso(due),
        priority=_priority(args.get("priority", "normal")),
    )
    ctx.refresh("tasks")
    if due:
        return f"Added task {task_id}: {title} — {human_when(due)}."
    return f"Added task {task_id}: {title}."


@tool(
    "list_tasks",
    "List tasks. View can be today, upcoming, all, done or overdue.",
    {
        "type": "object",
        "properties": {
            "view": {
                "type": "string",
                "enum": ["today", "upcoming", "all", "done", "overdue"],
            }
        },
        "required": [],
    },
    category="tasks",
)
def list_tasks(args: dict, ctx: ToolContext) -> str:
    view = str(args.get("view", "all")).lower()
    if view not in {"today", "upcoming", "all", "done", "overdue"}:
        view = "all"
    tasks = ctx.store.list_tasks(view)
    if not tasks:
        return f"No {view} tasks."
    lines = []
    for task in tasks:
        mark = "✓" if task["done"] else "○"
        due = f" — {human_when(task['due_at'])}" if task.get("due_at") else ""
        priority = " !!" if task.get("priority", 1) >= 2 else ""
        lines.append(f"{mark} #{task['id']} {task['title']}{due}{priority}")
    return "\n".join(lines)


@tool(
    "complete_task",
    "Mark a task complete by its number or by words from its title.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    category="tasks",
)
def complete_task(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which task should I complete?"
    if query.lstrip("#").isdigit():
        task = ctx.store.get_task(int(query.lstrip("#")))
        if not task:
            return f"There is no task #{query}."
        ctx.store.complete_task(task["id"])
        ctx.refresh("tasks")
        return f"Completed {task['title']}."
    matches = ctx.store.find_tasks(query)
    if not matches:
        return f"No open task matches {query!r}."
    if len(matches) > 1:
        listing = "\n".join(f"#{t['id']} {t['title']}" for t in matches[:8])
        return f"Which one?\n{listing}"
    task = matches[0]
    ctx.store.complete_task(task["id"])
    ctx.refresh("tasks")
    return f"Completed {task['title']}."


@tool(
    "delete_task",
    "Delete a task by number or words from its title.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    risk=Risk.ASK,
    category="tasks",
    action_label="delete a task",
)
def delete_task(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which task should I delete?"
    if query.lstrip("#").isdigit():
        task = ctx.store.get_task(int(query.lstrip("#")))
    else:
        matches = ctx.store.find_tasks(query, include_done=True)
        if len(matches) > 1:
            listing = "\n".join(f"#{t['id']} {t['title']}" for t in matches[:8])
            return f"Which one?\n{listing}"
        task = matches[0] if matches else None
    if not task:
        return f"No task matches {query!r}."
    ctx.store.delete_task(task["id"])
    ctx.refresh("tasks")
    return f"Deleted {task['title']}."


@tool(
    "set_reminder",
    "Set a reminder. Snugger will show a notification and speak when it is due.",
    {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "when": {"type": "string", "description": "e.g. 'in 20 minutes' or 'tomorrow 9am'."},
        },
        "required": ["text", "when"],
    },
    category="tasks",
)
def set_reminder(args: dict, ctx: ToolContext) -> str:
    text = str(args.get("text", "")).strip()
    when_text = str(args.get("when", "")).strip()
    if not text or not when_text:
        return "Tell me what to remind you about and when."
    when = parse_when(when_text)
    if not when:
        return f"I could not understand the time {when_text!r}."
    task_id = ctx.store.add_task(text, due_at=iso(when), priority=2)
    ctx.refresh("tasks")
    return f"Reminder set for {human_when(when)}: {text} (task #{task_id})."
