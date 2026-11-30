from __future__ import annotations

import unittest
from datetime import datetime

from snugger.timeparse import human_when, iso, parse_when


class TimeParseTests(unittest.TestCase):
    def setUp(self) -> None:
        # A Sunday morning, so weekday math is easy to read.
        self.base = datetime(2026, 11, 29, 10, 0)

    def test_tomorrow_with_time(self) -> None:
        self.assertEqual(
            parse_when("tomorrow at 5pm", self.base),
            datetime(2026, 11, 30, 17, 0),
        )

    def test_relative_minutes(self) -> None:
        self.assertEqual(
            parse_when("in 30 minutes", self.base),
            datetime(2026, 11, 29, 10, 30),
        )

    def test_weekday(self) -> None:
        self.assertEqual(
            parse_when("friday at 9am", self.base),
            datetime(2026, 12, 4, 9, 0),
        )

    def test_next_weekday_forces_the_following_week(self) -> None:
        self.assertEqual(
            parse_when("next monday", self.base),
            datetime(2026, 12, 7, 9, 0),
        )

    def test_noon(self) -> None:
        self.assertEqual(parse_when("noon", self.base), datetime(2026, 11, 29, 12, 0))

    def test_unclear_returns_none(self) -> None:
        self.assertIsNone(parse_when("whenever the mood strikes", self.base))

    def test_human_when(self) -> None:
        self.assertEqual(
            human_when(datetime(2026, 11, 30, 17, 0), self.base),
            "Tomorrow · 5:00 PM",
        )

    def test_iso_drops_microseconds(self) -> None:
        value = datetime(2026, 11, 30, 17, 0, 12, 345)
        self.assertEqual(iso(value), "2026-11-30T17:00:12")
        self.assertIsNone(iso(None))


if __name__ == "__main__":
    unittest.main()
