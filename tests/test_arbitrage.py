"""Tests for the cross-city spread (arbitrage) calculation."""

from __future__ import annotations

import unittest
from datetime import datetime

from pazar_takip.albion import PriceRecord
from pazar_takip.arbitrage import ArbitrageResult, PricePoint, calculate_arbitrage


def record(
    city: str,
    sell: int = 0,
    buy: int = 0,
    *,
    item: str = "T4_BAG",
    quality: int = 1,
    sell_time: datetime | None = None,
    buy_time: datetime | None = None,
) -> PriceRecord:
    """Builds a PriceRecord quickly for tests."""
    return PriceRecord(
        item_id=item,
        city=city,
        quality=quality,
        sell_price_min=sell,
        sell_price_min_date=sell_time if sell > 0 else None,
        sell_price_max=sell,
        sell_price_max_date=sell_time if sell > 0 else None,
        buy_price_min=0,
        buy_price_min_date=None,
        buy_price_max=buy,
        buy_price_max_date=buy_time if buy > 0 else None,
    )


class ArbitrageCalculationTest(unittest.TestCase):
    def test_listing_spread_uses_buy_target_and_fees(self) -> None:
        records = [
            record("Bridgewatch", sell=3677, buy=2583),
            record("Caerleon", sell=5147),
            record("Lymhurst", sell=3934),
            record("Martlock", buy=2627),
        ]
        result = calculate_arbitrage(records)[0]
        self.assertIsInstance(result, ArbitrageResult)
        self.assertEqual(result.buy, PricePoint("Bridgewatch", 3677, None))
        self.assertEqual(result.target, PricePoint("Caerleon", 5147, None))
        self.assertEqual(result.spread, 1470)
        self.assertAlmostEqual(result.spread_pct, 1470 / 3677 * 100, places=4)
        self.assertAlmostEqual(result.net, 1470 - 5147 * (8.0 + 2.5) / 100, places=4)
        self.assertAlmostEqual(result.net_pct, result.net / 3677 * 100, places=4)

    def test_instant_sale_picks_highest_buy_order_and_skips_setup_fee(self) -> None:
        records = [
            record("Bridgewatch", sell=3677, buy=2583),
            record("Black Market", buy=4424),
            record("Martlock", buy=2627),
            record("Caerleon", sell=5147),
        ]
        result = calculate_arbitrage(records)[0]
        self.assertEqual(result.instant, PricePoint("Black Market", 4424, None))
        self.assertEqual(result.instant_spread, 747)
        self.assertAlmostEqual(result.instant_net, 747 - 4424 * 0.08, places=4)
        self.assertAlmostEqual(
            result.instant_net_pct, result.instant_net / 3677 * 100, places=4
        )

    def test_same_city_is_not_a_target_and_instant_sale_can_be_negative(self) -> None:
        single_city = [record("Bridgewatch", sell=100, buy=500)]
        result = calculate_arbitrage(single_city)[0]
        self.assertEqual(result.buy, PricePoint("Bridgewatch", 100, None))
        self.assertIsNone(result.target)
        self.assertIsNone(result.spread)
        self.assertIsNone(result.net)
        self.assertIsNone(result.instant)
        self.assertIsNone(result.instant_spread)

        two_cities = [
            record("Bridgewatch", sell=100, buy=500),
            record("Caerleon", buy=90),
        ]
        result = calculate_arbitrage(two_cities)[0]
        # The 500 buy order in the same city is not a target; Caerleon's 90 stays.
        self.assertIsNone(result.target)
        self.assertEqual(result.instant, PricePoint("Caerleon", 90, None))
        self.assertEqual(result.instant_spread, -10)
        self.assertAlmostEqual(result.instant_net, -10 - 90 * 0.08, places=4)

    def test_zero_listings_count_as_missing_but_buy_orders_still_work(self) -> None:
        records = [
            record("Bridgewatch", sell=0, buy=10),
            record("Caerleon", sell=100, buy=0),
            record("Martlock", sell=0, buy=999),
            record("Lymhurst", sell=0, buy=0),
        ]
        result = calculate_arbitrage(records)[0]
        self.assertEqual(result.buy, PricePoint("Caerleon", 100, None))
        self.assertIsNone(result.target)
        self.assertEqual(result.instant, PricePoint("Martlock", 999, None))
        self.assertEqual(result.instant_spread, 899)
        self.assertAlmostEqual(result.instant_net, 899 - 999 * 0.08, places=4)

    def test_no_sell_listing_leaves_result_empty(self) -> None:
        result = calculate_arbitrage([record("Bridgewatch", sell=0, buy=50)])[0]
        self.assertIsNone(result.buy)
        self.assertIsNone(result.target)
        self.assertIsNone(result.instant)
        self.assertIsNone(result.spread)

    def test_tax_and_setup_parameters_can_be_changed(self) -> None:
        records = [record("Bridgewatch", sell=3677), record("Caerleon", sell=5147)]

        premium = calculate_arbitrage(records, tax_rate=4.0, setup_rate=0.0)[0]
        self.assertEqual(premium.tax_rate, 4.0)
        self.assertEqual(premium.setup_rate, 0.0)
        self.assertEqual(premium.spread, 1470)
        self.assertAlmostEqual(premium.net, 1470 - 5147 * 0.04, places=4)

        fee_free = calculate_arbitrage(records, tax_rate=0.0, setup_rate=0.0)[0]
        self.assertAlmostEqual(fee_free.net, 1470.0, places=4)

    def test_items_and_qualities_are_grouped_separately(self) -> None:
        records = [
            record("Bridgewatch", sell=100, item="T4_BAG", quality=1),
            record("Caerleon", sell=150, item="T4_BAG", quality=1),
            record("Bridgewatch", sell=200, item="T4_BAG", quality=2),
            record("Caerleon", sell=400, item="T4_BAG", quality=2),
            record("Bridgewatch", sell=10, item="T4_ORE", quality=1),
            record("Caerleon", sell=12, item="T4_ORE", quality=1),
        ]
        results = calculate_arbitrage(records)
        keys = [(r.item_id, r.quality) for r in results]
        self.assertEqual(keys, [("T4_BAG", 1), ("T4_BAG", 2), ("T4_ORE", 1)])
        self.assertEqual([r.spread for r in results], [50, 200, 2])

    def test_equal_prices_pick_the_alphabetically_first_city(self) -> None:
        records = [
            record("Lymhurst", sell=100, buy=120),
            record("Caerleon", sell=100, buy=120),
            record("Bridgewatch", sell=100, buy=120),
        ]
        result = calculate_arbitrage(records)[0]
        self.assertEqual(result.buy, PricePoint("Bridgewatch", 100, None))
        self.assertEqual(result.target, PricePoint("Caerleon", 100, None))
        self.assertEqual(result.instant, PricePoint("Caerleon", 120, None))
        self.assertEqual(result.spread, 0)

    def test_empty_list_returns_empty_result(self) -> None:
        self.assertEqual(calculate_arbitrage([]), [])

    def test_to_dict_converts_dates_to_iso_format(self) -> None:
        moment = datetime(2026, 12, 20, 9, 30)
        records = [
            record("Bridgewatch", sell=100, buy=90, sell_time=moment, buy_time=moment),
            record("Caerleon", sell=150, buy=140, buy_time=moment),
        ]
        data = calculate_arbitrage(records)[0].to_dict()
        self.assertEqual(data["item_id"], "T4_BAG")
        self.assertEqual(data["quality"], 1)
        self.assertEqual(
            data["buy"],
            {"place": "Bridgewatch", "price": 100, "time": "2026-12-20T09:30:00"},
        )
        self.assertEqual(data["target"], {"place": "Caerleon", "price": 150, "time": None})
        self.assertEqual(data["spread"], 50)
        self.assertIsNotNone(data["instant_sell"])
        # The 90 buy order in Bridgewatch is in the same city, so it is not used.
        self.assertEqual(data["instant_sell"]["place"], "Caerleon")
        self.assertEqual(data["instant_sell"]["price"], 140)
        self.assertEqual(data["instant_sell"]["time"], "2026-12-20T09:30:00")


if __name__ == "__main__":
    unittest.main()
