from __future__ import annotations

import unittest

from snugger.voice.wake import is_wake_phrase


class WakePhraseTests(unittest.TestCase):
    def test_exact_phrase(self) -> None:
        self.assertTrue(is_wake_phrase("Hey Snugger"))

    def test_phrase_with_a_request(self) -> None:
        self.assertTrue(is_wake_phrase("Hey Snugger, what's on my calendar?"))

    def test_name_alone(self) -> None:
        self.assertTrue(is_wake_phrase("Snugger"))

    def test_near_miss(self) -> None:
        self.assertTrue(is_wake_phrase("hey snuggler"))

    def test_okay_variant(self) -> None:
        self.assertTrue(is_wake_phrase("Okay Snugger"))

    def test_wrong_name(self) -> None:
        self.assertFalse(is_wake_phrase("hey computer"))

    def test_plain_sentence(self) -> None:
        self.assertFalse(is_wake_phrase("what is the weather today"))

    def test_empty(self) -> None:
        self.assertFalse(is_wake_phrase(""))
        self.assertFalse(is_wake_phrase("   "))


if __name__ == "__main__":
    unittest.main()
