"""Tests for the JSONL history store."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pazar_takip.albion import PriceRecord
from pazar_takip.storage import HISTORY_FILENAME, load_snapshots, save_snapshot


def _sample_record() -> PriceRecord:
    return PriceRecord(
        item_id="T4_BAG",
        city="Bridgewatch",
        quality=1,
        sell_price_min=3677,
        sell_price_min_date=datetime(2026, 12, 19, 19, 5),
        sell_price_max=3688,
        sell_price_max_date=datetime(2026, 12, 19, 19, 5),
        buy_price_min=1,
        buy_price_min_date=datetime(2026, 12, 19, 19, 5),
        buy_price_max=2583,
        buy_price_max_date=datetime(2026, 12, 19, 19, 5),
    )


class StorageTest(unittest.TestCase):
    def test_save_and_load_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            moment = datetime(2026, 12, 20, 10, 50, tzinfo=timezone.utc)
            file_path = save_snapshot(
                [_sample_record()], server="europe", quality=1, data_dir=temp_dir, now=moment
            )
            self.assertEqual(file_path.name, HISTORY_FILENAME)
            self.assertTrue(file_path.exists())
            self.assertEqual(len(file_path.read_text(encoding="utf-8").splitlines()), 1)

            save_snapshot(
                [_sample_record()], server="west", quality=2, data_dir=temp_dir, now=moment
            )
            snapshots = load_snapshots(temp_dir)
            self.assertEqual(len(snapshots), 2)
            first = snapshots[0]
            self.assertEqual(first["fetched_at"], "2026-12-20T10:50:00+00:00")
            self.assertEqual(first["server"], "europe")
            self.assertEqual(first["quality"], 1)
            self.assertEqual(first["records"][0]["item_id"], "T4_BAG")
            self.assertEqual(first["records"][0]["sell_price_min"], 3677)
            self.assertEqual(
                first["records"][0]["sell_price_min_date"], "2026-12-19T19:05:00"
            )
            self.assertEqual(snapshots[1]["server"], "west")
            self.assertEqual(snapshots[1]["quality"], 2)

    def test_missing_file_returns_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(load_snapshots(temp_dir), [])

    def test_blank_lines_are_skipped_when_loading(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = Path(temp_dir) / HISTORY_FILENAME
            file_path.write_text('{"fetched_at": "x"}\n\n   \n', encoding="utf-8")
            self.assertEqual(load_snapshots(temp_dir), [{"fetched_at": "x"}])


if __name__ == "__main__":
    unittest.main()
