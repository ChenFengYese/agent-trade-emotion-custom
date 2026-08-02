from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trade_system.theory_paper_v2.application.generative_topology_run import (
    ModelAttemptResult,
    ModelAttemptStatus,
)
from trade_system.theory_paper_v2.application.seen_v1_diagnostic import (
    SYMBOLS,
    SeenV1DiagnosticError,
    _action_horizon_summary,
    _agent_schema,
    _baseline_maximum_drawdown,
    _maximum_drawdown,
    _provider_agent_schema,
    initial_candidate_state,
    normalize_source_cycle,
    process_new_closed_bars,
    protect_genesis_lots,
    run_candidate_cycle,
    run_seen_v1_candidates,
    verify_closed_bar_immutability,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    canonical_digest,
    load_json_strict,
    self_digest,
    verify_self_digest,
    write_once_json,
)
from trade_system.theory_paper_v2.presentation.seen_v1_diagnostic_cli import (
    DEFAULT_BINDING,
    DEFAULT_SOURCE,
    PROJECT_ROOT as CLI_PROJECT_ROOT,
)


ROOT = Path(__file__).resolve().parents[1]
CONTINUOUS_CONFIG = load_json_strict(
    ROOT / "config" / "theory_paper_v2.continuous_p0.v1.json"
)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _kline(
    open_time: datetime,
    *,
    close: Decimal,
    timeframe_hours: int = 1,
    low: Decimal | None = None,
) -> list[object]:
    open_ms = int(open_time.timestamp() * 1000)
    close_ms = open_ms + timeframe_hours * 3_600_000 - 1
    volume = Decimal("100")
    opening = close - Decimal("0.2")
    high = close + Decimal("1")
    low_value = close - Decimal("1") if low is None else low
    return [
        open_ms,
        str(opening),
        str(high),
        str(low_value),
        str(close),
        str(volume),
        close_ms,
        str(close * volume),
        100,
        "50",
        str(close * Decimal("50")),
        "0",
    ]


def _raw_bars(
    *,
    count: int,
    start: datetime,
    base: Decimal,
    timeframe_hours: int,
) -> list[list[object]]:
    return [
        _kline(
            start + timedelta(hours=index * timeframe_hours),
            close=base + Decimal(index) / Decimal("10"),
            timeframe_hours=timeframe_hours,
        )
        for index in range(count)
    ]


def _source_cycle(cycle_index: int, *, extra_hours: int = 0) -> tuple[dict, dict, str]:
    start = datetime(2026, 7, 1, tzinfo=UTC)
    one_hour_count = 120 + extra_hours
    last_closed = start + timedelta(hours=one_hour_count)
    observed = last_closed + timedelta(seconds=1)
    decision = observed + timedelta(seconds=1)
    symbols = []
    for symbol_index, symbol in enumerate(SYMBOLS):
        base = Decimal("100") + Decimal(symbol_index * 10)
        one_hour = _raw_bars(
            count=one_hour_count,
            start=start,
            base=base,
            timeframe_hours=1,
        )
        active = _kline(
            start + timedelta(hours=one_hour_count),
            close=base + Decimal(one_hour_count) / Decimal("10"),
        )
        four_hour = _raw_bars(
            count=30 + extra_hours // 4,
            start=start,
            base=base,
            timeframe_hours=4,
        )
        one_day = _raw_bars(
            count=5,
            start=start,
            base=base,
            timeframe_hours=24,
        )
        last = one_hour[-1]
        symbols.append(
            {
                "symbol": symbol,
                "observed_at": _iso(observed),
                "measures": {
                    "price": str(last[4]),
                    "timeframes": {
                        "1h": {
                            "last_closed_bar": {
                                "open": str(last[1]),
                                "high": str(last[2]),
                                "low": str(last[3]),
                                "close": str(last[4]),
                                "volume": str(last[5]),
                                "open_time": last[0],
                                "close_time": last[6],
                            }
                        }
                    },
                },
                "raw": {
                    "klines": {
                        "15m": _raw_bars(
                            count=16,
                            start=observed - timedelta(hours=4),
                            base=base,
                            timeframe_hours=1,
                        ),
                        "1h": [*one_hour, active],
                        "4h": four_hour,
                        "1d": one_day,
                        "1w": _raw_bars(
                            count=2,
                            start=start - timedelta(days=14),
                            base=base,
                            timeframe_hours=168,
                        ),
                    },
                    "liquidations": None,
                },
                "data_quality": {"status": "TEST_FIXTURE"},
            }
        )
    market = {
        "observed_at": _iso(observed),
        "symbols": symbols,
    }
    news = {
        "observed_at": _iso(observed),
        "queries": {
            symbol: {
                "items": [
                    {
                        "published_at": _iso(observed - timedelta(hours=2)),
                        "source": "fixture",
                        "title": f"{symbol} fixture headline",
                    }
                ]
            }
            for symbol in SYMBOLS
        },
    }
    return market, news, _iso(decision)


def _source_config(*, activated_at: str) -> dict:
    positions = [
        {
            "symbol": symbol,
            "side": "LONG",
            "entry_price": 100 + index * 10,
            "notional_usdt": 500,
        }
        for index, symbol in enumerate(SYMBOLS)
        if symbol != "MUUSDT"
    ]
    return {
        "activated_at": activated_at,
        "initial_portfolio": {
            "initial_cash_usdt": 10000,
            "positions": positions,
            "orders": [
                {
                    "symbol": "SNDKUSDT",
                    "side": "BUY",
                    "limit_price": 90,
                    "notional_usdt": 100,
                }
            ],
        },
        "risk_policy": {
            "standard_thesis_risk_fraction": "0.005",
            "per_instrument_open_pending_risk_fraction": "0.01",
            "portfolio_open_pending_risk_fraction": "0.03",
            "gross_notional_equity_multiple": "1.5",
            "daily_realized_loss_fraction": "0.02",
            "drawdown_no_new_risk_fraction": "0.05",
            "default_taker_fee_rate": "0.0005",
            "default_market_slippage_bps": "2",
            "default_stop_slippage_bps": "3",
        },
    }


class _HoldStrategyTransport:
    def __init__(self) -> None:
        self.call_count = 0
        self.requests = []

    @staticmethod
    def _bytes(value: object) -> bytes:
        return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()

    def invoke(self, request):
        self.call_count += 1
        self.requests.append(request)
        packet = json.loads(request.provider_input_bytes)
        decisions = []
        for symbol_row in packet["symbols"]:
            feasible = [
                row["action_id"]
                for row in symbol_row["candidate_rows"]
                if row["hard_feasible"]
            ]
            preferred = "HOLD_CORE" if "HOLD_CORE" in feasible else "WAIT_WITH_REVIEW"
            ranked = [preferred, *[value for value in feasible if value != preferred]]
            evidence = symbol_row["allowed_evidence_refs"][0]
            decisions.append(
                {
                    "symbol": symbol_row["symbol"],
                    "selected_action": preferred,
                    "ranked_actions": ranked,
                    "path_updates": [
                        {
                            "path_id": path_id,
                            "thesis": f"fixture {path_id} path",
                            "horizon_hours": 24,
                            "status": "UNKNOWN",
                            "evidence_refs": [evidence],
                            "falsifier": "next closed bar contradicts the fixture path",
                        }
                        for path_id in ("PRIMARY", "ALTERNATIVE", "NULL")
                    ],
                    "decision_reason": "fixture ranks the disclosed feasible set",
                    "risk_cost_reason": "fixture preserves frozen risk and cost limits",
                    "wait_reason": (
                        "relative utility favors waiting for the next closed bar"
                        if preferred == "WAIT_WITH_REVIEW"
                        else None
                    ),
                    "exit_reason": None,
                }
            )
        output = {
            "prior_state_digest": packet["prior_state_digest"],
            "execution_order": list(SYMBOLS),
            "symbol_decisions": decisions,
            "portfolio_reason": "fixture compares all six symbols under one risk budget",
            "requested_features": [],
        }
        return ModelAttemptResult(
            status=ModelAttemptStatus.COMPLETE,
            raw_event_bytes=b'{"type":"turn.completed"}\n',
            raw_stderr_bytes=b"",
            raw_output_bytes=self._bytes(output),
            requested_model=request.model,
            served_model_attestation=None,
            usage=None,
            tool_call_names=(),
            retry_count=0,
            latency_ms=1,
        )


class SeenV1DiagnosticTests(unittest.TestCase):
    def setUp(self) -> None:
        market, news, decision_at = _source_cycle(1)
        self.context = normalize_source_cycle(
            market,
            cycle_index=1,
            decision_at=decision_at,
            news=news,
        )
        activated_at = _iso(datetime(2026, 7, 5, 22, 30, tzinfo=UTC))
        self.source_config = _source_config(activated_at=activated_at)

    def test_cli_defaults_resolve_inside_repository(self) -> None:
        self.assertEqual(CLI_PROJECT_ROOT, ROOT)
        self.assertEqual(
            DEFAULT_SOURCE, ROOT / ".runtime" / "theory-paper-v1" / "current"
        )
        self.assertEqual(
            DEFAULT_BINDING,
            ROOT / "config" / "theory_paper_v2.seen_v1_diagnostic.v1_4.json",
        )

    def test_active_bar_is_excluded_and_closed_revision_fails(self) -> None:
        for symbol in SYMBOLS:
            self.assertEqual(
                len(self.context["symbols"][symbol]["timeframes"]["1h"]), 120
            )
        duplicate = json.loads(canonical_bytes(self.context))
        duplicate["symbols"]["BTCUSDT"]["timeframes"]["1h"][-1]["close"] = "999"
        duplicate = self_digest(duplicate, "context_digest")
        with self.assertRaisesRegex(
            SeenV1DiagnosticError, "SHARED_CLOSED_MARKET_BAR_REVISION"
        ):
            verify_closed_bar_immutability((self.context, duplicate))

    def test_provider_schema_removes_only_unsupported_uniqueness_keyword(self) -> None:
        local = _agent_schema()
        provider = _provider_agent_schema()

        def keys(value):
            if isinstance(value, dict):
                return set(value) | set().union(*(keys(item) for item in value.values()))
            if isinstance(value, list):
                return set().union(*(keys(item) for item in value))
            return set()

        self.assertIn("uniqueItems", keys(local))
        self.assertNotIn("uniqueItems", keys(provider))
        self.assertEqual(provider["properties"]["execution_order"]["minItems"], 6)
        self.assertEqual(provider["properties"]["symbol_decisions"]["maxItems"], 6)
        self.assertTrue(local["properties"]["execution_order"]["uniqueItems"])

    def test_drawdown_includes_genesis_and_action_proxy_is_explicit(self) -> None:
        self.assertEqual(
            _maximum_drawdown(
                [Decimal("9860"), Decimal("9900")],
                initial_equity=Decimal("10000"),
            ),
            Decimal("0.014"),
        )
        self.assertEqual(
            _baseline_maximum_drawdown(
                [
                    {"portfolio_metrics": {"drawdown_fraction": "0.014"}},
                    {"portfolio_metrics": {"drawdown_fraction": "0.009"}},
                ]
            ),
            Decimal("0.014"),
        )
        summary = _action_horizon_summary(
            {
                "ARM": [
                    {
                        "selected_action": "WAIT_WITH_REVIEW",
                        "forward_returns": {
                            "step_1": "0.01",
                            "step_4": "0.02",
                            "step_8": "0.03",
                            "step_24": "0.10",
                        },
                    }
                ]
            }
        )["ARM"]
        self.assertEqual(
            summary["flat_or_exit_positive_continuation_count_step_24"], 1
        )
        self.assertIn("NOT_COUNTERFACTUAL_PNL", summary["interpretation_boundary"])

    def test_processes_intermediate_bar_and_matches_stop(self) -> None:
        state = initial_candidate_state(
            arm_id="CURRENT_DETERMINISTIC_CONTINUOUS",
            source_config=self.source_config,
            activated_at=self.source_config["activated_at"],
        )
        geometry = {
            symbol: {"status": "VALID", "stop_new": "105"}
            for symbol in SYMBOLS
        }
        state, _ = protect_genesis_lots(
            state,
            geometries=geometry,
            decision_at=self.context["decision_at"],
        )
        prior_close = self.context["symbols"]["SNDKUSDT"]["timeframes"]["1h"][-1][
            "close_time_ms"
        ]
        state["processed_close_time_ms"] = {
            symbol: int(prior_close) for symbol in SYMBOLS
        }
        market, news, decision_at = _source_cycle(2, extra_hours=2)
        second = normalize_source_cycle(
            market,
            cycle_index=2,
            decision_at=decision_at,
            news=news,
        )
        first_new = second["symbols"]["SNDKUSDT"]["timeframes"]["1h"][-2]
        first_new["low"] = "90"
        second = self_digest(second, "context_digest")
        updated, transitions = process_new_closed_bars(
            state,
            context=second,
            source_config=self.source_config,
        )
        sndk = [
            lot
            for lot in updated["portfolio"]["lots"]
            if lot["instrument_id"] == "SNDKUSDT"
        ]
        self.assertEqual(sndk[0]["remaining_quantity"], "0")
        self.assertEqual(len(transitions), 1)
        self.assertEqual(transitions[0]["bar_id"], first_new["bar_id"])
        self.assertEqual(
            updated["processed_close_time_ms"]["SNDKUSDT"],
            second["symbols"]["SNDKUSDT"]["timeframes"]["1h"][-1][
                "close_time_ms"
            ],
        )

    def test_deterministic_cycle_preserves_digest_chain_and_cancels_orders(self) -> None:
        state = initial_candidate_state(
            arm_id="CURRENT_DETERMINISTIC_CONTINUOUS",
            source_config=self.source_config,
            activated_at=self.source_config["activated_at"],
        )
        final, record, raw = run_candidate_cycle(
            state,
            context=self.context,
            source_config=self.source_config,
            continuous_config=CONTINUOUS_CONFIG,
        )
        self.assertEqual(final["previous_state_digest"], state["state_digest"])
        self.assertEqual(final["revision"], 1)
        self.assertTrue(all(row["status"] == "CANCELLED" for row in final["source_orders"]))
        self.assertEqual(record["prior_state_digest"], state["state_digest"])
        self.assertEqual(record["post_state_digest"], final["state_digest"])
        self.assertEqual(raw, {})
        verify_self_digest(final, "state_digest")
        verify_self_digest(record, "record_digest")

    def test_strategy_agent_cycle_uses_one_portfolio_call(self) -> None:
        state = initial_candidate_state(
            arm_id="CURRENT_SINGLE_STRATEGY_AGENT",
            source_config=self.source_config,
            activated_at=self.source_config["activated_at"],
        )
        transport = _HoldStrategyTransport()
        final, record, raw = run_candidate_cycle(
            state,
            context=self.context,
            source_config=self.source_config,
            continuous_config=CONTINUOUS_CONFIG,
            transport=transport,
        )
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(
            json.loads(transport.requests[0].semantic_output_schema_bytes),
            _provider_agent_schema(),
        )
        packet = json.loads(transport.requests[0].provider_input_bytes)
        self.assertEqual(
            packet["output_contract"]["symbol_decisions_order"], list(SYMBOLS)
        )
        self.assertIn("no duplicates", packet["output_contract"]["array_uniqueness"])
        self.assertEqual(record["agent_receipt"]["retry_count"], 0)
        self.assertEqual(set(record["execution_order"]), set(SYMBOLS))
        self.assertEqual(len(raw), 4)
        self.assertEqual(
            [row["path_id"] for row in final["symbol_states"]["BTCUSDT"]["paths"]],
            ["PRIMARY", "ALTERNATIVE", "NULL"],
        )
        verify_self_digest(final, "state_digest")

    def test_full_candidate_sequence_reaches_terminal_with_outcomes_sealed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            run_id = "seen-v1-synthetic-sequence"
            run_root = runtime / run_id
            run_root.mkdir()
            contexts = []
            for cycle_index in range(1, 26):
                market, news, decision_at = _source_cycle(
                    cycle_index, extra_hours=cycle_index - 1
                )
                context = normalize_source_cycle(
                    market,
                    cycle_index=cycle_index,
                    decision_at=decision_at,
                    news=news,
                )
                contexts.append(context)
                write_once_json(
                    run_root / "contexts" / f"cycle-{cycle_index:04d}.json",
                    context,
                )
            source_config = _source_config(
                activated_at=_iso(datetime(2026, 7, 5, 22, 30, tzinfo=UTC))
            )
            manifest = self_digest(
                {
                    "schema_id": "seen_v1_diagnostic_manifest",
                    "schema_version": "1.0.0",
                    "run_id": run_id,
                    "source_config": source_config,
                    "contract_bindings": {
                        "continuous_config_canonical_digest": canonical_digest(
                            CONTINUOUS_CONFIG
                        )
                    },
                    "arms": [
                        "CURRENT_DETERMINISTIC_CONTINUOUS",
                        "CURRENT_SINGLE_STRATEGY_AGENT",
                    ],
                    "recorded_v1_decisions_opened": False,
                    "recorded_v1_outcomes_opened": False,
                },
                "manifest_digest",
            )
            write_once_json(run_root / "manifest.json", manifest)
            checkpoint = {
                "schema_id": "seen_v1_diagnostic_checkpoint",
                "schema_version": "1.0.0",
                "run_id": run_id,
                "manifest_digest": manifest["manifest_digest"],
                "status": "PREPARED_OUTCOMES_SEALED",
                "arm_progress": {
                    arm: {
                        "completed_decision_cycles": 0,
                        "terminal_observation_complete": False,
                        "event_chain_head_digest": None,
                    }
                    for arm in manifest["arms"]
                },
                "candidate_terminal_receipt": None,
                "recorded_v1_decisions_opened": False,
                "recorded_v1_outcomes_opened": False,
            }
            write_once_json(run_root / "checkpoint.json", checkpoint)
            transport = _HoldStrategyTransport()
            receipt = run_seen_v1_candidates(
                runtime_root=runtime,
                run_id=run_id,
                continuous_config_path=ROOT
                / "config"
                / "theory_paper_v2.continuous_p0.v1.json",
                transport=transport,
            )
            self.assertEqual(transport.call_count, 24)
            self.assertFalse(receipt["recorded_v1_outcomes_opened"])
            self.assertTrue(receipt["outcome_access_permitted_after_this_receipt"])
            for arm in manifest["arms"]:
                self.assertEqual(receipt["arms"][arm]["completed_decision_cycles"], 24)
                self.assertTrue(receipt["arms"][arm]["terminal_observation_complete"])
                state = load_json_strict(
                    run_root / "arms" / arm / "states" / "cycle-0025.json"
                )
                verify_self_digest(state, "state_digest")


if __name__ == "__main__":
    unittest.main()
