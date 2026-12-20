"""Fetches price data from the Albion Online Data Project (AODP) API.

AODP is a community project that publishes market data collected by players
through a client add-on. The API needs no key; responses are JSON and can be
requested compressed (gzip).
"""

from __future__ import annotations

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

SERVER_URLS = {
    "west": "https://west.albion-online-data.com",
    "europe": "https://europe.albion-online-data.com",
    "east": "https://east.albion-online-data.com",
}
SERVER_LABELS = {
    "west": "Americas (west)",
    "europe": "Europe (europe)",
    "east": "Asia (east)",
}
_SERVER_ALIASES = {
    "west": "west",
    "america": "west",
    "americas": "west",
    "europe": "europe",
    "eu": "europe",
    "east": "east",
    "asia": "east",
}

# Five royal cities + Caerleon + the Black Market in Caerleon by default.
DEFAULT_CITIES = (
    "Bridgewatch",
    "Fort Sterling",
    "Lymhurst",
    "Martlock",
    "Thetford",
    "Caerleon",
    "Black Market",
)
# Brecilien is a Roads of Avalon city, so it is opt-in.
EXTRA_CITIES = ("Brecilien",)
ALL_CITIES = DEFAULT_CITIES + EXTRA_CITIES

USER_AGENT = "pazar-takip/0.1"
REQUEST_TIMEOUT_S = 25
_MAX_ATTEMPTS = 2
_SHORT_WAIT_S = 15

_ITEM_PATTERN = re.compile(r"^[A-Z0-9_@-]+$")
_CITY_LOOKUP = {city.casefold(): city for city in ALL_CITIES}


class SourceError(Exception):
    """Raised when data cannot be retrieved from AODP."""


@dataclass(frozen=True)
class PriceRecord:
    """A single AODP price record for one item + city + quality."""

    item_id: str
    city: str
    quality: int
    sell_price_min: int
    sell_price_min_date: datetime | None
    sell_price_max: int
    sell_price_max_date: datetime | None
    buy_price_min: int
    buy_price_min_date: datetime | None
    buy_price_max: int
    buy_price_max_date: datetime | None

    def to_dict(self) -> dict[str, Any]:
        """Converts the record into a JSON-serialisable dictionary."""
        return {
            "item_id": self.item_id,
            "city": self.city,
            "quality": self.quality,
            "sell_price_min": self.sell_price_min,
            "sell_price_min_date": _date_to_iso(self.sell_price_min_date),
            "sell_price_max": self.sell_price_max,
            "sell_price_max_date": _date_to_iso(self.sell_price_max_date),
            "buy_price_min": self.buy_price_min,
            "buy_price_min_date": _date_to_iso(self.buy_price_min_date),
            "buy_price_max": self.buy_price_max,
            "buy_price_max_date": _date_to_iso(self.buy_price_max_date),
        }


def _date_to_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_date(value: Any) -> datetime | None:
    """Turns an AODP ISO date string into a naive UTC datetime.

    AODP sends "0001-01-01T00:00:00" for empty values; we treat that as None.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    if parsed.year <= 1:
        return None
    return parsed


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_prices(raw_data: Any) -> list[PriceRecord]:
    """Converts the AODP JSON list into PriceRecord objects."""
    if not isinstance(raw_data, list):
        raise SourceError("Unexpected AODP response format (expected a JSON array).")

    records: list[PriceRecord] = []
    for raw in raw_data:
        if not isinstance(raw, dict):
            raise SourceError("An AODP record is not an object.")
        item_id = raw.get("item_id")
        city = raw.get("city")
        if not isinstance(item_id, str) or not item_id or not isinstance(city, str) or not city:
            raise SourceError("An AODP record is missing item_id or city.")
        records.append(
            PriceRecord(
                item_id=item_id,
                city=city,
                quality=_to_int(raw.get("quality", 1)) or 1,
                sell_price_min=_to_int(raw.get("sell_price_min")),
                sell_price_min_date=_parse_date(raw.get("sell_price_min_date")),
                sell_price_max=_to_int(raw.get("sell_price_max")),
                sell_price_max_date=_parse_date(raw.get("sell_price_max_date")),
                buy_price_min=_to_int(raw.get("buy_price_min")),
                buy_price_min_date=_parse_date(raw.get("buy_price_min_date")),
                buy_price_max=_to_int(raw.get("buy_price_max")),
                buy_price_max_date=_parse_date(raw.get("buy_price_max_date")),
            )
        )
    return records


def normalize_item_ids(items: Iterable[str]) -> list[str]:
    """Upper-cases item ids, validates them and drops duplicates."""
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        item = raw.strip().upper()
        if not item or not _ITEM_PATTERN.match(item):
            raise ValueError(
                f"Invalid item id: {raw!r}. Example: T4_BAG or T4_BAG@1"
            )
        if item not in seen:
            seen.add(item)
            result.append(item)
    if not result:
        raise ValueError("At least one item id is required. Example: T4_BAG")
    return result


def resolve_server(value: str) -> str:
    """Maps a server name or alias ('eu', 'americas', ...) to its canonical name."""
    key = value.strip().casefold()
    if key not in _SERVER_ALIASES:
        choices = ", ".join(SERVER_URLS)
        raise ValueError(f"Unknown server: {value!r}. Choices: {choices}")
    return _SERVER_ALIASES[key]


def resolve_cities(value: str | None) -> list[str]:
    """Turns the --cities text into a city list; fixes the casing of known names."""
    if value is None or not value.strip():
        return list(DEFAULT_CITIES)
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if not parts:
        return list(DEFAULT_CITIES)
    if len(parts) == 1 and parts[0].casefold() == "all":
        return list(ALL_CITIES)

    cities: list[str] = []
    seen: set[str] = set()
    for part in parts:
        city = _CITY_LOOKUP.get(part.casefold(), part)
        if city not in seen:
            seen.add(city)
            cities.append(city)
    return cities


def _build_url(
    items: Sequence[str], cities: Sequence[str], quality: int, server: str
) -> str:
    base_url = SERVER_URLS[server]
    item_path = ",".join(urllib.parse.quote(item, safe="@_-") for item in items)
    city_query = ",".join(urllib.parse.quote(city, safe="") for city in cities)
    return (
        f"{base_url}/api/v2/stats/prices/{item_path}.json"
        f"?locations={city_query}&qualities={quality}"
    )


def _wait_seconds(headers: Any, now: float | None = None) -> int | None:
    """Reads how many seconds to wait from a 429 response's headers."""
    if headers is None:
        return None
    now = time.time() if now is None else now

    retry_after = headers.get("Retry-After")
    if retry_after:
        try:
            return max(0, int(float(retry_after)))
        except (TypeError, ValueError):
            pass

    reset = headers.get("ratelimit-reset")
    if reset:
        try:
            return max(0, int(float(reset) - now))
        except (TypeError, ValueError):
            return None
    return None


def _fetch_raw(url: str, timeout: int) -> Any:
    """Sends the request, decompresses the response and returns parsed JSON."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        },
    )

    attempt = 0
    while True:
        attempt += 1
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                text = raw.decode("utf-8")
            return json.loads(text)
        except urllib.error.HTTPError as error:
            if error.code == 429:
                wait = _wait_seconds(error.headers)
                error.close()
                if (
                    wait is not None
                    and wait <= _SHORT_WAIT_S
                    and attempt < _MAX_ATTEMPTS
                ):
                    time.sleep(wait + 1)
                    continue
                if wait is not None and wait > 0:
                    raise SourceError(
                        f"AODP rate limit hit (HTTP 429). "
                        f"Try again in about {wait} seconds."
                    ) from error
                raise SourceError(
                    "AODP rate limit hit (HTTP 429). Wait a moment and try again."
                ) from error
            error.close()
            raise SourceError(
                f"AODP server returned HTTP {error.code}: {error.reason}"
            ) from error
        except urllib.error.URLError as error:
            raise SourceError(
                f"Could not reach AODP ({error.reason}). Check your internet connection."
            ) from error
        except TimeoutError as error:
            raise SourceError(
                "The AODP request timed out. Try again later."
            ) from error
        except gzip.BadGzipFile as error:
            raise SourceError("Could not decompress the AODP response (corrupt gzip data).") from error
        except json.JSONDecodeError as error:
            raise SourceError("AODP response is not valid JSON.") from error
        except UnicodeDecodeError as error:
            raise SourceError("AODP response could not be decoded as UTF-8.") from error


def fetch_prices(
    items: Sequence[str],
    cities: Sequence[str] | None = None,
    quality: int = 1,
    server: str = "europe",
    timeout: int = REQUEST_TIMEOUT_S,
) -> list[PriceRecord]:
    """Fetches price records from AODP in a single request.

    All items and cities are combined into one URL, which lowers the chance of
    hitting the API's rate limit.
    """
    if not items:
        raise ValueError("At least one item id is required.")
    if quality not in (1, 2, 3, 4, 5):
        raise ValueError("Quality must be between 1 and 5.")
    if server not in SERVER_URLS:
        raise ValueError(f"Unknown server: {server!r}")

    city_list = list(cities) if cities else list(DEFAULT_CITIES)
    url = _build_url(items, city_list, quality, server)
    raw_data = _fetch_raw(url, timeout)
    return parse_prices(raw_data)
