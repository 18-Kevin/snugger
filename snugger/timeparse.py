"""Small natural-language date parser used by tasks, events and reminders.

It intentionally handles the phrases people actually use on a laptop:
"tomorrow at 5pm", "in 40 minutes", "next friday", "dec 3 14:30".
Anything it cannot understand returns None so the caller can ask again.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from dateutil import parser as date_parser

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
    "mon": 0,
    "tue": 1,
    "tues": 1,
    "wed": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}

_TIME_RE = re.compile(
    r"^(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>am|pm)?$", re.I
)
_IN_RE = re.compile(
    r"^in\s+(?P<count>\d+)\s*(?P<unit>min|mins|minute|minutes|hour|hours|hr|hrs|day|days|week|weeks)$",
    re.I,
)
_DAY_PREFIX_RE = re.compile(
    r"^(?P<day>today|tomorrow|next\s+[a-z]+|[a-z]+)(?:\s+(?:at|@))?\s*(?P<rest>.*)$",
    re.I,
)
_EVENT_REQUEST_RE = re.compile(
    r"^(?:please\s+)?schedule\s+(?P<title>[^\n?!;]{1,180}?)\s+"
    r"(?P<day>today|tomorrow)(?:\s+at\s+(?P<clock>\d{1,2}(?::\d{2})?\s*(?:am|pm)?))?[.?!]?$",
    re.I,
)


def _at(dt: datetime, hour: int, minute: int) -> datetime:
    return dt.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _parse_time_only(text: str) -> tuple[int, int] | None:
    match = _TIME_RE.match(text.strip())
    if not match:
        return None
    hour = int(match.group("hour"))
    minute = int(match.group("minute") or 0)
    ampm = (match.group("ampm") or "").lower()
    if minute > 59 or hour > 23:
        return None
    if ampm:
        if not 1 <= hour <= 12:
            return None
        if ampm == "pm" and hour != 12:
            hour += 12
        if ampm == "am" and hour == 12:
            hour = 0
    return hour, minute


def _next_weekday(now: datetime, target: int, force_next: bool) -> datetime:
    delta = (target - now.weekday()) % 7
    if delta == 0:
        delta = 7
    if force_next and delta < 7:
        delta += 7
    return now + timedelta(days=delta)


def parse_when(text: str | None, base: datetime | None = None) -> datetime | None:
    """Return a naive local datetime, or None when the phrase is unclear."""
    if not text:
        return None
    raw = " ".join(str(text).strip().split())
    if not raw:
        return None
    now = base or datetime.now()
    lowered = raw.lower().strip(" .,")

    if lowered in {"now", "right now"}:
        return now.replace(second=0, microsecond=0)
    if lowered in {"noon", "midday"}:
        target = _at(now, 12, 0)
        return target if target > now else target + timedelta(days=1)
    if lowered == "midnight":
        target = _at(now, 0, 0)
        return target if target > now else target + timedelta(days=1)

    match = _IN_RE.match(lowered)
    if match:
        count = int(match.group("count"))
        unit = match.group("unit").lower()
        if unit.startswith("min"):
            return now + timedelta(minutes=count)
        if unit.startswith("h"):
            return now + timedelta(hours=count)
        if unit.startswith("d"):
            return now + timedelta(days=count)
        return now + timedelta(weeks=count)

    # "tomorrow", "tomorrow at 5pm", "friday 9:30", "next monday"
    prefix = _DAY_PREFIX_RE.match(lowered)
    if prefix:
        day_token = prefix.group("day").strip()
        rest = prefix.group("rest").strip()
        target_date: datetime | None = None
        default_hour = 9

        if day_token == "today":
            target_date = now
            default_hour = 18
        elif day_token == "tomorrow":
            target_date = now + timedelta(days=1)
            default_hour = 9
        elif day_token in WEEKDAYS:
            target_date = _next_weekday(now, WEEKDAYS[day_token], False)
            default_hour = 9
        elif day_token.startswith("next "):
            name = day_token[5:].strip()
            if name in WEEKDAYS:
                target_date = _next_weekday(now, WEEKDAYS[name], True)
                default_hour = 9

        if target_date is not None:
            time_part = _parse_time_only(rest) if rest else None
            if time_part:
                return _at(target_date, *time_part)
            if not rest:
                return _at(target_date, default_hour, 0)

    time_only = _parse_time_only(lowered)
    if time_only:
        target = _at(now, *time_only)
        return target if target > now else target + timedelta(days=1)

    try:
        parsed = date_parser.parse(raw, default=now, fuzzy=False)
    except (ValueError, OverflowError, TypeError):
        return None

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    # A bare date means 9am, not the current minute.
    if not re.search(r"\d{1,2}:\d{2}|\d{1,2}\s*(am|pm)", lowered):
        if parsed.hour == now.hour and parsed.minute == now.minute:
            parsed = parsed.replace(hour=9, minute=0)
    parsed = parsed.replace(second=0, microsecond=0)
    if parsed < now - timedelta(minutes=2) and " " not in raw:
        parsed += timedelta(days=1)
    return parsed


def human_when(value: datetime | str | None, now: datetime | None = None) -> str:
    if not value:
        return "No date"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    now = now or datetime.now()
    delta_days = (value.date() - now.date()).days
    clock = value.strftime("%I:%M %p").lstrip("0")
    if delta_days == 0:
        day = "Today"
    elif delta_days == 1:
        day = "Tomorrow"
    elif delta_days == -1:
        day = "Yesterday"
    elif 0 < delta_days < 7:
        day = value.strftime("%A")
    else:
        day = value.strftime("%b %d")
    return f"{day} · {clock}"


def parse_event_request(text: str, base: datetime | None = None) -> tuple[str, datetime] | None:
    """Recognize a simple scheduling request for an editable local draft."""
    match = _EVENT_REQUEST_RE.fullmatch(text.strip())
    if match is None:
        return None
    clock = match.group("clock")
    if clock and _parse_time_only(clock) is None:
        return None
    when = parse_when(match.group("day") + (f" at {clock}" if clock else ""), base)
    if when is None:
        return None
    return match.group("title").strip(), when


def iso(value: datetime | None) -> str | None:
    return value.replace(microsecond=0).isoformat() if value else None
