from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from snugger.store import SCHEMA_VERSION, Store, today_key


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

    def test_an_old_messages_table_is_migrated_without_losing_anything(self) -> None:
        path = Path(self._tmp.name) / "old.db"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT INTO messages (role, content, created_at) "
                "VALUES ('user', 'An old question', '2026-01-02T10:00:00')"
            )
            conn.execute(
                "INSERT INTO messages (role, content, created_at) "
                "VALUES ('assistant', 'An old answer', '2026-01-02T10:01:00')"
            )
            conn.execute("PRAGMA user_version = 0")
            conn.commit()
        finally:
            conn.close()
        migrated = Store(path)
        try:
            version = migrated._conn.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(int(version), SCHEMA_VERSION)
            rows = migrated.conversation_messages()
            self.assertEqual(
                [row["content"] for row in rows],
                ["An old question", "An old answer"],
            )
            conversation = migrated.active_conversation()
            self.assertEqual(conversation["title"], "Earlier conversation")
            self.assertTrue(path.with_name(f"{path.name}.pre-v{SCHEMA_VERSION}.bak").exists())
        finally:
            migrated.close()

    def test_conversations_are_isolated_and_searchable(self) -> None:
        first = self.store.active_conversation_id()
        self.store.add_message("user", "Plan the garden")
        self.store.add_message("assistant", "Start with the soil.")
        second = self.store.create_conversation("Inbox clean-up")
        self.store.add_message("user", "Find the invoice from Ada")
        self.assertEqual(self.store.active_conversation_id(), second)

        self.store.set_active_conversation(first)
        self.assertEqual(
            [row["content"] for row in self.store.recent_messages(10)],
            ["Plan the garden", "Start with the soil."],
        )
        self.store.set_active_conversation(second)
        self.assertEqual(
            [row["content"] for row in self.store.recent_messages(10)],
            ["Find the invoice from Ada"],
        )

        conv = self.store.get_conversation(first)
        self.assertEqual(conv["title"], "Plan the garden")
        self.store.update_conversation(first, folder="Home", favourite=1)
        listed = self.store.list_conversations()
        self.assertEqual(listed[0]["id"], first)  # favourites sort first
        self.assertEqual(self.store.conversation_folders(), ["Home"])

        hits = self.store.search_conversations("invoice")
        self.assertEqual([row["id"] for row in hits], [second])
        self.assertIn("invoice", str(hits[0]["preview"]).lower())

        self.store.update_conversation(first, archived=1)
        self.assertNotIn(first, [row["id"] for row in self.store.list_conversations()])
        self.assertIn(
            first,
            [row["id"] for row in self.store.list_conversations(include_archived=True)],
        )

    def test_branch_edit_and_export_keep_the_original_safe(self) -> None:
        conversation = self.store.create_conversation("Branches")
        self.store.add_message("user", "First question", conversation)
        first_answer = self.store.add_message("assistant", "First answer", conversation)
        edited_id = self.store.add_message("user", "Second question", conversation)
        self.store.add_message("assistant", "Second answer", conversation)

        branch = self.store.branch_conversation(conversation, first_answer)
        branch_rows = self.store.conversation_messages(branch)
        self.assertEqual(
            [row["content"] for row in branch_rows],
            ["First question", "First answer"],
        )
        self.assertIn("branch", self.store.get_conversation(branch)["title"].lower())
        self.assertEqual(len(self.store.conversation_messages(conversation)), 4)

        self.assertTrue(
            self.store.edit_message_and_truncate(edited_id, "Second question, edited")
        )
        rows = self.store.conversation_messages(conversation)
        self.assertEqual(
            [row["content"] for row in rows],
            ["First question", "First answer", "Second question, edited"],
        )
        exported = self.store.conversation_markdown(conversation)
        self.assertIn("# Branches", exported)
        self.assertIn("Second question, edited", exported)
        self.assertNotIn("Second answer", exported)

        self.assertTrue(self.store.delete_conversation(branch))
        self.assertIsNone(self.store.get_conversation(branch))

    def test_only_relevant_memories_are_selected(self) -> None:
        self.store.remember("coffee order", "Black, no sugar")
        self.store.remember("dentist", "Friday at nine")
        self.assertEqual(len(self.store.list_memories()), 2)
        self.assertEqual(
            [row["key"] for row in self.store.relevant_memories("What coffee do I like?")],
            ["coffee order"],
        )
        self.assertEqual(self.store.relevant_memories("weather tomorrow"), [])
        self.store.update_memory("coffee order", "tea order", "Green tea")
        self.assertEqual(self.store.recall("coffee order"), [])
        self.assertEqual(self.store.recall("tea order")[0]["value"], "Green tea")
        self.assertTrue(self.store.forget("tea order"))

    def test_clearing_all_conversations_leaves_one_ready(self) -> None:
        self.store.create_conversation("One")
        self.store.create_conversation("Two")
        self.store.clear_all_conversations()
        rows = self.store.list_conversations(include_archived=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message_count"], 0)
        self.assertTrue(self.store.active_conversation_id())
        self.assertEqual(self.store.conversation_messages(), [])


if __name__ == "__main__":
    unittest.main()
