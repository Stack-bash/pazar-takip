"""Tests for the number formatting and table helpers."""

from __future__ import annotations

import unittest
from datetime import datetime

from pazar_takip import formatting


class FormattingTest(unittest.TestCase):
    def test_numbers_and_signed_numbers_are_formatted(self) -> None:
        self.assertEqual(formatting.format_number(3677), "3,677")
        self.assertEqual(formatting.format_number(1264.12, 1), "1,264.1")
        self.assertEqual(formatting.format_number(-50), "-50")
        self.assertEqual(formatting.format_number(0), "0")
        self.assertEqual(formatting.format_signed(1470), "+1,470")
        self.assertEqual(formatting.format_signed(-120), "-120")
        self.assertEqual(formatting.format_signed(0), "+0")

    def test_percent_and_rate_text(self) -> None:
        self.assertEqual(formatting.format_percent(40.0), "+40.0%")
        self.assertEqual(formatting.format_percent(-5.26), "-5.3%")
        self.assertEqual(formatting.format_percent(0.01), "+0.0%")
        self.assertEqual(formatting.format_rate(8.0), "8")
        self.assertEqual(formatting.format_rate(2.5), "2.5")
        self.assertEqual(formatting.format_rate(0.0), "0")

    def test_age_text_is_calculated_from_now(self) -> None:
        now = datetime(2026, 12, 20, 12, 0)
        self.assertEqual(formatting.format_age(None, now), "-")
        self.assertEqual(
            formatting.format_age(datetime(2026, 12, 20, 11, 59, 30), now), "just now"
        )
        self.assertEqual(formatting.format_age(datetime(2026, 12, 20, 11, 55), now), "5m ago")
        self.assertEqual(formatting.format_age(datetime(2026, 12, 20, 9, 0), now), "3h ago")
        self.assertEqual(formatting.format_age(datetime(2026, 12, 18, 11, 0), now), "2d ago")

    def test_date_formatting(self) -> None:
        self.assertEqual(formatting.format_date(None), "-")
        self.assertEqual(
            formatting.format_date(datetime(2026, 12, 20, 9, 5)), "2026-12-20 09:05"
        )

    def test_draw_table_alignment_and_separators(self) -> None:
        table = formatting.draw_table(
            ["City", "Price"],
            [["Bridgewatch", "3,677"], ["Caerleon", "5,147"]],
            ["l", "r"],
        )
        lines = table.splitlines()
        self.assertEqual(lines[0], "City".ljust(11) + " | Price")
        self.assertEqual(lines[1], "------------+------")
        self.assertEqual(lines[2], "Bridgewatch | 3,677")
        self.assertEqual(lines[3], "Caerleon    | 5,147")

    def test_draw_table_raises_on_wrong_column_count(self) -> None:
        with self.assertRaises(ValueError):
            formatting.draw_table(["A", "B"], [["one"]])
        with self.assertRaises(ValueError):
            formatting.draw_table(["A"], [["1"]], ["l", "r"])


if __name__ == "__main__":
    unittest.main()
