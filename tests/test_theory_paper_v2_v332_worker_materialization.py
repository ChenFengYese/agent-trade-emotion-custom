from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    loads_json_strict,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AttentionRequest,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperExecutionIntentV1,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.controller_state import (
    ControllerStateError,
    FileControllerState,
    PAPER_ACTION_EXECUTION_RECEIPT_NAME,
    PAPER_ACTION_EXECUTION_RECEIPT_SCHEMA_ID,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
)
from trade_system.theory_paper_v2.v32_durable_json import write_once_json


class CountingClock:
    def __init__(self, value: str) -> None:
        self.value = value
        self.calls = 0
        self.fail = False

    def __call__(self) -> str:
        self.calls += 1
        if self.fail:
            raise AssertionError("clock must not be read for an existing task")
        return self.value


class WorkerMaterializationTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "run-materialize"
        self.root.mkdir()
        self.cycle_id = "cycle-1"
        transport = self.root / "cycles" / self.cycle_id / "transport"
        transport.mkdir(parents=True)
        self.identity = {
            "run_id": self.root.name,
            "run_manifest_identity_sha256": "1" * 64,
            "run_manifest_raw_sha256": "2" * 64,
            "theory_manifest_sha256": "3" * 64,
            "implementation_sha256": "4" * 64,
            "contract_identity": "V332_TEST_CONTRACT",
            "market_contract_identity": "OKX:HYPE-USDT-SWAP",
            "experiment_identity": "5" * 64,
        }
        packet = {
            "cycle_id": self.cycle_id,
            "theory_identity": {"manifest_digest": "3" * 64},
            "input_snapshot": {"sealed_at": "2026-08-13T00:00:00+00:00"},
            "decision_deadline_at": "2026-08-13T01:00:00+00:00",
            "time_budget_seconds": 600,
        }
        request = {
            "schema_id": "agent_trade_emotion_market_cycle_agent_decision_request",
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            "packet": packet,
            "packet_sha256": hashlib.sha256(canonical_bytes(packet)).hexdigest(),
            "packet_size_bytes": len(canonical_bytes(packet)),
        }
        (transport / "agent-request.json").write_bytes(
            canonical_bytes(request) + b"\n"
        )
        binding = {
            "schema_id": "agent_trade_emotion_v331_cycle_run_binding",
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            "run_manifest_identity_sha256": "1" * 64,
            "run_id": self.root.name,
            "theory_manifest_sha256": "3" * 64,
            "implementation_sha256": "4" * 64,
            "contract_identity": "V332_TEST_CONTRACT",
            "market_contract_identity": "OKX:HYPE-USDT-SWAP",
            "experiment_identity": "5" * 64,
        }
        (transport / "run-binding.json").write_bytes(
            canonical_bytes(binding) + b"\n"
        )
        self.clock = CountingClock("2026-08-13T00:05:00+00:00")
        self.state = FileControllerState(
            self.root,
            **self.identity,
            clock=self.clock,
        )

    def _complete_decision_worker(self, execution_ref: str) -> None:
        task_path = self.state.materialize_worker_task(
            self.cycle_id, "decision-v1"
        )
        prepared = self.state.prepare_worker(
            self.cycle_id, "decision-v1", task_path
        )
        dispatch_id = str(prepared["dispatch_id"])
        self.state.mark_spawn_requested(
            self.cycle_id, "decision-v1", dispatch_id
        )
        self.state.acknowledge_spawn(
            self.cycle_id,
            "decision-v1",
            dispatch_id,
            execution_ref,
        )
        task = loads_json_strict(task_path.read_bytes())
        body = "Hold cash while waiting for a better asymmetric setup."
        result = {
            "schema_id": "agent_trade_emotion_v331_worker_result",
            "schema_version": "1.0.0",
            "run_id": self.root.name,
            "cycle_id": self.cycle_id,
            "worker_id": "decision-v1",
            "status": "COMPLETED",
            "started_at": "2026-08-13T00:05:00+00:00",
            "completed_at": "2026-08-13T00:05:20+00:00",
            "elapsed_seconds": 20,
            "input_refs": task["input_refs"],
            "body_markdown": body,
        }
        (task_path.parent / "result.json").write_bytes(
            canonical_bytes(result) + b"\n"
        )
        request = loads_json_strict(
            (
                self.root
                / "cycles"
                / self.cycle_id
                / "transport"
                / "agent-request.json"
            ).read_bytes()
        )
        body_raw = body.encode("utf-8")
        delivery = {
            "schema_id": (
                "agent_trade_emotion_market_cycle_agent_decision_delivery"
            ),
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            "request_sha256": request["packet_sha256"],
            "theory_identity": request["packet"]["theory_identity"],
            "delivered_at": "2026-08-13T00:05:20+00:00",
            "media_type": "text/markdown",
            "encoding": "UTF-8",
            "decision_size_bytes": len(body_raw),
            "decision_sha256": hashlib.sha256(body_raw).hexdigest(),
            "decision_text": body,
        }
        delivery_raw = canonical_bytes(delivery) + b"\n"
        (
            self.root
            / "cycles"
            / self.cycle_id
            / "transport"
            / "agent-delivery.json"
        ).write_bytes(delivery_raw)
        self.clock.value = "2026-08-13T00:05:30+00:00"
        self.state.complete_worker(
            self.cycle_id,
            "decision-v1",
            dispatch_id,
            hashlib.sha256(delivery_raw).hexdigest(),
        )

    def _prepare_direct_paper_action(
        self,
    ) -> tuple[str, Path, dict[str, object]]:
        execution_ref = "codex:/root/direct-paper-agent"
        self._complete_decision_worker(execution_ref)
        ledger = FilePaperLedger(self.root / "paper")
        before = ledger.append(
            account_id="hype-paper",
            expected_revision=0,
            event_id="account-setup-1",
            event_type="ACCOUNT_OPENED",
            occurred_at="2026-08-13T00:00:00+00:00",
            payload={"mode": "LOCAL_PAPER"},
        )
        transport = self.root / "cycles" / self.cycle_id / "transport"
        agent_request_raw = (transport / "agent-request.json").read_bytes()
        agent_request = loads_json_strict(agent_request_raw)
        decision_delivery_raw = (transport / "agent-delivery.json").read_bytes()
        decision_delivery = loads_json_strict(decision_delivery_raw)
        shared = {
            "logical_agent_id": "HYPE_TRADER",
            "agent_generation": 1,
            "account_id": "hype-paper",
            "expected_account_version": 1,
            "ledger_head_record_sha256": before.record_sha256,
            "paper_context_sha256": "6" * 64,
            "decision_request_sha256": agent_request["packet_sha256"],
            "agent_request_document_sha256": hashlib.sha256(
                agent_request_raw
            ).hexdigest(),
        }
        attention_request = {
            "schema_id": "agent-trade-emotion.attention-decision-request",
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            **shared,
            "continuity_nonce": "hype-continuity-g1",
            "symbol": "HYPE-USDT-SWAP",
            "behavior_plan_sha256": "7" * 64,
            "agent_decision_sha256": decision_delivery[
                "decision_sha256"
            ],
            "data_cursor": "8" * 64,
            "required_supersedes": None,
            "issued_at": "2026-08-13T00:05:30+00:00",
            "valid_until": "2026-08-13T00:14:00+00:00",
            "output_relative_path": "transport/attention-decision.json",
        }
        intent_request = {
            "schema_id": (
                "agent-trade-emotion.paper-execution-intent-request"
            ),
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            **shared,
            "physical_task_id": execution_ref,
            "symbol": "HYPE-USDT-SWAP",
            "decision_sha256": decision_delivery["decision_sha256"],
            "issued_at": "2026-08-13T00:05:30+00:00",
            "valid_until": "2026-08-13T00:14:00+00:00",
            "output_relative_path": (
                "transport/paper-execution-intent.json"
            ),
        }
        write_once_json(
            transport / "attention-decision-request.json",
            attention_request,
        )
        write_once_json(
            transport / "paper-execution-intent-request.json",
            intent_request,
        )
        self.clock.value = "2026-08-13T00:06:00+00:00"
        task_path = self.state.materialize_worker_task(
            self.cycle_id, "paper-action-v1"
        )
        task = loads_json_strict(task_path.read_bytes())
        prepared = self.state.prepare_worker(
            self.cycle_id, "paper-action-v1", task_path
        )
        dispatch_id = str(prepared["dispatch_id"])
        self.state.mark_spawn_requested(
            self.cycle_id, "paper-action-v1", dispatch_id
        )
        self.state.acknowledge_spawn(
            self.cycle_id,
            "paper-action-v1",
            dispatch_id,
            execution_ref,
        )

        attention = AttentionRequest(
            request_id="hype-attention-direct-1",
            logical_agent_id="HYPE_TRADER",
            agent_generation=1,
            continuity_nonce="hype-continuity-g1",
            symbol="HYPE-USDT-SWAP",
            mode="WAKE_AFTER",
            issued_at="2026-08-13T00:06:10+00:00",
            continue_until=None,
            earliest_wake_at="2026-08-13T00:07:00+00:00",
            latest_useful_at="2026-08-13T00:13:00+00:00",
            reason_summary="Wait for one stronger activation signal.",
            requested_focus="Reassess activation and invalidation.",
            hypothesis_or_episode_ref=self.cycle_id,
            position_and_open_order_ref="hype-paper",
            data_cursor="8" * 64,
        )
        attention_raw = canonical_bytes(attention.to_dict()) + b"\n"
        (transport / "attention-decision.json").write_bytes(attention_raw)
        intent_request_raw = (
            transport / "paper-execution-intent-request.json"
        ).read_bytes()
        intent = PaperExecutionIntentV1(
            intent_id="hype-wait-direct-1",
            execution_intent_request_sha256=hashlib.sha256(
                intent_request_raw
            ).hexdigest(),
            decision_request_sha256=agent_request["packet_sha256"],
            paper_context_sha256="6" * 64,
            ledger_head_record_sha256=before.record_sha256,
            decision_cycle_id=self.cycle_id,
            decision_sha256=decision_delivery["decision_sha256"],
            account_id="hype-paper",
            logical_agent_id="HYPE_TRADER",
            agent_generation=1,
            expected_account_version=1,
            symbol="HYPE-USDT-SWAP",
            authored_at="2026-08-13T00:06:10+00:00",
            valid_until="2026-08-13T00:13:00+00:00",
            action="WAIT",
            episode_id="hype-episode-direct-1",
            transition_id="hype-wait-direct-1",
            tranche_id=None,
            role="CASH_FLAT",
            pre_state={"signed_quantity": "0"},
            target_state={"signed_quantity": "0"},
            position_delta={"signed_quantity_change": "0"},
            evidence_delta="Activation remains absent at the frozen cutoff.",
            activation="Remain flat until the stated evidence changes.",
            hard_invalidation="Reassess before this intent expires.",
            risk_budget={
                "maximum_loss": "50",
                "notional_cap": "500",
                "max_observed_drawdown": "100",
            },
            command=None,
            bracket=None,
        )
        intent_raw = canonical_bytes(intent.to_dict()) + b"\n"
        (transport / "paper-execution-intent.json").write_bytes(intent_raw)

        attention_request_raw = (
            transport / "attention-decision-request.json"
        ).read_bytes()
        attention_receipt = {
            "schema_id": "agent-trade-emotion.attention-decision-receipt",
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            "attention_decision_request_sha256": hashlib.sha256(
                attention_request_raw
            ).hexdigest(),
            "agent_request_document_sha256": shared[
                "agent_request_document_sha256"
            ],
            "behavior_plan_sha256": "7" * 64,
            "paper_context_sha256": "6" * 64,
            "ledger_head_record_sha256": before.record_sha256,
            "data_cursor": "8" * 64,
            "logical_agent_id": "HYPE_TRADER",
            "agent_generation": 1,
            "continuity_nonce": "hype-continuity-g1",
            "symbol": "HYPE-USDT-SWAP",
            "account_id": "hype-paper",
            "attention_request_id": attention.request_id,
            "attention_request_sha256": attention.agent_owned_sha256,
            "attention_document_sha256": hashlib.sha256(
                attention_raw
            ).hexdigest(),
            "received_at": "2026-08-13T00:06:20+00:00",
        }
        write_once_json(
            transport / "attention-decision-receipt.json",
            attention_receipt,
        )
        intent_receipt = {
            "schema_id": (
                "agent-trade-emotion.paper-execution-intent-receipt"
            ),
            "schema_version": "1.0.0",
            "cycle_id": self.cycle_id,
            "intent_sha256": intent.intent_sha256,
            "intent_document_sha256": hashlib.sha256(intent_raw).hexdigest(),
            "received_at": "2026-08-13T00:06:21+00:00",
        }
        write_once_json(
            transport / "paper-execution-intent-receipt.json",
            intent_receipt,
        )
        attention_event = FileAttentionRepository(
            self.root / "attention"
        ).append(
            "HYPE_TRADER",
            event_id="request:hype-attention-direct-1",
            event_type="ATTENTION_REQUEST_SUBMITTED",
            occurred_at="2026-08-13T00:06:20+00:00",
            payload={
                "request": attention.to_dict(),
                "accepted_at": "2026-08-13T00:06:20+00:00",
            },
        )
        after = ledger.append(
            account_id="hype-paper",
            expected_revision=1,
            event_id="intent-direct-1",
            event_type="INTENT_RECORDED",
            occurred_at="2026-08-13T00:06:21+00:00",
            payload={"execution_intent": intent.to_dict()},
        )
        result = {
            "schema_id": "agent_trade_emotion_v331_worker_result",
            "schema_version": "1.0.0",
            "run_id": self.root.name,
            "cycle_id": self.cycle_id,
            "worker_id": "paper-action-v1",
            "status": "COMPLETED",
            "started_at": "2026-08-13T00:06:00+00:00",
            "completed_at": "2026-08-13T00:06:22+00:00",
            "elapsed_seconds": 22,
            "input_refs": task["input_refs"],
            "body_markdown": "Agent committed its own local-paper action.",
        }
        result_raw = canonical_bytes(result) + b"\n"
        (task_path.parent / "result.json").write_bytes(result_raw)
        attention_receipt_raw = (
            transport / "attention-decision-receipt.json"
        ).read_bytes()
        intent_receipt_raw = (
            transport / "paper-execution-intent-receipt.json"
        ).read_bytes()
        execution_receipt: dict[str, object] = {
            "schema_id": PAPER_ACTION_EXECUTION_RECEIPT_SCHEMA_ID,
            "schema_version": "1.0.0",
            "run_id": self.root.name,
            "cycle_id": self.cycle_id,
            "worker_id": "paper-action-v1",
            "worker_contract_identity": (
                "V332_AGENT_DIRECT_LOCAL_PAPER_ACTION_V2"
            ),
            "dispatch_id": dispatch_id,
            "spawn_execution_ref": execution_ref,
            "task_sha256": hashlib.sha256(task_path.read_bytes()).hexdigest(),
            "result_sha256": hashlib.sha256(result_raw).hexdigest(),
            "execution_capability_sha256": task["execution_port"][
                "capability_sha256"
            ],
            "attention_document_sha256": hashlib.sha256(
                attention_raw
            ).hexdigest(),
            "intent_document_sha256": hashlib.sha256(intent_raw).hexdigest(),
            "attention_receipt_sha256": hashlib.sha256(
                attention_receipt_raw
            ).hexdigest(),
            "intent_receipt_sha256": hashlib.sha256(
                intent_receipt_raw
            ).hexdigest(),
            "logical_agent_id": "HYPE_TRADER",
            "attention_owner_revision": attention_event.revision,
            "attention_owner_event_sha256": attention_event.event_sha256,
            "account_id": "hype-paper",
            "ledger_before_revision": 1,
            "ledger_before_head_record_sha256": before.record_sha256,
            "ledger_after_revision": 2,
            "ledger_after_head_record_sha256": after.record_sha256,
            "completed_at": "2026-08-13T00:06:23+00:00",
        }
        self.clock.value = "2026-08-13T00:06:24+00:00"
        return dispatch_id, transport, execution_receipt

    def test_task_is_derived_and_repeated_materialization_is_byte_identical(self) -> None:
        task_path = self.state.materialize_worker_task(
            self.cycle_id, "decision-v1"
        )
        first = task_path.read_bytes()
        task = loads_json_strict(first)
        receipt_path = task_path.parent / "controller-task-receipt.json"
        receipt = loads_json_strict(receipt_path.read_bytes())
        self.assertEqual(
            hashlib.sha256(first).hexdigest(), receipt["task_sha256"]
        )
        self.assertEqual(task["run_id"], self.root.name)
        self.assertEqual(task["experiment_identity"], "5" * 64)
        self.assertEqual(task["schema_version"], "2.0.0")
        self.assertEqual(
            task["result_contract"]["exact_fields"],
            [
                "schema_id",
                "schema_version",
                "run_id",
                "cycle_id",
                "worker_id",
                "status",
                "started_at",
                "completed_at",
                "elapsed_seconds",
                "input_refs",
                "body_markdown",
            ],
        )
        self.assertFalse(
            task["result_contract"]["input_refs"][
                "additional_fields_allowed"
            ]
        )
        self.assertEqual(
            task["result_contract"]["timing"]["frozen_deadline_at"],
            "2026-08-13T00:15:00+00:00",
        )
        self.assertEqual(
            task["timing"],
            {
                "created_at": "2026-08-13T00:05:00+00:00",
                "not_before_at": "2026-08-13T00:00:00+00:00",
                "frozen_deadline_at": "2026-08-13T00:15:00+00:00",
                "hard_stop_seconds": 600,
            },
        )
        self.assertEqual(self.clock.calls, 1)

        self.clock.fail = True
        repeated = self.state.materialize_worker_task(
            self.cycle_id, "decision-v1"
        )
        self.assertEqual(repeated, task_path)
        self.assertEqual(repeated.read_bytes(), first)
        self.assertEqual(self.clock.calls, 1)

    def test_existing_task_without_controller_receipt_is_rejected(self) -> None:
        task_path = self.state.materialize_worker_task(
            self.cycle_id, "decision-v1"
        )
        (task_path.parent / "controller-task-receipt.json").unlink()
        self.clock.fail = True
        with self.assertRaisesRegex(
            ControllerStateError,
            "CONTROLLER_WORKER_TASK_RECEIPT_MISSING_OR_INVALID",
        ):
            self.state.materialize_worker_task(
                self.cycle_id, "decision-v1"
            )

    def test_daily_deep_deadline_is_truncated_to_request_hard_stop(self) -> None:
        task_path = self.state.materialize_worker_task(
            self.cycle_id, "daily-deep-v1"
        )
        task = loads_json_strict(task_path.read_bytes())
        self.assertEqual(
            {
                "created_at": "2026-08-13T00:05:00+00:00",
                "not_before_at": "2026-08-13T00:00:00+00:00",
                "frozen_deadline_at": "2026-08-13T00:15:00+00:00",
                "hard_stop_seconds": 600,
            },
            task["timing"],
        )

    def test_named_legacy_experiment_identity_gets_deterministic_task_digest(self) -> None:
        legacy_root = self.root.parent / "legacy-named-run"
        legacy_root.mkdir()
        shutil.copytree(self.root / "cycles", legacy_root / "cycles")
        binding_path = (
            legacy_root
            / "cycles"
            / self.cycle_id
            / "transport"
            / "run-binding.json"
        )
        binding = loads_json_strict(binding_path.read_bytes())
        binding["run_id"] = legacy_root.name
        binding["experiment_identity"] = "V332_OFFLINE_SYSTEM_FEASIBILITY"
        binding_path.write_bytes(canonical_bytes(binding) + b"\n")
        identity = {
            **self.identity,
            "run_id": legacy_root.name,
            "experiment_identity": "V332_OFFLINE_SYSTEM_FEASIBILITY",
        }
        state = FileControllerState(
            legacy_root,
            **identity,
            clock=CountingClock("2026-08-13T00:05:00+00:00"),
        )
        task = loads_json_strict(
            state.materialize_worker_task(
                self.cycle_id, "decision-v1"
            ).read_bytes()
        )
        self.assertEqual(
            hashlib.sha256(
                b"V332_OFFLINE_SYSTEM_FEASIBILITY"
            ).hexdigest(),
            task["identities"]["experiment_contract_sha256"],
        )

    def test_caller_has_no_identity_deadline_or_write_boundary_parameters(self) -> None:
        with self.assertRaises(TypeError):
            self.state.materialize_worker_task(  # type: ignore[call-arg]
                self.cycle_id,
                "decision-v1",
                run_id="forged-run",
            )

        binding_path = (
            self.root / "cycles" / self.cycle_id / "transport" / "run-binding.json"
        )
        binding = loads_json_strict(binding_path.read_bytes())
        binding["run_id"] = "forged-run"
        binding_path.write_bytes(canonical_bytes(binding) + b"\n")
        with self.assertRaisesRegex(
            ControllerStateError, "CONTROLLER_RUN_BINDING_INVALID"
        ):
            self.state.materialize_worker_task(self.cycle_id, "decision-v1")

    def test_direct_paper_action_requires_execution_receipt_to_complete(self) -> None:
        dispatch_id, _, _ = self._prepare_direct_paper_action()
        admission = self.state.validate_direct_paper_action_submission(
            self.cycle_id, dispatch_id
        )
        self.assertEqual("paper-action-v1", admission["worker_id"])
        self.assertEqual(
            "V332_AGENT_DIRECT_LOCAL_PAPER_ACTION_V2",
            admission["worker_contract_identity"],
        )
        task = loads_json_strict(
            (
                self.root
                / "agents"
                / f"{self.cycle_id}--paper-action-v1"
                / "task.json"
            ).read_bytes()
        )
        port = task["execution_port"]
        self.assertEqual("LOCAL_PAPER_DIRECT", port["mode"])
        self.assertEqual(
            "trade_system.theory_paper_v2.presentation.paper_agent",
            port["module"],
        )
        self.assertEqual("commit_paper_action", port["entrypoint"])
        self.assertEqual(
            "commit_paper_action(*, runtime_root: Path, theory_package: "
            "Path, decision_cycle_id: str)",
            port["call_signature"],
        )
        self.assertEqual(
            str(self.root.resolve()),
            port["argument_sources"]["runtime_root"],
        )
        self.assertEqual(
            self.cycle_id,
            port["argument_sources"]["decision_cycle_id"],
        )
        theory_package = (
            Path(__file__).resolve().parents[1]
            / "theory"
            / "versions"
            / "v3.3.2"
        ).resolve()
        self.assertEqual(
            str(theory_package),
            port["argument_sources"]["theory_package"],
        )
        self.assertEqual([], port["cli"]["caller_supplied_trade_fields"])
        self.assertEqual("PYTHON_MODULE_CLI", port["cli"]["kind"])
        self.assertEqual("python3.12", port["cli"]["executable"])
        self.assertEqual("commit", port["cli"]["subcommand"])
        self.assertEqual(
            [
                "--runtime-root",
                str(self.root.resolve()),
                "--theory-package",
                str(theory_package),
                "commit",
                self.cycle_id,
            ],
            port["cli"]["argv"],
        )
        self.assertEqual(
            admission["execution_capability_sha256"],
            port["capability_sha256"],
        )
        with self.assertRaisesRegex(
            ControllerStateError,
            "CONTROLLER_PAPER_ACTION_EXECUTION_RECEIPT_"
            "MISSING_OR_INVALID",
        ):
            self.state.complete_direct_paper_action(
                self.cycle_id, dispatch_id
            )

    def test_direct_paper_action_rejects_attention_owner_head_mismatch(self) -> None:
        dispatch_id, transport, execution_receipt = (
            self._prepare_direct_paper_action()
        )
        execution_receipt["attention_owner_event_sha256"] = "f" * 64
        write_once_json(
            transport / PAPER_ACTION_EXECUTION_RECEIPT_NAME,
            execution_receipt,
        )
        with self.assertRaisesRegex(
            ControllerStateError,
            "CONTROLLER_PAPER_ACTION_ATTENTION_OWNER_INVALID",
        ):
            self.state.complete_direct_paper_action(
                self.cycle_id, dispatch_id
            )

    def test_direct_paper_action_rejects_tampered_execution_receipt(self) -> None:
        dispatch_id, transport, execution_receipt = (
            self._prepare_direct_paper_action()
        )
        execution_receipt["ledger_after_revision"] = 3
        write_once_json(
            transport / PAPER_ACTION_EXECUTION_RECEIPT_NAME,
            execution_receipt,
        )
        with self.assertRaisesRegex(
            ControllerStateError,
            "CONTROLLER_PAPER_ACTION_LEDGER_OWNER_INVALID",
        ):
            self.state.complete_direct_paper_action(
                self.cycle_id, dispatch_id
            )

    def test_direct_paper_action_replays_owner_facts_and_completes(self) -> None:
        dispatch_id, transport, execution_receipt = (
            self._prepare_direct_paper_action()
        )
        write_once_json(
            transport / PAPER_ACTION_EXECUTION_RECEIPT_NAME,
            execution_receipt,
        )
        completed = self.state.complete_direct_paper_action(
            self.cycle_id, dispatch_id
        )
        self.assertEqual("COMPLETED", completed["status"])
        self.assertEqual(
            execution_receipt["result_sha256"],
            completed["output_sha256"],
        )
        self.clock.fail = True
        repeated = self.state.complete_direct_paper_action(
            self.cycle_id, dispatch_id
        )
        self.assertEqual(completed, repeated)


if __name__ == "__main__":
    unittest.main()
