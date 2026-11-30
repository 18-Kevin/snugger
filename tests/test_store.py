from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from snugger.store import Store, today_key


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_tasks_round_trip(self) -> None:
        due = f"{today_key()}T09:00:00"
        task_id = self.store.add_task("Call the dentist", due_at=due, priority=2)
        tasks = self.store.list_tasks("today")
        self.assertEqual([task["id"] for task in tasks], [task_id])
        self.assertEqual(tasks[0]["title"], "Call the dentist")
        self.assertTrue(self.store.complete_task(task_id))
        self.assertEqual(self.store.list_tasks("today"), [])
        self.assertEqual(len(self.store.list_tasks("done")), 1)

    def test_events_by_day(self) -> None:
        event_id = self.store.add_event(
            "Dentist", "2026-12-01T10:00:00", "2026-12-01T11:00:00"
        )
        self.assertEqual(len(self.store.events_on("2026-12-01")), 1)
        self.assertEqual(self.store.events_on("2026-12-02"), [])
        self.assertTrue(self.store.delete_event(event_id))

    def test_mail_cache_is_unique_per_uid(self) -> None:
        self.store.upsert_mail("INBOX", "42", "a@example.com", "Hello", "2026-11-29T08:00:00", "One")
        self.store.upsert_mail("INBOX", "42", "a@example.com", "Hello again", "2026-11-29T08:05:00", "Two")
        rows = self.store.list_mail()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["subject"], "Hello again")
        self.assertEqual(self.store.unread_mail_count(), 1)
        self.store.mark_mail_seen(rows[0]["id"])
        self.assertEqual(self.store.unread_mail_count(), 0)

    def test_memory_and_messages(self) -> None:
        self.store.remember("Coffee", "Black, one sugar")
        self.store.remember("coffee", "Black")
        facts = self.store.recall("coffee")
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["value"], "Black")

        self.store.add_message("user", "Hello")
        self.store.add_message("assistant", "Hi")
        messages = self.store.recent_messages()
        self.assertEqual([row["role"] for row in messages], ["user", "assistant"])
        self.store.clear_messages()
        self.assertEqual(self.store.recent_messages(), [])

    def test_stats(self) -> None:
        self.store.add_task("Due today", due_at=f"{today_key()}T23:59:00")
        self.store.add_event("Today", f"{today_key()}T12:00:00")
        stats = self.store.stats()
        self.assertEqual(stats["tasks_today"], 1)
        self.assertEqual(stats["events_today"], 1)


if __name__ == "__main__":
    unittest.main()
