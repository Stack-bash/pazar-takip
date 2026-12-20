"""Unit tests for the AODP data source (never touches the internet)."""

from __future__ import annotations

import email.message
import gzip
import io
import json
import time
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from pazar_takip import albion

FIXTURE = Path(__file__).parent / "fixtures" / "aodp_sample.json"


class FakeResponse:
    """A tiny test double that behaves like a urllib response."""

    def __init__(self, body: bytes, compressed: bool = False) -> None:
        if compressed:
            body = gzip.compress(body)
        self._body = body
        self.headers = {"Content-Encoding": "gzip"} if compressed else {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def _fixture_data() -> list[dict[str, object]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _http_429(wait_s: int) -> urllib.error.HTTPError:
    headers = email.message.Message()
    headers["ratelimit-reset"] = str(int(time.time()) + wait_s)
    return urllib.error.HTTPError(
        "https://example.test/api",
        429,
        "Too Many Requests",
        headers,
        io.BytesIO(b"Throttled"),
    )


class AlbionSourceTest(unittest.TestCase):
    def test_url_encodes_items_and_cities(self) -> None:
        url = albion._build_url(
            ["T4_BAG", "T4_BAG@1"], ["Fort Sterling", "Black Market"], 2, "europe"
        )
        self.assertEqual(
            url,
            "https://europe.albion-online-data.com/api/v2/stats/prices/"
            "T4_BAG,T4_BAG@1.json?locations=Fort%20Sterling,Black%20Market&qualities=2",
        )

    def test_real_schema_is_parsed(self) -> None:
        records = albion.parse_prices(_fixture_data())
        self.assertEqual(len(records), 6)

        bridge = next(
            r for r in records if r.item_id == "T4_BAG" and r.city == "Bridgewatch"
        )
        self.assertEqual(bridge.sell_price_min, 3677)
        self.assertEqual(bridge.buy_price_max, 2583)
        self.assertEqual(bridge.sell_price_min_date, datetime(2026, 12, 19, 19, 5))
        self.assertEqual(bridge.quality, 1)

        black_market = next(r for r in records if r.city == "Black Market")
        self.assertEqual(black_market.sell_price_min, 0)
        self.assertIsNone(black_market.sell_price_min_date)
        self.assertEqual(black_market.buy_price_max, 4424)
        self.assertEqual(black_market.buy_price_max_date, datetime(2026, 12, 20, 1, 0))

    def test_gzip_response_is_decompressed_and_request_headers_are_right(self) -> None:
        body = json.dumps(_fixture_data()).encode("utf-8")
        captured: dict[str, object] = {}

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            captured["headers"] = {
                key.lower(): value for key, value in request.header_items()
            }
            captured["timeout"] = timeout
            return FakeResponse(body, compressed=True)

        with patch.object(albion.urllib.request, "urlopen", side_effect=fake_urlopen):
            records = albion.fetch_prices(
                ["T4_BAG"],
                cities=["Bridgewatch", "Fort Sterling"],
                quality=1,
                server="europe",
            )

        self.assertEqual(len(records), 6)
        self.assertIn("europe.albion-online-data.com", str(captured["url"]))
        self.assertIn("locations=Bridgewatch,Fort%20Sterling", str(captured["url"]))
        headers = captured["headers"]
        assert isinstance(headers, dict)
        self.assertEqual(headers["accept-encoding"], "gzip")
        self.assertEqual(headers["user-agent"], albion.USER_AGENT)
        self.assertEqual(captured["timeout"], albion.REQUEST_TIMEOUT_S)

    def test_429_with_long_wait_raises_clear_error(self) -> None:
        with (
            patch.object(
                albion.urllib.request, "urlopen", side_effect=_http_429(300)
            ) as urlopen,
            patch.object(albion.time, "sleep") as sleep,
        ):
            with self.assertRaises(albion.SourceError) as context:
                albion.fetch_prices(["T4_BAG"])

        self.assertEqual(urlopen.call_count, 1)
        self.assertIn("HTTP 429", str(context.exception))
        self.assertIn("seconds", str(context.exception))
        sleep.assert_not_called()

    def test_429_with_short_wait_retries_once(self) -> None:
        body = json.dumps(_fixture_data()).encode("utf-8")
        successful = FakeResponse(body, compressed=True)
        with (
            patch.object(
                albion.urllib.request, "urlopen", side_effect=[_http_429(2), successful]
            ) as urlopen,
            patch.object(albion.time, "sleep") as sleep,
        ):
            records = albion.fetch_prices(["T4_BAG"])

        self.assertEqual(len(records), 6)
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()
        self.assertGreaterEqual(sleep.call_args.args[0], 2)

    def test_network_error_and_broken_json_become_clear_messages(self) -> None:
        with patch.object(
            albion.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("no connection"),
        ):
            with self.assertRaisesRegex(albion.SourceError, "Could not reach"):
                albion.fetch_prices(["T4_BAG"])

        with patch.object(
            albion.urllib.request,
            "urlopen",
            return_value=FakeResponse(b"this is not json"),
        ):
            with self.assertRaisesRegex(albion.SourceError, "JSON"):
                albion.fetch_prices(["T4_BAG"])

    def test_broken_schema_raises_error(self) -> None:
        with self.assertRaises(albion.SourceError):
            albion.parse_prices({"unexpected": "object"})
        with self.assertRaises(albion.SourceError):
            albion.parse_prices([{"item_id": "T4_BAG"}])

    def test_item_ids_are_normalized(self) -> None:
        self.assertEqual(
            albion.normalize_item_ids([" t4_bag ", "T4_BAG", "t4_bag@1"]),
            ["T4_BAG", "T4_BAG@1"],
        )
        with self.assertRaises(ValueError):
            albion.normalize_item_ids(["T4 BAG"])
        with self.assertRaises(ValueError):
            albion.normalize_item_ids([])

    def test_server_and_city_resolution(self) -> None:
        self.assertEqual(albion.resolve_server("EU"), "europe")
        self.assertEqual(albion.resolve_server("west"), "west")
        with self.assertRaises(ValueError):
            albion.resolve_server("mars")

        self.assertEqual(albion.resolve_cities(None), list(albion.DEFAULT_CITIES))
        self.assertIn("Brecilien", albion.resolve_cities("all"))
        self.assertEqual(
            albion.resolve_cities("bridgewatch, fort sterling, Bridgewatch"),
            ["Bridgewatch", "Fort Sterling"],
        )
        self.assertEqual(albion.resolve_cities("UnknownPlace"), ["UnknownPlace"])


if __name__ == "__main__":
    unittest.main()
