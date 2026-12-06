"""Small, explicit schedules for background routines.

A routine is a saved request that may run when nobody is at the keyboard. The
schedule language is deliberately narrow: a clock time and one of four shapes.
That keeps the next-run calculation testable and avoids a hidden cron parser.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .store import next_recurrence
from .timeparse import parse_when

ROUTINE_REPEATS = {
    "daily": "Every day",
    "weekdays": "Every weekday",
    "weekly": "Every week",
    "once": "Once",
}

WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


def weekday_index(value: object, default: int | None = None) -> int | None:
    """Accept ``0``-``6``, a weekday name, or an empty value."""
    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, int):
        return value if 0 <= value <= 6 else default
    text = str(value).strip().lower()
    if text.isascii() and text.isdigit() and len(text) <= 1:
        number = int(text)
        return number if 0 <= number <= 6 else default
    for index, name in enumerate(WEEKDAY_NAMES):
        if text in (name.lower(), name[:3].lower()):
            return index
    return default


def _clock(text: str, now: datetime) -> tuple[int, int] | None:
    parsed = parse_when(text, base=now)
    if parsed is None:
        return None
    return parsed.hour, parsed.minute


def next_run(
    time_text: str,
    repeat: str,
    weekday: object = None,
    now: datetime | None = None,
) -> datetime | None:
    """Return the next local datetime for a routine, or ``None``.

    ``time_text`` is parsed by the same natural-language helper as tasks, so
    "8am", "08:00" and "tomorrow at 7:30" all work. A repeating routine always
    uses the clock time; the calendar date only matters for a one-off routine.
    """
    now = now or datetime.now()
    key = (repeat or "").strip().lower()
    if key not in ROUTINE_REPEATS:
        return None
    if key == "once":
        target = parse_when(time_text, base=now)
        return target if target is not None and target > now else None
    clock = _clock(time_text, now)
    if clock is None:
        return None
    hour, minute = clock

    if key == "weekly":
        day = weekday_index(weekday, now.weekday())
        if day is None:
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        target += timedelta(days=(day - now.weekday()) % 7)
        if target <= now:
            target += timedelta(days=7)
        return target

    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    if key == "weekdays":
        while target.weekday() >= 5:
            target += timedelta(days=1)
    return target


def next_after(
    value: datetime | str | None,
    repeat: str,
    now: datetime | None = None,
) -> datetime | None:
    """Advance a stored run time to the next future occurrence.

    ``None`` means the routine has no further run (a one-off, or a schedule
    that can no longer be parsed). A routine that was due while the app was
    closed advances through every missed occurrence, not just one.
    """
    now = now or datetime.now()
    key = (repeat or "").strip().lower()
    if key not in ROUTINE_REPEATS or key == "once":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if value is None:
        return None
    if value <= now:
        return next_run(value.strftime("%H:%M"), key, value.weekday(), now)
    return next_recurrence(value, key, now)


def describe(repeat: str, weekday: object = None, time_text: str = "") -> str:
    key = (repeat or "").strip().lower()
    label = ROUTINE_REPEATS.get(key, key or "No schedule")
    if key == "weekly":
        day = weekday_index(weekday, None)
        if day is not None:
            label += f" on {WEEKDAY_NAMES[day]}"
    if time_text:
        label += f" at {time_text}"
    return label
