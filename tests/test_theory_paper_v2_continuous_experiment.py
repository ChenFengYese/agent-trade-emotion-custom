from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from trade_system.theory_paper_v2.application.continuous_experiment import (
    ContinuousExperimentError,
    _agent_schema,
    _candidate_set,
    _descriptive_net_leadership,
    _drawdown,
    _feature_observations,
    _feature_requests_for_state,
    _feasible_ids,
    _initial_arm_state,
    _provider_agent_schema,
    _state_after_action,
    _verify_decision_terminal,
    evaluate_continuous_experiment,
    freeze_continuous_experiment,
    run_continuous_decisions,
)
from trade_system.theory_paper_v2.domain.action_discrimination.model import ActionId
from trade_system.theory_paper_v2.domain.action_discrimination.engine import (
    market_measurements,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    load_json_strict,
    self_digest,
    verify_self_digest,
)
from trade_system.theory_paper_v2.infrastructure.fresh_market.binance_usdm import (
    BinanceUsdmCollectionError,
    BinanceUsdmFreshCollector,
    HttpCapture,
)
from trade_system.theory_paper_v2.infrastructure.fresh_market.okx_public import (
    OkxPublicFreshCollector,
)
from trade_system.theory_paper_v2.application.generative_topology_run import (
    ModelAttemptResult,
    ModelAttemptStatus,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "theory_paper_v2.continuous_p0.v1.json"


def _bars(count: int = 96) -> list[dict[str, object]]:
    start = datetime(2026, 7, 1, tzinfo=UTC)
    rows: list[dict[str, object]] = []
    for index in range(count):
        close = Decimal("100") + Decimal(index) / Decimal("10")
        volume = Decimal("10") + Decimal(index % 5)
        available = start + timedelta(hours=index + 1)
        rows.append(
            {
                "bar_id": f"bar-{index}",
                "open": str(close - Decimal("0.2")),
                "high": str(close + Decimal("1")),
                "low": str(close - Decimal("1")),
                "close": str(close),
                "volume": str(volume),
                "quote_asset_volume": str(close * volume),
                "taker_buy_base_volume": str(volume / Decimal("2")),
                "available_at": available.isoformat(timespec="milliseconds").replace(
                    "+00:00", "Z"
                ),
            }
        )
    return rows


def _features() -> list[dict[str, object]]:
    return [
        {
            "observation_id": "F-BB20",
            "value": {
                "middle": "100",
                "upper": "105",
                "lower": "95",
                "bandwidth": "0.1",
                "percent_b": "0.5",
            },
        },
        {
            "observation_id": "F-VWAP24",
            "value": {"vwap": "100"},
        },
        {
            "observation_id": "F-EMA20",
            "value": {"ema20": "100"},
        },
    ]


class _OfflinePublicTransport:
    def __init__(self) -> None:
        self.server_time = datetime(2026, 8, 2, 4, 30, tzinfo=UTC)
        self.server_time_ms = int(self.server_time.timestamp() * 1000)

    @staticmethod
    def _bytes(value: object) -> bytes:
        return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()

    def get(self, url: str, timeout: float) -> HttpCapture:
        self.timeout = timeout
        parsed = urlsplit(url)
        if parsed.path == "/fapi/v1/time":
            value: object = {"serverTime": self.server_time_ms}
        elif parsed.path == "/fapi/v1/exchangeInfo":
            value = {
                "timezone": "UTC",
                "symbols": [
                    {
                        "symbol": "BTCUSDT",
                        "status": "TRADING",
                        "contractType": "PERPETUAL",
                        "baseAsset": "BTC",
                        "quoteAsset": "USDT",
                        "filters": [
                            {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                            {"filterType": "LOT_SIZE", "stepSize": "0.001"},
                        ],
                    }
                ],
            }
        elif parsed.path == "/fapi/v1/klines":
            query = parse_qs(parsed.query)
            start = int(query["startTime"][0])
            limit = int(query["limit"][0])
            rows: list[list[object]] = []
            for index in range(limit):
                open_time = start + index * 3_600_000
                opening = Decimal("100000") + Decimal(index * 10)
                close = opening + Decimal("20")
                volume = Decimal("100")
                rows.append(
                    [
                        open_time,
                        str(opening),
                        str(opening + Decimal("100")),
                        str(opening - Decimal("100")),
                        str(close),
                        str(volume),
                        open_time + 3_600_000 - 1,
                        str(close * volume),
                        100,
                        "50",
                        str(close * Decimal("50")),
                        "0",
                    ]
                )
            value = rows
        elif parsed.path == "/fapi/v1/fundingRate":
            query = parse_qs(parsed.query)
            start = int(query["startTime"][0])
            end = int(query["endTime"][0])
            first = ((start + 28_800_000 - 1) // 28_800_000) * 28_800_000
            value = [
                {
                    "symbol": "BTCUSDT",
                    "fundingTime": timestamp,
                    "fundingRate": "0.0001",
                    "markPrice": "101000",
                }
                for timestamp in range(first, end + 1, 28_800_000)
            ]
        else:  # pragma: no cover - exact allowlist fixture
            raise AssertionError(parsed.path)
        return HttpCapture(
            status=200,
            headers={"Content-Type": "application/json"},
            body=self._bytes(value),
            received_at=self.server_time + timedelta(seconds=1),
            final_url=url,
        )


class _OfflineOkxTransport:
    def __init__(self) -> None:
        self.server_time = datetime(2026, 8, 2, 4, 30, tzinfo=UTC)
        self.server_time_ms = int(self.server_time.timestamp() * 1000)
        self.requested_urls: list[str] = []

    @staticmethod
    def _bytes(value: object) -> bytes:
        return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()

    def get(self, url: str, timeout: float) -> HttpCapture:
        self.requested_urls.append(url)
        self.timeout = timeout
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        if parsed.path == "/api/v5/public/time":
            value: object = {
                "code": "0",
                "msg": "",
                "data": [{"ts": str(self.server_time_ms)}],
            }
        elif parsed.path == "/api/v5/public/instruments":
            value = {
                "code": "0",
                "msg": "",
                "data": [
                    {
                        "instType": "SWAP",
                        "instId": "BTC-USDT-SWAP",
                        "state": "live",
                        "ctType": "linear",
                        "settleCcy": "USDT",
                        "ctValCcy": "BTC",
                        "tickSz": "0.1",
                        "lotSz": "1",
                        "ctVal": "0.01",
                    }
                ],
            }
        elif parsed.path == "/api/v5/market/history-candles":
            current_hour = int(query["after"][0])
            limit = int(query["limit"][0])
            start = current_hour - limit * 3_600_000
            rows: list[list[str]] = []
            for index in range(limit):
                open_time = start + index * 3_600_000
                opening = Decimal("100000") + Decimal(index * 10)
                close = opening + Decimal("20")
                base_volume = Decimal("100")
                rows.append(
                    [
                        str(open_time),
                        str(opening),
                        str(opening + Decimal("100")),
                        str(opening - Decimal("100")),
                        str(close),
                        "10000",
                        str(base_volume),
                        str(close * base_volume),
                        "1",
                    ]
                )
            value = {"code": "0", "msg": "", "data": list(reversed(rows))}
        elif parsed.path == "/api/v5/public/funding-rate-history":
            after = int(query["after"][0])
            latest = ((after - 1) // 28_800_000) * 28_800_000
            value = {
                "code": "0",
                "msg": "",
                "data": [
                    {
                        "instType": "SWAP",
                        "instId": "BTC-USDT-SWAP",
                        "fundingTime": str(timestamp),
                        "realizedRate": "0.0001",
                    }
                    for timestamp in range(
                        latest, latest - 40 * 28_800_000, -28_800_000
                    )
                ],
            }
        else:  # pragma: no cover - exact allowlist fixture
            raise AssertionError(parsed.path)
        return HttpCapture(
            status=200,
            headers={"Content-Type": "application/json"},
            body=self._bytes(value),
            received_at=self.server_time + timedelta(seconds=1),
            final_url=url,
        )


class _WaitStrategyTransport:
    def invoke(self, request):
        packet = json.loads(request.provider_input_bytes)
        feasible = packet["feasible_action_ids"]
        evidence = packet["current_pit_context"]["market_measurements"][0][
            "evidence_id"
        ]
        output = {
            "prior_state_digest": packet["prior_accepted_state"]["state_digest"],
            "selected_action": feasible[0],
            "ranked_actions": feasible,
            "path_updates": [
                {
                    "path_id": path_id,
                    "hypothesis_id": next(
                        row["hypothesis_id"]
                        for row in packet["prior_accepted_state"]["paths"]
                        if row["path_id"] == path_id
                    ),
                    "lineage_operation": "UPDATE",
                    "replaces_hypothesis_id": None,
                    "thesis": f"fixture thesis for {path_id}",
                    "horizon_hours": 24,
                    "status": "UNKNOWN",
                    "evidence_refs": [evidence],
                    "falsifier": "next closed bar invalidates fixture path",
                }
                for path_id in ("PRIMARY", "ALTERNATIVE", "NULL")
            ],
            "decision_reason": "mechanical fixture ranks the exact feasible set",
            "risk_cost_reason": "fixture keeps the frozen risk and cost boundary",
            "wait_reason": (
                "fixture relative utility favors the next review"
                if feasible[0] == "WAIT_WITH_REVIEW"
                else None
            ),
            "exit_reason": None,
            "next_review_trigger": "review after the next closed hourly bar",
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

    @staticmethod
    def _bytes(value: object) -> bytes:
        return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


class ContinuousExperimentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_json_strict(CONFIG)
        self.rules = {
            "price_tick": "0.1",
            "quantity_step": "0.001",
            "contract_multiplier": "1",
        }
        self.now = datetime(2026, 7, 31, 10, tzinfo=UTC)
        self.geometry = {
            "status": "VALID",
            "stop_new": "95",
            "normal_target": "110",
            "trend_target": "120",
        }

    def test_generic_feature_observations_are_pit_and_recomputable(self) -> None:
        bars = _bars()
        decision_at = str(bars[-1]["available_at"])
        observations = _feature_observations(
            bars,
            decision_at=decision_at,
            requests=self.config["feature_requests"],
        )
        by_id = {row["observation_id"]: row for row in observations}
        self.assertEqual(set(by_id), {"F-BB20", "F-VWAP24", "F-EMA20"})
        self.assertEqual(by_id["F-VWAP24"]["status"], "OBSERVED")
        window = bars[-24:]
        expected_vwap = sum(
            Decimal(str(row["quote_asset_volume"])) for row in window
        ) / sum(Decimal(str(row["volume"])) for row in window)
        self.assertEqual(
            Decimal(by_id["F-VWAP24"]["value"]["vwap"]), expected_vwap
        )
        self.assertTrue(
            all(row["available_at"] <= decision_at for row in observations)
        )
        self.assertTrue(
            all(len(row["observation_digest"]) == 64 for row in observations)
        )

    def test_provider_projection_feature_fulfillment_and_genesis_drawdown(self) -> None:
        local = _agent_schema()
        provider = _provider_agent_schema()

        def keys(value):
            if isinstance(value, dict):
                return set(value) | set().union(
                    *(keys(item) for item in value.values())
                )
            if isinstance(value, list):
                return set().union(*(keys(item) for item in value))
            return set()

        self.assertIn("uniqueItems", keys(local))
        self.assertNotIn("uniqueItems", keys(provider))
        self.assertEqual(
            _drawdown(
                [Decimal("9860"), Decimal("9900")],
                initial_equity=Decimal("10000"),
            ),
            Decimal("0.014"),
        )
        state = _initial_arm_state("SINGLE_STRATEGY_AGENT", self.config)
        state["requested_features"] = [
            {
                "feature_id": "ORDER_FLOW_DELTA",
                "purpose": "distinguish absorption from continuation",
                "timeframe": "1h",
            }
        ]
        requests = _feature_requests_for_state(self.config, state)
        observations = _feature_observations(
            _bars(),
            decision_at=str(_bars()[-1]["available_at"]),
            requests=requests,
        )
        requested = next(
            row for row in observations if row["feature_id"] == "ORDER_FLOW_DELTA"
        )
        self.assertEqual(requested["status"], "UNKNOWN")
        self.assertEqual(requested["request_source"], "PRIOR_AGENT_REQUEST")

    def test_descriptive_net_leadership_preserves_ties(self) -> None:
        leader, leaders = _descriptive_net_leadership(
            [
                {"arm_id": "STATIC_V1", "net_pnl": "-5.39253428"},
                {"arm_id": "DETERMINISTIC_CONTINUOUS", "net_pnl": "0"},
                {"arm_id": "SINGLE_STRATEGY_AGENT", "net_pnl": "0"},
            ]
        )
        self.assertEqual(leader, "TIE")
        self.assertEqual(
            leaders,
            ["DETERMINISTIC_CONTINUOUS", "SINGLE_STRATEGY_AGENT"],
        )

    def test_open_core_after_invalidation_starts_new_episode(self) -> None:
        prior = _initial_arm_state("DETERMINISTIC_CONTINUOUS", self.config)
        old_episode = prior["strategic_episode"]["episode_id"]
        prior.pop("state_digest")
        prior["strategic_episode"]["strategic_status"] = "INVALIDATED"
        prior = self_digest(prior, "state_digest")
        post, transition = _state_after_action(
            prior,
            prior,
            action=ActionId.OPEN_CORE,
            action_reason="fixture starts a new strategic episode",
            agent_output=None,
            decision_at=self.now,
            mark=Decimal("100"),
            geometry=self.geometry,
            feature_rows=_features(),
            cycle_index=4,
            config=self.config,
            rules=self.rules,
        )
        new_episode = post["strategic_episode"]["episode_id"]
        self.assertNotEqual(old_episode, new_episode)
        self.assertEqual(post["strategic_episode"]["strategic_status"], "ACTIVE")
        self.assertTrue(transition["new_strategic_episode_started"])
        self.assertEqual(post["portfolio"]["lots"][0]["episode_id"], new_episode)
        self.assertTrue(
            all(path["lineage_operation"] == "REPLACE" for path in post["paths"])
        )

    def test_state_digest_lot_role_and_risk_persist_across_actions(self) -> None:
        prior = _initial_arm_state("DETERMINISTIC_CONTINUOUS", self.config)
        rows = _candidate_set(
            prior,
            decision_at=self.now,
            mark=Decimal("100"),
            geometry=self.geometry,
            feature_rows=_features(),
            cycle_index=0,
            config=self.config,
            rules=self.rules,
        )
        self.assertEqual(
            set(_feasible_ids(rows)),
            {ActionId.WAIT_WITH_REVIEW.value, ActionId.OPEN_CORE.value},
        )
        post, _ = _state_after_action(
            prior,
            prior,
            action=ActionId.OPEN_CORE,
            action_reason="fixture opens the frozen core tranche",
            agent_output=None,
            decision_at=self.now,
            mark=Decimal("100"),
            geometry=self.geometry,
            feature_rows=_features(),
            cycle_index=0,
            config=self.config,
            rules=self.rules,
        )
        verify_self_digest(post, "state_digest")
        self.assertEqual(post["previous_state_digest"], prior["state_digest"])
        self.assertEqual(post["revision"], 1)
        self.assertEqual(post["portfolio"]["lots"][0]["role"], "CORE")
        self.assertGreater(Decimal(post["risk_budget"]["open_risk"]), 0)
        self.assertGreater(Decimal(post["risk_budget"]["remaining_capacity"]), 0)
        next_rows = _candidate_set(
            post,
            decision_at=self.now + timedelta(hours=1),
            mark=Decimal("101"),
            geometry=self.geometry,
            feature_rows=_features(),
            cycle_index=1,
            config=self.config,
            rules=self.rules,
        )
        self.assertIn(ActionId.HOLD_CORE.value, _feasible_ids(next_rows))
        self.assertIn(ActionId.EXIT_WITH_REENTRY.value, _feasible_ids(next_rows))

    def test_outcome_gate_rejects_nonterminal_receipt(self) -> None:
        manifest = {
            "manifest_digest": "a" * 64,
            "decision_count": 16,
        }
        terminal = self_digest(
            {
                "run_id": "fixture-run",
                "manifest_digest": "a" * 64,
                "terminal": False,
                "completed_cycle_count": 15,
                "completed_arm_decision_count": 45,
                "strategy_agent_output_count": 15,
                "outcome_access_authorized_after_this_receipt": False,
            },
            "terminal_receipt_digest",
        )
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(
                ContinuousExperimentError,
                "OUTCOME_ACCESS_BEFORE_TERMINAL_RECEIPT",
            ):
                _verify_decision_terminal(
                    runtime_root=Path(directory),
                    run_id="fixture-run",
                    manifest=manifest,
                    terminal=terminal,
                )

    def test_public_source_failure_is_reported_as_experiment_stop(self) -> None:
        class UnavailableCollector:
            def collect(self, *, requested_closed_bar_count: int):
                self.requested_closed_bar_count = requested_closed_bar_count
                raise BinanceUsdmCollectionError("EVIDENCE_SOURCE_UNAVAILABLE")

        collector = UnavailableCollector()
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(
                ContinuousExperimentError,
                "EVIDENCE_SOURCE_UNAVAILABLE",
            ):
                freeze_continuous_experiment(
                    config_path=CONFIG,
                    runtime_root=Path(directory),
                    collector=collector,  # type: ignore[arg-type]
                )
        self.assertEqual(collector.requested_closed_bar_count, 256)

    def test_full_mechanical_path_reaches_terminal_before_evaluation(self) -> None:
        public = _OfflinePublicTransport()
        collector = BinanceUsdmFreshCollector(
            transport=public,
            clock=lambda: public.server_time,
            timeout=2,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frozen = freeze_continuous_experiment(
                config_path=CONFIG,
                runtime_root=root / "runtime",
                collector=collector,
            )
            self.assertEqual(frozen.decision_count, 16)
            terminal = run_continuous_decisions(
                runtime_root=root / "runtime",
                run_id=frozen.run_id,
                transport=_WaitStrategyTransport(),  # type: ignore[arg-type]
            )
            self.assertTrue(terminal["terminal"])
            self.assertEqual(terminal["completed_arm_decision_count"], 48)
            result = evaluate_continuous_experiment(
                runtime_root=root / "runtime",
                run_id=frozen.run_id,
                artifact_root=root / "artifacts",
            )
            self.assertEqual(
                result["terminal_verdict"], "RAW_RESULT_COMPLETE_DESCRIPTIVE_ONLY"
            )
            artifact = root / "artifacts" / frozen.run_id
            self.assertTrue((artifact / "decision_genesis.json").is_file())
            self.assertTrue((artifact / "decision_terminal_receipt.json").is_file())
            self.assertTrue((artifact / "raw_decision_outcomes.json").is_file())
            self.assertFalse(result["claims"]["predictive_validity_proven"])

    def test_okx_public_shape_reaches_terminal_without_imputing_missing_data(
        self,
    ) -> None:
        public = _OfflineOkxTransport()
        collector = OkxPublicFreshCollector(
            transport=public,
            clock=lambda: public.server_time,
            timeout=2,
        )
        config = dict(self.config)
        config["experiment_id"] = "THEORY_AGENT_V2_CONTINUOUS_P0_OKX_FIXTURE"
        config["dataset"] = dict(config["dataset"])
        config["dataset"]["provider"] = "OKX_OFFICIAL_PUBLIC"
        config["financial_contract"] = dict(config["financial_contract"])
        config["financial_contract"]["funding_source"] = (
            "OKX_PUBLIC_REALIZED_FUNDING_HISTORY"
        )
        config["financial_contract"]["funding_cost_quality"] = (
            "OBSERVED_REALIZED_RATE_WITH_TRADE_CANDLE_CLOSE_MARK_PROXY_"
            "NOT_COST_COMPLETE"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "okx-config.json"
            config_path.write_text(
                json.dumps(config, separators=(",", ":"), sort_keys=True),
                encoding="utf-8",
            )
            frozen = freeze_continuous_experiment(
                config_path=config_path,
                runtime_root=root / "runtime",
                collector=collector,
            )
            dataset = load_json_strict(
                frozen.run_root / "frozen" / "market_dataset.json"
            )
            self.assertEqual(dataset["provider"], "OKX_OFFICIAL_PUBLIC_API")
            self.assertEqual(len(dataset["bars"]), 256)
            self.assertIsNone(dataset["bars"][0]["trade_count"])
            self.assertIsNone(dataset["bars"][0]["taker_buy_base_volume"])
            self.assertEqual(dataset["instrument_rules"]["quantity_step"], "0.01")
            self.assertTrue(dataset["funding_events"])
            first_decision_ms = (
                dataset["bars"][dataset["selected_decision_indices"][0]][
                    "close_time_ms"
                ]
                + 1
            )
            self.assertTrue(
                all(
                    row["funding_time_ms"] >= first_decision_ms
                    for row in dataset["funding_events"]
                )
            )
            self.assertTrue(
                all(
                    row["mark_price_basis"]
                    == "TRADE_CANDLE_CLOSE_IMMEDIATELY_BEFORE_SETTLEMENT_PROXY"
                    for row in dataset["funding_events"]
                )
            )
            decision_index = dataset["selected_decision_indices"][0]
            decision_at = dataset["bars"][decision_index]["available_at"]
            measurements = market_measurements(
                dataset["bars"][: decision_index + 1],
                dataset["derived_4h_bars"],
                dataset["derived_1d_bars"],
                decision_at=decision_at,
            )
            taker = next(
                row for row in measurements if row["evidence_id"] == "E-TAKER"
            )
            self.assertEqual(taker["status"], "UNKNOWN")
            self.assertIsNone(taker["value"])
            self.assertEqual(
                taker["reason_code"], "UNKNOWN_NOT_PROVIDED_BY_SOURCE"
            )
            terminal = run_continuous_decisions(
                runtime_root=root / "runtime",
                run_id=frozen.run_id,
                transport=_WaitStrategyTransport(),  # type: ignore[arg-type]
            )
            self.assertTrue(terminal["terminal"])
            result = evaluate_continuous_experiment(
                runtime_root=root / "runtime",
                run_id=frozen.run_id,
                artifact_root=root / "artifacts",
            )
            self.assertFalse(result["claims"]["cost_complete"])
            self.assertIn(
                "FUNDING_SETTLEMENT_MARK_USES_PRECEDING_TRADE_CANDLE_CLOSE_PROXY_"
                "NOT_COST_COMPLETE",
                result["limitations"],
            )


if __name__ == "__main__":
    unittest.main()
