from __future__ import annotations

from collections import deque
import json
import unittest
import urllib.error
import urllib.parse

from trade_system.theory_paper_v2.domain.contracts.canonical import loads_json_strict
from trade_system.theory_paper_v2.infrastructure.v32_okx_public_bundle_transport import (
    V32OkxPublicBundleTransport,
    V32OkxPublicBundleTransportError,
)


class Response:
    def __init__(
        self, body: str, status: int = 200, *, final_url: str | None = None
    ) -> None:
        self.status = status
        self.body = body.encode()
        self.final_url = final_url

    def read(self, amount: int = -1) -> bytes:
        return self.body if amount < 0 else self.body[:amount]

    def geturl(self) -> str:
        assert self.final_url is not None
        return self.final_url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class Opener:
    def __init__(self, outcomes) -> None:
        self.outcomes = deque(outcomes)
        self.urls: list[str] = []
        self.requests = []
        self.timeouts: list[float] = []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        self.requests.append(request)
        self.timeouts.append(timeout)
        outcome = self.outcomes.popleft()
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome.final_url is None:
            outcome.final_url = request.full_url
        return outcome


def body(data) -> str:
    return json.dumps({"code": "0", "msg": "", "data": data}, separators=(",", ":"))


class V32OkxPublicBundleTransportTests(unittest.TestCase):
    def clock(self):
        self.tick += 1
        return f"2026-08-08T00:00:{self.tick:02d}Z"

    def setUp(self) -> None:
        self.tick = 0
        outcomes = [Response(body([{"ts": "1786147200000"}]))]
        outcomes.extend(Response(body([{"ok": "1"}])) for _ in range(11))
        self.opener = Opener(outcomes)

    def test_exact_twelve_public_requests_and_frozen_queries(self) -> None:
        transport = V32OkxPublicBundleTransport(
            clock=self.clock, opener=self.opener
        )
        raw = transport.fetch_once(instrument_id="BTC-USDT-SWAP")
        document = loads_json_strict(raw)
        self.assertEqual(12, len(document["components"]))
        self.assertEqual(12, len(self.opener.urls))
        self.assertTrue(
            all(
                url.startswith("https://www.okx.com/api/v5/")
                for url in self.opener.urls
            )
        )
        self.assertTrue(all(request.method == "GET" for request in self.opener.requests))
        self.assertTrue(all(timeout == 10.0 for timeout in self.opener.timeouts))
        for request in self.opener.requests:
            header_names = {name.casefold() for name, _ in request.header_items()}
            self.assertEqual({"accept", "user-agent"}, header_names)
            self.assertFalse(
                header_names
                & {
                    "authorization",
                    "cookie",
                    "ok-access-key",
                    "ok-access-passphrase",
                    "ok-access-sign",
                }
            )
            query_names = {
                name.casefold()
                for name in urllib.parse.parse_qs(
                    urllib.parse.urlsplit(request.full_url).query
                )
            }
            self.assertFalse(
                query_names
                & {"apikey", "api_key", "key", "passphrase", "secret", "sign"}
            )
        candle = document["components"][4]
        self.assertEqual("15m", candle["query"]["bar"])
        self.assertEqual("96", candle["query"]["limit"])
        self.assertFalse(any("apiKey" in url or "orders" in url for url in self.opener.urls))
        with self.assertRaisesRegex(
            V32OkxPublicBundleTransportError,
            "ATTEMPT_ALREADY_CONSUMED",
        ):
            transport.fetch_once(instrument_id="BTC-USDT-SWAP")
        self.assertEqual(12, len(self.opener.urls))

    def test_optional_failure_becomes_unknown_without_retry(self) -> None:
        outcomes = [Response(body([{"ts": "1786147200000"}]))]
        outcomes.extend(Response(body([{"ok": "1"}])) for _ in range(7))
        outcomes.append(urllib.error.URLError("unavailable"))
        outcomes.extend(Response(body([{"ok": "1"}])) for _ in range(3))
        opener = Opener(outcomes)
        raw = V32OkxPublicBundleTransport(
            clock=self.clock, opener=opener
        ).fetch_once(instrument_id="BTC-USDT-SWAP")
        document = loads_json_strict(raw)
        oi = document["components"][8]
        self.assertEqual("UNKNOWN", oi["status"])
        self.assertEqual("PUBLIC_OPEN_INTEREST_UNAVAILABLE", oi["error_code"])
        self.assertEqual(12, len(opener.urls))

    def test_required_failure_aborts_and_is_not_retried(self) -> None:
        opener = Opener([urllib.error.URLError("down")])
        transport = V32OkxPublicBundleTransport(
            clock=self.clock, opener=opener
        )
        with self.assertRaises(V32OkxPublicBundleTransportError):
            transport.fetch_once(instrument_id="BTC-USDT-SWAP")
        with self.assertRaisesRegex(
            V32OkxPublicBundleTransportError,
            "ATTEMPT_ALREADY_CONSUMED",
        ):
            transport.fetch_once(instrument_id="BTC-USDT-SWAP")
        self.assertEqual(1, len(opener.urls))

    def test_required_redirect_is_rejected_without_follow_or_retry(self) -> None:
        opener = Opener(
            [
                Response(
                    body([{"ts": "1786147200000"}]),
                    final_url="https://www.okx.com/api/v5/public/time?redirected=1",
                )
            ]
        )
        with self.assertRaisesRegex(
            V32OkxPublicBundleTransportError,
            "SERVER_TIME_REDIRECT_FORBIDDEN",
        ):
            V32OkxPublicBundleTransport(
                clock=self.clock, opener=opener
            ).fetch_once(instrument_id="BTC-USDT-SWAP")
        self.assertEqual(1, len(opener.urls))

    def test_optional_redirect_becomes_unknown_and_other_requests_continue(self) -> None:
        outcomes = [Response(body([{"ts": "1786147200000"}]))]
        outcomes.extend(Response(body([{"ok": "1"}])) for _ in range(7))
        outcomes.append(
            Response(
                body([{"ok": "1"}]),
                final_url=(
                    "https://www.okx.com/api/v5/public/open-interest?redirected=1"
                ),
            )
        )
        outcomes.extend(Response(body([{"ok": "1"}])) for _ in range(3))
        opener = Opener(outcomes)
        document = loads_json_strict(
            V32OkxPublicBundleTransport(
                clock=self.clock, opener=opener
            ).fetch_once(instrument_id="BTC-USDT-SWAP")
        )
        self.assertEqual("UNKNOWN", document["components"][8]["status"])
        self.assertEqual(
            "PUBLIC_OPEN_INTEREST_UNAVAILABLE",
            document["components"][8]["error_code"],
        )
        self.assertEqual(12, len(opener.urls))

    def test_wrong_instrument_never_opens_a_request(self) -> None:
        transport = V32OkxPublicBundleTransport(
            clock=self.clock, opener=self.opener
        )
        with self.assertRaisesRegex(
            V32OkxPublicBundleTransportError,
            "INSTRUMENT_INVALID",
        ):
            transport.fetch_once(instrument_id="ETH-USDT-SWAP")
        self.assertEqual([], self.opener.urls)


if __name__ == "__main__":
    unittest.main()
