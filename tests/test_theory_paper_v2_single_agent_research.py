from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trade_system.theory_paper_v2.application.single_agent_research import (
    COMPARISON_CLASSES,
    REQUIRED_PATH_CLASSES,
    SYMBOLS,
    SingleAgentResearchError,
    _agent_decision_contract,
    _maximum_drawdown,
    _news_rows,
    _ordered_selected_actions,
    _entry_geometry,
    _lot_document,
    _portfolio_document,
    _pnl_reconciles,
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

    def test_multi_symbol_decision_applies_all_protection_before_new_risk(self) -> None:
        decision = {
            "symbol_decisions": {
                symbol: {"selected_actions": []}
                for symbol in SYMBOLS
            }
        }
        decision["symbol_decisions"]["SNDKUSDT"]["selected_actions"] = [
            {"action_id": "sndk-protect", "action_type": "SET_PROTECTION"},
            {"action_id": "sndk-hold", "action_type": "HOLD"},
        ]
        decision["symbol_decisions"]["MUUSDT"]["selected_actions"] = [
            {"action_id": "mu-open", "action_type": "OPEN_TACTICAL"}
        ]
        decision["symbol_decisions"]["BTCUSDT"]["selected_actions"] = [
            {"action_id": "btc-protect", "action_type": "MOVE_STOP"}
        ]
        ordered = _ordered_selected_actions(decision)
        self.assertEqual(
            [action["action_id"] for _, action in ordered],
            ["sndk-protect", "btc-protect", "sndk-hold", "mu-open"],
        )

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
        state["episodes"]["SNDKUSDT"] = {
            "episode_id": "episode-1",
            "revision": 1,
            "strategic_status": "ACTIVE",
            "exposure_status": "EXPOSED_TACTICAL_ONLY",
            "reentry_contract": None,
            "episode_digest": "pre-bar",
        }
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("0", updated["portfolio"]["lots"][0]["remaining_quantity"])
        self.assertEqual("110", updated["portfolio"]["fills"][0]["fill_price"])
        self.assertEqual("TACTICAL_TARGET_FILLED", events[0]["event_type"])
        self.assertEqual("FLAT_WATCH", updated["episodes"]["SNDKUSDT"]["exposure_status"])

        state, context = self.state_and_context((tactical,), low="89", high="112")
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("PROTECTIVE_STOP_FILLED", events[0]["event_type"])
        self.assertEqual("89.973", updated["portfolio"]["fills"][0]["fill_price"])

    def test_observed_funding_is_applied_once_at_settlement(self) -> None:
        state, context = self.state_and_context((self.lot(LotRole.CORE),), low="99", high="101")
        state["funding_status"] = "OBSERVED_OKX_REALIZED_FUNDING_APPLIED"
        state["funding_usdt"] = "0"
        state["processed_funding_event_ids"] = []
        context["symbols"]["SNDKUSDT"]["funding_events"] = [
            {
                "event_id": "SNDKUSDT:funding:1",
                "funding_time_ms": int(self.now.timestamp() * 1000),
                "funding_time": self.iso(self.now),
                "available_at": self.iso(self.now + timedelta(minutes=1)),
                "funding_rate": "0.001",
                "settlement_mark_proxy": "100",
                "settlement_mark_basis": "TEST_PROXY",
                "source": "OKX_PUBLIC_REALIZED_FUNDING_HISTORY",
            }
        ]
        updated, events = _process_bars(state, context, policy=self.policy)
        self.assertEqual("-0.1", updated["funding_usdt"])
        self.assertEqual(["SNDKUSDT:funding:1"], updated["processed_funding_event_ids"])
        self.assertEqual(
            1,
            len([event for event in events if event["event_type"] == "FUNDING_SETTLEMENT_APPLIED"]),
        )
        updated_again, events_again = _process_bars(updated, context, policy=self.policy)
        self.assertEqual("-0.1", updated_again["funding_usdt"])
        self.assertFalse(
            [event for event in events_again if event["event_type"] == "FUNDING_SETTLEMENT_APPLIED"]
        )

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

    def test_pnl_reconciliation_allows_only_decimal_rounding_dust(self) -> None:
        candidate = Decimal("28.15827679609942350234527755")
        attribution = Decimal("28.15827679609942350234527754")
        self.assertTrue(_pnl_reconciles(candidate, attribution))
        self.assertFalse(_pnl_reconciles(candidate, candidate - Decimal("0.000000001")))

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
                ],
                "theory_source_catalog": [
                    {
                        "source_ref": "CORE_V2_1:16_DYNAMIC_COMPETING_PATHS",
                        "document": "CORE_TRADING_THEORY_v2_1.md",
                    }
                ],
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
                "mechanism_ids": (
                    ["RANGE"]
                    if path_class == "RANGE_REFORMATION"
                    else ["ABSORPTION_REVERSAL"]
                    if path_class in {"NORMAL_PULLBACK", "EXHAUSTION_OR_FAILURE"}
                    else ["CONTINUATION"]
                ),
                "support_level": "PLAUSIBLE",
                "probability_pct": "25",
                "confidence": "LOW",
                "theory_source_refs": ["CORE_V2_1:16_DYNAMIC_COMPETING_PATHS"],
                "thesis": f"Assess {path_class}.",
                "horizon": "1H_TO_1D",
                "observed_prefix": "Current mark and closed-bar state are observed.",
                "evidence_for_refs": [evidence_ref],
                "evidence_against_refs": [],
                "next_support_observations": ["Next closed-bar confirmation."],
                "soft_contradictions": ["A mixed response would weaken this path."],
                "hard_falsifiers": ["Closed-bar structural invalidation."],
                "expiry_at": self.iso(self.now + timedelta(hours=4)),
                "favorable_path": "Price follows the stated thesis with controlled variance.",
                "adverse_path": "Price violates the structural premise.",
                "normal_path_variation": "A one-bar counter move remains normal noise.",
                "data_gaps": ["liquidations"],
                "what_changed": "Genesis path set created from current evidence.",
                "limitations": ["short window"],
            }
            for path_class in sorted(REQUIRED_PATH_CLASSES)
        ]
        row = {
            "market_conclusion": "The market remains mixed and requires conditional path management.",
            "dynamic_update_summary": "Genesis creates the first falsifiable path set.",
            "analysis_trace": [
                {
                    "trace_id": "trace-observation",
                    "epistemic_type": "OBSERVATION",
                    "statement": "The current mark is visible at the decision boundary.",
                    "evidence_refs": [evidence_ref],
                    "theory_source_refs": ["CORE_V2_1:16_DYNAMIC_COMPETING_PATHS"],
                    "limitation": "One mark is a point snapshot.",
                },
                {
                    "trace_id": "trace-inference",
                    "epistemic_type": "INFERENCE",
                    "statement": "The evidence balance is mixed.",
                    "evidence_refs": [evidence_ref],
                    "theory_source_refs": ["CORE_V2_1:16_DYNAMIC_COMPETING_PATHS"],
                    "limitation": "The inference is not participant identity.",
                },
                {
                    "trace_id": "trace-hypothesis",
                    "epistemic_type": "HYPOTHESIS",
                    "statement": "Four competing paths remain falsifiable.",
                    "evidence_refs": [],
                    "theory_source_refs": ["CORE_V2_1:16_DYNAMIC_COMPETING_PATHS"],
                    "limitation": "Probabilities are not calibrated frequencies.",
                },
                {
                    "trace_id": "trace-policy",
                    "epistemic_type": "POLICY",
                    "statement": "Wait with an explicit review obligation.",
                    "evidence_refs": [],
                    "theory_source_refs": ["CORE_V2_1:16_DYNAMIC_COMPETING_PATHS"],
                    "limitation": "Waiting has opportunity cost.",
                },
            ],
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
                "observation_requests": [],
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
                "runner_up_path_id": paths[1]["path_id"],
                "path_selection_rationale": "The primary path has the best current evidence balance.",
                "ranking_uncertainty": "Evidence remains ordinal and uncalibrated.",
                "probability_boundary": "Subjective evidence-constrained probabilities, not calibrated frequencies.",
                "switch_conditions": ["Independent closed-bar evidence favors the runner-up."],
                "hard_invalidators": [],
                "soft_challenges": ["mixed evidence"],
                "pending_observations": ["next closed bar"],
                "review_by": self.iso(self.now + timedelta(hours=1)),
                "invalidation_basis": None,
            },
            "action_comparison": [
                {
                    "action_class": action_class,
                    "feasible": action_class in {"HOLD", "WAIT"},
                    "relative_utility": "LOW" if action_class != "WAIT" else "HIGHEST",
                    "reason": "Compared under current evidence.",
                    "applicable_path_ids": [paths[0]["path_id"]],
                    "best_case": "The action captures its supporting path.",
                    "failure_case": "The competing path dominates.",
                    "opportunity_cost": "Foregone exposure or avoided loss is explicit.",
                    "risk_and_cost": "Fees, slippage, and stop loss are considered.",
                    "hard_vetoes": [],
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

    def test_cross_market_observation_has_a_citable_evidence_ref(self) -> None:
        context, row = self.valid_symbol_decision()
        cross_ref = "cross_market:six-symbol:relative-strength"
        context["market"]["cross_market"] = {"evidence_ref": cross_ref, "rows": []}
        row["sentiment_assessment"]["dimensions"]["cross_market_risk_appetite"][
            "evidence_refs"
        ] = [cross_ref]
        result = _validate_symbol_decision(
            row,
            symbol="SNDKUSDT",
            agent_context=context,
            previous_episode=None,
        )
        self.assertEqual(
            [cross_ref],
            result["sentiment_assessment"]["dimensions"][
                "cross_market_risk_appetite"
            ]["evidence_refs"],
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
        self.assertEqual(
            sorted(COMPARISON_CLASSES),
            contract["action_comparison"]["required_classes"],
        )

    def test_required_paths_cannot_be_replaced_by_optional_story(self) -> None:
        context, row = self.valid_symbol_decision()
        row["strategic_assessment"]["paths"] = row["strategic_assessment"]["paths"][1:]
        with self.assertRaisesRegex(SingleAgentResearchError, "COMPETING_PATH_SET_INCOMPLETE"):
            _validate_symbol_decision(
                row,
                symbol="SNDKUSDT",
                agent_context=context,
                previous_episode=None,
            )

    def test_undeclared_genesis_thesis_cannot_self_prove_invalidation(self) -> None:
        context, row = self.valid_symbol_decision()
        row["strategic_assessment"]["episode_operation"] = "INVALIDATE"
        row["strategic_assessment"]["strategic_status"] = "INVALIDATED"
        previous = {
            "episode_id": "episode-1",
            "strategic_status": "CHALLENGED",
            "origin_hypothesis": "EXOGENOUS_INITIAL_POSITION_THESIS_UNDECLARED",
            "hard_invalidators": ["GENESIS_THESIS_UNDECLARED"],
            "paths": [],
        }
        with self.assertRaisesRegex(
            SingleAgentResearchError,
            "GENESIS_UNDECLARED_THESIS_NOT_HARD_FALSIFIER",
        ):
            _validate_symbol_decision(
                row,
                symbol="SNDKUSDT",
                agent_context=context,
                previous_episode=previous,
            )

    def test_optional_liquidity_path_is_allowed_without_replacing_core_paths(self) -> None:
        context, row = self.valid_symbol_decision()
        for path in row["strategic_assessment"]["paths"]:
            path["probability_pct"] = "20"
        extra = dict(row["strategic_assessment"]["paths"][0])
        extra.update(
            {
                "path_id": "episode-1:liquidity_stress",
                "path_class": "LIQUIDITY_STRESS",
                "mechanism_ids": ["LIQUIDATION_CASCADE_OR_LIQUIDITY_VACUUM"],
                "thesis": "A liquidity stress path remains separately testable.",
                "probability_pct": "20",
            }
        )
        row["strategic_assessment"]["paths"].append(extra)
        result = _validate_symbol_decision(
            row,
            symbol="SNDKUSDT",
            agent_context=context,
            previous_episode=None,
        )
        self.assertIn(
            "LIQUIDITY_STRESS",
            {item["path_class"] for item in result["strategic_assessment"]["paths"]},
        )

    def test_pending_observation_request_must_be_resolved_or_carried(self) -> None:
        context, row = self.valid_symbol_decision()
        primary = row["strategic_assessment"]["primary_path_id"]
        row["evidence_update"]["observation_requests"] = [
            {
                "request_id": "request-1",
                "observation": "Independent liquidation proxy",
                "purpose_path_ids": [primary],
                "timeframe": "1h",
                "premise": "Distinguish continuation from forced deleveraging.",
                "source_preference": "PUBLIC_PRIMARY_SOURCE",
                "cost_tier": "LOW",
                "status": "PENDING",
                "evidence_refs": [],
                "resolution_note": "Not present in the current frozen context.",
                "limitation": "Public coverage may remain incomplete.",
            }
        ]
        first = _validate_symbol_decision(
            row,
            symbol="SNDKUSDT",
            agent_context=context,
            previous_episode=None,
        )
        previous = {
            "episode_id": "episode-1",
            "strategic_status": "CHALLENGED",
            "origin_hypothesis": "Genesis watch",
            "hard_invalidators": [],
            "paths": first["strategic_assessment"]["paths"],
            "observation_requests": first["evidence_update"]["observation_requests"],
        }
        row["strategic_assessment"]["episode_operation"] = "UPDATE"
        row["evidence_update"]["observation_requests"] = []
        with self.assertRaisesRegex(
            SingleAgentResearchError,
            "PENDING_OBSERVATION_REQUEST_DROPPED",
        ):
            _validate_symbol_decision(
                row,
                symbol="SNDKUSDT",
                agent_context=context,
                previous_episode=previous,
            )


if __name__ == "__main__":
    unittest.main()
