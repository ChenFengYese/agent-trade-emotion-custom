from __future__ import annotations

import unittest
from datetime import UTC, datetime
from decimal import Decimal

from trade_system.theory_paper_v2.application.prospective_single_agent import (
    SYMBOLS,
    _prospective_source_config,
    _request_specs,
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

    def test_missing_weekly_history_remains_explicit_unknown(self) -> None:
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
                    "1h": rows(60 * 60 * 1000),
                    "4h": rows(4 * 60 * 60 * 1000),
                    "1d": rows(24 * 60 * 60 * 1000),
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
        self.assertEqual("UNKNOWN", context["technical"]["1w"]["status"])
        self.assertEqual(0, context["technical"]["1w"]["bar_count"])
        self.assertEqual([], context["recent_closed_bars"]["1w"])


if __name__ == "__main__":
    unittest.main()
