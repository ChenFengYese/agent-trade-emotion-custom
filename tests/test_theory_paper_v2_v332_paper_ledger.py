from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from trade_system.theory_paper_v2.application.market_cycle.paper import (
    PaperTradingError,
    PaperTradingService,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    InstrumentSpecV1,
    OrderTruthV1,
    PaperCommandV1,
    PaperContractError,
    PaperCostModelV1,
    PaperMarketSliceV1,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
    PaperLedgerError,
)


ZERO_SHA = "0" * 64
ONE_SHA = "1" * 64


class _DecisionAuthority:
    def __init__(self) -> None:
        self.generations = {"hype-trader": 1, "contract-agent": 1}
        self.decisions = {ONE_SHA}

    def current_generation(self, logical_agent_id: str) -> int | None:
        return self.generations.get(logical_agent_id)

    def verifies_decision(self, command: PaperCommandV1) -> bool:
        return command.decision_sha256 in self.decisions


class _MarketEvidence:
    def __init__(self) -> None:
        self.sources = {ZERO_SHA, ONE_SHA, "2" * 64}

    def verifies_market_slice(self, market: PaperMarketSliceV1) -> bool:
        return market.source_sha256 in self.sources


class V332PaperLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.model = PaperCostModelV1(
            model_id="public-stress-v1",
            maker_fee_bps="1",
            taker_fee_bps="2",
            market_impact_bps="1",
            funding_status="UNKNOWN",
            borrow_status="UNKNOWN",
        )
        self.ledger = FilePaperLedger(self.root)
        self.authority = _DecisionAuthority()
        self.authority.generations["loss-agent"] = 1
        self.market_evidence = _MarketEvidence()
        self.service = PaperTradingService(
            self.ledger,
            cost_models=(self.model,),
            decision_authority=self.authority,
            market_evidence=self.market_evidence,
        )
        self.service.open_account(
            account_id="hype-paper",
            account_mode="LINEAR_PERP",
            owner_logical_agent_id="hype-trader",
            base_currency="USDT",
            permitted_symbol="HYPE-USDT-SWAP",
            max_leverage="5",
            initial_balance="10000",
            opened_at="2026-08-12T12:00:00+00:00",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _command(
        self,
        *,
        command_id: str,
        version: int,
        command_type: str = "MARKET",
        side: str | None = "BUY",
        quantity: str | None = "2",
        limit_price: str | None = None,
        trigger_price: str | None = None,
        target_order_id: str | None = None,
        reduce_only: bool = False,
        time_in_force: str = "GTC",
        agent_generation: int = 1,
        submitted_at: str = "2026-08-12T12:01:00+00:00",
    ) -> PaperCommandV1:
        return PaperCommandV1(
            command_id=command_id,
            account_id="hype-paper",
            logical_agent_id="hype-trader",
            agent_generation=agent_generation,
            decision_sha256=ONE_SHA,
            expected_account_version=version,
            symbol="HYPE-USDT-SWAP",
            command_type=command_type,
            side=side,
            quantity=quantity,
            limit_price=limit_price,
            trigger_price=trigger_price,
            target_order_id=target_order_id,
            reduce_only=reduce_only,
            time_in_force=time_in_force,
            submitted_at=submitted_at,
            expires_at=None,
            cost_model_id=self.model.model_id,
        )

    @staticmethod
    def _quote(
        *,
        observed_at: str,
        bid: str,
        ask: str,
        quantity: str | None = "10",
        source: str = ZERO_SHA,
        available_at: str | None = None,
    ) -> PaperMarketSliceV1:
        return PaperMarketSliceV1(
            symbol="HYPE-USDT-SWAP",
            observed_at=observed_at,
            available_at=available_at or observed_at,
            source_sha256=source,
            granularity="QUOTE",
            path_status="ORDERED",
            bid=bid,
            ask=ask,
            available_quantity=quantity,
        )

    def test_market_fill_is_replayable_idempotent_and_cost_explicit(self) -> None:
        command = self._command(command_id="open-long", version=1)
        submitted = self.service.submit(command)
        self.assertEqual(submitted.version, 3)
        filled = self.service.observe(
            account_id="hype-paper",
            expected_account_version=3,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="99.9", ask="100"
            ),
        )
        self.assertEqual(filled.version, 5)
        self.assertEqual(filled.positions[0].quantity, "2")
        self.assertEqual(filled.positions[0].average_entry_price, "100.01")
        self.assertEqual(filled.orders[0].state, "FILLED")
        self.assertLess(float(filled.cash_balance), 10000.0)
        self.assertGreater(float(filled.reserved_margin), 0.0)
        self.assertEqual(
            Decimal(filled.available_balance),
            Decimal(filled.cash_balance) - Decimal(filled.reserved_margin),
        )

        duplicate = self.service.submit(command)
        self.assertEqual(duplicate.version, 5)
        restarted = PaperTradingService(
            FilePaperLedger(self.root), cost_models=(self.model,)
        ).load_account("hype-paper")
        self.assertEqual(restarted.to_dict(), filled.to_dict())
        fill_payload = self.ledger.load_records("hype-paper")[-1].payload["fill"]
        self.assertEqual(fill_payload["funding_cost_status"], "UNKNOWN")
        self.assertEqual(fill_payload["borrow_cost_status"], "UNKNOWN")

    def test_version_and_agent_account_isolation_fail_closed(self) -> None:
        with self.assertRaisesRegex(PaperTradingError, "PAPER_ACCOUNT_VERSION_CONFLICT"):
            self.service.submit(self._command(command_id="stale", version=0))
        foreign = self._command(command_id="foreign", version=1)
        foreign = PaperCommandV1(**{
            **{key: value for key, value in foreign.to_dict().items() if key not in {"schema_id", "schema_version"}},
            "logical_agent_id": "sndk-trader",
        })
        with self.assertRaisesRegex(
            PaperTradingError, "PAPER_AGENT_ACCOUNT_OWNERSHIP_MISMATCH"
        ):
            self.service.submit(foreign)
        self.assertEqual(self.service.load_account("hype-paper").version, 1)

    def test_limit_partial_fill_then_cancel_records_exact_history(self) -> None:
        limit = self._command(
            command_id="limit-buy",
            version=1,
            command_type="LIMIT",
            limit_price="95",
        )
        state = self.service.submit(limit)
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00",
                bid="94.8",
                ask="94.9",
                quantity="1",
            ),
        )
        self.assertEqual(state.orders[0].state, "PARTIALLY_FILLED")
        self.assertEqual(state.orders[0].remaining_quantity, "1")
        cancel = self._command(
            command_id="cancel-limit",
            version=state.version,
            command_type="CANCEL",
            side=None,
            quantity=None,
            target_order_id="limit-buy",
            submitted_at="2026-08-12T12:01:02+00:00",
        )
        cancelled = self.service.submit(cancel)
        self.assertEqual(cancelled.orders[0].state, "CANCELLED")
        self.assertEqual(cancelled.positions[0].quantity, "1")

    def test_reduce_only_rejects_absent_or_oversized_position(self) -> None:
        reduce = self._command(
            command_id="reduce-empty",
            version=1,
            command_type="REDUCE",
            side="SELL",
            quantity="1",
            reduce_only=True,
        )
        state = self.service.submit(reduce)
        self.assertEqual(state.orders[0].state, "REJECTED")
        self.assertEqual(state.orders[0].resolution_reason, "REDUCE_ONLY_WITHOUT_POSITION")

    def test_reduce_fill_releases_margin_and_records_realized_pnl(self) -> None:
        state = self.service.submit(self._command(command_id="open", version=1))
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="99.9", ask="100"
            ),
        )
        reduce = self._command(
            command_id="take-one",
            version=state.version,
            command_type="REDUCE",
            side="SELL",
            quantity="1",
            reduce_only=True,
            submitted_at="2026-08-12T12:02:00+00:00",
        )
        state = self.service.submit(reduce)
        before_margin = Decimal(state.reserved_margin)
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:02:01+00:00", bid="109.9", ask="110"
            ),
        )
        self.assertEqual(state.positions[0].quantity, "1")
        self.assertGreater(Decimal(state.realized_pnl), 0)
        self.assertLess(Decimal(state.reserved_margin), before_margin)

    def test_market_without_observable_size_is_unresolved_not_filled(self) -> None:
        state = self.service.submit(self._command(command_id="unknown-size", version=1))
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00",
                bid="99.9",
                ask="100",
                quantity=None,
            ),
        )
        self.assertEqual(state.orders[0].state, "UNRESOLVED")
        self.assertEqual(state.orders[0].resolution_reason, "NO_EXECUTABLE_QUOTE_OR_SIZE")
        self.assertEqual(state.positions, ())

    def test_fill_that_exceeds_isolated_collateral_is_unresolved(self) -> None:
        state = self.service.submit(
            self._command(command_id="oversized", version=1, quantity="1000")
        )
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00",
                bid="99.9",
                ask="100",
                quantity="1000",
            ),
        )
        self.assertEqual(state.orders[0].state, "UNRESOLVED")
        self.assertEqual(
            state.orders[0].resolution_reason,
            "AVAILABLE_COLLATERAL_INSUFFICIENT_AT_FILL",
        )
        self.assertEqual(state.reserved_margin, "0")

    def test_unordered_bar_that_touches_stop_and_target_does_not_choose_path(self) -> None:
        state = self.service.submit(self._command(command_id="entry", version=1))
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="99.9", ask="100"
            ),
        )
        stop = self._command(
            command_id="protect-stop",
            version=state.version,
            command_type="STOP_LOSS",
            side="SELL",
            quantity="2",
            trigger_price="90",
            reduce_only=True,
            submitted_at="2026-08-12T12:02:00+00:00",
        )
        state = self.service.submit(stop)
        target = self._command(
            command_id="protect-target",
            version=state.version,
            command_type="TAKE_PROFIT",
            side="SELL",
            quantity="2",
            trigger_price="110",
            reduce_only=True,
            submitted_at="2026-08-12T12:02:01+00:00",
        )
        state = self.service.submit(target)
        bar = PaperMarketSliceV1(
            symbol="HYPE-USDT-SWAP",
            observed_at="2026-08-12T12:03:00+00:00",
            available_at="2026-08-12T12:03:01+00:00",
            source_sha256=ONE_SHA,
            granularity="BAR",
            path_status="UNORDERED",
            low="85",
            high="115",
        )
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=bar,
        )
        protective = [order for order in state.orders if order.command_type != "MARKET"]
        self.assertEqual({order.state for order in protective}, {"UNRESOLVED"})
        self.assertEqual(state.positions[0].quantity, "2")

    def test_command_shape_and_ledger_tamper_are_rejected(self) -> None:
        with self.assertRaises(PaperContractError):
            self._command(
                command_id="bad-limit",
                version=1,
                command_type="LIMIT",
                limit_price=None,
            )
        self.service.submit(self._command(command_id="tamper", version=1))
        path = self.root / "accounts" / "hype-paper" / "events.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        value = json.loads(lines[-1])
        value["payload"]["order"]["state"] = "FILLED"
        lines[-1] = json.dumps(value, separators=(",", ":"), sort_keys=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(PaperLedgerError):
            FilePaperLedger(self.root).load_records("hype-paper")

    def test_market_cursor_is_durable_and_duplicate_or_regressive_slice_is_rejected(self) -> None:
        first = self._quote(
            observed_at="2026-08-12T12:00:01+00:00",
            available_at="2026-08-12T12:00:02+00:00",
            bid="99",
            ask="100",
            source=ONE_SHA,
        )
        state = self.service.observe(
            account_id="hype-paper", expected_account_version=1, market=first
        )
        self.assertEqual(state.version, 2)
        self.assertEqual(state.last_market_observed_at, first.observed_at)
        self.assertEqual(state.last_market_available_at, first.available_at)
        self.assertEqual(state.last_market_source_sha256, ONE_SHA)
        restarted = PaperTradingService(
            FilePaperLedger(self.root), cost_models=(self.model,)
        ).load_account("hype-paper")
        self.assertEqual(restarted.to_dict(), state.to_dict())
        with self.assertRaisesRegex(PaperTradingError, "PAPER_MARKET_SLICE_NOT_FORWARD"):
            self.service.observe(
                account_id="hype-paper", expected_account_version=state.version, market=first
            )
        with self.assertRaisesRegex(PaperTradingError, "PAPER_MARKET_SLICE_NOT_FORWARD"):
            self.service.observe(
                account_id="hype-paper",
                expected_account_version=state.version,
                market=self._quote(
                    observed_at="2026-08-12T12:00:00+00:00",
                    available_at="2026-08-12T12:00:03+00:00",
                    bid="99",
                    ask="100",
                    source="2" * 64,
                ),
            )

    def test_one_slice_shares_side_liquidity_and_market_remainder_is_terminal(self) -> None:
        state = self.service.submit(
            self._command(command_id="first-market", version=1, quantity="2")
        )
        state = self.service.submit(
            self._command(
                command_id="second-market",
                version=state.version,
                quantity="2",
                submitted_at="2026-08-12T12:01:00+00:00",
            )
        )
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00",
                bid="99.9",
                ask="100",
                quantity="3",
            ),
        )
        orders = {order.order_id: order for order in state.orders}
        self.assertEqual(orders["first-market"].state, "FILLED")
        self.assertEqual(orders["second-market"].filled_quantity, "1")
        self.assertEqual(orders["second-market"].state, "UNRESOLVED")
        self.assertEqual(
            orders["second-market"].resolution_reason,
            "UNFILLED_REMAINDER_AFTER_FIRST_ELIGIBLE_SLICE",
        )
        self.assertEqual(state.positions[0].quantity, "3")

    def test_legal_reduce_can_close_into_explicit_collateral_deficit(self) -> None:
        account_id = "loss-paper"
        self.service.open_account(
            account_id=account_id,
            account_mode="LINEAR_PERP",
            owner_logical_agent_id="loss-agent",
            base_currency="USDT",
            permitted_symbol="HYPE-USDT-SWAP",
            max_leverage="5",
            initial_balance="1.1",
            opened_at="2026-08-12T12:00:00+00:00",
        )
        def command(command_id: str, version: int, kind: str, side: str, when: str) -> PaperCommandV1:
            return PaperCommandV1(
                command_id=command_id,
                account_id=account_id,
                logical_agent_id="loss-agent",
                agent_generation=1,
                decision_sha256=ONE_SHA,
                expected_account_version=version,
                symbol="HYPE-USDT-SWAP",
                command_type=kind,
                side=side,
                quantity="1",
                limit_price=None,
                trigger_price=None,
                target_order_id=None,
                reduce_only=kind == "REDUCE",
                time_in_force="GTC",
                submitted_at=when,
                expires_at=None,
                cost_model_id=self.model.model_id,
            )
        state = self.service.submit(
            command("loss-open", 1, "MARKET", "BUY", "2026-08-12T12:01:00+00:00")
        )
        state = self.service.observe(
            account_id=account_id,
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="4.99", ask="5"
            ),
        )
        state = self.service.submit(
            command("loss-close", state.version, "REDUCE", "SELL", "2026-08-12T12:02:00+00:00")
        )
        state = self.service.observe(
            account_id=account_id,
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:02:01+00:00", bid="0.01", ask="0.02"
            ),
        )
        self.assertEqual(state.positions[0].quantity, "0")
        self.assertLess(Decimal(state.available_balance), 0)
        self.assertGreater(Decimal(state.collateral_deficit), 0)

    def test_command_time_and_agent_generation_are_monotone(self) -> None:
        with self.assertRaisesRegex(PaperTradingError, "PAPER_COMMAND_TIME_REGRESSION"):
            self.service.submit(
                self._command(
                    command_id="before-open",
                    version=1,
                    submitted_at="2026-08-12T11:59:59+00:00",
                )
            )
        self.authority.generations["hype-trader"] = 2
        state = self.service.submit(
            self._command(
                command_id="next-generation",
                version=1,
                agent_generation=2,
            )
        )
        self.assertEqual(state.owner_agent_generation, 2)
        with self.assertRaisesRegex(PaperTradingError, "PAPER_AGENT_GENERATION_NOT_CURRENT"):
            self.service.submit(
                self._command(
                    command_id="old-generation",
                    version=state.version,
                    agent_generation=1,
                    submitted_at="2026-08-12T12:01:01+00:00",
                )
            )

    def test_command_and_market_require_current_sealed_authority(self) -> None:
        self.authority.decisions.clear()
        with self.assertRaisesRegex(
            PaperTradingError, "PAPER_DECISION_REFERENCE_UNVERIFIED"
        ):
            self.service.submit(self._command(command_id="forged-decision", version=1))
        self.authority.decisions.add(ONE_SHA)
        state = self.service.submit(self._command(command_id="valid-decision", version=1))
        self.market_evidence.sources.clear()
        with self.assertRaisesRegex(
            PaperTradingError, "PAPER_MARKET_EVIDENCE_UNVERIFIED"
        ):
            self.service.observe(
                account_id="hype-paper",
                expected_account_version=state.version,
                market=self._quote(
                    observed_at="2026-08-12T12:01:01+00:00",
                    bid="99",
                    ask="100",
                ),
            )

    def test_ioc_limit_expires_on_first_eligible_slice_and_limit_cost_is_taker(self) -> None:
        state = self.service.submit(
            self._command(
                command_id="ioc-away",
                version=1,
                command_type="LIMIT",
                limit_price="90",
                time_in_force="IOC",
            )
        )
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="99", ask="100"
            ),
        )
        self.assertEqual(state.orders[0].state, "EXPIRED")
        self.assertEqual(state.orders[0].resolution_reason, "IOC_NOT_FILLED")

        limit = self._command(
            command_id="crossed-limit",
            version=state.version,
            command_type="LIMIT",
            limit_price="101",
            submitted_at="2026-08-12T12:02:00+00:00",
        )
        state = self.service.submit(limit)
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:02:01+00:00", bid="99.9", ask="100"
            ),
        )
        fill = self.ledger.load_records("hype-paper")[-1].payload["fill"]
        self.assertEqual(fill["fee"], "0.040004")
        self.assertEqual(fill["impact_cost"], "0.02")

    def test_competing_reduce_orders_terminalize_after_position_is_consumed(self) -> None:
        state = self.service.submit(self._command(command_id="position", version=1))
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00", bid="99.9", ask="100"
            ),
        )
        first = self._command(
            command_id="reduce-first", version=state.version, command_type="REDUCE",
            side="SELL", quantity="2", reduce_only=True,
            submitted_at="2026-08-12T12:02:00+00:00",
        )
        state = self.service.submit(first)
        second = self._command(
            command_id="reduce-second", version=state.version, command_type="REDUCE",
            side="SELL", quantity="2", reduce_only=True,
            submitted_at="2026-08-12T12:02:00+00:00",
        )
        state = self.service.submit(second)
        state = self.service.observe(
            account_id="hype-paper",
            expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:02:01+00:00", bid="101", ask="101.1"
            ),
        )
        orders = {order.order_id: order for order in state.orders}
        self.assertEqual(orders["reduce-first"].state, "FILLED")
        self.assertEqual(orders["reduce-second"].state, "UNRESOLVED")
        self.assertEqual(
            orders["reduce-second"].resolution_reason,
            "REDUCE_ONLY_NO_REMAINING_POSITION",
        )
        self.assertEqual(state.positions[0].quantity, "0")

    def test_cost_model_without_amount_source_rejects_modeled_or_observed_status(self) -> None:
        for status in ("MODELED", "OBSERVED"):
            with self.subTest(status=status), self.assertRaises(PaperContractError):
                PaperCostModelV1(
                    model_id=f"bad-{status.lower()}",
                    maker_fee_bps="1",
                    taker_fee_bps="2",
                    market_impact_bps="1",
                    funding_status=status,
                    borrow_status="UNKNOWN",
                )

    def test_replay_rejects_order_identity_that_conflicts_with_account(self) -> None:
        wrong = OrderTruthV1(
            order_id="wrong-order",
            command_id="wrong-command",
            account_id="different-account",
            logical_agent_id="hype-trader",
            symbol="HYPE-USDT-SWAP",
            command_type="MARKET",
            side="BUY",
            original_quantity="1",
            filled_quantity="0",
            remaining_quantity="1",
            limit_price=None,
            trigger_price=None,
            reduce_only=False,
            time_in_force="GTC",
            expires_at=None,
            cost_model_id=self.model.model_id,
            state="OPEN",
            created_at="2026-08-12T12:01:00+00:00",
            updated_at="2026-08-12T12:01:00+00:00",
        )
        self.ledger.append_many(
            account_id="hype-paper",
            expected_revision=1,
            events=({
                "event_id": "wrong-order-event",
                "event_type": "ORDER_OPENED",
                "occurred_at": "2026-08-12T12:01:00+00:00",
                "payload": {"order": wrong.to_dict()},
            },),
        )
        with self.assertRaisesRegex(PaperTradingError, "PAPER_ORDER_ACCOUNT_MISMATCH"):
            self.service.load_account("hype-paper")

    def test_instrument_spec_multiplier_drives_notional_margin_and_pnl(self) -> None:
        spec = InstrumentSpecV1(
            instrument_spec_id="hype-contract-v1",
            symbol="HYPE-USDT-SWAP",
            account_mode="LINEAR_PERP",
            quote_currency="USDT",
            contract_multiplier="0.1",
            quantity_basis="CONTRACTS",
        )
        self.service.open_account(
            account_id="contract-paper",
            account_mode="LINEAR_PERP",
            owner_logical_agent_id="contract-agent",
            base_currency="USDT",
            permitted_symbol="HYPE-USDT-SWAP",
            max_leverage="5",
            initial_balance="1000",
            opened_at="2026-08-12T12:00:00+00:00",
            instrument_spec=spec,
        )
        command = PaperCommandV1(
            command_id="ten-contracts", account_id="contract-paper",
            logical_agent_id="contract-agent", agent_generation=1,
            decision_sha256=ONE_SHA, expected_account_version=1,
            symbol="HYPE-USDT-SWAP", command_type="MARKET", side="BUY",
            quantity="10", limit_price=None, trigger_price=None,
            target_order_id=None, reduce_only=False, time_in_force="GTC",
            submitted_at="2026-08-12T12:01:00+00:00", expires_at=None,
            cost_model_id=self.model.model_id,
        )
        state = self.service.submit(command)
        state = self.service.observe(
            account_id="contract-paper", expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:01:01+00:00",
                bid="99.9", ask="100", quantity="10",
            ),
        )
        self.assertEqual(state.instrument_spec, spec)
        self.assertEqual(state.reserved_margin, "20.002")
        self.assertEqual(state.fees_paid, "0.020002")
        close = PaperCommandV1(
            command_id="close-contracts", account_id="contract-paper",
            logical_agent_id="contract-agent", agent_generation=1,
            decision_sha256=ONE_SHA, expected_account_version=state.version,
            symbol="HYPE-USDT-SWAP", command_type="REDUCE", side="SELL",
            quantity="10", limit_price=None, trigger_price=None,
            target_order_id=None, reduce_only=True, time_in_force="GTC",
            submitted_at="2026-08-12T12:02:00+00:00", expires_at=None,
            cost_model_id=self.model.model_id,
        )
        state = self.service.submit(close)
        state = self.service.observe(
            account_id="contract-paper", expected_account_version=state.version,
            market=self._quote(
                observed_at="2026-08-12T12:02:01+00:00",
                bid="110", ask="110.1", quantity="10",
            ),
        )
        self.assertEqual(state.positions[0].quantity, "0")
        self.assertEqual(state.reserved_margin, "0")
        self.assertEqual(state.realized_pnl, "9.979")
        fill = self.ledger.load_records("contract-paper")[-1].payload["fill"]
        self.assertEqual(fill["instrument_spec_id"], "hype-contract-v1")
        self.assertEqual(fill["quantity_basis"], "CONTRACTS")
        self.assertEqual(fill["contract_multiplier"], "0.1")
        self.assertEqual(fill["notional"], "109.989")


if __name__ == "__main__":
    unittest.main()
