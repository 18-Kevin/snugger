"""Tasks and reminders."""

from __future__ import annotations

from ..safety import Risk
from ..timeparse import human_when, iso, parse_when
from .base import ToolContext, tool

PRIORITIES = {"low": 0, "normal": 1, "medium": 1, "high": 2}


def _priority(value: str) -> int:
    return PRIORITIES.get(str(value or "normal").lower(), 1)


def _task_line(task: dict, indent: str = "") -> str:
    mark = "✓" if task.get("done") else "○"
    due = f" — {human_when(task['due_at'])}" if task.get("due_at") else ""
    bits = []
    if task.get("priority", 1) >= 2:
        bits.append("high priority")
    if task.get("recurrence"):
        bits.append(str(task["recurrence"]))
    if task.get("tags"):
        bits.append("tags: " + str(task["tags"]))
    if task.get("snoozed_until"):
        bits.append("snoozed until " + human_when(task["snoozed_until"]))
    extra = f" ({'; '.join(bits)})" if bits else ""
    return f"{indent}{mark} #{task['id']} {task['title']}{due}{extra}"


@tool(
    "add_task",
    "Add a task or to-do. The due date can be natural language such as "
    "'tomorrow at 5pm' or 'friday 9am'. Optional tags and a repeat schedule are "
    "supported; set parent to add a subtask.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "due": {"type": "string", "description": "Optional natural-language date."},
            "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            "notes": {"type": "string"},
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional labels such as home, work or errand.",
            },
            "recurrence": {
                "type": "string",
                "enum": [
                    "",
                    "daily",
                    "weekdays",
                    "weekly",
                    "biweekly",
                    "monthly",
                    "yearly",
                ],
                "description": "How often the task repeats. Empty means never.",
            },
            "parent": {
                "type": "string",
                "description": "Optional parent task number or words from its title.",
            },
        },
        "required": ["title"],
    },
    category="tasks",
    repeatable=False,
)
def add_task(args: dict, ctx: ToolContext) -> str:
    title = str(args.get("title", "")).strip()
    if not title:
        return "What is the task?"
    due_text = str(args.get("due", "")).strip()
    due = parse_when(due_text) if due_text else None
    if due_text and not due:
        return f"I could not understand the date {due_text!r}. Try 'tomorrow at 5pm'."
    parent_id = 0
    parent_text = str(args.get("parent", "")).strip()
    if parent_text:
        parent = _find_one_task(ctx, parent_text)
        if parent is None:
            return f"I could not find a task matching {parent_text!r}."
        parent_id = int(parent["id"])
    recurrence = str(args.get("recurrence", "") or "").strip().lower()
    if recurrence not in {"", "daily", "weekdays", "weekly", "biweekly", "monthly", "yearly"}:
        return f"I do not know the repeat schedule {recurrence!r}."
    if recurrence and not due:
        return (
            "A repeating task needs a due date so I know when the next one "
            "should start."
        )
    task_id = ctx.store.add_task(
        title,
        notes=str(args.get("notes", "")),
        due_at=iso(due),
        priority=_priority(args.get("priority", "normal")),
        recurrence=recurrence,
        tags=args.get("tags") or [],
        parent_id=parent_id,
    )
    ctx.refresh("tasks")
    repeat = f" Repeats {recurrence}." if recurrence else ""
    parent_note = f" as a subtask of #{parent_id}" if parent_id else ""
    if due:
        return f"Added task {task_id}{parent_note}: {title} — {human_when(due)}.{repeat}"
    return f"Added task {task_id}{parent_note}: {title}.{repeat}"


def _find_one_task(ctx: ToolContext, query: str) -> dict | None:
    text = query.strip()
    if text.lstrip("#").isdigit():
        return ctx.store.get_task(int(text.lstrip("#")))
    matches = ctx.store.find_tasks(text, include_done=True)
    return matches[0] if len(matches) == 1 else None


@tool(
    "list_tasks",
    "List tasks. View can be today, upcoming, all, done or overdue. Optional tag "
    "filter; subtasks are shown under their parent.",
    {
        "type": "object",
        "properties": {
            "view": {
                "type": "string",
                "enum": ["today", "upcoming", "all", "done", "overdue"],
            },
            "tag": {"type": "string"},
        },
        "required": [],
    },
    category="tasks",
)
def list_tasks(args: dict, ctx: ToolContext) -> str:
    view = str(args.get("view", "all")).lower()
    if view not in {"today", "upcoming", "all", "done", "overdue"}:
        view = "all"
    tag = str(args.get("tag", "")).strip()
    tasks = ctx.store.list_tasks(view, tag=tag)
    if not tasks:
        suffix = f" tagged {tag!r}" if tag else ""
        return f"No {view} tasks{suffix}."
    lines: list[str] = []
    for task in tasks:
        lines.append(_task_line(task))
        for child in ctx.store.subtasks(int(task["id"])):
            lines.append(_task_line(child, "   ↳ "))
    return "\n".join(lines)


@tool(
    "complete_task",
    "Mark a task complete by its number or by words from its title. A repeating "
    "task immediately creates its next occurrence.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    category="tasks",
    repeatable=False,
)
def complete_task(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which task should I complete?"
    if query.lstrip("#").isdigit():
        task = ctx.store.get_task(int(query.lstrip("#")))
        if not task:
            return f"There is no task #{query}."
    else:
        matches = ctx.store.find_tasks(query)
        if not matches:
            return f"No open task matches {query!r}."
        if len(matches) > 1:
            listing = "\n".join(f"#{t['id']} {t['title']}" for t in matches[:8])
            return f"Which one?\n{listing}"
        task = matches[0]
    ok, next_task = ctx.store.complete_task_and_schedule(int(task["id"]))
    if not ok:
        return f"I could not complete {task['title']}."
    ctx.refresh("tasks")
    if next_task:
        return (
            f"Completed {task['title']}. The next occurrence is "
            f"#{next_task['id']} — {human_when(next_task.get('due_at'))}."
        )
    return f"Completed {task['title']}."


@tool(
    "update_task",
    "Change an existing task's title, due date, priority, notes, tags or repeat "
    "schedule. Use a task number or words from its title.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "title": {"type": "string"},
            "due": {"type": "string"},
            "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            "notes": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "recurrence": {
                "type": "string",
                "enum": [
                    "",
                    "daily",
                    "weekdays",
                    "weekly",
                    "biweekly",
                    "monthly",
                    "yearly",
                ],
            },
        },
        "required": ["query"],
    },
    category="tasks",
    repeatable=False,
)
def update_task(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which task should I change?"
    if query.lstrip("#").isdigit():
        task = ctx.store.get_task(int(query.lstrip("#")))
    else:
        matches = ctx.store.find_tasks(query)
        if len(matches) > 1:
            listing = "\n".join(f"#{t['id']} {t['title']}" for t in matches[:8])
            return f"Which one?\n{listing}"
        task = matches[0] if matches else None
    if not task:
        return f"No open task matches {query!r}."
    changes: dict = {}
    if "title" in args and str(args["title"]).strip():
        changes["title"] = str(args["title"]).strip()
    if "notes" in args:
        changes["notes"] = str(args["notes"])
    if "priority" in args:
        changes["priority"] = _priority(args["priority"])
    if "tags" in args:
        changes["tags"] = args.get("tags") or []
    if "recurrence" in args:
        recurrence = str(args["recurrence"] or "").strip().lower()
        if recurrence not in {"", "daily", "weekdays", "weekly", "biweekly", "monthly", "yearly"}:
            return f"I do not know the repeat schedule {recurrence!r}."
        changes["recurrence"] = recurrence
    if "due" in args:
        due_text = str(args["due"]).strip()
        if due_text:
            due = parse_when(due_text)
            if not due:
                return f"I could not understand the date {due_text!r}."
            changes["due_at"] = iso(due)
        else:
            changes["due_at"] = None
    if changes.get("recurrence") and not (
        changes.get("due_at") or task.get("due_at")
    ):
        return "A repeating task needs a due date."
    changes["reminded"] = 0
    changes["snoozed_until"] = None
    if not ctx.store.update_task(int(task["id"]), **changes):
        return "Nothing changed."
    ctx.refresh("tasks")
    return f"Updated task #{task['id']}: {changes.get('title', task['title'])}."


@tool(
    "snooze_task",
    "Silence a task reminder until later, such as 'in 30 minutes' or 'tomorrow 9am'. "
    "The task itself stays open and visible.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "until": {"type": "string"},
        },
        "required": ["query", "until"],
    },
    category="tasks",
    repeatable=False,
)
def snooze_task(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    until_text = str(args.get("until", "")).strip()
    if not query or not until_text:
        return "Tell me which task to snooze and for how long."
    if query.lstrip("#").isdigit():
        task = ctx.store.get_task(int(query.lstrip("#")))
    else:
        matches = ctx.store.find_tasks(query)
        if len(matches) > 1:
            listing = "\n".join(f"#{t['id']} {t['title']}" for t in matches[:8])
            return f"Which one?\n{listing}"
        task = matches[0] if matches else None
    if not task:
        return f"No open task matches {query!r}."
    until = parse_when(until_text)
    if not until:
        return f"I could not understand the time {until_text!r}."
    ctx.store.snooze_task(int(task["id"]), iso(until) or "")
    ctx.refresh("tasks")
    return f"Snoozed {task['title']} until {human_when(until)}."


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
    repeatable=False,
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
    repeatable=False,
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
