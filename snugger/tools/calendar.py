"""A local calendar. No account required, nothing leaves the laptop."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..safety import Risk
from ..timeparse import human_when, iso, parse_when
from .base import ToolContext, tool


def _range_for(when: str) -> tuple[datetime, datetime]:
    now = datetime.now()
    text = (when or "today").strip().lower()
    if text in {"today", ""}:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if text == "tomorrow":
        start = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if text in {"week", "this week", "next 7 days"}:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7)
    if text in {"month", "this month"}:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start.month == 12:
            end = start.replace(year=start.year + 1, month=1)
        else:
            end = start.replace(month=start.month + 1)
        return start, end
    if text == "next week":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=7)
        return start, start + timedelta(days=7)
    parsed = parse_when(text)
    if parsed:
        start = parsed.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


@tool(
    "add_event",
    "Add a calendar event. Start and end can be natural language such as "
    "'tomorrow at 3pm'.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "start": {"type": "string"},
            "end": {"type": "string"},
            "location": {"type": "string"},
            "notes": {"type": "string"},
        },
        "required": ["title", "start"],
    },
    category="calendar",
    repeatable=False,
)
def add_event(args: dict, ctx: ToolContext) -> str:
    title = str(args.get("title", "")).strip()
    if not title:
        return "What is the event?"
    start = parse_when(str(args.get("start", "")))
    if not start:
        return f"I could not understand the start time {args.get('start')!r}."
    end_text = str(args.get("end", "")).strip()
    end = parse_when(end_text) if end_text else start + timedelta(hours=1)
    if end and end <= start:
        end = start + timedelta(hours=1)
    event_id = ctx.store.add_event(
        title,
        iso(start) or "",
        iso(end),
        str(args.get("location", "")),
        str(args.get("notes", "")),
    )
    overlaps = ctx.store.overlapping_events(
        iso(start) or "", iso(end) or iso(start) or "", event_id
    )
    ctx.refresh("calendar")
    warning = ""
    if overlaps:
        warning = " Overlaps: " + ", ".join(
            f"{item['title']} ({item['starts_at'][11:16]})" for item in overlaps[:3]
        )
    return f"Added event {event_id}: {title} — {human_when(start)}.{warning}"


@tool(
    "update_event",
    "Change an existing calendar event's title, time, location or notes.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "title": {"type": "string"},
            "start": {"type": "string"},
            "end": {"type": "string"},
            "location": {"type": "string"},
            "notes": {"type": "string"},
        },
        "required": ["query"],
    },
    category="calendar",
    repeatable=False,
)
def update_event(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which event should I change?"
    if query.lstrip("#").isdigit():
        event_id = int(query.lstrip("#"))
        rows = ctx.store.list_events("0000-01-01", "9999-12-31")
        event = next((item for item in rows if int(item["id"]) == event_id), None)
    else:
        matches = ctx.store.find_events(query)
        if len(matches) > 1:
            listing = "\n".join(
                f"#{item['id']} {item['title']} — {item['starts_at'][:16]}"
                for item in matches[:8]
            )
            return f"Which one?\n{listing}"
        event = matches[0] if matches else None
    if not event:
        return f"No upcoming event matches {query!r}."
    changes: dict = {}
    if "title" in args and str(args["title"]).strip():
        changes["title"] = str(args["title"]).strip()
    if "location" in args:
        changes["location"] = str(args["location"])
    if "notes" in args:
        changes["notes"] = str(args["notes"])
    if "start" in args and str(args["start"]).strip():
        start = parse_when(str(args["start"]))
        if not start:
            return f"I could not understand the start time {args['start']!r}."
        changes["starts_at"] = iso(start)
    if "end" in args and str(args["end"]).strip():
        end = parse_when(str(args["end"]))
        if not end:
            return f"I could not understand the end time {args['end']!r}."
        changes["ends_at"] = iso(end)
    if not changes:
        return "Nothing changed."
    ctx.store.update_event(int(event["id"]), **changes)
    ctx.refresh("calendar")
    return f"Updated event #{event['id']}."


@tool(
    "list_events",
    "List calendar events for today, tomorrow, the week, the month, or a specific day.",
    {
        "type": "object",
        "properties": {
            "when": {"type": "string", "description": "today, tomorrow, week, month or a date."}
        },
        "required": [],
    },
    category="calendar",
)
def list_events(args: dict, ctx: ToolContext) -> str:
    start, end = _range_for(str(args.get("when", "today")))
    events = ctx.store.list_events(start.isoformat(), end.isoformat())
    if not events:
        return "Nothing on the calendar for that period."
    lines = []
    for event in events:
        try:
            when = datetime.fromisoformat(event["starts_at"])
            stamp = human_when(when)
        except ValueError:
            stamp = event["starts_at"]
        place = f" at {event['location']}" if event.get("location") else ""
        lines.append(f"• {stamp}: {event['title']}{place} (#{event['id']})")
    return "\n".join(lines)


@tool(
    "delete_event",
    "Delete a calendar event by words from its title.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    risk=Risk.ASK,
    category="calendar",
    action_label="delete a calendar event",
    repeatable=False,
)
def delete_event(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which event should I delete?"
    if query.lstrip("#").isdigit():
        event_id = int(query.lstrip("#"))
        row = ctx.store.list_events("0000-01-01", "9999-12-31")
        event = next((item for item in row if item["id"] == event_id), None)
    else:
        matches = ctx.store.find_events(query)
        if len(matches) > 1:
            listing = "\n".join(
                f"#{e['id']} {e['title']} — {e['starts_at'][:16]}" for e in matches[:8]
            )
            return f"Which one?\n{listing}"
        event = matches[0] if matches else None
    if not event:
        return f"No upcoming event matches {query!r}."
    ctx.store.delete_event(event["id"])
    ctx.refresh("calendar")
    return f"Deleted {event['title']}."
