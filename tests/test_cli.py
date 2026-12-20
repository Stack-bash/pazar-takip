"""Command-line interface tests (network calls are mocked)."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from unittest.mock import patch

from pazar_takip import cli
from pazar_takip.albion import PriceRecord, SourceError
from pazar_takip.storage import load_snapshots


def _record(
    item: str,
    city: str,
    sell: int,
    buy: int,
    moment: datetime | None = None,
) -> PriceRecord:
    return PriceRecord(
        item_id=item,
        city=city,
        quality=1,
        sell_price_min=sell,
        sell_price_min_date=moment if sell > 0 else None,
        sell_price_max=sell,
        sell_price_max_date=moment if sell > 0 else None,
        buy_price_min=0,
        buy_price_min_date=None,
        buy_price_max=buy,
        buy_price_max_date=moment if buy > 0 else None,
    )


def _sample_records() -> list[PriceRecord]:
    return [
        _record("T4_BAG", "Bridgewatch", 3677, 2583, datetime(2026, 12, 19, 19, 5)),
        _record("T4_BAG", "Caerleon", 5147, 0, datetime(2026, 12, 19, 21, 30)),
        _record("T4_BAG", "Black Market", 0, 4424, datetime(2026, 12, 20, 1, 0)),
        _record("T4_BAG", "Martlock", 0, 2627, datetime(2026, 12, 19, 22, 25)),
    ]


def _run(
    argv: list[str], records: list[PriceRecord] | None = None, error: Exception | None = None
) -> tuple[int, str, str, object]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch.object(cli, "fetch_prices") as fetch:
        if error is not None:
            fetch.side_effect = error
        else:
            fetch.return_value = _sample_records() if records is None else records
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(argv)
    return code, stdout.getvalue(), stderr.getvalue(), fetch


class CommandLineTest(unittest.TestCase):
    def test_price_command_prints_table_and_fetches_data(self) -> None:
        code, out, err, fetch = _run(["price", "t4_bag", "--server", "west"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Server: Americas (west)", out)
        self.assertIn("T4_BAG", out)
        self.assertIn("Buy", out)
        self.assertIn("Bridgewatch", out)
        self.assertIn("3,677", out)
        self.assertIn("2,583", out)
        self.assertIn("Black Market", out)
        self.assertIn("4,424", out)

        fetch.assert_called_once()
        args, kwargs = fetch.call_args
        self.assertEqual(args[0], ["T4_BAG"])
        self.assertEqual(kwargs["server"], "west")
        self.assertEqual(kwargs["quality"], 1)
        self.assertIn("Bridgewatch", kwargs["cities"])

    def test_price_json_output_is_valid_json_with_expected_fields(self) -> None:
        code, out, err, _ = _run(["price", "T4_BAG", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        self.assertEqual(data["server"], "europe")
        self.assertEqual(data["quality"], 1)
        self.assertEqual(len(data["records"]), 4)
        bridge = next(r for r in data["records"] if r["city"] == "Bridgewatch")
        self.assertEqual(bridge["sell_price_min"], 3677)
        self.assertEqual(bridge["sell_price_min_date"], "2026-12-19T19:05:00")

    def test_arbitrage_command_shows_spread_and_fees(self) -> None:
        code, out, err, _ = _run(
            ["arbitrage", "T4_BAG", "--tax", "8", "--setup", "2.5"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("Sales tax: 8% | Listing setup: 2.5%", out)
        self.assertIn("Listing spread : Bridgewatch 3,677", out)
        self.assertIn("-> Caerleon 5,147", out)
        self.assertIn("gross +1,470 (+40.0%)   net +930 (+25.3%)", out)
        self.assertIn("Instant sale   : Bridgewatch 3,677", out)
        self.assertIn("-> Black Market 4,424", out)
        self.assertIn("gross +747 (+20.3%)   net +393 (+10.7%)", out)

    def test_arbitrage_json_uses_premium_tax(self) -> None:
        code, out, err, _ = _run(
            ["arbitrage", "T4_BAG", "--tax", "4", "--setup", "0", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        data = json.loads(out)
        self.assertEqual(data["tax_rate"], 4.0)
        self.assertEqual(data["setup_rate"], 0.0)
        result = data["results"][0]
        self.assertEqual(result["spread"], 1470)
        self.assertAlmostEqual(result["net"], 1470 - 5147 * 0.04, places=4)
        self.assertAlmostEqual(result["instant_net"], 747 - 4424 * 0.04, places=4)
        self.assertEqual(result["buy"]["place"], "Bridgewatch")
        self.assertEqual(result["target"]["place"], "Caerleon")
        self.assertEqual(result["instant_sell"]["place"], "Black Market")

    def test_save_option_writes_to_history_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            code, out, err, _ = _run(
                ["price", "T4_BAG", "--save", "--data-dir", temp_dir]
            )
            self.assertEqual(code, 0)
            self.assertEqual(err, "")
            self.assertIn("Saved data", out)
            snapshots = load_snapshots(temp_dir)
            self.assertEqual(len(snapshots), 1)
            self.assertEqual(snapshots[0]["server"], "europe")
            self.assertEqual(len(snapshots[0]["records"]), 4)
            self.assertEqual(snapshots[0]["records"][0]["item_id"], "T4_BAG")

    def test_json_and_save_keep_stdout_clean(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            code, out, err, _ = _run(
                ["price", "T4_BAG", "--json", "--save", "--data-dir", temp_dir]
            )
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(len(data["records"]), 4)
            self.assertIn("Saved data", err)
            self.assertEqual(len(load_snapshots(temp_dir)), 1)

    def test_source_error_prints_message_and_returns_code_1(self) -> None:
        code, out, err, _ = _run(
            ["price", "T4_BAG"], error=SourceError("Could not reach AODP")
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Error: Could not reach AODP", err)

    def test_invalid_server_raises_user_error(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as context:
            cli.main(["price", "T4_BAG", "--server", "mars"])
        self.assertEqual(context.exception.code, 2)
        self.assertIn("Unknown server", err.getvalue())

    def test_invalid_item_id_raises_user_error(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as context:
            cli.main(["price", "T4 BAG"])
        self.assertEqual(context.exception.code, 2)
        self.assertIn("Invalid item id", err.getvalue())

    def test_no_data_prints_explanatory_message(self) -> None:
        code, out, err, _ = _run(["price", "T4_BAG"], records=[])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("No data found", out)

    def test_no_arguments_prints_help_text(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main([])
        self.assertEqual(code, 0)
        self.assertIn("usage: pazar", out.getvalue())


if __name__ == "__main__":
    unittest.main()
