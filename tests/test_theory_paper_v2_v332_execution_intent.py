from __future__ import annotations

import tempfile
from dataclasses import replace
import hashlib
from pathlib import Path
import unittest

from trade_system.theory_paper_v2.application.market_cycle.paper import (
    PaperTradingError,
    PaperTradingService,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperCommandV1,
    PaperContractError,
    PaperCostModelV1,
    PaperExecutionIntentV1,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import canonical_bytes
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_intent_mailbox import (
    LocalPaperExecutionIntentMailbox,
)
from trade_system.theory_paper_v2.v32_durable_json import write_once_json


class _DecisionAuthority:
    @staticmethod
    def current_generation(logical_agent_id: str) -> int | None:
        return 1 if logical_agent_id == "HYPE_TRADER" else None

    @staticmethod
    def verifies_decision(command: PaperCommandV1) -> bool:
        return command.decision_cycle_id == "hype-decision-1"

    @staticmethod
    def verifies_execution_intent(intent: PaperExecutionIntentV1) -> bool:
        return (
            intent.execution_intent_request_sha256 == "5" * 64
            and intent.decision_request_sha256 == "2" * 64
            and intent.paper_context_sha256 == "3" * 64
            and len(intent.ledger_head_record_sha256) == 64
        )


def _command(*, side: str = "BUY") -> PaperCommandV1:
    return PaperCommandV1(
        command_id="hype-transition-1",
        account_id="hype-paper",
        logical_agent_id="HYPE_TRADER",
        agent_generation=1,
        decision_cycle_id="hype-decision-1",
        decision_sha256="1" * 64,
        expected_account_version=1,
        symbol="HYPE-USDT-SWAP",
        command_type="MARKET",
        side=side,
        quantity="1",
        limit_price=None,
        trigger_price=None,
        target_order_id=None,
        reduce_only=False,
        time_in_force="GTC",
        submitted_at="2026-08-13T08:01:00Z",
        expires_at=None,
        cost_model_id="paper-cost-v1",
    )


def _intent(*, command: PaperCommandV1 | None = None) -> PaperExecutionIntentV1:
    selected = _command() if command is None else command
    signed_quantity = "-1" if selected.side == "SELL" else "1"
    return PaperExecutionIntentV1(
        intent_id="hype-transition-1",
        execution_intent_request_sha256="5" * 64,
        decision_request_sha256="2" * 64,
        paper_context_sha256="3" * 64,
        ledger_head_record_sha256="4" * 64,
        decision_cycle_id="hype-decision-1",
        decision_sha256="1" * 64,
        account_id="hype-paper",
        logical_agent_id="HYPE_TRADER",
        agent_generation=1,
        expected_account_version=1,
        symbol="HYPE-USDT-SWAP",
        authored_at="2026-08-13T08:01:00Z",
        valid_until="2026-08-13T08:06:00Z",
        action="OPEN",
        episode_id="hype-episode-1",
        transition_id="hype-transition-1",
        tranche_id="hype-core-1",
        role="CORE",
        pre_state={"status": "FLAT", "signed_quantity": "0"},
        target_state={"status": "ACTIVE", "signed_quantity": signed_quantity},
        position_delta={"action": "OPEN", "signed_quantity_change": signed_quantity},
        evidence_delta="The frozen activation condition is observed at the cutoff.",
        activation="Only execute this exact one-contract paper command.",
        hard_invalidation="Cancel if the intent expires before submission.",
        risk_budget={
            "maximum_loss": "50",
            "notional_cap": "500",
            "max_observed_drawdown": "100",
            "stress_note": "Local paper only; unknown gap and carry remain explicit.",
        },
        command=selected,
    )


class V332PaperExecutionIntentTests(unittest.TestCase):
    def test_write_once_agent_intent_gets_one_trusted_receipt_time(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "cycles"
            times = iter(("2026-08-13T08:02:00Z", "2026-08-13T08:05:00Z"))
            mailbox = LocalPaperExecutionIntentMailbox(
                root, clock=lambda: next(times)
            )
            packet = {
                "cycle_id": "hype-decision-1",
                "paper_context": {
                    "paper_context_sha256": "3" * 64,
                    "ledger_head": {
                        "revision": 1,
                        "record_sha256": "4" * 64,
                    },
                    "account": {
                        "account_id": "hype-paper",
                        "owner_logical_agent_id": "HYPE_TRADER",
                        "owner_agent_generation": 1,
                        "permitted_symbol": "HYPE-USDT-SWAP",
                    },
                },
            }
            packet_sha256 = hashlib.sha256(canonical_bytes(packet)).hexdigest()
            write_once_json(
                root / "hype-decision-1" / "transport" / "agent-request.json",
                {"packet": packet, "packet_sha256": packet_sha256},
            )
            issued = mailbox.issue_request(
                "hype-decision-1",
                logical_agent_id="HYPE_TRADER",
                agent_generation=1,
                physical_task_id="hype-trader-task-g1",
                decision_sha256="1" * 64,
                issued_at="2026-08-13T08:00:30Z",
                valid_until="2026-08-13T08:06:00Z",
            )
            intent = replace(
                _intent(),
                execution_intent_request_sha256=issued.request_sha256,
                decision_request_sha256=packet_sha256,
            )
            write_once_json(
                mailbox.intent_path(intent.decision_cycle_id), intent.to_dict()
            )

            first = mailbox.receive(intent.decision_cycle_id)
            second = mailbox.receive(intent.decision_cycle_id)

            self.assertEqual("2026-08-13T08:02:00Z", first.received_at)
            self.assertEqual(first, second)
            self.assertEqual(intent, first.intent)

    def test_intent_binds_every_command_field_and_transition_semantics(self) -> None:
        intent = _intent()
        self.assertEqual(
            PaperExecutionIntentV1.from_dict(intent.to_dict()).to_dict(),
            intent.to_dict(),
        )
        self.assertEqual(len(intent.intent_sha256), 64)
        sell_intent = _intent(command=_command(side="SELL"))
        self.assertNotEqual(intent.intent_sha256, sell_intent.intent_sha256)
        mismatched_document = intent.to_dict()
        mismatched_document["intent_id"] = "different-intent-id"
        with self.assertRaisesRegex(PaperContractError, "command binding mismatch"):
            PaperExecutionIntentV1.from_dict(mismatched_document)

    def test_intent_required_service_rejects_direct_command_and_replays_intent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            ledger = FilePaperLedger(Path(temporary) / "paper")
            model = PaperCostModelV1(
                model_id="paper-cost-v1",
                maker_fee_bps="2",
                taker_fee_bps="5",
                market_impact_bps="3",
                funding_status="NOT_APPLICABLE",
                borrow_status="NOT_APPLICABLE",
            )
            service = PaperTradingService(
                ledger,
                cost_models=(model,),
                decision_authority=_DecisionAuthority(),
                require_execution_intent=True,
            )
            service.open_account(
                account_id="hype-paper",
                account_mode="CASH_SPOT",
                owner_logical_agent_id="HYPE_TRADER",
                base_currency="USDT",
                permitted_symbol="HYPE-USDT-SWAP",
                max_leverage="1",
                initial_balance="10000",
                opened_at="2026-08-13T08:00:00Z",
            )
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_EXECUTION_INTENT_REQUIRED"
            ):
                service.submit(_command())
            intent = _intent()
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_EXECUTION_INTENT_RECEIPT_TIME_REQUIRED"
            ):
                service.submit_intent(intent)
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_EXECUTION_INTENT_EXPIRED"
            ):
                service.submit_intent(
                    intent, received_at="2026-08-13T08:07:00Z"
                )
            trusted_received_at = "2026-08-13T08:02:00Z"
            state = service.submit_intent(
                intent, received_at=trusted_received_at
            )
            self.assertEqual(state.applied_command_ids, (intent.intent_id,))
            self.assertEqual(state.orders[0].state, "OPEN")
            self.assertEqual(state.orders[0].created_at, trusted_received_at)
            self.assertEqual(
                service.submit_intent(intent, received_at=trusted_received_at), state
            )
            records = ledger.load_records("hype-paper")
            accepted = next(
                item for item in records if item.event_type == "COMMAND_ACCEPTED"
            )
            self.assertEqual(
                accepted.payload["execution_intent"], intent.to_dict()
            )
            self.assertEqual(accepted.payload["accepted_at"], trusted_received_at)
            self.assertEqual(accepted.occurred_at, trusted_received_at)
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_EXECUTION_INTENT_RECEIPT_CONFLICT"
            ):
                service.submit_intent(
                    intent, received_at="2026-08-13T08:03:00Z"
                )

    def test_non_executable_wait_is_persisted_without_order_or_fill(self) -> None:
        wait_document = _intent().to_dict()
        wait_document.update(
            {
                "action": "WAIT",
                "role": "CASH_FLAT",
                "command": None,
                "target_state": {"status": "FLAT", "signed_quantity": "0"},
                "position_delta": {
                    "action": "WAIT",
                    "signed_quantity_change": "0",
                },
            }
        )
        wait = PaperExecutionIntentV1.from_dict(wait_document)
        forbidden_wait = _intent().to_dict()
        forbidden_wait["action"] = "WAIT"
        forbidden_wait["role"] = "CASH_FLAT"
        with self.assertRaisesRegex(
            PaperContractError, "non-executable action cannot carry"
        ):
            PaperExecutionIntentV1.from_dict(forbidden_wait)
        with tempfile.TemporaryDirectory() as temporary:
            ledger = FilePaperLedger(Path(temporary) / "paper")
            service = PaperTradingService(
                ledger,
                cost_models=(
                    PaperCostModelV1(
                        model_id="paper-cost-v1",
                        maker_fee_bps="2",
                        taker_fee_bps="5",
                        market_impact_bps="3",
                        funding_status="NOT_APPLICABLE",
                        borrow_status="NOT_APPLICABLE",
                    ),
                ),
                decision_authority=_DecisionAuthority(),
                require_execution_intent=True,
            )
            service.open_account(
                account_id="hype-paper",
                account_mode="CASH_SPOT",
                owner_logical_agent_id="HYPE_TRADER",
                base_currency="USDT",
                permitted_symbol="HYPE-USDT-SWAP",
                max_leverage="1",
                initial_balance="10000",
                opened_at="2026-08-13T08:00:00Z",
            )
            wait = replace(
                wait,
                ledger_head_record_sha256=ledger.load_records("hype-paper")[-1].record_sha256,
            )
            state = service.submit_intent(wait, received_at=wait.authored_at)
            self.assertEqual(2, state.version)
            self.assertEqual((), state.orders)
            self.assertEqual((), state.positions)
            self.assertEqual((), state.applied_command_ids)
            self.assertEqual(
                "INTENT_RECORDED", ledger.load_records("hype-paper")[-1].event_type
            )
            self.assertEqual(
                state,
                service.submit_intent(wait, received_at=wait.authored_at),
            )


if __name__ == "__main__":
    unittest.main()
