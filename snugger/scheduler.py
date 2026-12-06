"""A small background clock for reminders and upcoming events."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Callable

from .config import Config
from .logging_setup import get_logger
from .routines import next_after
from .store import Store
from .timeparse import human_when

log = get_logger("snugger.scheduler")


class Scheduler(threading.Thread):
    def __init__(
        self,
        store: Store,
        config: Config,
        notify: Callable[[str, str], None],
        speak: Callable[[str], None],
        refresh: Callable[[str], None],
    ) -> None:
        super().__init__(name="snugger-scheduler", daemon=True)
        self.store = store
        self.config = config
        self.notify = notify
        self.speak = speak
        self.refresh = refresh
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        # Wait a moment so the window is ready before the first notification.
        self._stop.wait(4)
        try:
            self._recover_missed()
        except Exception:
            log.exception("Missed reminder recovery failed")
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                log.exception("Scheduler tick failed")
            self._stop.wait(20)

    def _recover_missed(self) -> None:
        """One quiet summary for reminders that passed while Snugger was closed."""
        cutoff = (datetime.now() - timedelta(minutes=5)).replace(microsecond=0).isoformat()
        tasks = [
            task
            for task in self.store.missed_reminders()
            if str(task.get("due_at") or "") < cutoff
        ]
        events = self.store.missed_events(hours=24)
        if not tasks and not events:
            return
        parts: list[str] = []
        if tasks:
            names = ", ".join(str(task["title"]) for task in tasks[:3])
            extra = f" and {len(tasks) - 3} more" if len(tasks) > 3 else ""
            parts.append(f"{len(tasks)} reminder(s) passed: {names}{extra}")
        if events:
            names = ", ".join(str(event["title"]) for event in events[:3])
            extra = f" and {len(events) - 3} more" if len(events) > 3 else ""
            parts.append(f"{len(events)} event(s) already started: {names}{extra}")
        summary = "While you were away, " + "; ".join(parts) + "."
        self.notify("While you were away", summary)
        self.speak(summary)
        for task in tasks:
            self.store.mark_reminded(int(task["id"]))
        for event in events:
            self.store.mark_event_notified(int(event["id"]))
        self.refresh("tasks")
        self.refresh("calendar")

    def _tick(self) -> None:
        self._tick_briefing()
        for task in self.store.due_reminders():
            title = str(task["title"])
            self.notify("Reminder", title)
            self.speak(f"Reminder: {title}")
            self.store.mark_reminded(int(task["id"]))
            self.refresh("tasks")

        for event in self.store.events_starting_within(minutes=12):
            when = human_when(event["starts_at"])
            title = str(event["title"])
            self.notify("Coming up", f"{title} — {when}")
            self.speak(f"Coming up: {title} at {when.split('·')[-1].strip()}")
            self.store.mark_event_notified(int(event["id"]))
            self.refresh("calendar")

    def _tick_briefing(self, now: datetime | None = None) -> None:
        now = (now or datetime.now()).replace(microsecond=0)
        stamp = now.isoformat()
        schedule = self.store.briefing_schedule()
        if not schedule or not schedule["next_at"] or schedule["next_at"] > stamp:
            return
        following = next_after(schedule["next_at"], schedule["repeat"], now)
        claimed = self.store.claim_briefing(
            schedule["next_at"], following.isoformat() if following else None,
            stamp, schedule["repeat"],
        )
        if claimed:
            self.run_briefing(now)

    def run_briefing(self, now: datetime | None = None) -> None:
        try:
            tasks, events = self.store.briefing_counts((now or datetime.now()).date().isoformat())
            task_label = "task" if tasks == 1 else "tasks"
            event_label = "event" if events == 1 else "events"
            message = f"{tasks} open {task_label} due by today · {events} calendar {event_label} today."
            self.notify("Daily briefing", message)
            self.store.log_activity("routine", message, "ok")
        except Exception:
            log.exception("Daily briefing failed")
            message = "The daily briefing could not read the local task or calendar data."
            self.notify("Daily briefing", message)
            self.store.log_activity("routine", message, "failed")
        self.refresh("activity")
