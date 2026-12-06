from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from snugger.knownfolders import desktop, documents, downloads, pictures, videos
from snugger.localsearch import SearchEngine
from snugger.media import kind_for, recent_media
from snugger.store import Store


class MediaTests(unittest.TestCase):
    def test_kind_is_guessed_from_suffix(self) -> None:
        self.assertEqual(kind_for(Path("holiday.JPG")), "photo")
        self.assertEqual(kind_for(Path("clip.mp4")), "video")
        self.assertEqual(kind_for(Path("letter.pdf")), "file")

    def test_recent_media_only_looks_at_real_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = root / "photo.png"
            photo.write_bytes(b"fake")
            video = root / "clip.mp4"
            video.write_bytes(b"fake")
            document = root / "letter.txt"
            document.write_text("hello", encoding="utf-8")
            empty = root / "empty.txt"
            empty.write_text("", encoding="utf-8")
            # Newest first, and empty files are noise.
            os.utime(photo, (100, 100))
            os.utime(video, (200, 200))
            os.utime(document, (300, 300))
            with patch("snugger.media.pictures", return_value=root), patch(
                "snugger.media.videos", return_value=root
            ), patch("snugger.media.downloads", return_value=root), patch(
                "snugger.media.desktop", return_value=root
            ), patch("snugger.media.documents", return_value=root):
                items = recent_media("all", 10)
                photos = recent_media("photo", 10)
            self.assertEqual([item.name for item in items], ["letter.txt", "clip.mp4", "photo.png"])
            self.assertEqual([item.name for item in photos], ["photo.png"])
            self.assertNotIn("empty.txt", [item.name for item in items])


class SearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "test.db")
        self.engine = SearchEngine(self.store)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_tasks_events_notes_and_pages_share_one_search(self) -> None:
        self.store.add_task("Call the dentist", notes="Ask about Friday")
        self.store.add_event("Dentist appointment", "2030-04-03T09:00:00")
        self.store.add_note("Dentist questions", "Bring the insurance card")
        self.store.add_message("user", "A word about the dentist visit")

        hits = self.engine.search("dentist", 20)
        categories = {hit.category for hit in hits}
        self.assertIn("Task", categories)
        self.assertIn("Calendar", categories)
        self.assertIn("Note", categories)
        self.assertIn("Conversation", categories)
        self.assertIn("Web", categories)
        self.assertNotIn("Page", categories)

        page_hits = self.engine.search("settings", 20)
        self.assertTrue(any(hit.action == "page" and hit.payload == "settings" for hit in page_hits))

    def test_conversations_are_searchable_and_openable_from_search(self) -> None:
        self.store.create_conversation("Garden planning")
        self.store.add_message("user", "We need soil and tomato seeds")
        conversation_id = self.store.active_conversation_id()
        hits = self.engine.search("tomato seeds", 20)
        match = next(hit for hit in hits if hit.category == "Conversation")
        self.assertEqual(match.action, "conversation")
        self.assertEqual(int(match.payload), conversation_id)
        self.assertIn("soil", match.subtitle)

    def test_file_hits_use_the_cached_scan(self) -> None:
        from snugger.media import MediaItem

        item = MediaItem(
            path=Path(r"C:\Users\someone\Pictures\beach day.jpg"),
            kind="photo",
            size=2048,
            modified=1_800_000_000,
        )
        self.engine.set_files([item])
        hits = self.engine.search("beach", 20)
        self.assertTrue(any(hit.action == "file" and hit.title == "beach day.jpg" for hit in hits))

    def test_empty_search_still_offers_places_to_go(self) -> None:
        hits = self.engine.search("", 20)
        self.assertTrue(any(hit.category == "Page" for hit in hits))
        self.assertTrue(any(hit.category == "Action" for hit in hits))


if __name__ == "__main__":
    unittest.main()
