from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from trade_system.theory_paper_v2.application.prospective_single_agent import (
    SYMBOLS,
    _aggregate_candle_rows,
    _capture_request,
    _prospective_source_config,
    _request_routes,
    _request_specs,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    load_json_strict,
    verify_self_digest,
)
from trade_system.theory_paper_v2.application.single_agent_research import (
    _symbol_context,
)


class ProspectiveSingleAgentTests(unittest.TestCase):
    def template(self) -> dict:
        return {
            "initial_equity_usdt": "10000",
            "initial_market_notional_usdt": {
                "SNDKUSDT": "500",
                "ETHUSDT": "1000",
                "SOLUSDT": "800",
                "BTCUSDT": "1000",
                "HYPEUSDT": "800",
            },
            "source_config": {"risk_policy": {"minimum_reward_risk": "1.5"}},
        }

    def context(self) -> dict:
        return {
            "symbols": {
                symbol: {"mark": str(100 + index * 10)}
                for index, symbol in enumerate(SYMBOLS)
            }
        }

    def test_initial_cost_is_102_percent_but_quantity_preserves_market_notional(self) -> None:
        config = _prospective_source_config(self.template(), self.context())
        positions = {
            row["symbol"]: row for row in config["initial_portfolio"]["positions"]
        }
        row = positions["SNDKUSDT"]
        self.assertEqual("102", row["entry_price"])
        self.assertEqual(Decimal("5"), Decimal(row["quantity"]))
        self.assertEqual("500", row["market_notional_at_genesis_usdt"])
        self.assertNotIn("MUUSDT", positions)
        self.assertEqual([], config["initial_portfolio"]["orders"])

    def test_slow_sentiment_routes_are_four_hour_and_terminal_only(self) -> None:
        hourly = {spec.name for spec in _request_specs(2)}
        review = {spec.name for spec in _request_specs(4)}
        terminal = {spec.name for spec in _request_specs(25)}
        for name in {"long_short", "taker_volume", "liquidations"}:
            self.assertNotIn(name, hourly)
            self.assertIn(name, review)
            self.assertIn(name, terminal)
        for name in {"mark", "funding_history", "oi_history", "book", "trades"}:
            self.assertIn(name, hourly)

    def test_candles_use_300_rows_and_official_current_route_fallback(self) -> None:
        spec = next(
            value
            for value in _request_specs(1)
            if value.symbol == "SNDKUSDT" and value.name == "candles_1h"
        )
        self.assertEqual("300", dict(spec.query)["limit"])
        self.assertEqual(
            ["/api/v5/market/history-candles", "/api/v5/market/candles"],
            [value.path for value in _request_routes(spec)],
        )

    def test_complete_lower_bars_aggregate_into_fixed_utc_bucket(self) -> None:
        hour_ms = 60 * 60 * 1000
        quarter_ms = 15 * 60 * 1000
        rows = [
            [
                index * quarter_ms,
                str(100 + index),
                str(102 + index),
                str(99 + index),
                str(101 + index),
                "10",
                (index + 1) * quarter_ms - 1,
                "1000",
            ]
            for index in range(8)
        ]
        aggregated = _aggregate_candle_rows(
            rows,
            source_duration_ms=quarter_ms,
            target_duration_ms=hour_ms,
            source_timeframe="15m",
        )
        self.assertEqual(2, len(aggregated))
        self.assertEqual("100", aggregated[0][1])
        self.assertEqual("105", aggregated[0][2])
        self.assertEqual("99", aggregated[0][3])
        self.assertEqual("104", aggregated[0][4])
        self.assertEqual("40", aggregated[0][5])
        self.assertEqual("4000", aggregated[0][7])
        self.assertIn("DERIVED_15M", aggregated[0][11])
        self.assertEqual(
            1,
            len(
                _aggregate_candle_rows(
                    rows[:-1],
                    source_duration_ms=quarter_ms,
                    target_duration_ms=hour_ms,
                    source_timeframe="15m",
                )
            ),
        )

    def test_failed_primary_route_and_successful_fallback_are_receipted(self) -> None:
        spec = next(
            value
            for value in _request_specs(1)
            if value.symbol == "SNDKUSDT" and value.name == "candles_1h"
        )
        now = datetime(2026, 8, 3, 7, tzinfo=UTC)
        raw = json.dumps(
            {
                "code": "0",
                "msg": "",
                "data": [["1", "1", "2", "0.5", "1.5", "10", "10", "15", "1"]],
            },
            separators=(",", ":"),
        ).encode()

        class FlakyCollector:
            def __init__(self) -> None:
                self.calls: list[str] = []

            def _get(self, *, request_id: str, path: str, query_items: dict):
                self.calls.append(path)
                if len(self.calls) == 1:
                    raise ValueError("synthetic TLS failure")
                capture = SimpleNamespace(
                    request_started_at=now,
                    response_received_at=now + timedelta(seconds=1),
                    http_status=200,
                    raw_body_sha256=hashlib.sha256(raw).hexdigest(),
                    raw_body_byte_length=len(raw),
                    request_identity_digest="a" * 64,
                )
                return capture, raw

        collector = FlakyCollector()
        with tempfile.TemporaryDirectory() as directory:
            result = _capture_request(
                collector,
                spec,
                receipt_root=Path(directory),
            )
            self.assertEqual("SUCCESS", result["status"])
            self.assertEqual("/api/v5/market/candles", result["used_spec"].path)
            receipt = load_json_strict(
                Path(directory) / "SNDKUSDT" / "candles_1h.json"
            )
            verify_self_digest(receipt, "receipt_digest")
            self.assertEqual(2, len(receipt["attempts"]))
            self.assertEqual("FAILED_UNKNOWN", receipt["attempts"][0]["status"])
            self.assertEqual("SUCCESS", receipt["attempts"][1]["status"])

    def test_missing_higher_timeframes_remain_explicit_unknown(self) -> None:
        observed = datetime(2026, 8, 3, 7, tzinfo=UTC)
        observed_ms = int(observed.timestamp() * 1000)

        def rows(duration_ms: int) -> list[list[str | int]]:
            return [
                [
                    observed_ms - (30 - index) * duration_ms,
                    "100",
                    "102",
                    "99",
                    str(100 + index / 10),
                    "10",
                    observed_ms - (29 - index) * duration_ms,
                ]
                for index in range(30)
            ]

        source = {
            "symbol": "MUUSDT",
            "observed_at": observed.isoformat().replace("+00:00", "Z"),
            "raw": {
                "klines": {
                    "15m": rows(15 * 60 * 1000),
                    "1h": [],
                    "4h": [],
                    "1d": [],
                    "1w": [],
                }
            },
            "measures": {"price": "100"},
        }
        context = _symbol_context(
            source,
            market_observed_at=source["observed_at"],
            decision_at=source["observed_at"],
            news={"queries": {}},
        )
        for timeframe in ("1h", "4h", "1d", "1w"):
            self.assertEqual("UNKNOWN", context["technical"][timeframe]["status"])
            self.assertEqual(0, context["technical"][timeframe]["bar_count"])
            self.assertEqual([], context["recent_closed_bars"][timeframe])


if __name__ == "__main__":
    unittest.main()
