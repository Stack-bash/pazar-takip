# Pazar Takip

Price and cross-city market arbitrage tracker for game economies. The first target is **Albion Online**: it pulls prices from the community-run [Albion Online Data Project](https://www.albion-online-data.com/) (AODP), connects the cheapest buy city to the most profitable sell city, and shows the net profit after tax and listing setup fees.

`Python 3.10+` · no dependencies (standard library only) · 39 offline tests

## Features

- **`price` command** — shows the cheapest sell listing ("Buy") and the highest buy order ("Sell") in the selected cities as a table, along with each price's last update time and how stale it is ("Age").
- **`arbitrage` command** — compares the city where you can buy an item cheapest with the city where you can sell it for the most; calculates gross and net profit for two scenarios:
  - **Listing spread:** listing the item in the target city and selling it (sales tax + listing setup fee deducted).
  - **Instant sale:** selling immediately into the buy order in the target city (only sales tax deducted).
- **3 servers** (`europe`, `west`, `east`), **quality 1–5**, any list of cities or `all` (including Brecilien).
- **`--json`** for machine-readable output instead of a table.
- **`--save`** appends every fetch to `data/history.jsonl`; price history charts will be built from this.
- **Resilient HTTP layer:** gzip decompression, a short wait on HTTP 429 based on the `Retry-After` / `ratelimit-reset` headers with a single retry, clear error messages.
- **Offline tests:** 39 tests run against fake HTTP responses and never touch the internet.

## Example output

`python -m pazar_takip arbitrage T4_BAG T5_BAG T6_BAG` (Europe server, quality 1, live data):

```text
Server: Europe (europe) | Quality: 1 | Sales tax: 8% | Listing setup: 2.5%
Cities: Bridgewatch, Fort Sterling, Lymhurst, Martlock, Thetford, Caerleon, Black Market

T4_BAG  (quality 1)
  Listing spread : Thetford 4,092 (9h ago) -> Lymhurst 9,963 (11h ago)
                   gross +5,871 (+143.5%)   net +4,825 (+117.9%)
  Instant sale   : Thetford 4,092 (9h ago) -> Black Market 6,952 (11h ago)
                   gross +2,860 (+69.9%)   net +2,304 (+56.3%)

T5_BAG  (quality 1)
  Listing spread : Thetford 10,999 (9h ago) -> Caerleon 26,479 (12h ago)
                   gross +15,480 (+140.7%)   net +12,700 (+115.5%)
  Instant sale   : Thetford 10,999 (9h ago) -> Black Market 13,904 (7h ago)
                   gross +2,905 (+26.4%)   net +1,793 (+16.3%)

T6_BAG  (quality 1)
  Listing spread : Thetford 43,999 (8h ago) -> Fort Sterling 499,224 (12h ago)
                   gross +455,225 (+1034.6%)   net +402,806 (+915.5%)
  Instant sale   : Thetford 43,999 (8h ago) -> Black Market 59,408 (8h ago)
                   gross +15,409 (+35.0%)   net +10,656 (+24.2%)

Note: Buy = cheapest sell listing in the selected cities (you buy instantly).
     Listing spread: assumes listing at the cheapest sell listing price in the target city; fees = sales tax + listing setup.
     Instant sale: sell at once into the highest buy order in the target city; fees = sales tax only.
     Percentages are relative to the buy price. Premium players can use --tax 4.
     Data comes from the AODP community; it may be delayed or stale (check the ages).
```

`python -m pazar_takip price T4_BAG`:

```text
Server: Europe (europe) | Quality: 1

T4_BAG
City          |   Buy |  Sell | Last data (UTC)  | Age
--------------+-------+-------+------------------+--------
Bridgewatch   | 8,879 | 3,227 | 2026-12-20 10:25 | 35m ago
Fort Sterling | 5,085 |     - | 2026-12-19 20:30 | 14h ago
Lymhurst      | 9,963 | 3,512 | 2026-12-19 23:30 | 11h ago
Martlock      |     - |     - | -                | -
Thetford      | 4,092 | 3,024 | 2026-12-20 01:20 | 9h ago
Caerleon      | 7,347 |     - | 2026-12-20 10:20 | 40m ago
Black Market  |     - | 6,952 | -                | -

Note: 'Buy' = cheapest sell listing (sell_price_min), 'Sell' = highest buy order (buy_price_max).
     Last data and Age show the UTC update time of the 'Buy' price. '-' = no data for that city.
```

## Requirements

Python 3.10 or newer; no extra packages are needed.

## Installation

```powershell
git clone https://github.com/Stack-bash/pazar-takip.git
cd pazar-takip

# Run directly
python -m pazar_takip --help

# Optional: install as the `pazar` command
pip install -e .
pazar arbitrage T4_BAG
```

## Usage

```powershell
python -m pazar_takip price T4_BAG
python -m pazar_takip arbitrage T4_BAG T5_BAG T6_BAG
python -m pazar_takip arbitrage T4_BAG --tax 4 --setup 0        # Premium player
python -m pazar_takip arbitrage T4_BAG --cities "Bridgewatch,Caerleon,Black Market"
python -m pazar_takip arbitrage T4_BAG@2 --quality 3            # enchanted item, quality 3
python -m pazar_takip arbitrage T4_BAG --server west --json
python -m pazar_takip price T5_ORE --cities all --save
```

Item ids are Albion item ids, written in upper case (`T4_BAG`, `T5_ORE`). `@1`, `@2`, `@3` suffixes mark enchanted items; `--quality` is the item's quality level (1–5).

### Options

Common to both commands:

| Option | Description | Default |
|---|---|---|
| `--server NAME` | `west` (Americas), `europe` (Europe), `east` (Asia) | `europe` |
| `--quality 1-5` | Item quality | `1` |
| `--cities LIST` | Comma-separated city list or `all` (including Brecilien) | 5 royal cities + Caerleon + Black Market |
| `--save` | Append the fetched data to `data/history.jsonl` | off |
| `--data-dir DIR` | Directory of the history file | `data` |
| `--json` | JSON output instead of a table | off |

Only for the `arbitrage` command:

| Option | Description | Default |
|---|---|---|
| `--tax PCT` | Sales tax rate (%) — use `4` for Premium players | `8` |
| `--setup PCT` | Listing setup fee (%) | `2.5` |

## How is the arbitrage calculated?

- **Buy price:** the lowest sell listing in the selected cities (`sell_price_min`) — the price you pay if you buy the item instantly.
- **Listing target:** the highest sell listing (`sell_price_min`) in a city other than the buy city.
- **Instant sale target:** the highest buy order (`buy_price_max`) in a city other than the buy city.
- The target city cannot be the same as the buy city; prices returned as `0` are treated as "no data".

```text
Listing spread : gross = target − buy
                 net   = gross − target × (tax + setup) / 100

Instant sale   : gross = buy order − buy
                 net   = gross − buy order × tax / 100
```

Percentages are relative to the buy price. Default rates are 8% sales tax (4% with Premium) and a 2.5% listing setup fee; since these rates can change with game updates, pass the current values with `--tax` and `--setup`.

## Data source and limitations

- Data comes from **AODP**: a community project that publishes market data collected by players through a client add-on. The API needs no key and is free.
- Prices **can be delayed or stale**. In the first live run, `T6_BAG` showed a very high target price of 499,224 in Fort Sterling; the listing had not been updated for 12 hours. That is why every price is shown with its age: when you see a large spread, check the age first and whether the listing is actually sellable.
- Outputs are a list of opportunities calculated from raw data; not investment advice.

## History data

`--save` appends each fetch to `data/history.jsonl` as a single line (JSONL):

```json
{"fetched_at": "2026-12-20T11:00:00+00:00", "server": "europe", "quality": 1, "records": [{"item_id": "T4_BAG", "city": "Bridgewatch", ...}]}
```

The `data/` folder is in `.gitignore`; live snapshots are not committed to the repository. The `history` command will read this file and draw price charts.

## Project structure

```text
pazar_takip/
  albion.py      AODP client: request, gzip, 429 backoff, PriceRecord model, validation
  arbitrage.py   Cross-city spread calculation (listing spread and instant sale)
  storage.py     Writing/reading snapshots in data/history.jsonl
  formatting.py  Number/date/percent formatting and ASCII table
  cli.py         argparse commands: price, arbitrage
  __main__.py    python -m pazar_takip entry point
tests/
  test_albion.py  test_arbitrage.py  test_formatting.py  test_cli.py  test_storage.py
  fixtures/aodp_sample.json           fake AODP response
pyproject.toml
```

## Tests

```powershell
python -m unittest discover -s tests -t . -v
```

All 39 tests run without an internet connection; network requests are mocked with fake responses.

## Roadmap

- [x] Core CLI: AODP price fetching, price table, arbitrage calculation, history snapshots
- [ ] `history` command: price history chart from `history.jsonl`
- [ ] Threshold-based notification bot (Discord / Telegram)
- [ ] Small web interface
- [ ] A second market/game source (e.g. Steam Market)

## Implementation notes

- Using `urllib.request` for HTTP + JSON + gzip without extra libraries; on a 429 response, reading the wait time from the headers and retrying.
- Translating raw dictionaries from the API into a `dataclass` model; treating a `0` price as "no data" and `0001-01-01` dates as `None`.
- Keeping business rules (the arbitrage calculation) separate from network code: the same function runs against live data and in tests.
- Writing network-independent tests: 39 tests run in seconds against fake AODP responses, so the suite needs no internet connection.
