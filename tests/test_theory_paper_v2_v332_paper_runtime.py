from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from datetime import datetime, timedelta
import hashlib
import inspect
import tempfile
import unittest
from unittest.mock import patch

from tests.test_theory_paper_v2_v332_experiment_runtime import (
    _V332_PACKAGE,
    _policy,
)
from tests.test_theory_paper_v2_v332_hype_data import (
    _BASE,
    _candles_body,
    _instrument_body,
    _json,
    _mark_body,
    _ms,
    _seal,
    _seal_core,
    _server_body,
)
from tests.test_theory_paper_v2_v332_offline_e2e import (
    _DECISION_BYTES,
    _DECISION_SHA,
    _FixedRuntimeClock,
    _seal_execution_book,
    _v332_request,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    loads_json_strict,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AttentionRequest,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperBracketV1,
    PaperCommandV1,
    PaperExecutionIntentV1,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_runtime import (
    V332AgentPaperActionPort,
    V332HypePaperRuntime,
    V332PaperRuntimeError,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_decision_mailbox import (
    LocalAttentionDecisionMailbox,
)
from trade_system.theory_paper_v2.application.market_cycle.attention import (
    AttentionService,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_intent_mailbox import (
    LocalPaperExecutionIntentMailbox,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.runtime import (
    build_market_cycle_runtime,
    initialize_v332_run,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.controller_state import (
    ControllerStateError,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_INSTRUMENT_ID,
    HYPE_OKX_PROFILE_ID,
    build_hype_data_profile_service,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_transport import (
    CLOSED_CANDLES_15M_PATH,
    INSTRUMENT_PATH,
    MARK_PRICE_PATH,
    SERVER_TIME_PATH,
    FUNDING_RATE_HISTORY_PATH,
    ORDER_BOOK_PATH,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)
from trade_system.theory_paper_v2.v32_durable_json import write_once_json


class V332HypePaperRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.runtime_root = Path(self.temporary.name) / "v332-paper-runtime"
        self.setup_cycle_id = f"{self.runtime_root.name}.paper-setup"
        policy = replace(
            _policy(self.runtime_root.name),
            starts_at="2026-08-13T12:00:00Z",
        )
        initialize_v332_run(
            self.runtime_root,
            theory_package=_V332_PACKAGE,
            experiment_policy=policy,
        )
        self.clock = _FixedRuntimeClock()
        self.runtime = build_market_cycle_runtime(
            runtime_root=self.runtime_root,
            theory_package=_V332_PACKAGE,
            expected_theory_identity=V332_THEORY_IDENTITY,
            clock=self.clock,
        )
        self.clock.current = "2026-08-13T12:00:11.500000+00:00"
        self.raw_store = FileRawCaptureStore(self.runtime_root)
        _seal_core(self.raw_store, cycle_id=self.setup_cycle_id)
        self.paper = V332HypePaperRuntime(
            self.runtime,
            setup_cycle_id=self.setup_cycle_id,
        )

    def _setup_account(self):
        return self.paper.setup(
            physical_task_id="scripted-agent:v332-offline-decision-v1",
            continuity_nonce="hype-paper-agent-continuity-g1",
        )

    def _seal_post_account_core(self, cycle_id: str) -> None:
        """Capture the four independent public routes after account setup."""

        server_offset = 12
        instrument_offset = 15
        mark_offset = 18
        candles_offset = 21
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="server-time",
            component_id="SERVER_TIME",
            path=SERVER_TIME_PATH,
            query={},
            body=_server_body(),
            start_offset=server_offset,
        )
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="instrument",
            component_id="INSTRUMENT",
            path=INSTRUMENT_PATH,
            query={"instId": HYPE_OKX_INSTRUMENT_ID, "instType": "SWAP"},
            body=_instrument_body(),
            start_offset=instrument_offset,
        )
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="mark-price",
            component_id="MARK_PRICE",
            path=MARK_PRICE_PATH,
            query={"instId": HYPE_OKX_INSTRUMENT_ID, "instType": "SWAP"},
            body=_mark_body(),
            start_offset=mark_offset,
        )
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="closed-candles-15m",
            component_id="CLOSED_CANDLES_15M",
            path=CLOSED_CANDLES_15M_PATH,
            query={
                "after": _ms(_BASE),
                "bar": "15m",
                "instId": HYPE_OKX_INSTRUMENT_ID,
                "limit": "96",
            },
            body=_candles_body(),
            start_offset=candles_offset,
        )

    def _prepare_decision_worker_result(
        self, cycle_id: str
    ) -> tuple[dict[str, object], Path, dict[str, object]]:
        request = replace(
            _v332_request(cycle_id),
            requested_at="2026-08-13T12:00:11.750000+00:00",
        )
        self.runtime.service.create(request)
        self._seal_post_account_core(cycle_id)
        self.clock.current = "2026-08-13T12:00:24+00:00"
        self.assertEqual(
            "INPUT_SEALED",
            self.runtime.service.run_next(cycle_id).state.stage,
        )
        self.assertEqual(
            "AGENT_DELIVERY_PENDING",
            self.runtime.service.run_next(cycle_id).pending_reason,
        )
        prepared = dict(
            self.runtime.service.controller_prepare_worker(
                cycle_id, "decision-v1"
            )
        )
        dispatch_id = str(prepared["dispatch_id"])
        self.runtime.service.controller_mark_worker_spawn_requested(
            cycle_id, "decision-v1", dispatch_id
        )
        self.runtime.service.controller_acknowledge_worker_spawn(
            cycle_id,
            "decision-v1",
            dispatch_id,
            "scripted-agent:v332-result-contract",
        )
        task_path = Path(str(prepared["task_path"]))
        task = dict(loads_json_strict(task_path.read_bytes()))
        return prepared, task_path, task

    def _decision_result(
        self,
        cycle_id: str,
        task: dict[str, object],
    ) -> dict[str, object]:
        refs = task["input_refs"]
        assert isinstance(refs, list)
        return {
            "schema_id": "agent_trade_emotion_v331_worker_result",
            "schema_version": "1.0.0",
            "run_id": self.runtime.run_manifest.run_id,
            "cycle_id": cycle_id,
            "worker_id": "decision-v1",
            "status": "COMPLETED",
            "started_at": task["timing"]["created_at"],
            "completed_at": "2026-08-13T12:00:24.100000+00:00",
            "elapsed_seconds": 0,
            "input_refs": [
                {
                    field: item[field]
                    for field in ("role", "path", "sha256", "available_at")
                }
                for item in refs
            ],
            "body_markdown": _DECISION_BYTES.decode("utf-8"),
        }

    def _seal_decision(
        self,
        cycle_id: str = "hype-decision-001",
        *,
        seal_plan: bool = True,
        bind_attention: bool = True,
    ) -> str:
        request = replace(
            _v332_request(cycle_id),
            requested_at="2026-08-13T12:00:11.750000+00:00",
        )
        self.runtime.service.create(request)
        self._seal_post_account_core(cycle_id)
        self.clock.current = "2026-08-13T12:00:24+00:00"
        self.assertEqual(
            self.runtime.service.run_next(cycle_id).state.stage,
            "INPUT_SEALED",
        )
        pending = self.runtime.service.run_next(cycle_id)
        self.assertFalse(pending.changed)
        self.assertEqual(pending.pending_reason, "AGENT_DELIVERY_PENDING")
        prepared = self.runtime.service.controller_prepare_worker(
            cycle_id, "decision-v1"
        )
        dispatch_id = prepared["dispatch_id"]
        self.runtime.service.controller_mark_worker_spawn_requested(
            cycle_id, "decision-v1", dispatch_id
        )
        self.runtime.service.controller_acknowledge_worker_spawn(
            cycle_id,
            "decision-v1",
            dispatch_id,
            "scripted-agent:v332-offline-decision-v1",
        )
        task_path = Path(prepared["task_path"])
        task = loads_json_strict(task_path.read_bytes())
        result = {
            "schema_id": "agent_trade_emotion_v331_worker_result",
            "schema_version": "1.0.0",
            "run_id": self.runtime.run_manifest.run_id,
            "cycle_id": cycle_id,
            "worker_id": "decision-v1",
            "status": "COMPLETED",
            "started_at": task["timing"]["created_at"],
            "completed_at": "2026-08-13T12:00:24.100000+00:00",
            "elapsed_seconds": 0,
            "input_refs": [
                {field: item[field] for field in ("role", "path", "sha256")}
                for item in task["input_refs"]
            ],
            "body_markdown": _DECISION_BYTES.decode("utf-8"),
        }
        (task_path.parent / "result.json").write_bytes(
            canonical_bytes(result) + b"\n"
        )
        self.clock.current = "2026-08-13T12:00:24.200000+00:00"
        self.assertEqual(
            "CREATED",
            self.runtime.service.deliver_agent_decision(
                cycle_id, _DECISION_BYTES
            ),
        )
        delivery_path = (
            self.runtime_root
            / "cycles"
            / cycle_id
            / "transport"
            / "agent-delivery.json"
        )
        delivery = loads_json_strict(delivery_path.read_bytes())
        self.runtime.service.controller_complete_worker(
            cycle_id,
            "decision-v1",
            dispatch_id,
            hashlib.sha256(delivery_path.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            self.runtime.service.run_next(cycle_id).state.stage,
            "ANALYZED",
        )
        if seal_plan:
            self.assertEqual(
                self.runtime.service.run_next(cycle_id).state.stage,
                "PLAN_SEALED",
            )
        data_slice = build_hype_data_profile_service(
            raw_store=self.raw_store
        ).replay(HYPE_OKX_PROFILE_ID, cycle_id=cycle_id).data_slice
        self.assertIsNotNone(data_slice)
        assert data_slice is not None
        if seal_plan:
            self.clock.current = "2026-08-13T12:00:25+00:00"
            attention_mailbox = LocalAttentionDecisionMailbox(
                self.runtime_root / "cycles",
                cycle_repository=self.runtime.repository,
                attention=AttentionService(
                    FileAttentionRepository(self.runtime_root / "attention")
                ),
                clock=lambda: "2026-08-13T12:00:25.250000+00:00",
            )
            issued_attention = self.paper._issue_attention_decision_request(
                attention_mailbox,
                decision_cycle_id=cycle_id,
                valid_until="2026-08-13T12:01:01+00:00",
            )
            if not bind_attention:
                return cycle_id
            write_once_json(
                attention_mailbox.decision_path(cycle_id),
                AttentionRequest(
                request_id=f"{cycle_id}-attention",
                logical_agent_id=self.paper.logical_agent_id,
                agent_generation=1,
                continuity_nonce="hype-paper-agent-continuity-g1",
                symbol="HYPE-USDT-SWAP",
                mode="WAKE_AFTER",
                issued_at="2026-08-13T12:00:25+00:00",
                continue_until=None,
                earliest_wake_at="2026-08-13T12:00:30+00:00",
                latest_useful_at="2026-08-13T12:01:00+00:00",
                reason_summary="Re-check the exact sealed HYPE decision.",
                requested_focus="Paper transition and bounded risk.",
                hypothesis_or_episode_ref=cycle_id,
                position_and_open_order_ref=self.paper.account_id,
                data_cursor=data_slice.data_cursor,
                supersedes=issued_attention.document["required_supersedes"],
                ).to_dict(),
            )
            self.paper._receive_and_bind_attention(
                attention_mailbox, decision_cycle_id=cycle_id
            )
        return cycle_id

    def _intent(
        self, cycle_id: str, *, intent_request_sha256: str
    ) -> PaperExecutionIntentV1:
        request = loads_json_strict(
            (
                self.runtime_root
                / "cycles"
                / cycle_id
                / "transport"
                / "agent-request.json"
            ).read_bytes()
        )
        paper_context = request["packet"]["paper_context"]
        command = PaperCommandV1(
            command_id="hype-intent-open-001",
            account_id=self.paper.account_id,
            logical_agent_id=self.paper.logical_agent_id,
            agent_generation=1,
            decision_cycle_id=cycle_id,
            decision_sha256=_DECISION_SHA,
            expected_account_version=1,
            symbol="HYPE-USDT-SWAP",
            command_type="MARKET",
            side="BUY",
            quantity="2",
            limit_price=None,
            trigger_price=None,
            target_order_id=None,
            reduce_only=False,
            time_in_force="GTC",
            submitted_at="2026-08-13T12:00:26+00:00",
            expires_at=None,
            cost_model_id="v332-pilot-modeled-costs-v1",
        )
        return PaperExecutionIntentV1(
            intent_id=command.command_id,
            execution_intent_request_sha256=intent_request_sha256,
            decision_request_sha256=request["packet_sha256"],
            paper_context_sha256=paper_context["paper_context_sha256"],
            ledger_head_record_sha256=paper_context["ledger_head"][
                "record_sha256"
            ],
            decision_cycle_id=cycle_id,
            decision_sha256=_DECISION_SHA,
            account_id=self.paper.account_id,
            logical_agent_id=self.paper.logical_agent_id,
            agent_generation=1,
            expected_account_version=1,
            symbol="HYPE-USDT-SWAP",
            authored_at="2026-08-13T12:00:26+00:00",
            valid_until="2026-08-13T12:01:00+00:00",
            action="OPEN",
            episode_id="hype-episode-001",
            transition_id="hype-transition-001",
            tranche_id="hype-tranche-001",
            role="TACTICAL",
            pre_state={"signed_quantity": "0"},
            target_state={"signed_quantity": "2"},
            position_delta={"signed_quantity_change": "2"},
            evidence_delta="The sealed HYPE path activated the bounded probe.",
            activation="Exact decision and paper head remain valid.",
            hard_invalidation="The Agent cancels or the risk boundary fails.",
            risk_budget={
                "maximum_loss": "50",
                "notional_cap": "1000",
                "max_observed_drawdown": "500",
            },
            command=command,
        )

    def _mailbox(self) -> LocalPaperExecutionIntentMailbox:
        return LocalPaperExecutionIntentMailbox(
            self.runtime_root / "cycles",
            clock=lambda: "2026-08-13T12:00:27+00:00",
        )

    def _short_bracket_intent(
        self,
        cycle_id: str,
        *,
        intent_request_sha256: str,
        stop_price: str = "43.125",
        maximum_loss: str = "50",
    ) -> PaperExecutionIntentV1:
        base = self._intent(
            cycle_id, intent_request_sha256=intent_request_sha256
        )
        assert base.command is not None
        common = {
            "account_id": base.account_id,
            "logical_agent_id": base.logical_agent_id,
            "agent_generation": base.agent_generation,
            "decision_cycle_id": base.decision_cycle_id,
            "decision_sha256": base.decision_sha256,
            "expected_account_version": base.expected_account_version,
            "symbol": base.symbol,
            "submitted_at": base.authored_at,
            "expires_at": None,
            "cost_model_id": base.command.cost_model_id,
        }
        entry = PaperCommandV1(
            command_id="hype-short-bracket-001",
            command_type="LIMIT",
            side="SELL",
            quantity="2",
            limit_price="43.1",
            trigger_price=None,
            target_order_id=None,
            reduce_only=False,
            time_in_force="GTC",
            **common,
        )
        stop = PaperCommandV1(
            command_id="hype-short-bracket-stop-001",
            command_type="STOP_LOSS",
            side="BUY",
            quantity="2",
            limit_price=None,
            trigger_price=stop_price,
            target_order_id=None,
            reduce_only=True,
            time_in_force="GTC",
            **common,
        )
        target = PaperCommandV1(
            command_id="hype-short-bracket-target-001",
            command_type="TAKE_PROFIT",
            side="BUY",
            quantity="2",
            limit_price=None,
            trigger_price="43",
            target_order_id=None,
            reduce_only=True,
            time_in_force="GTC",
            **common,
        )
        bracket = PaperBracketV1(
            bracket_id=entry.command_id,
            entry=entry,
            protective_stop=stop,
            take_profits=(target,),
        )
        return replace(
            base,
            intent_id=entry.command_id,
            transition_id="hype-short-bracket-transition-001",
            tranche_id="hype-short-bracket-tranche-001",
            target_state={"signed_quantity": "-2"},
            position_delta={"signed_quantity_change": "-2"},
            risk_budget={
                "maximum_loss": maximum_loss,
                "notional_cap": "1000",
                "max_observed_drawdown": "500",
            },
            command=entry,
            bracket=bracket,
            wire_schema_version="1.3.0",
        )

    def _issue_intent_request(self, cycle_id: str):
        self.clock.current = "2026-08-13T12:00:25.500000+00:00"
        mailbox = self._mailbox()
        issued = self.paper._issue_execution_intent_request(
            mailbox,
            decision_cycle_id=cycle_id,
            valid_until="2026-08-13T12:01:01+00:00",
        )
        return mailbox, issued

    @staticmethod
    def _write_intent(
        mailbox: LocalPaperExecutionIntentMailbox,
        intent: PaperExecutionIntentV1,
    ) -> None:
        write_once_json(
            mailbox.intent_path(intent.decision_cycle_id), intent.to_dict()
        )

    def _prepare_direct_paper_action(
        self,
        *,
        intent_transform=lambda value: value,
    ):
        self._setup_account()
        cycle_id = self._seal_decision(seal_plan=False)
        self.assertEqual(
            "PLAN_SEALED",
            self.runtime.service.run_next(cycle_id).state.stage,
        )
        prepared = self.paper.materialize_paper_action_worker(
            decision_cycle_id=cycle_id
        )
        dispatch_id = prepared["dispatch_id"]
        self.runtime.service.controller_mark_worker_spawn_requested(
            cycle_id, "paper-action-v1", dispatch_id
        )
        execution_ref = "scripted-agent:v332-offline-decision-v1"
        self.runtime.service.controller_acknowledge_worker_spawn(
            cycle_id, "paper-action-v1", dispatch_id, execution_ref
        )
        task_path = Path(prepared["task_path"])
        task = loads_json_strict(task_path.read_bytes())

        data_slice = build_hype_data_profile_service(
            raw_store=self.raw_store
        ).replay(HYPE_OKX_PROFILE_ID, cycle_id=cycle_id).data_slice
        assert data_slice is not None
        attention_mailbox = LocalAttentionDecisionMailbox(
            self.runtime_root / "cycles",
            cycle_repository=self.runtime.repository,
            attention=AttentionService(
                FileAttentionRepository(self.runtime_root / "attention")
            ),
            clock=lambda: "2026-08-13T12:00:27+00:00",
        )
        write_once_json(
            attention_mailbox.decision_path(cycle_id),
            AttentionRequest(
                request_id="hype-attention-worker-001",
                logical_agent_id=self.paper.logical_agent_id,
                agent_generation=1,
                continuity_nonce="hype-paper-agent-continuity-g1",
                symbol=HYPE_OKX_INSTRUMENT_ID,
                mode="WAKE_AFTER",
                issued_at="2026-08-13T12:00:26+00:00",
                continue_until=None,
                earliest_wake_at="2026-08-13T12:00:30+00:00",
                latest_useful_at="2026-08-13T12:01:00+00:00",
                reason_summary="Re-check paper action after this bounded probe.",
                requested_focus="Position, costs, and invalidation.",
                hypothesis_or_episode_ref=cycle_id,
                position_and_open_order_ref=self.paper.account_id,
                data_cursor=data_slice.data_cursor,
            ).to_dict(),
        )
        intent_mailbox = self._mailbox()
        issued = loads_json_strict(
            intent_mailbox.intent_request_path(cycle_id).read_bytes()
        )
        intent = self._intent(
            cycle_id,
            intent_request_sha256=hashlib.sha256(
                canonical_bytes(issued) + b"\n"
            ).hexdigest(),
        )
        self._write_intent(intent_mailbox, intent_transform(intent))
        result = {
            "schema_id": "agent_trade_emotion_v331_worker_result",
            "schema_version": "1.0.0",
            "run_id": self.runtime.run_manifest.run_id,
            "cycle_id": cycle_id,
            "worker_id": "paper-action-v1",
            "status": "COMPLETED",
            "started_at": task["timing"]["created_at"],
            "completed_at": "2026-08-13T12:00:28+00:00",
            "elapsed_seconds": 2,
            "input_refs": [
                {field: item[field] for field in ("role", "path", "sha256")}
                for item in task["input_refs"]
            ],
            "body_markdown": "Agent authored both sealed paper sidecars.",
        }
        result_raw = canonical_bytes(result) + b"\n"
        (task_path.parent / "result.json").write_bytes(result_raw)
        return cycle_id, prepared, task, intent_mailbox, execution_ref

    def test_setup_is_after_admitted_slice_and_has_no_external_order_surface(self) -> None:
        before = self.paper.status()
        self.assertIsNone(before["account"])
        self.assertIsNone(before["agent_registry"])

        account = self.paper.setup(
            physical_task_id="scripted-agent:v332-offline-decision-v1",
            continuity_nonce="hype-paper-agent-continuity-g1",
            registered_at="2000-01-01T00:00:00Z",
            opened_at="2000-01-01T00:00:00Z",
        )
        self.assertEqual(self.clock.current, account.last_fact_at)
        self.assertEqual(account.account_mode, "LINEAR_PERP")
        self.assertEqual(
            account.instrument_spec.parameter_status, "OBSERVED_RAW_BOUND"
        )
        status = self.paper.status()
        self.assertFalse(status["external_orders_supported"])
        self.assertFalse(self.paper.external_orders_supported)
        self.assertEqual(status["ledger_revision"], 1)
        self.assertEqual(
            status["agent_registry"]["logical_agent_id"],
            "HYPE_CAPABILITY_TRADER",
        )
        self.assertEqual(
            {"decision_cycle_id"},
            set(
                inspect.signature(
                    V332AgentPaperActionPort(self.paper).commit_paper_action
                ).parameters
            ),
        )
        for removed in (
            "issue_attention_decision_request",
            "receive_and_bind_attention",
            "issue_execution_intent_request",
            "receive_and_submit_intent",
            "observe_latest",
            "advance_funding",
        ):
            self.assertFalse(hasattr(self.paper, removed), removed)
        forbidden = {
            "approve",
            "action",
            "side",
            "quantity",
            "price",
            "account_id",
            "valid_until",
            "mailbox",
            "path",
            "execution_ref",
            "override",
        }
        self.assertTrue(
            forbidden.isdisjoint(
                inspect.signature(
                    V332AgentPaperActionPort(self.paper).commit_paper_action
                ).parameters
            )
        )

    def test_exact_attention_intent_and_admitted_quote_close_the_local_loop(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision()
        mailbox, issued = self._issue_intent_request(cycle_id)
        intent = self._intent(
            cycle_id, intent_request_sha256=issued.request_sha256
        )
        self._write_intent(mailbox, intent)

        submitted = self.paper._receive_and_submit_intent(
            mailbox,
            decision_cycle_id=cycle_id,
        )
        self.assertEqual(submitted.orders[0].state, "OPEN")
        self.assertEqual(self.paper.status()["ledger_revision"], 3)

        execution_cycle = "hype-execution-quote-001"
        _seal_execution_book(self.raw_store, cycle_id=execution_cycle)
        observed = self.paper._observe_latest(
            cycle_id=execution_cycle,
            granularity="QUOTE",
        )
        self.assertEqual(observed.orders[0].state, "FILLED")
        self.assertEqual(observed.positions[0].quantity, "2")
        self.assertGreater(len(self.paper.status()["ledger_head_record_sha256"]), 0)

    def test_extra_worker_result_field_is_rejected_before_delivery(self) -> None:
        self._setup_account()
        cycle_id = "hype-result-extra-field"
        _, task_path, task = self._prepare_decision_worker_result(cycle_id)
        invalid = {
            **self._decision_result(cycle_id, task),
            "task_kind": "DECISION",
        }
        (task_path.parent / "result.json").write_bytes(
            canonical_bytes(invalid) + b"\n"
        )
        delivery_path = (
            self.runtime_root
            / "cycles"
            / cycle_id
            / "transport"
            / "agent-delivery.json"
        )

        with self.assertRaisesRegex(
            ControllerStateError, "CONTROLLER_WORKER_RESULT_INVALID"
        ):
            self.runtime.service.deliver_worker_result(
                cycle_id, "decision-v1"
            )
        self.assertFalse(delivery_path.exists())

    def test_valid_worker_result_is_admitted_then_delivered_and_completed(self) -> None:
        self._setup_account()
        cycle_id = "hype-result-admitted"
        prepared, task_path, task = self._prepare_decision_worker_result(
            cycle_id
        )
        result = self._decision_result(cycle_id, task)
        (task_path.parent / "result.json").write_bytes(
            canonical_bytes(result) + b"\n"
        )
        self.clock.current = "2026-08-13T12:00:24.200000+00:00"

        delivered = self.runtime.service.deliver_worker_result(
            cycle_id, "decision-v1"
        )
        self.assertEqual("CREATED", delivered["delivery_status"])
        self.assertNotIn(
            "body_markdown", delivered["result_admission"]
        )
        self.assertEqual(
            hashlib.sha256(_DECISION_BYTES).hexdigest(),
            delivered["result_admission"]["body_sha256"],
        )
        delivery_path = (
            self.runtime_root
            / "cycles"
            / cycle_id
            / "transport"
            / "agent-delivery.json"
        )
        delivery = loads_json_strict(delivery_path.read_bytes())
        self.assertEqual(
            _DECISION_BYTES.decode("utf-8"), delivery["decision_text"]
        )
        completed = self.runtime.service.controller_complete_worker(
            cycle_id,
            "decision-v1",
            str(prepared["dispatch_id"]),
            hashlib.sha256(delivery_path.read_bytes()).hexdigest(),
        )
        self.assertEqual("COMPLETED", completed["status"])

    def test_paper_actions_require_the_actual_controller_worker_identity(self) -> None:
        self.paper.setup(
            physical_task_id="caller-supplied-but-not-dispatched-agent",
            continuity_nonce="hype-paper-agent-continuity-g1",
        )
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "DECISION_WORKER_IDENTITY_MISMATCH"
        ):
            self._seal_decision("hype-decision-wrong-worker")
        self.assertEqual(self.paper.status()["ledger_revision"], 1)

    def test_wait_intent_is_durable_without_creating_an_order(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision()
        mailbox, issued = self._issue_intent_request(cycle_id)
        executable = self._intent(
            cycle_id, intent_request_sha256=issued.request_sha256
        )
        wait = replace(
            executable,
            intent_id="hype-intent-wait-001",
            action="WAIT",
            transition_id="hype-transition-wait-001",
            tranche_id=None,
            role="CASH_FLAT",
            target_state={"signed_quantity": "0"},
            position_delta={"signed_quantity_change": "0"},
            command=None,
        )
        self._write_intent(mailbox, wait)

        recorded = self.paper._receive_and_submit_intent(
            mailbox, decision_cycle_id=cycle_id
        )

        self.assertEqual(2, recorded.version)
        self.assertEqual((), recorded.orders)
        self.assertEqual((), recorded.positions)
        self.assertEqual((), recorded.applied_command_ids)
        self.assertEqual(2, self.paper.status()["ledger_revision"])
        self.assertEqual(
            recorded,
            self.paper._receive_and_submit_intent(
                mailbox, decision_cycle_id=cycle_id
            ),
        )

    def test_intent_request_is_not_issued_before_behavior_plan_is_sealed(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision(seal_plan=False)
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "PLAN_NOT_SEALED"
        ):
            self._issue_intent_request(cycle_id)
        self.assertFalse(
            self._mailbox().intent_request_path(cycle_id).exists()
        )

    def test_policy_risk_cap_rejects_before_ledger_mutation(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision()
        mailbox, issued = self._issue_intent_request(cycle_id)
        intent = replace(
            self._intent(
                cycle_id, intent_request_sha256=issued.request_sha256
            ),
            risk_budget={
                "maximum_loss": "101",
                "notional_cap": "1000",
                "max_observed_drawdown": "500",
            },
        )
        self._write_intent(mailbox, intent)
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "RISK_POLICY_EXCEEDED"
        ):
            self.paper._receive_and_submit_intent(
                mailbox,
                decision_cycle_id=cycle_id,
            )
        self.assertEqual(self.paper.status()["ledger_revision"], 1)

    def test_recomputed_notional_and_unbounded_short_reject_before_mutation(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision()
        mailbox, issued = self._issue_intent_request(cycle_id)
        too_small = replace(
            self._intent(cycle_id, intent_request_sha256=issued.request_sha256),
            risk_budget={
                "maximum_loss": "50",
                "notional_cap": "1",
                "max_observed_drawdown": "500",
            },
        )
        self._write_intent(mailbox, too_small)
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "RECOMPUTED_NOTIONAL_CAP_EXCEEDED"
        ):
            self.paper._receive_and_submit_intent(
                mailbox, decision_cycle_id=cycle_id
            )
        self.assertEqual(1, self.paper.status()["ledger_revision"])

        short_cycle = self._seal_decision("hype-decision-short-risk")
        short_mailbox, short_issued = self._issue_intent_request(short_cycle)
        long_intent = self._intent(
            short_cycle, intent_request_sha256=short_issued.request_sha256
        )
        assert long_intent.command is not None
        short_command = replace(
            long_intent.command,
            command_id="hype-intent-short-001",
            decision_cycle_id=short_cycle,
            side="SELL",
            submitted_at="2026-08-13T12:00:26+00:00",
        )
        short = replace(
            long_intent,
            intent_id=short_command.command_id,
            decision_cycle_id=short_cycle,
            transition_id="hype-transition-short-001",
            tranche_id="hype-tranche-short-001",
            target_state={"signed_quantity": "-2"},
            position_delta={"signed_quantity_change": "-2"},
            command=short_command,
        )
        self._write_intent(short_mailbox, short)
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "UNBOUNDED_SHORT_RISK_FORBIDDEN"
        ):
            self.paper._receive_and_submit_intent(
                short_mailbox, decision_cycle_id=short_cycle
            )
        self.assertEqual(1, self.paper.status()["ledger_revision"])

    def test_linear_perp_short_bracket_is_atomic_held_and_forward_only(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision("hype-short-bracket-runtime")
        mailbox, issued = self._issue_intent_request(cycle_id)
        intent = self._short_bracket_intent(
            cycle_id, intent_request_sha256=issued.request_sha256
        )
        self._write_intent(mailbox, intent)

        accepted = self.paper._receive_and_submit_intent(
            mailbox, decision_cycle_id=cycle_id
        )
        self.assertEqual(
            ["OPEN", "HELD", "HELD"],
            [item.state for item in accepted.orders],
        )
        self.assertEqual(
            [item.command_id for item in intent.bracket.commands],
            list(accepted.applied_command_ids),
        )

        entry_cycle = "hype-short-bracket-entry-quote"
        _seal_execution_book(self.raw_store, cycle_id=entry_cycle)
        entry_filled = self.paper._observe_latest(
            cycle_id=entry_cycle, granularity="QUOTE"
        )
        self.assertEqual("-2", entry_filled.positions[0].quantity)
        self.assertEqual(
            ["FILLED", "OPEN", "OPEN"],
            [item.state for item in entry_filled.orders],
        )

        forward_cycle = "hype-short-bracket-forward-stop-quote"
        _seal_core(self.raw_store, cycle_id=forward_cycle)
        _seal(
            self.raw_store,
            cycle_id=forward_cycle,
            capture_id="order-book",
            component_id="ORDER_BOOK",
            path=ORDER_BOOK_PATH,
            query={"instId": HYPE_OKX_INSTRUMENT_ID, "sz": "20"},
            body=_json(
                {
                    "code": "0",
                    "msg": "",
                    "data": [
                        {
                            "asks": [["43.13", "10", "0", "1"]],
                            "bids": [["43.12", "8", "0", "1"]],
                            "ts": _ms(_BASE + timedelta(seconds=70)),
                            "seqId": "102",
                            "prevSeqId": "101",
                        }
                    ],
                }
            ),
            start_offset=70,
        )
        stopped = self.paper._observe_latest(
            cycle_id=forward_cycle, granularity="QUOTE"
        )
        self.assertEqual("0", stopped.positions[0].quantity)
        self.assertEqual(
            ["FILLED", "FILLED", "CANCELLED"],
            [item.state for item in stopped.orders],
        )

    def test_short_bracket_modeled_loss_over_policy_is_zero_write(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision("hype-short-bracket-over-policy")
        mailbox, issued = self._issue_intent_request(cycle_id)
        intent = self._short_bracket_intent(
            cycle_id,
            intent_request_sha256=issued.request_sha256,
            stop_price="600",
            maximum_loss="100",
        )
        self._write_intent(mailbox, intent)

        with self.assertRaisesRegex(
            V332PaperRuntimeError,
            "BRACKET_MODELED_LOSS_CAP_EXCEEDED",
        ):
            self.paper._receive_and_submit_intent(
                mailbox, decision_cycle_id=cycle_id
            )
        self.assertEqual(1, self.paper.status()["ledger_revision"])

    def test_action_window_rejects_request_and_receipt_at_outcome_hard_stop(self) -> None:
        self._setup_account()
        cycle_id = self._seal_decision()
        plan = self.runtime.repository.load_artifact(cycle_id, "BehaviorPlan")
        mailbox = self._mailbox()
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "ACTION_WINDOW_EXCEEDS_HARD_STOP"
        ):
            self.paper._issue_execution_intent_request(
                mailbox,
                decision_cycle_id=cycle_id,
                valid_until=(
                    datetime.fromisoformat(plan["outcome_due_at"])
                    + timedelta(seconds=1)
                ).isoformat(),
            )
        self.assertFalse(mailbox.intent_request_path(cycle_id).exists())

        mailbox, issued = self._issue_intent_request(cycle_id)
        self._write_intent(
            mailbox,
            self._intent(
                cycle_id, intent_request_sha256=issued.request_sha256
            ),
        )
        self.clock.current = plan["outcome_due_at"]
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "ACTION_WINDOW_EXPIRED"
        ):
            self.paper._receive_and_submit_intent(
                mailbox, decision_cycle_id=cycle_id
            )
        self.assertFalse(mailbox.receipt_path(cycle_id).exists())
        self.assertEqual(1, self.paper.status()["ledger_revision"])

    def test_sidecar_issuance_owns_time_and_retry_reuses_sealed_time(self) -> None:
        self.assertNotIn(
            "issued_at",
            inspect.signature(
                self.paper._issue_attention_decision_request
            ).parameters,
        )
        self.assertNotIn(
            "issued_at",
            inspect.signature(
                self.paper._issue_execution_intent_request
            ).parameters,
        )
        self._setup_account()
        cycle_id = self._seal_decision(seal_plan=False)
        self.assertEqual(
            "PLAN_SEALED",
            self.runtime.service.run_next(cycle_id).state.stage,
        )

        attention_mailbox = LocalAttentionDecisionMailbox(
            self.runtime_root / "cycles",
            cycle_repository=self.runtime.repository,
            attention=AttentionService(
                FileAttentionRepository(self.runtime_root / "attention")
            ),
            clock=lambda: "2026-08-13T12:00:27+00:00",
        )
        self.clock.current = "2026-08-13T12:00:25+00:00"
        trusted_now = self.runtime.controller_state.trusted_now
        with patch.object(
            self.runtime.controller_state,
            "trusted_now",
            side_effect=trusted_now,
        ) as attention_clock:
            first_attention = self.paper._issue_attention_decision_request(
                attention_mailbox,
                decision_cycle_id=cycle_id,
                valid_until="2026-08-13T12:01:01+00:00",
            )
        self.assertEqual(1, attention_clock.call_count)
        self.assertEqual(
            "2026-08-13T12:00:25+00:00",
            first_attention.document["issued_at"],
        )

        self.clock.current = "2026-08-13T12:00:25.250000+00:00"
        trusted_now = self.runtime.controller_state.trusted_now
        with patch.object(
            self.runtime.controller_state,
            "trusted_now",
            side_effect=trusted_now,
        ) as attention_retry_clock:
            retried_attention = self.paper._issue_attention_decision_request(
                attention_mailbox,
                decision_cycle_id=cycle_id,
                valid_until="2026-08-13T12:01:01+00:00",
            )
        self.assertEqual(1, attention_retry_clock.call_count)
        self.assertEqual(first_attention, retried_attention)

        self.clock.current = "2026-08-13T12:00:25.500000+00:00"
        intent_mailbox = self._mailbox()
        trusted_now = self.runtime.controller_state.trusted_now
        with patch.object(
            self.runtime.controller_state,
            "trusted_now",
            side_effect=trusted_now,
        ) as intent_clock:
            first_intent = self.paper._issue_execution_intent_request(
                intent_mailbox,
                decision_cycle_id=cycle_id,
                valid_until="2026-08-13T12:01:01+00:00",
            )
        self.assertEqual(1, intent_clock.call_count)
        self.assertEqual(
            "2026-08-13T12:00:25.500000+00:00",
            first_intent.document["issued_at"],
        )

        self.clock.current = "2026-08-13T12:00:25.750000+00:00"
        trusted_now = self.runtime.controller_state.trusted_now
        with patch.object(
            self.runtime.controller_state,
            "trusted_now",
            side_effect=trusted_now,
        ) as retry_clock:
            retried_intent = self.paper._issue_execution_intent_request(
                intent_mailbox,
                decision_cycle_id=cycle_id,
                valid_until="2026-08-13T12:01:01+00:00",
            )
        self.assertEqual(1, retry_clock.call_count)
        self.assertEqual(first_intent, retried_intent)

    def test_paper_action_worker_has_exact_sidecar_boundary_and_same_agent(self) -> None:
        cycle_id, prepared, task, intent_mailbox, execution_ref = (
            self._prepare_direct_paper_action()
        )
        dispatch_id = prepared["dispatch_id"]
        task_path = Path(prepared["task_path"])
        expected_allowed = {
            str((task_path.parent / "events.jsonl").resolve()),
            str((task_path.parent / "result.json").resolve()),
            str(
                (
                    self.runtime_root
                    / "cycles"
                    / cycle_id
                    / "transport"
                    / "attention-decision.json"
                ).resolve()
            ),
            str(intent_mailbox.intent_path(cycle_id).resolve()),
            str(
                (
                    self.runtime_root
                    / "cycles"
                    / cycle_id
                    / "transport"
                    / "paper-action-execution-receipt.json"
                ).resolve()
            ),
        }
        self.assertEqual(
            expected_allowed,
            set(task["write_boundary"]["worker_may_write_only"]),
        )
        self.clock.current = "2026-08-13T12:00:28.500000+00:00"
        with patch.object(
            self.runtime.controller_state,
            "complete_direct_paper_action",
            side_effect=RuntimeError("simulated post-receipt crash"),
        ):
            with self.assertRaisesRegex(
                V332PaperRuntimeError, "ACTION_COMPLETION_FAILED"
            ):
                V332AgentPaperActionPort(self.paper).commit_paper_action(
                    decision_cycle_id=cycle_id
                )
        completed = V332AgentPaperActionPort(
            self.paper
        ).commit_paper_action(
            decision_cycle_id=cycle_id,
        )
        self.assertEqual("COMPLETED", completed["status"])
        self.assertEqual(execution_ref, completed["spawn_execution_ref"])
        execution_receipt = loads_json_strict(
            (
                self.runtime_root
                / "cycles"
                / cycle_id
                / "transport"
                / "paper-action-execution-receipt.json"
            ).read_bytes()
        )
        self.assertEqual(dispatch_id, execution_receipt["dispatch_id"])
        self.assertEqual(
            self.paper.status()["ledger_head_record_sha256"],
            execution_receipt["ledger_after_head_record_sha256"],
        )
        self.assertEqual(
            completed,
            V332AgentPaperActionPort(self.paper).commit_paper_action(
                decision_cycle_id=cycle_id
            ),
        )

    def test_direct_risk_rejection_does_not_mutate_fact_owners(self) -> None:
        def excessive_risk(intent):
            return replace(
                intent,
                risk_budget={
                    **intent.risk_budget,
                    "maximum_loss": "101",
                },
            )

        cycle_id, _, _, _, _ = self._prepare_direct_paper_action(
            intent_transform=excessive_risk
        )
        self.clock.current = "2026-08-13T12:00:28.500000+00:00"
        with self.assertRaisesRegex(
            V332PaperRuntimeError, "RISK_POLICY_EXCEEDED"
        ):
            V332AgentPaperActionPort(self.paper).commit_paper_action(
                decision_cycle_id=cycle_id
            )
        status = self.paper.status()
        self.assertEqual(1, status["ledger_revision"])
        self.assertEqual([], status["attention_request_ids"])

    def test_direct_recovers_owner_facts_without_receipt_after_deadline(self) -> None:
        cycle_id, _, _, _, _ = self._prepare_direct_paper_action()
        execution_receipt = (
            self.runtime_root
            / "cycles"
            / cycle_id
            / "transport"
            / "paper-action-execution-receipt.json"
        )
        self.clock.current = "2026-08-13T12:00:28.500000+00:00"
        with patch(
            (
                "trade_system.theory_paper_v2.infrastructure.market_cycle."
                "paper_runtime.write_once_json"
            ),
            side_effect=CanonicalContractError("simulated receipt crash"),
        ):
            with self.assertRaisesRegex(
                V332PaperRuntimeError,
                "ACTION_EXECUTION_RECEIPT_FAILED",
            ):
                V332AgentPaperActionPort(self.paper).commit_paper_action(
                    decision_cycle_id=cycle_id
                )
        self.assertFalse(execution_receipt.exists())
        committed_status = self.paper.status()
        self.assertGreater(committed_status["ledger_revision"], 1)
        self.assertEqual(
            ["hype-attention-worker-001"],
            committed_status["attention_request_ids"],
        )

        plan = self.runtime.repository.load_artifact(
            cycle_id, "BehaviorPlan"
        )
        self.clock.current = (
            datetime.fromisoformat(plan["outcome_due_at"])
            + timedelta(seconds=1)
        ).isoformat()
        completed = V332AgentPaperActionPort(
            self.paper
        ).commit_paper_action(decision_cycle_id=cycle_id)
        self.assertEqual("COMPLETED", completed["status"])
        self.assertEqual(committed_status, self.paper.status())
        receipt = loads_json_strict(execution_receipt.read_bytes())
        self.assertLess(
            datetime.fromisoformat(receipt["completed_at"]),
            datetime.fromisoformat(plan["outcome_due_at"]),
        )
        self.assertEqual(
            completed,
            V332AgentPaperActionPort(self.paper).commit_paper_action(
                decision_cycle_id=cycle_id
            ),
        )

    def test_runtime_funding_uses_admitted_slice_and_is_idempotent(self) -> None:
        account = self._setup_account()
        cycle_id = "hype-funding-runtime-001"
        self._seal_post_account_core(cycle_id)
        rows = [
            {
                "instType": "SWAP",
                "instId": HYPE_OKX_INSTRUMENT_ID,
                "fundingRate": "0.0001",
                "fundingTime": _ms(moment),
                "realizedRate": "0.0001",
            }
            for moment in (
                datetime.fromisoformat(account.last_fact_at)
                - timedelta(seconds=1),
                datetime.fromisoformat(account.last_fact_at)
                + timedelta(seconds=2),
            )
        ]
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="funding-rate-history",
            component_id="FUNDING_RATE_HISTORY",
            path=FUNDING_RATE_HISTORY_PATH,
            query={"instId": HYPE_OKX_INSTRUMENT_ID, "limit": "10"},
            body=_json({"code": "0", "msg": "", "data": rows}),
            start_offset=30,
        )
        coverage_end_at = (
            datetime.fromisoformat(account.last_fact_at) + timedelta(seconds=1)
        ).isoformat()
        first = self.paper._advance_funding(
            cycle_id=cycle_id, coverage_end_at=coverage_end_at
        )
        self.assertEqual("COMPLETE", first.status)
        replay = self.paper._advance_funding(
            cycle_id=cycle_id, coverage_end_at=coverage_end_at
        )
        self.assertEqual("COMPLETE", replay.status)
        self.assertEqual(first.account_version, replay.account_version)


if __name__ == "__main__":
    unittest.main()
