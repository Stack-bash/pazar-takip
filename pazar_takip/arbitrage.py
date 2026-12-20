"""Cross-city price spread (arbitrage) calculation.

The rough logic:
- Buy: the cheapest sell listing in the selected cities (sell_price_min).
- Listing target: the highest sell listing price in a city other than the buy city.
- Instant sale: the highest buy order in a city other than the buy city (buy_price_max).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .albion import PriceRecord

# Albion market: 8% sales tax (4% with Premium), 2.5% listing setup fee.
# These rates can change, so the CLI lets you override them with --tax and --setup.
DEFAULT_TAX_RATE = 8.0
DEFAULT_SETUP_RATE = 2.5


@dataclass(frozen=True)
class PricePoint:
    """A price in a city and the last time that price was updated."""

    place: str
    price: int
    time: datetime | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "place": self.place,
            "price": self.price,
            "time": self.time.isoformat() if self.time is not None else None,
        }


@dataclass(frozen=True)
class ArbitrageResult:
    """The spread result calculated for one item + quality."""

    item_id: str
    quality: int
    tax_rate: float
    setup_rate: float
    buy: PricePoint | None
    target: PricePoint | None
    spread: int | None
    spread_pct: float | None
    net: float | None
    net_pct: float | None
    instant: PricePoint | None
    instant_spread: int | None
    instant_net: float | None
    instant_net_pct: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "quality": self.quality,
            "tax_rate": self.tax_rate,
            "setup_rate": self.setup_rate,
            "buy": self.buy.to_dict() if self.buy is not None else None,
            "target": self.target.to_dict() if self.target is not None else None,
            "spread": self.spread,
            "spread_pct": self.spread_pct,
            "net": self.net,
            "net_pct": self.net_pct,
            "instant_sell": self.instant.to_dict() if self.instant is not None else None,
            "instant_spread": self.instant_spread,
            "instant_net": self.instant_net,
            "instant_net_pct": self.instant_net_pct,
        }


def _cheapest_listing(records: Sequence[PriceRecord]) -> PriceRecord | None:
    candidates = [r for r in records if r.sell_price_min > 0]
    if not candidates:
        return None
    return min(candidates, key=lambda r: (r.sell_price_min, r.city))


def _priciest_listing(records: Sequence[PriceRecord]) -> PriceRecord | None:
    candidates = [r for r in records if r.sell_price_min > 0]
    if not candidates:
        return None
    return min(candidates, key=lambda r: (-r.sell_price_min, r.city))


def _highest_bid(records: Sequence[PriceRecord]) -> PriceRecord | None:
    candidates = [r for r in records if r.buy_price_max > 0]
    if not candidates:
        return None
    return min(candidates, key=lambda r: (-r.buy_price_max, r.city))


def calculate_arbitrage(
    records: Sequence[PriceRecord],
    tax_rate: float = DEFAULT_TAX_RATE,
    setup_rate: float = DEFAULT_SETUP_RATE,
) -> list[ArbitrageResult]:
    """Groups price records by item + quality and calculates the spreads.

    Zero prices mean "no data". The buy city, the target city and the instant
    sale city must differ from the buy city, so prices within the same city
    never produce a false "cross-city" spread.
    """
    groups: dict[tuple[str, int], list[PriceRecord]] = defaultdict(list)
    for record in records:
        groups[(record.item_id, record.quality)].append(record)

    results: list[ArbitrageResult] = []
    for item_id, quality in sorted(groups):
        group = groups[(item_id, quality)]
        buy_record = _cheapest_listing(group)

        buy = None
        target = None
        spread = spread_pct = net = net_pct = None
        instant = None
        instant_spread = instant_net = instant_net_pct = None

        if buy_record is not None:
            buy = PricePoint(
                buy_record.city, buy_record.sell_price_min, buy_record.sell_price_min_date
            )
            others = [r for r in group if r.city != buy_record.city]

            target_record = _priciest_listing(others)
            if target_record is not None:
                target = PricePoint(
                    target_record.city,
                    target_record.sell_price_min,
                    target_record.sell_price_min_date,
                )
                spread = target.price - buy.price
                spread_pct = spread / buy.price * 100
                # Selling through a listing pays both sales tax and the setup fee.
                net = spread - target.price * (tax_rate + setup_rate) / 100
                net_pct = net / buy.price * 100

            instant_record = _highest_bid(others)
            if instant_record is not None:
                instant = PricePoint(
                    instant_record.city,
                    instant_record.buy_price_max,
                    instant_record.buy_price_max_date,
                )
                instant_spread = instant.price - buy.price
                # Filling an existing buy order is not a new listing: no setup fee.
                instant_net = instant_spread - instant.price * tax_rate / 100
                instant_net_pct = instant_net / buy.price * 100

        results.append(
            ArbitrageResult(
                item_id=item_id,
                quality=quality,
                tax_rate=tax_rate,
                setup_rate=setup_rate,
                buy=buy,
                target=target,
                spread=spread,
                spread_pct=spread_pct,
                net=net,
                net_pct=net_pct,
                instant=instant,
                instant_spread=instant_spread,
                instant_net=instant_net,
                instant_net_pct=instant_net_pct,
            )
        )
    return results
