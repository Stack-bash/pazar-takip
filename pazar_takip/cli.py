"""Pazar Takip command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from . import __version__
from .albion import (
    SERVER_LABELS,
    PriceRecord,
    SourceError,
    fetch_prices,
    normalize_item_ids,
    resolve_cities,
    resolve_server,
)
from .arbitrage import (
    DEFAULT_SETUP_RATE,
    DEFAULT_TAX_RATE,
    ArbitrageResult,
    PricePoint,
    calculate_arbitrage,
)
from .formatting import (
    draw_table,
    format_age,
    format_date,
    format_number,
    format_percent,
    format_rate,
    format_signed,
)
from .storage import DEFAULT_DATA_DIR, save_snapshot


def _rate_type(value: str) -> float:
    try:
        rate = float(value.replace(",", "."))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"Expected a number: {value!r}") from error
    if not 0 <= rate <= 100:
        raise argparse.ArgumentTypeError("Rate must be between 0 and 100.")
    return rate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pazar",
        description=(
            "Price and cross-city market arbitrage tracker for game economies "
            "(Albion Online / Albion Online Data Project)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--server",
        default="europe",
        metavar="NAME",
        help=(
            "game server: west (Americas), europe (Europe), east (Asia). "
            "Default: europe"
        ),
    )
    common.add_argument(
        "--quality",
        type=int,
        choices=(1, 2, 3, 4, 5),
        default=1,
        help="item quality 1-5 (default: 1)",
    )
    common.add_argument(
        "--cities",
        metavar="LIST",
        help=(
            "comma-separated city list or 'all'. Default: "
            "5 royal cities + Caerleon + Black Market"
        ),
    )
    common.add_argument(
        "--save",
        action="store_true",
        help="append the fetched data to data/history.jsonl (history for future charts)",
    )
    common.add_argument(
        "--data-dir",
        default=DEFAULT_DATA_DIR,
        metavar="DIR",
        help=f"directory for the history file (default: {DEFAULT_DATA_DIR})",
    )
    common.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="print JSON instead of a table",
    )

    price = subparsers.add_parser(
        "price",
        parents=[common],
        help="show the raw buy/sell prices city by city",
        description=(
            "Shows the cheapest sell listing and the highest buy order in the "
            "selected cities."
        ),
    )
    price.add_argument(
        "items",
        nargs="+",
        metavar="ITEM",
        help="Albion item id, e.g. T4_BAG or T4_BAG@1",
    )
    price.set_defaults(handler=_handle_price)

    arbitrage = subparsers.add_parser(
        "arbitrage",
        parents=[common],
        help="calculate the price spread between cities",
        description=(
            "Compares the cheapest sell listing with target prices in other "
            "cities; takes the sales tax and setup fee into account."
        ),
    )
    arbitrage.add_argument(
        "items",
        nargs="+",
        metavar="ITEM",
        help="Albion item id, e.g. T4_BAG or T4_BAG@1",
    )
    arbitrage.add_argument(
        "--tax",
        type=_rate_type,
        default=DEFAULT_TAX_RATE,
        metavar="PCT",
        help="sales tax %% (default: 8; use 4 for Premium)",
    )
    arbitrage.add_argument(
        "--setup",
        type=_rate_type,
        default=DEFAULT_SETUP_RATE,
        metavar="PCT",
        help="listing setup fee %% (default: 2.5)",
    )
    arbitrage.set_defaults(handler=_handle_arbitrage)

    return parser


def _prepare_inputs(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> tuple[list[str], str, list[str]]:
    try:
        items = normalize_item_ids(args.items)
        server = resolve_server(args.server)
        cities = resolve_cities(args.cities)
    except ValueError as error:
        parser.error(str(error))
    return items, server, cities


def _save_and_report(
    args: argparse.Namespace, records: list[PriceRecord], server: str
) -> int:
    if not args.save:
        return 0
    if not records:
        print("Warning: nothing to save, no records were fetched.", file=sys.stderr)
        return 0
    try:
        file_path = save_snapshot(
            records,
            server=server,
            quality=args.quality,
            data_dir=args.data_dir,
        )
    except OSError as error:
        print(f"Warning: could not save data: {error}", file=sys.stderr)
        return 1
    # In JSON mode keep stdout clean, so the info message goes to stderr.
    target = sys.stderr if args.json_output else sys.stdout
    print(f"Saved data: {file_path} ({len(records)} records)", file=target)
    return 0


def _price_text(
    records: list[PriceRecord],
    items: Sequence[str],
    cities: Sequence[str],
    server: str,
    quality: int,
) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    lines: list[str] = [f"Server: {SERVER_LABELS[server]} | Quality: {quality}"]
    if not records:
        lines.append("")
        lines.append(
            "No data found for these items. Check the item id, cities and server."
        )
        return "\n".join(lines)

    item_records: dict[str, list[PriceRecord]] = {}
    for record in records:
        item_records.setdefault(record.item_id, []).append(record)
    city_order = {city: index for index, city in enumerate(cities)}

    for item in items:
        group = item_records.get(item, [])
        lines.append("")
        lines.append(item)
        if not group:
            lines.append("  No data for this item in the selected cities.")
            continue

        ordered = sorted(
            group,
            key=lambda r: (city_order.get(r.city, len(city_order)), r.city),
        )
        table_rows: list[list[str]] = []
        for record in ordered:
            if record.sell_price_min > 0:
                buy = format_number(record.sell_price_min)
                last_data = format_date(record.sell_price_min_date)
                age = format_age(record.sell_price_min_date, now)
            else:
                buy, last_data, age = "-", "-", "-"
            sell = format_number(record.buy_price_max) if record.buy_price_max > 0 else "-"
            table_rows.append([record.city, buy, sell, last_data, age])

        lines.append(
            draw_table(
                ["City", "Buy", "Sell", "Last data (UTC)", "Age"],
                table_rows,
                ["l", "r", "r", "l", "l"],
            )
        )

    lines.append("")
    lines.append(
        "Note: 'Buy' = cheapest sell listing (sell_price_min), "
        "'Sell' = highest buy order (buy_price_max)."
    )
    lines.append(
        "     Last data and Age show the UTC update time of the 'Buy' price. "
        "'-' = no data for that city."
    )
    return "\n".join(lines)


def _point_text(point: PricePoint, now: datetime | None) -> str:
    return f"{point.place} {format_number(point.price)} ({format_age(point.time, now)})"


def _profit_text(
    gross: int, gross_pct: float, net: float, net_pct: float
) -> str:
    return (
        f"gross {format_signed(gross)} ({format_percent(gross_pct)})   "
        f"net {format_signed(net)} ({format_percent(net_pct)})"
    )


def _arbitrage_text(
    results: list[ArbitrageResult],
    items: Sequence[str],
    server: str,
    quality: int,
    cities: Sequence[str],
    tax_rate: float,
    setup_rate: float,
) -> str:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    lines: list[str] = [
        (
            f"Server: {SERVER_LABELS[server]} | Quality: {quality} | "
            f"Sales tax: {format_rate(tax_rate)}% | "
            f"Listing setup: {format_rate(setup_rate)}%"
        ),
        f"Cities: {', '.join(cities)}",
    ]
    result_map = {(result.item_id, result.quality): result for result in results}

    for item in items:
        result = result_map.get((item, quality))
        lines.append("")
        lines.append(f"{item}  (quality {quality})")
        if result is None or result.buy is None:
            lines.append("  No sell listing data.")
            continue

        buy_text = _point_text(result.buy, now)
        if result.target is not None:
            lines.append(
                f"  Listing spread : {buy_text} -> {_point_text(result.target, now)}"
            )
            lines.append(
                "                   "
                + _profit_text(result.spread, result.spread_pct, result.net, result.net_pct)
            )
        else:
            lines.append(
                f"  Listing spread : {buy_text} -> no sell listing in another city"
            )

        if result.instant is not None:
            lines.append(
                f"  Instant sale   : {buy_text} -> {_point_text(result.instant, now)}"
            )
            instant_gross_pct = result.instant_spread / result.buy.price * 100
            lines.append(
                "                   "
                + _profit_text(
                    result.instant_spread,
                    instant_gross_pct,
                    result.instant_net,
                    result.instant_net_pct,
                )
            )
        else:
            lines.append("  Instant sale   : no buy order in another city")

    lines.append("")
    lines.append("Note: Buy = cheapest sell listing in the selected cities (you buy instantly).")
    lines.append(
        "     Listing spread: assumes listing at the cheapest sell listing price in the "
        "target city; fees = sales tax + listing setup."
    )
    lines.append(
        "     Instant sale: sell at once into the highest buy order in the target city; "
        "fees = sales tax only."
    )
    lines.append(
        "     Percentages are relative to the buy price. Premium players can use --tax 4."
    )
    lines.append(
        "     Data comes from the AODP community; it may be delayed or stale (check the ages)."
    )
    return "\n".join(lines)


def _handle_price(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    items, server, cities = _prepare_inputs(args, parser)
    records = fetch_prices(
        items, cities=cities, quality=args.quality, server=server
    )
    if args.json_output:
        data: dict[str, Any] = {
            "server": server,
            "quality": args.quality,
            "cities": cities,
            "records": [record.to_dict() for record in records],
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(_price_text(records, items, cities, server, args.quality))
    return _save_and_report(args, records, server)


def _handle_arbitrage(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    items, server, cities = _prepare_inputs(args, parser)
    records = fetch_prices(
        items, cities=cities, quality=args.quality, server=server
    )
    results = calculate_arbitrage(
        records, tax_rate=args.tax, setup_rate=args.setup
    )
    if args.json_output:
        data: dict[str, Any] = {
            "server": server,
            "quality": args.quality,
            "cities": cities,
            "tax_rate": args.tax,
            "setup_rate": args.setup,
            "results": [result.to_dict() for result in results],
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(
            _arbitrage_text(
                results,
                items,
                server,
                args.quality,
                cities,
                args.tax,
                args.setup,
            )
        )
    return _save_and_report(args, records, server)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.handler(args, parser)
    except SourceError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
