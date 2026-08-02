from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trade_system.theory_paper_v2.application.single_agent_research import (
    COMPARISON_CLASSES,
    PATH_CLASSES,
    SYMBOLS,
    SingleAgentResearchError,
    _agent_decision_contract,
    _maximum_drawdown,
    _news_rows,
    _entry_geometry,
    _lot_document,
    _portfolio_document,
    _process_bars,
    _validate_symbol_decision,
)
from trade_system.theory_paper_v2.domain.position import LotRole
from trade_system.theory_paper_v2.infrastructure.offline_portfolio import (
    Attribution,
    LotSide,
    OfflineLot,
    PortfolioState,
)


class SingleAgentResearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 7, 30, 12, tzinfo=UTC)
        self.policy = {
            "standard_risk_fraction": Decimal("0.005"),
            "probe_risk_fraction": Decimal("0.0015"),
            "symbol_risk_fraction": Decimal("0.01"),
            "portfolio_risk_fraction": Decimal("0.03"),
            "gross_multiple": Decimal("1.5"),
            "drawdown_fraction": Decimal("0.05"),
            "minimum_reward_risk": Decimal("1.5"),
            "taker_fee_rate": Decimal("0.0005"),
            "maker_fee_rate": Decimal("0.0002"),
            "market_slippage_bps": Decimal("2"),
            "stop_slippage_bps": Decimal("3"),
            "symbol_notional_fraction": Decimal("0.35"),
            "minimum_notional_usdt": Decimal("50"),
            "maximum_notional_usdt": Decimal("1500"),
        }

    @staticmethod
    def iso(value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def lot(self, role: LotRole, *, target: Decimal | None = None) -> OfflineLot:
        return OfflineLot(
            lot_id=f"lot-{role.value.lower()}",
            instrument_id="SNDKUSDT",
            side=LotSide.LONG,
            role=role,
            attribution=Attribution.STRATEGY,
            quantity=Decimal("1"),
            remaining_quantity=Decimal("1"),
            entry_price=Decimal("100"),
            stop_price=Decimal("90"),
            target_price=target,
            opened_at=self.now - timedelta(hours=1),
            episode_id="episode-1",
            stage_id="stage-1",
            geometry_id="geometry-1",
        )

    def state_and_context(self, lots: tuple[OfflineLot, ...], *, low: str, high: str):
        portfolio = PortfolioState(
            portfolio_id="portfolio-1",
            revision=0,
            initial_equity=Decimal("10000"),
            realized_pnl_before_cost=Decimal("0"),
            total_fees=Decimal("0"),
            lots=lots,
            fills=(),
        )
        contracts = {}
        for lot in lots:
            contracts[lot.lot_id] = {
                "lot_id": lot.lot_id,
                "episode_id": lot.episode_id,
                "role": lot.role.value,
                "management_checkpoint": "110" if lot.role is LotRole.CORE else None,
                "management_checkpoint_id": "checkpoint-1" if lot.role is LotRole.CORE else None,
                "protection_active_from": self.iso(self.now - timedelta(hours=1)),
                "checkpoint_event_ids": [],
            }
        state = {
            "run_id": "research-run",
            "portfolio": _portfolio_document(portfolio),
            "lot_contracts": contracts,
            "episodes": {symbol: None for symbol in SYMBOLS},
            "orders": [],
            "processed_15m_close_time_ms": {symbol: 0 for symbol in SYMBOLS},
            "target_events": [],
        }
        close = self.now + timedelta(minutes=15)
        empty = {"execution_bars_15m": []}
        context = {
            "decision_at": self.iso(close),
            "symbols": {symbol: dict(empty) for symbol in SYMBOLS},
        }
        context["symbols"]["SNDKUSDT"] = {
            "execution_bars_15m": [
                {
                    "bar_id": "bar-1",
                    "open_time": self.iso(self.now),
                    "available_at": self.iso(close),
                    "close_time_ms": int(close.timestamp() * 1000),
                    "open": "100",
                    "high": high,
                    "low": low,
                    "close": "105",
                }
            ]
        }
        return state, context

    def test_core_checkpoint_is_event_not_automatic_exit(self) -> None:
        state, context = self.state_and_context((self.lot(LotRole.CORE),), low="99", high="112")
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("1", updated["portfolio"]["lots"][0]["remaining_quantity"])
        self.assertEqual("CORE_MANAGEMENT_CHECKPOINT_REACHED", events[0]["event_type"])
        self.assertFalse(events[0]["automatic_exit"])

    def test_tactical_target_fills_exactly_and_stop_wins_same_bar(self) -> None:
        tactical = self.lot(LotRole.TACTICAL, target=Decimal("110"))
        state, context = self.state_and_context((tactical,), low="99", high="112")
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("0", updated["portfolio"]["lots"][0]["remaining_quantity"])
        self.assertEqual("110", updated["portfolio"]["fills"][0]["fill_price"])
        self.assertEqual("TACTICAL_TARGET_FILLED", events[0]["event_type"])

        state, context = self.state_and_context((tactical,), low="89", high="112")
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("PROTECTIVE_STOP_FILLED", events[0]["event_type"])
        self.assertEqual("89.973", updated["portfolio"]["fills"][0]["fill_price"])

    def test_net_reward_risk_includes_costs(self) -> None:
        geometry = _entry_geometry(
            side=LotSide.LONG,
            reference=Decimal("100"),
            notional=Decimal("500"),
            stop=Decimal("95"),
            reward_checkpoint=Decimal("112"),
            policy=self.policy,
        )
        self.assertGreater(geometry["net_loss"], Decimal("25"))
        self.assertLess(geometry["net_reward"], Decimal("60"))
        self.assertGreater(geometry["net_reward_risk"], Decimal("1.5"))

    def valid_symbol_decision(self) -> tuple[dict, dict]:
        evidence_ref = "SNDKUSDT:mark"
        context = {
            "decision_at": self.iso(self.now),
            "agent_task": {
                "required_sentiment_dimensions": [
                    "price_and_flow_emotion",
                    "leverage_and_crowding",
                    "public_event_narrative",
                    "cross_market_risk_appetite",
                ]
            },
            "market": {
                "symbols": {
                    "SNDKUSDT": {"evidence_catalog": [{"evidence_ref": evidence_ref}]}
                }
            },
        }
        dimensions = {
            name: {
                "state": "MIXED",
                "interpretation": "Observed evidence is mixed.",
                "evidence_refs": [evidence_ref],
                "limitations": ["proxy"],
            }
            for name in context["agent_task"]["required_sentiment_dimensions"]
        }
        paths = [
            {
                "path_id": f"episode-1:{path_class.lower()}",
                "path_class": path_class,
                "support_level": "PLAUSIBLE",
                "thesis": f"Assess {path_class}.",
                "horizon": "1H_TO_1D",
                "evidence_for_refs": [evidence_ref],
                "evidence_against_refs": [],
                "invalidators": ["closed-bar invalidation"],
                "limitations": ["short window"],
            }
            for path_class in sorted(PATH_CLASSES)
        ]
        row = {
            "sentiment_assessment": {
                "summary": "Mixed emotion with no decisive edge.",
                "dimensions": dimensions,
                "limitations": ["proxy"],
            },
            "evidence_update": {
                "added_refs": [evidence_ref],
                "changed_premises": [],
                "removed_or_weakened_premises": [],
                "unknowns": ["liquidations"],
            },
            "strategic_assessment": {
                "episode_operation": "OPEN",
                "episode_id": "episode-1",
                "strategic_status": "CHALLENGED",
                "primary_direction": "NEUTRAL",
                "primary_horizon": "1D",
                "market_regime": "MIXED",
                "origin_hypothesis": "Genesis watch",
                "paths": paths,
                "primary_path_id": paths[0]["path_id"],
                "hard_invalidators": [],
                "soft_challenges": ["mixed evidence"],
                "pending_observations": ["next closed bar"],
                "review_by": self.iso(self.now + timedelta(hours=1)),
            },
            "action_comparison": [
                {
                    "action_class": action_class,
                    "feasible": action_class in {"HOLD", "WAIT"},
                    "relative_utility": "LOW" if action_class != "WAIT" else "HIGHEST",
                    "reason": "Compared under current evidence.",
                }
                for action_class in sorted(COMPARISON_CLASSES)
            ],
            "selected_actions": [
                {
                    "action_id": "wait-1",
                    "action_type": "WAIT",
                    "path_id": paths[0]["path_id"],
                    "reason": "The relative utility of immediate risk is lower.",
                    "evidence_refs": [evidence_ref],
                    "wait_basis": "RELATIVE_UTILITY",
                    "required_observations": ["next closed bar"],
                    "review_by": self.iso(self.now + timedelta(hours=1)),
                }
            ],
        }
        return context, row

    def test_wait_requires_real_obligation_and_sentiment_is_mandatory(self) -> None:
        context, row = self.valid_symbol_decision()
        result = _validate_symbol_decision(
            row,
            symbol="SNDKUSDT",
            agent_context=context,
            previous_episode=None,
        )
        self.assertEqual("WAIT", result["selected_actions"][0]["action_type"])
        row["selected_actions"][0]["required_observations"] = []
        with self.assertRaisesRegex(SingleAgentResearchError, "WAIT_OBLIGATION_INVALID"):
            _validate_symbol_decision(
                row,
                symbol="SNDKUSDT",
                agent_context=context,
                previous_episode=None,
            )

    def test_hold_uses_episode_review_obligation_without_fake_wait(self) -> None:
        context, row = self.valid_symbol_decision()
        row["selected_actions"] = [
            {
                "action_id": "hold-1",
                "action_type": "HOLD",
                "path_id": row["strategic_assessment"]["primary_path_id"],
                "reason": "Keep protected exposure while the episode remains active.",
                "evidence_refs": ["SNDKUSDT:mark"],
            }
        ]
        result = _validate_symbol_decision(
            row,
            symbol="SNDKUSDT",
            agent_context=context,
            previous_episode=None,
        )
        self.assertEqual("HOLD", result["selected_actions"][0]["action_type"])

    def test_rfc_news_timestamp_is_visible_only_after_publication(self) -> None:
        news = {
            "queries": {
                "SNDKUSDT": {
                    "items": [
                        {
                            "published_at": "Wed, 29 Jul 2026 15:37:26 GMT",
                            "source": "example",
                            "title": "Public headline",
                            "url": "https://example.invalid/item",
                        }
                    ]
                }
            }
        }
        before = _news_rows(news, "SNDKUSDT", "2026-07-29T15:37:25Z")
        after = _news_rows(news, "SNDKUSDT", "2026-07-29T15:37:26Z")
        self.assertEqual([], before)
        self.assertEqual(1, len(after))
        self.assertEqual("2026-07-29T15:37:26.000Z", after[0]["published_at"])

    def test_maximum_drawdown_includes_genesis_equity(self) -> None:
        curve = [
            {"equity_before_unknown_funding_usdt": "9900"},
            {"equity_before_unknown_funding_usdt": "9950"},
            {"equity_before_unknown_funding_usdt": "9925"},
        ]
        result = _maximum_drawdown(curve, initial_equity=Decimal("10000"))
        self.assertEqual(Decimal("0.01"), result)

    def test_agent_context_exposes_exact_genesis_episode_literal(self) -> None:
        contract = _agent_decision_contract()
        transition = contract["episode_transition"]
        self.assertIn("OPEN", transition["allowed_operations"])
        self.assertNotIn("CREATE", transition["allowed_operations"])
        self.assertIn("OPEN", transition["genesis_without_previous_episode"])
        self.assertEqual(
            ["ACTIVE", "CHALLENGED"],
            transition["operation_status_pairs"]["OPEN"],
        )


if __name__ == "__main__":
    unittest.main()
