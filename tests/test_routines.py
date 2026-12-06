from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from snugger.config import Config
from snugger.routines import next_after, next_run
from snugger.scheduler import Scheduler
from snugger.store import Store


class BriefingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root / "snugger.db")
        self.addCleanup(self.store.close)
        self.notify = Mock()
        self.refresh = Mock()
        self.scheduler = Scheduler(
            self.store, Config(config_dir=self.root / "config"),
            self.notify, Mock(), self.refresh,
        )

    def test_a_due_briefing_runs_once_and_keeps_its_schedule_across_restarts(self) -> None:
        self.store.add_task("An overdue task", due_at="2026-12-03T09:00:00")
        self.store.add_task("A future task", due_at="2026-12-08T09:00:00")
        self.store.add_event("Today's event", "2026-12-04T12:00:00")
        self.store.add_event("Tomorrow's event", "2026-12-05T12:00:00")
        self.store.save_briefing_schedule("08:00", "weekdays", "2026-12-04T08:00:00")
        tick = datetime(2026, 12, 4, 8, 1)
        self.scheduler._tick_briefing(tick)
        self.scheduler._tick_briefing(tick)
        self.notify.assert_called_once()
        self.assertIn("1 open task", self.notify.call_args.args[1])
        self.assertIn("1 calendar event", self.notify.call_args.args[1])
        self.refresh.assert_called_once_with("activity")
        self.assertEqual(self.store.recent_activity(1)[0]["kind"], "routine")

        reopened = Store(self.root / "snugger.db")
        try:
            self.assertEqual(reopened.briefing_schedule()["next_at"], "2026-12-07T08:00:00")
            self.assertEqual(reopened.briefing_schedule()["last_at"], "2026-12-04T08:01:00")
        finally:
            reopened.close()

    def test_paused_or_removed_schedules_do_not_run(self) -> None:
        self.store.save_briefing_schedule("08:00", "daily", None)
        self.scheduler._tick_briefing(datetime(2026, 12, 6, 10))
        self.store.delete_briefing_schedule()
        self.scheduler._tick_briefing(datetime(2026, 12, 7, 10))
        self.notify.assert_not_called()

    def test_repeating_schedules_use_the_clock_and_advance_after_long_gaps(self) -> None:
        now = datetime(2026, 12, 4, 7)
        self.assertEqual(next_run("tomorrow at 8am", "daily", now=now), datetime(2026, 12, 4, 8))
        self.assertEqual(next_after("2020-05-08T08:00:00", "weekdays", now), datetime(2026, 12, 4, 8))
