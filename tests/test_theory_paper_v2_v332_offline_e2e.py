from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import hashlib
import tempfile
import unittest

from tests.test_theory_paper_v2_v332_hype_data import _json, _seal, _seal_core
from trade_system.theory_paper_v2.application.market_cycle.agent_session import (
    AgentSessionService,
)
from trade_system.theory_paper_v2.application.market_cycle.attention import (
    AttentionService,
)
from trade_system.theory_paper_v2.application.market_cycle.paper import (
    PaperTradingError,
    PaperTradingService,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    loads_json_strict,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AgentRegistry,
    AttentionRequest,
)
from trade_system.theory_paper_v2.domain.market_cycle.contracts import CycleRequest
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperCommandV1,
    PaperCostModelV1,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_authority import (
    SealedCyclePaperDecisionAuthority,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.repository import (
    FileCycleRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.projections import (
    WorkbenchProjectionService,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.runtime import (
    RUN_MANIFEST_RELATIVE_PATH,
    RUN_MANIFEST_SCHEMA_ID,
    RUN_MANIFEST_SCHEMA_VERSION,
    V332_RUNTIME_CONTRACT_IDENTITY,
    FrozenRunManifest,
    build_market_cycle_runtime,
    current_implementation_identity,
    initialize_run_identity_seal,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_CONTRACT_IDENTITY,
    HYPE_OKX_DATA_PROFILE,
    build_hype_data_profile_service,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_transport import (
    ORDER_BOOK_PATH,
)
from trade_system.theory_paper_v2.infrastructure.market_data.paper_evidence import (
    AdmittedAssetSlicePaperMarketEvidence,
    PaperAssetEvidenceBinding,
)
from trade_system.theory_paper_v2.presentation.market_workbench import (
    load_hype_data_slices,
)


_ROOT = Path(__file__).resolve().parents[1]
_V332_PACKAGE = _ROOT / "theory" / "versions" / "v3.3.2"
_DECISION_BYTES = (
    b"ACTION=LONG_REFERENCE\n"
    b"POSITION=paper-only 2 contracts; protective actions remain Agent-owned.\n"
)
_DECISION_SHA = hashlib.sha256(_DECISION_BYTES).hexdigest()


class _FixedRuntimeClock:
    def __call__(self) -> str:
        return "2026-08-13T12:00:15+00:00"

    def monotonic_ns(self) -> int:
        return 1


def _dispatch_decision_worker(runtime: object, cycle_id: str) -> None:
    """Create the existing controller task envelope for one scripted Agent fixture."""

    runtime_root = runtime.runtime_root
    request_path = runtime_root / "cycles" / cycle_id / "transport" / "agent-request.json"
    request_raw = request_path.read_bytes()
    request = loads_json_strict(request_raw)
    packet = request["packet"]
    created_at = "2026-08-13T12:00:15+00:00"
    budget = packet["time_budget_seconds"]
    deadline_at = (
        datetime.fromisoformat(created_at) + timedelta(seconds=budget)
    ).isoformat()
    task_path = runtime_root / "agents" / f"{cycle_id}--decision-v1" / "task.json"
    task_path.parent.mkdir(parents=True)
    task = {
        "schema_id": "agent_trade_emotion_v331_worker_task",
        "schema_version": "1.0.0",
        "worker_contract_identity": "V331_AGENT_FIRST_DECISION_READABLE_V1",
        "run_id": runtime.run_manifest.run_id,
        "cycle_id": cycle_id,
        "worker_id": "decision-v1",
        "task_kind": "DECISION",
        "stage": "INPUT_SEALED",
        "identities": {
            "agent_contract_identity": runtime.run_manifest.contract_identity,
            "implementation_sha256": runtime.run_manifest.implementation_sha256,
            "run_manifest_sha256": runtime.run_manifest.initial_open_raw_sha256,
            "theory_manifest_sha256": runtime.run_manifest.theory_manifest_sha256,
            "experiment_contract_sha256": "0" * 64,
        },
        "experiment_identity": runtime.run_manifest.experiment_identity,
        "timing": {
            "created_at": created_at,
            "not_before_at": created_at,
            "frozen_deadline_at": deadline_at,
            "hard_stop_seconds": budget,
        },
        "input_refs": [
            {
                "role": "agent_request_and_non_authoritative_calculations",
                "path": str(request_path.resolve(strict=True)),
                "sha256": hashlib.sha256(request_raw).hexdigest(),
                "available_at": packet["input_snapshot"]["sealed_at"],
            }
        ],
        "write_boundary": {
            "worker_root": str(task_path.parent.resolve()),
            "events_path": str((task_path.parent / "events.jsonl").resolve()),
            "result_path": str((task_path.parent / "result.json").resolve()),
            "worker_may_write_only": ["events.jsonl", "result.json"],
        },
    }
    task_path.write_bytes(canonical_bytes(task) + b"\n")
    prepared = runtime.service.controller_prepare_worker(
        cycle_id, "decision-v1", task_path
    )
    dispatch_id = prepared["dispatch_id"]
    runtime.service.controller_mark_worker_spawn_requested(
        cycle_id, "decision-v1", dispatch_id
    )
    runtime.service.controller_acknowledge_worker_spawn(
        cycle_id,
        "decision-v1",
        dispatch_id,
        "scripted-agent:v332-offline-e2e",
    )


def _deliver_and_complete_decision(runtime: object, cycle_id: str) -> None:
    _dispatch_decision_worker(runtime, cycle_id)
    runtime.service.deliver_agent_decision(cycle_id, _DECISION_BYTES)
    task_path = runtime.runtime_root / "agents" / f"{cycle_id}--decision-v1" / "task.json"
    task = loads_json_strict(task_path.read_bytes())
    delivery_path = (
        runtime.runtime_root
        / "cycles"
        / cycle_id
        / "transport"
        / "agent-delivery.json"
    )
    delivery = loads_json_strict(delivery_path.read_bytes())
    result = {
        "schema_id": "agent_trade_emotion_v331_worker_result",
        "schema_version": "1.0.0",
        "run_id": runtime.run_manifest.run_id,
        "cycle_id": cycle_id,
        "worker_id": "decision-v1",
        "status": "COMPLETED",
        "started_at": task["timing"]["created_at"],
        "completed_at": delivery["delivered_at"],
        "elapsed_seconds": 0,
        "input_refs": [
            {field: item[field] for field in ("role", "path", "sha256")}
            for item in task["input_refs"]
        ],
        "body_markdown": delivery["decision_text"],
    }
    (task_path.parent / "result.json").write_bytes(canonical_bytes(result) + b"\n")
    dispatch = runtime.service.controller_recover_worker(cycle_id, "decision-v1")
    runtime.service.controller_complete_worker(
        cycle_id,
        "decision-v1",
        dispatch["dispatch_id"],
        hashlib.sha256(delivery_path.read_bytes()).hexdigest(),
    )


def _seal_execution_book(store: FileRawCaptureStore, *, cycle_id: str) -> None:
    _seal_core(store, cycle_id=cycle_id)
    _seal(
        store,
        cycle_id=cycle_id,
        capture_id="order-book",
        component_id="ORDER_BOOK",
        path=ORDER_BOOK_PATH,
        query={"instId": "HYPE-USDT-SWAP", "sz": "20"},
        body=_json(
            {
                "code": "0",
                "msg": "",
                "data": [
                    {
                        "asks": [["43.13", "10", "0", "1"]],
                        "bids": [["43.12", "8", "0", "1"]],
                        "ts": "1786622465000",
                        "seqId": "101",
                        "prevSeqId": "100",
                    }
                ],
            }
        ),
        start_offset=65,
    )


class V332OfflineEndToEndTests(unittest.TestCase):
    def test_hype_data_two_agents_admission_gated_accounts_and_workbench_replay(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime_root = root / "v332-offline-runtime"
            runtime_root.mkdir()
            raw_store = FileRawCaptureStore(runtime_root)
            cycle_id = "v332-offline-hype-cycle"
            profile_service = build_hype_data_profile_service(raw_store=raw_store)
            manifest_document = {
                "schema_id": RUN_MANIFEST_SCHEMA_ID,
                "schema_version": RUN_MANIFEST_SCHEMA_VERSION,
                "run_id": runtime_root.name,
                "theory_manifest_sha256": V332_THEORY_IDENTITY.manifest_digest,
                "implementation_sha256": current_implementation_identity(),
                "contract_identity": V332_RUNTIME_CONTRACT_IDENTITY,
                "market_contract_identity": HYPE_OKX_CONTRACT_IDENTITY,
                "experiment_identity": "V332_OFFLINE_SYSTEM_FEASIBILITY",
                "status": "OPEN",
            }
            manifest_raw = canonical_bytes(manifest_document) + b"\n"
            manifest_path = runtime_root / RUN_MANIFEST_RELATIVE_PATH
            manifest_path.parent.mkdir(parents=True)
            manifest_path.write_bytes(manifest_raw)
            initialize_run_identity_seal(
                runtime_root,
                FrozenRunManifest(
                    run_id=runtime_root.name,
                    theory_manifest_sha256=V332_THEORY_IDENTITY.manifest_digest,
                    implementation_sha256=manifest_document["implementation_sha256"],
                    contract_identity=V332_RUNTIME_CONTRACT_IDENTITY,
                    market_contract_identity=HYPE_OKX_CONTRACT_IDENTITY,
                    experiment_identity=manifest_document["experiment_identity"],
                    status="OPEN",
                    raw_sha256=hashlib.sha256(manifest_raw).hexdigest(),
                ),
            )
            runtime = build_market_cycle_runtime(
                runtime_root=runtime_root,
                theory_package=_V332_PACKAGE,
                expected_theory_identity=V332_THEORY_IDENTITY,
                clock=_FixedRuntimeClock(),
            )
            request = CycleRequest(
                request_id="v332-offline-request",
                cycle_id=cycle_id,
                requested_at="2026-08-13T12:00:00+00:00",
                venue_id="OKX",
                instrument_id="HYPE-USDT-SWAP",
                contract_identity=HYPE_OKX_CONTRACT_IDENTITY,
                analysis_profile="COLD",
                data_profile=HYPE_OKX_DATA_PROFILE.market_data_profile,
                outcome_horizon_seconds=900,
                outcome_tolerance_seconds=30,
                lawful_actions=(
                    "LONG_REFERENCE",
                    "SHORT_REFERENCE",
                    "WAIT",
                    "OTHER_INFORMATION_ACTION",
                ),
                theory_identity=V332_THEORY_IDENTITY,
            )
            runtime.service.create(request)
            _seal_core(raw_store, cycle_id=cycle_id)
            input_result = runtime.service.run_next(cycle_id)
            self.assertEqual(input_result.state.stage, "INPUT_SEALED")
            snapshot = runtime.repository.load_artifact(cycle_id, "InputSnapshot")
            data_slice = profile_service.replay(
                HYPE_OKX_DATA_PROFILE.profile_id,
                cycle_id=cycle_id,
            ).data_slice
            self.assertIsNotNone(data_slice)
            self.assertEqual(snapshot["theory_identity"], V332_THEORY_IDENTITY.to_dict())
            self.assertEqual(snapshot["instrument_id"], "HYPE-USDT-SWAP")
            pending = runtime.service.run_next(cycle_id)
            self.assertFalse(pending.changed)
            self.assertEqual(pending.pending_reason, "AGENT_DELIVERY_PENDING")
            self.assertTrue(
                (runtime_root / "cycles" / cycle_id / "transport" / "agent-request.json").is_file()
            )
            _deliver_and_complete_decision(runtime, cycle_id)
            analyzed = runtime.service.run_next(cycle_id)
            self.assertEqual(analyzed.state.stage, "ANALYZED")
            plan_sealed = runtime.service.run_next(cycle_id)
            self.assertEqual(plan_sealed.state.stage, "PLAN_SEALED")
            hypothesis = runtime.repository.load_artifact(cycle_id, "HypothesisRecord")
            self.assertEqual(hypothesis["agent_decision_sha256"], _DECISION_SHA)

            execution_cycle_id = "v332-offline-hype-execution-slice"
            _seal_execution_book(raw_store, cycle_id=execution_cycle_id)

            attention_repository = FileAttentionRepository(root / "attention")
            sessions = AgentSessionService(attention_repository)
            attention = AttentionService(attention_repository)
            for logical_agent_id, symbol in (
                ("HYPE_TRADER", "HYPE-USDT-SWAP"),
                ("SNDK_TRADER", "SNDK-USDT-SWAP"),
            ):
                sessions.register(
                    AgentRegistry(
                        logical_agent_id=logical_agent_id,
                        symbol=symbol,
                        generation=1,
                        continuity_nonce=f"ctx-{logical_agent_id.casefold()}-g1",
                        physical_task_id=f"task-{logical_agent_id.casefold()}-g1",
                        status="ACTIVE",
                        registered_at="2026-08-13T12:00:00+00:00",
                    )
                )
                attention.submit_request(
                    AttentionRequest(
                        request_id=f"wake-{logical_agent_id.casefold()}-001",
                        logical_agent_id=logical_agent_id,
                        agent_generation=1,
                        continuity_nonce=f"ctx-{logical_agent_id.casefold()}-g1",
                        symbol=symbol,
                        mode="WAKE_AFTER",
                        issued_at="2026-08-13T12:00:01+00:00",
                        continue_until=None,
                        earliest_wake_at="2026-08-13T12:05:00+00:00",
                        latest_useful_at="2026-08-13T12:10:00+00:00",
                        reason_summary="Agent selected a bounded re-check window.",
                        requested_focus="Re-check the Agent-owned path and risk boundary.",
                        hypothesis_or_episode_ref=(
                            cycle_id
                            if logical_agent_id == "HYPE_TRADER"
                            else "sndk-profile-not-admitted"
                        ),
                        position_and_open_order_ref=f"paper-{logical_agent_id.casefold()}",
                        data_cursor=(
                            data_slice.data_cursor
                            if logical_agent_id == "HYPE_TRADER" and data_slice is not None
                            else "sndk-data-not-admitted"
                        ),
                    )
                )

            paper_ledger = FilePaperLedger(root / "paper")
            cost_model = PaperCostModelV1(
                model_id="bounded-public-paper-v1",
                maker_fee_bps="2",
                taker_fee_bps="4",
                market_impact_bps="2",
                funding_status="UNKNOWN",
                borrow_status="UNKNOWN",
            )
            decision_authority = SealedCyclePaperDecisionAuthority(
                sessions=sessions,
                attention=attention,
                cycle_repository=runtime.repository,
                agent_cycle_bindings={"HYPE_TRADER": (cycle_id,)},
            )
            market_evidence = AdmittedAssetSlicePaperMarketEvidence(
                profiles=profile_service,
                bindings=(
                    PaperAssetEvidenceBinding(
                        symbol="HYPE-USDT-SWAP",
                        profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
                        cycle_ids=(cycle_id, execution_cycle_id),
                    ),
                ),
            )
            paper = PaperTradingService(
                paper_ledger,
                cost_models=(cost_model,),
                decision_authority=decision_authority,
                market_evidence=market_evidence,
                carry_evidence=market_evidence,
            )
            hype_instrument_spec = market_evidence.latest_instrument_spec(
                "HYPE-USDT-SWAP",
                "LINEAR_PERP",
                available_by="2026-08-13T12:00:20+00:00",
            )
            self.assertIsNotNone(hype_instrument_spec)
            paper.open_account(
                account_id="hype-paper",
                account_mode="LINEAR_PERP",
                owner_logical_agent_id="HYPE_TRADER",
                base_currency="USDT",
                permitted_symbol="HYPE-USDT-SWAP",
                max_leverage="3",
                initial_balance="10000",
                opened_at="2026-08-13T12:00:20+00:00",
                instrument_spec=hype_instrument_spec,
            )
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_LINEAR_PERP_INSTRUMENT_SPEC_REQUIRED"
            ):
                paper.open_account(
                    account_id="sndk-paper",
                    account_mode="LINEAR_PERP",
                    owner_logical_agent_id="SNDK_TRADER",
                    base_currency="USDT",
                    permitted_symbol="SNDK-USDT-SWAP",
                    max_leverage="3",
                    initial_balance="10000",
                    opened_at="2026-08-13T12:00:20+00:00",
                )

            hype = paper.submit(
                PaperCommandV1(
                    command_id="hype-open-long",
                    account_id="hype-paper",
                    logical_agent_id="HYPE_TRADER",
                    agent_generation=1,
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
                    submitted_at="2026-08-13T12:01:00+00:00",
                    expires_at=None,
                    cost_model_id=cost_model.model_id,
                )
            )
            execution_quote = market_evidence.latest_order_book_slice(
                "HYPE-USDT-SWAP"
            )
            self.assertIsNotNone(execution_quote)
            assert execution_quote is not None
            hype = paper.observe(
                account_id="hype-paper",
                expected_account_version=hype.version,
                market=execution_quote,
            )
            with self.assertRaisesRegex(
                PaperTradingError, "PAPER_ACCOUNT_NOT_FOUND"
            ):
                paper.submit(
                    PaperCommandV1(
                        command_id="sndk-limit-long-not-admitted",
                        account_id="sndk-paper",
                        logical_agent_id="SNDK_TRADER",
                        agent_generation=1,
                        decision_sha256=_DECISION_SHA,
                        expected_account_version=1,
                        symbol="SNDK-USDT-SWAP",
                        command_type="LIMIT",
                        side="BUY",
                        quantity="1",
                        limit_price="100",
                        trigger_price=None,
                        target_order_id=None,
                        reduce_only=False,
                        time_in_force="GTC",
                        submitted_at="2026-08-13T12:01:00+00:00",
                        expires_at=None,
                        cost_model_id=cost_model.model_id,
                    )
            )
            self.assertEqual(hype.positions[0].symbol, "HYPE-USDT-SWAP")
            self.assertEqual(
                hype.instrument_spec.parameter_status, "OBSERVED_RAW_BOUND"
            )
            self.assertEqual(paper_ledger.load_records("sndk-paper"), ())

            projector = WorkbenchProjectionService(
                attention_repository=attention_repository,
                paper_ledger=paper_ledger,
                cycle_repository=runtime.repository,
                valuation_market_evidence=market_evidence,
            )
            first = projector.build(
                logical_agent_ids=("HYPE_TRADER", "SNDK_TRADER"),
                account_ids=("hype-paper",),
                data_slices=(data_slice,),
                cycle_ids=(cycle_id,),
            ).to_dict()
            restarted = WorkbenchProjectionService(
                attention_repository=FileAttentionRepository(root / "attention"),
                paper_ledger=FilePaperLedger(root / "paper"),
                cycle_repository=FileCycleRepository(
                    runtime_root / "cycles",
                    raw_capture_verifier=FileRawCaptureStore(runtime_root),
                ),
                valuation_market_evidence=AdmittedAssetSlicePaperMarketEvidence(
                    profiles=build_hype_data_profile_service(
                        raw_store=FileRawCaptureStore(runtime_root)
                    ),
                    bindings=(
                        PaperAssetEvidenceBinding(
                            symbol="HYPE-USDT-SWAP",
                            profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
                            cycle_ids=(cycle_id, execution_cycle_id),
                        ),
                    ),
                ),
            ).build(
                logical_agent_ids=("HYPE_TRADER", "SNDK_TRADER"),
                account_ids=("hype-paper",),
                data_slices=load_hype_data_slices(
                    runtime_root=runtime_root,
                    cycle_ids=(cycle_id,),
                ),
                cycle_ids=(cycle_id,),
            ).to_dict()
            self.assertEqual(first, restarted)
            self.assertEqual(first["portfolio"]["account_count"], 1)
            self.assertEqual(
                first["paper_accounts"][0]["valuation"]["mark"], "43.125"
            )
            self.assertEqual(
                first["paper_accounts"][0]["cost_effect"]["coverage_status"],
                "INCOMPLETE_UNKNOWN_CARRY_COSTS",
            )
            self.assertEqual(
                tuple(first["portfolio"]["symbols"]),
                ("HYPE-USDT-SWAP",),
            )
            self.assertEqual(first["data_coverage"][0]["profile_id"], HYPE_OKX_DATA_PROFILE.profile_id)
            self.assertEqual(
                {item["logical_agent_id"] for item in first["agent_states"]},
                {"HYPE_TRADER", "SNDK_TRADER"},
            )
            self.assertEqual(
                {
                    item["event_type"]
                    for item in first["timeline"]["items"]
                    if item["owner"] == "market_cycle"
                },
                {"InputSnapshot", "HypothesisRecord", "BehaviorPlan"},
            )


if __name__ == "__main__":
    unittest.main()
