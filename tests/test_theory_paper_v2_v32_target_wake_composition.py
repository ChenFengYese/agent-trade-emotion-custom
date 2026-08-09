from __future__ import annotations

from contextlib import ExitStack
import inspect
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from tests.test_theory_paper_v2_v32_agent_semantic_compiler import _full_fixture
from tests.test_theory_paper_v2_v32_dynamic_store import (
    _writer as _dynamic_writer,
)
from trade_system.theory_paper_v2.application.v32_prospective_runtime import (
    V32ProspectiveRuntimeError,
    initialize_v32_prospective_runtime_v1,
)
from trade_system.theory_paper_v2.domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
    AUTHORITY_SCHEMA_ID,
)
from trade_system.theory_paper_v2.domain.governance.v32_experiment_contract import (
    DIGEST_FIELD as EXPERIMENT_CONTRACT_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.domain.v32_cycle_audit_narrative import (
    build_v32_cycle_audit_policy_v1,
)
from trade_system.theory_paper_v2.domain.v32_agent_lifecycle import (
    AGENT_INPUT_CONTEXT_DIGEST_FIELD,
    AGENT_INPUT_CONTEXT_SCHEMA_ID,
    build_v32_agent_input_context_v1,
    build_v32_embedded_document_binding_v1,
)
from trade_system.theory_paper_v2.domain.v32_current_root_agent_mailbox import (
    CHECKPOINT_DIGEST_FIELD as MAILBOX_CHECKPOINT_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.domain.v32_tick_supervisor import (
    build_v32_analysis_tick_permit,
    build_v32_tick_supervisor_checkpoint,
    open_v32_tick_supervisor_permit,
)
from trade_system.theory_paper_v2.infrastructure.v32_dynamic_store import (
    CHECKPOINT_DIGEST_FIELD as DYNAMIC_CHECKPOINT_DIGEST_FIELD,
    LocalV32DynamicStore,
    STORE_ROOT as DYNAMIC_STORE_ROOT,
)
from trade_system.theory_paper_v2.infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
)
from trade_system.theory_paper_v2.infrastructure.v32_outcome_tick_store import (
    LocalV32OutcomeTickStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_tick_supervisor_store import (
    LocalV32TickSupervisorStore,
)
from trade_system.theory_paper_v2.presentation import (
    v32_target_wake_composition as composition,
)


RUN_ID = "v32-target-wake-test"
CREATED_AT = "2026-08-08T00:00:00Z"
CONTRACT_DIGEST = "b" * 64
AUTHORITY_DIGEST = "a" * 64
TIMEFRAME_DIGEST = "c" * 64
RESEARCH_DIGEST = "4" * 64
OUTCOME_DIGEST = "5" * 64
MAILBOX_BEFORE_DIGEST = "6" * 64
MAILBOX_AFTER_DIGEST = "7" * 64
REQUEST_DIGEST = "8" * 64


class _UnusedMaterial:
    @staticmethod
    def _unexpected(*args, **kwargs):
        del args, kwargs
        raise AssertionError("material port must remain unused before audit gate")

    build_timeframe_context = _unexpected
    build_proposal_packet = _unexpected
    lossless_context_package = _unexpected
    build_authorized_revision_cycle_registry = _unexpected
    build_outcome_schedule_set = _unexpected


class _Clock:
    adapter_id = "V32_TEST_INTERNAL_CLOCK"

    def __call__(self) -> str:
        return "2026-08-08T00:01:00Z"

    def monotonic_ns(self) -> int:
        return 1


class _FixedClock(_Clock):
    def __init__(self, value: str) -> None:
        self.value = value

    def __call__(self) -> str:
        return self.value


class _SequenceClock(_Clock):
    def __init__(self, values: list[str]) -> None:
        self._values = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _policy(run_id: str = RUN_ID) -> dict:
    return build_v32_cycle_audit_policy_v1(
        policy_id="v32-target-wake-test-policy",
        run_scope_id=run_id,
        frozen_at=CREATED_AT,
    )


def _fake_replay(run_root: Path, run_id: str = RUN_ID) -> dict:
    return {
        "full_loader_verified": True,
        "replay_only": True,
        "state_mutation_count": 0,
        "network_request_count": 0,
        "run_root": str(run_root),
        "authority_projection": {
            "authority": {
                "run_id": run_id,
                "recorded_at": CREATED_AT,
            },
            "experiment_contract": {
                EXPERIMENT_CONTRACT_DIGEST_FIELD: CONTRACT_DIGEST,
            },
            "manifest": {},
            "theory_approval": {},
            "authorization_receipt": {},
        },
        "global_source_bindings": {
            "authority": {
                "path": "config/test-authority.json",
                "schema_id": AUTHORITY_SCHEMA_ID,
                "digest_field": AUTHORITY_DIGEST_FIELD,
                "semantic_digest": AUTHORITY_DIGEST,
                "physical_sha256": "d" * 64,
            }
        },
        "cycle_audit_policy": _policy(run_id),
    }


def _active_analysis_boundary() -> tuple[dict, dict, dict]:
    predecessor = build_v32_tick_supervisor_checkpoint(
        run_id=RUN_ID,
        experiment_contract_digest=CONTRACT_DIGEST,
        active_authority_digest=AUTHORITY_DIGEST,
        research_checkpoint_digest=RESEARCH_DIGEST,
        outcome_checkpoint_digest=OUTCOME_DIGEST,
        timeframe_cache_digest=TIMEFRAME_DIGEST,
        created_at=CREATED_AT,
    )
    permit = build_v32_analysis_tick_permit(
        checkpoint=predecessor,
        schedule_sets=[],
        analysis_decision_at="2026-08-08T00:00:01Z",
        issued_at="2026-08-08T00:00:02Z",
        research_checkpoint_digest=RESEARCH_DIGEST,
        outcome_checkpoint_digest=OUTCOME_DIGEST,
        timeframe_cache_digest=TIMEFRAME_DIGEST,
        prior_dynamic_state_digest=None,
    )
    checkpoint = open_v32_tick_supervisor_permit(
        checkpoint=predecessor,
        permit=permit,
        schedule_sets=[],
        updated_at=permit["issued_at"],
    )
    return checkpoint, permit, predecessor


def _pending_request(*, stage: str, status: str) -> dict:
    return {
        "run_id": RUN_ID,
        "cycle_index": 1,
        "stage": stage,
        "stage_status": status,
        "next_action": (
            "CURRENT_ROOT_CODEX_CLAIM"
            if status == "REQUESTED"
            else "CURRENT_ROOT_CODEX_SUBMIT_DELIVERY"
        ),
        "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
        "request": {
            "current_root_agent_mailbox_request_digest": REQUEST_DIGEST
        },
        "claim": None if status == "REQUESTED" else {"claim": "bound"},
    }


def _persist_dynamic_agent_anchor(
    *,
    store: LocalV32DynamicStore,
    checkpoint: dict,
    run_id: str,
    predecessor: dict,
    permit: dict,
    packet: dict,
) -> tuple[dict, dict, dict]:
    current = dict(checkpoint)
    documents = (
        ("supervisor_checkpoint", predecessor),
        ("supervisor_permit", permit),
        ("proposal_packet", packet),
    )
    for index, (role, document) in enumerate(documents, start=1):
        current = dict(
            _dynamic_writer(store).persist_verified_artifact(
                run_id=run_id,
                cycle_index=1,
                role=role,
                relative_ref=(
                    f"{DYNAMIC_STORE_ROOT}/cycles/0001/test/"
                    f"{index:02d}-{role}.json"
                ),
                document=document,
                expected_checkpoint_digest=current[
                    DYNAMIC_CHECKPOINT_DIGEST_FIELD
                ],
                recorded_at="2026-08-07T00:15:20Z",
            )
        )
    packet_binding = next(
        row
        for row in current["artifact_bindings"]
        if row["cycle_index"] == 1 and row["role"] == "proposal_packet"
    )
    public_packet_binding = {
        field: packet_binding[field]
        for field in (
            "relative_ref",
            "schema_id",
            "digest_field",
            "semantic_digest",
            "physical_sha256",
        )
    }
    context = build_v32_agent_input_context_v1(
        agent_stage="PROPOSAL",
        canonical_packet=packet,
        canonical_packet_binding=public_packet_binding,
        created_at="2026-08-07T00:15:30Z",
    )
    current = dict(
        _dynamic_writer(store).persist_verified_artifact(
            run_id=run_id,
            cycle_index=1,
            role="proposal_input",
            relative_ref=(
                f"{DYNAMIC_STORE_ROOT}/cycles/0001/test/"
                "04-proposal_input.json"
            ),
            document=context,
            expected_checkpoint_digest=current[
                DYNAMIC_CHECKPOINT_DIGEST_FIELD
            ],
            recorded_at=context["created_at"],
        )
    )
    input_binding = next(
        row
        for row in current["artifact_bindings"]
        if row["cycle_index"] == 1 and row["role"] == "proposal_input"
    )
    public_input_binding = {
        field: input_binding[field]
        for field in (
            "relative_ref",
            "schema_id",
            "digest_field",
            "semantic_digest",
            "physical_sha256",
        )
    }
    return current, public_input_binding, context


def _prepare_real_proposal_request(
    *,
    project: Path,
    permit_decision_at: str = "2026-08-07T00:15:00Z",
    use_non_owning_request_binding: bool = False,
) -> dict:
    fixture = _full_fixture()
    packet = fixture["proposal_context"]["canonical_packet"]
    run_id = str(packet["run_id"])
    run_root = project / ".runtime" / "theory-paper-v32" / "runs" / run_id
    run_root.mkdir(parents=True)

    dynamic_store = LocalV32DynamicStore(run_root)
    dynamic_initial = dynamic_store.initialize_checkpoint(
        run_id=run_id,
        experiment_contract_digest=CONTRACT_DIGEST,
        active_authority_digest=AUTHORITY_DIGEST,
        created_at="2026-08-07T00:14:00Z",
    )
    outcome_store = LocalV32OutcomeTickStore(run_root)
    outcome_checkpoint = outcome_store.initialize_checkpoint(
        run_id=run_id, created_at="2026-08-07T00:14:00Z"
    )
    predecessor = build_v32_tick_supervisor_checkpoint(
        run_id=run_id,
        experiment_contract_digest=CONTRACT_DIGEST,
        active_authority_digest=AUTHORITY_DIGEST,
        research_checkpoint_digest=dynamic_initial[
            DYNAMIC_CHECKPOINT_DIGEST_FIELD
        ],
        outcome_checkpoint_digest=outcome_checkpoint["checkpoint_digest"],
        timeframe_cache_digest=TIMEFRAME_DIGEST,
        created_at="2026-08-07T00:14:00Z",
    )
    permit = build_v32_analysis_tick_permit(
        checkpoint=predecessor,
        schedule_sets=[],
        analysis_decision_at=permit_decision_at,
        issued_at="2026-08-07T00:15:01Z",
        research_checkpoint_digest=dynamic_initial[
            DYNAMIC_CHECKPOINT_DIGEST_FIELD
        ],
        outcome_checkpoint_digest=outcome_checkpoint["checkpoint_digest"],
        timeframe_cache_digest=TIMEFRAME_DIGEST,
        prior_dynamic_state_digest=None,
    )
    supervisor_store = LocalV32TickSupervisorStore(run_root)
    initialized = supervisor_store.initialize_checkpoint(checkpoint=predecessor)
    opened = supervisor_store.open_permit(
        permit=permit,
        schedule_sets=[],
        expected_checkpoint_digest=initialized[
            "tick_supervisor_checkpoint_digest"
        ],
        opened_at=permit["issued_at"],
    )
    dynamic_open = dynamic_store.open_cycle(
        run_id=run_id,
        cycle_index=1,
        expected_checkpoint_digest=dynamic_initial[
            DYNAMIC_CHECKPOINT_DIGEST_FIELD
        ],
        opened_at=permit["issued_at"],
    )
    dynamic_checkpoint, owning_binding, context = _persist_dynamic_agent_anchor(
        store=dynamic_store,
        checkpoint=dict(dynamic_open),
        run_id=run_id,
        predecessor=predecessor,
        permit=permit,
        packet=packet,
    )
    mailbox = LocalV32CurrentRootAgentMailbox(run_root)
    mailbox_checkpoint = mailbox.initialize_checkpoint(
        mailbox_id=f"mailbox::{run_id}::1",
        run_id=run_id,
        cycle_index=1,
        created_at=context["created_at"],
    )
    queued = mailbox.enqueue_request(
        run_id=run_id,
        cycle_index=1,
        expected_checkpoint_digest=mailbox_checkpoint[
            MAILBOX_CHECKPOINT_DIGEST_FIELD
        ],
        agent_input_context=context,
        agent_input_context_binding=(
            build_v32_embedded_document_binding_v1(
                relative_ref="artifacts/non-owning-proposal-input.json",
                document=context,
                schema_id=AGENT_INPUT_CONTEXT_SCHEMA_ID,
                digest_field=AGENT_INPUT_CONTEXT_DIGEST_FIELD,
            )
            if use_non_owning_request_binding
            else owning_binding
        ),
        reserved_at="2026-08-07T00:15:40Z",
    )
    return {
        "fixture": fixture,
        "context": context,
        "run_id": run_id,
        "run_root": run_root,
        "dynamic_store": dynamic_store,
        "dynamic_checkpoint": dynamic_checkpoint,
        "outcome_store": outcome_store,
        "supervisor_store": supervisor_store,
        "opened": opened,
        "permit": permit,
        "mailbox": mailbox,
        "queued": queued,
        "owning_binding": owning_binding,
    }


def _temporal_agent_mocks(*, entry_kind: str) -> dict:
    checkpoint, permit, predecessor = _active_analysis_boundary()
    supervisor = mock.Mock()
    supervisor.load_checkpoint.return_value = checkpoint
    supervisor.load_permit.return_value = permit
    supervisor.load_checkpoint_by_digest.return_value = predecessor
    outcome = mock.Mock()
    outcome.load_schedule_sets.return_value = []
    mailbox = mock.Mock()
    if entry_kind == "CLAIM":
        pending = _pending_request(stage="PROPOSAL", status="REQUESTED")
        claim = {"claim": "bound"}
        before = {
            "stage_status": "REQUESTED",
            "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
            "request": pending["request"],
            "canonical_packet_original": {},
        }
        after = {
            **before,
            "stage_status": "CLAIMED",
            "checkpoint_digest": MAILBOX_AFTER_DIGEST,
            "claim": claim,
            "lossless_context_package": {},
            "ordered_agent_input_delivery_units": [],
        }
        mailbox.claim_request.return_value = {
            "checkpoint": {
                MAILBOX_CHECKPOINT_DIGEST_FIELD: MAILBOX_AFTER_DIGEST
            },
            "request": pending["request"],
            "claim": claim,
        }
        write = mailbox.claim_request
    else:
        pending = _pending_request(stage="SELECTION", status="CLAIMED")
        before = {
            "stage_status": "CLAIMED",
            "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
            "request": pending["request"],
            "claim": pending["claim"],
        }
        delivery = {"delivery": "bound"}
        receipt = {"receipt": "bound"}
        after = {
            **before,
            "stage_status": "DELIVERED",
            "checkpoint_digest": MAILBOX_AFTER_DIGEST,
            "agent_delivery": delivery,
            "delivery_receipt": receipt,
        }
        mailbox.submit_delivery.return_value = {
            "checkpoint": {
                MAILBOX_CHECKPOINT_DIGEST_FIELD: MAILBOX_AFTER_DIGEST
            },
            "request": pending["request"],
            "claim": pending["claim"],
            "agent_delivery": delivery,
            "delivery_receipt": receipt,
        }
        write = mailbox.submit_delivery
    mailbox.next_pending_request.return_value = pending
    mailbox.load_stage_chain.side_effect = [before, after]
    return {
        "supervisor": supervisor,
        "outcome": outcome,
        "mailbox": mailbox,
        "write": write,
    }


class V32TargetWakeCompositionTests(unittest.TestCase):
    def _assert_temporal_agent_failure(
        self,
        *,
        entry_kind: str,
        clock_values: list[str],
        expected_code: str,
        expected_write_count: int,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            dependencies = _temporal_agent_mocks(entry_kind=entry_kind)
            anchor = {"anchor": "stable"}
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ),
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    return_value=dependencies["supervisor"],
                ),
                mock.patch.object(
                    composition,
                    "LocalV32OutcomeTickStore",
                    return_value=dependencies["outcome"],
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    return_value=dependencies["mailbox"],
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_SequenceClock(clock_values),
                ),
                mock.patch.object(
                    composition,
                    "_verify_target_agent_request_anchor",
                    return_value=anchor,
                ),
                mock.patch.object(
                    composition,
                    "_assert_target_agent_anchor_unchanged",
                    return_value=anchor,
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    expected_code,
                ):
                    if entry_kind == "CLAIM":
                        composition.read_and_claim_v32_target_agent_request_v1(
                            project_root=project,
                            expected_run_id=RUN_ID,
                        )
                    else:
                        composition.submit_v32_target_agent_delivery_v1(
                            project_root=project,
                            expected_run_id=RUN_ID,
                            stage="SELECTION",
                            expected_request_digest=REQUEST_DIGEST,
                            payload_utf8='{"selected":"WAIT"}',
                        )
            self.assertEqual(
                dependencies["write"].call_count, expected_write_count
            )

    def test_public_signature_exposes_no_clock_document_or_adapter_injection(self) -> None:
        signatures = {
            "wake": (
                inspect.signature(composition.run_v32_target_wake_v1),
                ("project_root", "expected_run_id"),
            ),
            "claim": (
                inspect.signature(
                    composition.read_and_claim_v32_target_agent_request_v1
                ),
                ("project_root", "expected_run_id"),
            ),
            "submit": (
                inspect.signature(composition.submit_v32_target_agent_delivery_v1),
                (
                    "project_root",
                    "expected_run_id",
                    "stage",
                    "expected_request_digest",
                    "payload_utf8",
                ),
            ),
        }
        for signature, expected in signatures.values():
            self.assertEqual(tuple(signature.parameters), expected)
            self.assertTrue(
                all(
                    parameter.kind is inspect.Parameter.KEYWORD_ONLY
                    for parameter in signature.parameters.values()
                )
            )
        forbidden = {
            "clock",
            "documents",
            "authority",
            "adapter",
            "transport",
            "wake_runner",
            "analysis_port",
            "outcome_port",
        }
        for signature, _ in signatures.values():
            self.assertFalse(forbidden.intersection(signature.parameters))

    def test_expired_agent_entry_rejects_without_touching_mailbox(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            checkpoint, permit, predecessor = _active_analysis_boundary()
            supervisor = mock.Mock()
            supervisor.load_checkpoint.return_value = checkpoint
            supervisor.load_permit.return_value = permit
            supervisor.load_checkpoint_by_digest.return_value = predecessor
            outcome = mock.Mock()
            outcome.load_schedule_sets.return_value = []
            mailbox_constructor = mock.Mock()
            deadline = "2026-08-08T00:11:01Z"
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ),
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    return_value=supervisor,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32OutcomeTickStore",
                    return_value=outcome,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    mailbox_constructor,
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_FixedClock(deadline),
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    "V32_RUNTIME_ACTIVE_ANALYSIS_AGENT_WINDOW_EXPIRED",
                ):
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project,
                        expected_run_id=RUN_ID,
                    )
            mailbox_constructor.assert_not_called()
            supervisor.fail_closed.assert_not_called()

    def test_pre_cas_deadline_boundary_writes_nothing_for_claim_and_submit(
        self,
    ) -> None:
        deadline = "2026-08-08T00:11:01Z"
        before = "2026-08-08T00:11:00.999999Z"
        for entry_kind in ("CLAIM", "SUBMIT"):
            with self.subTest(entry_kind=entry_kind):
                self._assert_temporal_agent_failure(
                    entry_kind=entry_kind,
                    clock_values=[before, deadline],
                    expected_code=(
                        "V32_RUNTIME_ACTIVE_ANALYSIS_AGENT_WINDOW_EXPIRED"
                    ),
                    expected_write_count=0,
                )

    def test_post_cas_deadline_boundary_quarantines_claim_and_submit(
        self,
    ) -> None:
        deadline = "2026-08-08T00:11:01Z"
        for entry_kind in ("CLAIM", "SUBMIT"):
            with self.subTest(entry_kind=entry_kind):
                self._assert_temporal_agent_failure(
                    entry_kind=entry_kind,
                    clock_values=[
                        "2026-08-08T00:11:00.999998Z",
                        "2026-08-08T00:11:00.999999Z",
                        deadline,
                    ],
                    expected_code=(
                        "V32_TARGET_AGENT_PERSISTED_MAILBOX_"
                        "QUARANTINED_AFTER_WINDOW"
                    ),
                    expected_write_count=1,
                )

    def test_pre_cas_clock_regression_writes_nothing_for_claim_and_submit(
        self,
    ) -> None:
        for entry_kind in ("CLAIM", "SUBMIT"):
            with self.subTest(entry_kind=entry_kind):
                self._assert_temporal_agent_failure(
                    entry_kind=entry_kind,
                    clock_values=[
                        "2026-08-08T00:01:00Z",
                        "2026-08-08T00:00:59Z",
                    ],
                    expected_code="V32_TARGET_AGENT_CLOCK_REGRESSION",
                    expected_write_count=0,
                )

    def test_post_cas_clock_regression_requires_unresolved_replay(
        self,
    ) -> None:
        for entry_kind in ("CLAIM", "SUBMIT"):
            with self.subTest(entry_kind=entry_kind):
                self._assert_temporal_agent_failure(
                    entry_kind=entry_kind,
                    clock_values=[
                        "2026-08-08T00:01:00Z",
                        "2026-08-08T00:01:01Z",
                        "2026-08-08T00:01:00.500000Z",
                    ],
                    expected_code=(
                        "V32_TARGET_AGENT_PERSISTED_POSTCHECK_"
                        "UNRESOLVED_REPLAY_REQUIRED"
                    ),
                    expected_write_count=1,
                )

    def test_claim_and_wake_share_one_per_run_exclusion_guard(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            claim_entered = threading.Event()
            release_claim = threading.Event()
            wake_entered = threading.Event()
            failures: list[BaseException] = []

            def claim_under_guard(**kwargs):
                del kwargs
                claim_entered.set()
                if not release_claim.wait(timeout=2):
                    raise AssertionError("test did not release guarded claim")
                return {"boundary": "claim"}

            def wake_under_guard(**kwargs):
                del kwargs
                wake_entered.set()
                return {"boundary": "wake"}

            def invoke_claim() -> None:
                try:
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project, expected_run_id=RUN_ID
                    )
                except BaseException as exc:  # pragma: no cover - assertion path
                    failures.append(exc)

            def invoke_wake() -> None:
                try:
                    composition.run_v32_target_wake_v1(
                        project_root=project, expected_run_id=RUN_ID
                    )
                except BaseException as exc:  # pragma: no cover - assertion path
                    failures.append(exc)

            with (
                mock.patch.object(
                    composition,
                    "_load_verified_target_context",
                    return_value=(project.resolve(), _fake_replay(run_root), run_root),
                ),
                mock.patch.object(
                    composition,
                    "_read_and_claim_v32_target_agent_request_under_guard",
                    side_effect=claim_under_guard,
                ),
                mock.patch.object(
                    composition,
                    "_run_v32_target_wake_under_guard",
                    side_effect=wake_under_guard,
                ),
            ):
                claim_thread = threading.Thread(target=invoke_claim)
                wake_thread = threading.Thread(target=invoke_wake)
                claim_thread.start()
                self.assertTrue(claim_entered.wait(timeout=1))
                wake_thread.start()
                self.assertFalse(wake_entered.wait(timeout=0.1))
                release_claim.set()
                claim_thread.join(timeout=2)
                wake_thread.join(timeout=2)

            self.assertFalse(claim_thread.is_alive())
            self.assertFalse(wake_thread.is_alive())
            self.assertTrue(wake_entered.is_set())
            self.assertEqual(failures, [])

    def test_target_claim_integrates_real_supervisor_outcome_and_mailbox(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            prepared = _prepare_real_proposal_request(project=project)
            run_id = prepared["run_id"]
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(prepared["run_root"], run_id),
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_SequenceClock(
                        [
                            "2026-08-07T00:15:50Z",
                            "2026-08-07T00:15:51Z",
                            "2026-08-07T00:15:52Z",
                        ]
                    ),
                ),
            ):
                result = composition.read_and_claim_v32_target_agent_request_v1(
                    project_root=project,
                    expected_run_id=run_id,
                )

            pending = prepared["mailbox"].next_pending_request(
                run_id=run_id, cycle_index=1
            )
            self.assertEqual(pending["stage_status"], "CLAIMED")
            self.assertEqual(
                result["request"], prepared["queued"]["request"]
            )
            self.assertEqual(
                result["supervisor_checkpoint_digest"],
                prepared["opened"]["tick_supervisor_checkpoint_digest"],
            )
            self.assertEqual(
                prepared["outcome_store"].load_schedule_sets(run_id=run_id), []
            )
            self.assertEqual(
                result["agent_boundary_at"], "2026-08-07T00:15:51Z"
            )
            self.assertEqual(
                result["agent_boundary_completed_at"],
                "2026-08-07T00:15:52Z",
            )

    def test_real_claim_rejects_packet_decision_stale_to_active_permit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            prepared = _prepare_real_proposal_request(
                project=project,
                permit_decision_at="2026-08-07T00:14:59Z",
            )
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(
                        prepared["run_root"], prepared["run_id"]
                    ),
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_FixedClock("2026-08-07T00:15:50Z"),
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    "V32_TARGET_AGENT_REQUEST_NOT_BOUND_TO_ACTIVE_PERMIT",
                ):
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project,
                        expected_run_id=prepared["run_id"],
                    )
            pending = prepared["mailbox"].next_pending_request(
                run_id=prepared["run_id"], cycle_index=1
            )
            self.assertEqual(pending["stage_status"], "REQUESTED")

    def test_real_claim_rejects_non_owning_dynamic_input_binding(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            prepared = _prepare_real_proposal_request(
                project=project,
                use_non_owning_request_binding=True,
            )
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(
                        prepared["run_root"], prepared["run_id"]
                    ),
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_FixedClock("2026-08-07T00:15:50Z"),
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    "V32_TARGET_AGENT_REQUEST_NOT_BOUND_TO_ACTIVE_PERMIT",
                ):
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project,
                        expected_run_id=prepared["run_id"],
                    )
            pending = prepared["mailbox"].next_pending_request(
                run_id=prepared["run_id"], cycle_index=1
            )
            self.assertEqual(pending["stage_status"], "REQUESTED")

    def test_target_agent_claim_replays_authority_and_binds_active_permit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            supervisor_checkpoint, permit, predecessor = (
                _active_analysis_boundary()
            )
            supervisor = mock.Mock()
            supervisor.load_checkpoint.return_value = supervisor_checkpoint
            supervisor.load_permit.return_value = permit
            supervisor.load_checkpoint_by_digest.return_value = predecessor
            outcome = mock.Mock()
            outcome.load_schedule_sets.return_value = []
            pending = _pending_request(stage="PROPOSAL", status="REQUESTED")
            claim = {"claim": "bound"}
            claimed = {
                "checkpoint": {
                    "current_root_agent_mailbox_checkpoint_digest": (
                        MAILBOX_AFTER_DIGEST
                    )
                },
                "request": pending["request"],
                "claim": claim,
            }
            mailbox = mock.Mock()
            mailbox.next_pending_request.return_value = pending
            mailbox.claim_request.return_value = claimed
            chain_before = {
                "stage_status": "REQUESTED",
                "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
                "request": pending["request"],
                "canonical_packet_original": {"packet": "complete"},
            }
            chain_after = {
                "stage_status": "CLAIMED",
                "checkpoint_digest": MAILBOX_AFTER_DIGEST,
                "request": pending["request"],
                "claim": claim,
                "canonical_packet_original": {"packet": "complete"},
                "lossless_context_package": {"context": "lossless"},
                "ordered_agent_input_delivery_units": [{"unit": 1}],
            }
            mailbox.load_stage_chain.side_effect = [chain_before, chain_after]
            events: list[str] = []
            anchor = {"anchor": "stable"}

            def replay(**kwargs):
                del kwargs
                events.append("authority-replay")
                return _fake_replay(run_root)

            def build_supervisor(*args, **kwargs):
                del args, kwargs
                events.append("supervisor")
                return supervisor

            def build_mailbox(*args, **kwargs):
                del args, kwargs
                events.append("mailbox")
                return mailbox

            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    side_effect=replay,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    side_effect=build_supervisor,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    side_effect=build_mailbox,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32OutcomeTickStore",
                    return_value=outcome,
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_SequenceClock(
                        [
                            "2026-08-08T00:01:00Z",
                            "2026-08-08T00:01:01Z",
                            "2026-08-08T00:01:02Z",
                        ]
                    ),
                ),
                mock.patch.object(
                    composition,
                    "_verify_target_agent_request_anchor",
                    return_value=anchor,
                ),
                mock.patch.object(
                    composition,
                    "_assert_target_agent_anchor_unchanged",
                    return_value=anchor,
                ),
                mock.patch.object(
                    composition, "V32OkxPublicBundleTransport"
                ) as source_transport,
                mock.patch.object(
                    composition, "V32OkxPublicMarkCaptureAdapter"
                ) as outcome_adapter,
            ):
                result = composition.read_and_claim_v32_target_agent_request_v1(
                    project_root=project,
                    expected_run_id=RUN_ID,
                )

            self.assertEqual(events, ["authority-replay", "supervisor", "mailbox"])
            mailbox.claim_request.assert_called_once_with(
                run_id=RUN_ID,
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=MAILBOX_BEFORE_DIGEST,
                claimed_at="2026-08-08T00:01:01Z",
            )
            self.assertEqual(
                result["input_materials"]["canonical_packet_original"],
                {"packet": "complete"},
            )
            self.assertEqual(
                result["active_analysis_permit_digest"],
                permit["tick_supervisor_permit_digest"],
            )
            self.assertEqual(
                result["supervisor_checkpoint_digest"],
                supervisor_checkpoint["tick_supervisor_checkpoint_digest"],
            )
            self.assertEqual(
                result["agent_boundary_at"], "2026-08-08T00:01:01Z"
            )
            self.assertEqual(
                result["agent_boundary_completed_at"],
                "2026-08-08T00:01:02Z",
            )
            self.assertEqual(supervisor.load_checkpoint.call_count, 6)
            self.assertEqual(supervisor.load_permit.call_count, 3)
            self.assertEqual(
                supervisor.load_checkpoint_by_digest.call_count, 3
            )
            self.assertEqual(outcome.load_schedule_sets.call_count, 3)
            source_transport.assert_not_called()
            outcome_adapter.assert_not_called()
            self.assertFalse(result["executable"])

    def test_target_agent_submit_checks_request_and_replays_delivery_chain(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            supervisor_checkpoint, permit, predecessor = (
                _active_analysis_boundary()
            )
            supervisor = mock.Mock()
            supervisor.load_checkpoint.return_value = supervisor_checkpoint
            supervisor.load_permit.return_value = permit
            supervisor.load_checkpoint_by_digest.return_value = predecessor
            outcome = mock.Mock()
            outcome.load_schedule_sets.return_value = []
            pending = _pending_request(stage="SELECTION", status="CLAIMED")
            delivery = {"delivery": "explicit"}
            receipt = {"receipt": "bound"}
            delivered = {
                "checkpoint": {
                    "current_root_agent_mailbox_checkpoint_digest": (
                        MAILBOX_AFTER_DIGEST
                    )
                },
                "request": pending["request"],
                "claim": pending["claim"],
                "agent_delivery": delivery,
                "delivery_receipt": receipt,
            }
            chain_before = {
                "stage_status": "CLAIMED",
                "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
                "request": pending["request"],
                "claim": pending["claim"],
            }
            chain_after = {
                **chain_before,
                "stage_status": "DELIVERED",
                "checkpoint_digest": MAILBOX_AFTER_DIGEST,
                "agent_delivery": delivery,
                "delivery_receipt": receipt,
            }
            mailbox = mock.Mock()
            mailbox.next_pending_request.return_value = pending
            mailbox.load_stage_chain.side_effect = [chain_before, chain_after]
            mailbox.submit_delivery.return_value = delivered
            anchor = {"anchor": "stable"}
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ) as replay,
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    return_value=supervisor,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    return_value=mailbox,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32OutcomeTickStore",
                    return_value=outcome,
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_SequenceClock(
                        [
                            "2026-08-08T00:01:00Z",
                            "2026-08-08T00:01:01Z",
                            "2026-08-08T00:01:02Z",
                        ]
                    ),
                ),
                mock.patch.object(
                    composition,
                    "_verify_target_agent_request_anchor",
                    return_value=anchor,
                ),
                mock.patch.object(
                    composition,
                    "_assert_target_agent_anchor_unchanged",
                    return_value=anchor,
                ),
            ):
                result = composition.submit_v32_target_agent_delivery_v1(
                    project_root=project,
                    expected_run_id=RUN_ID,
                    stage="SELECTION",
                    expected_request_digest=REQUEST_DIGEST,
                    payload_utf8='{"selected":"WAIT"}',
                )

            replay.assert_called_once_with(
                project_root=project.resolve(), expected_run_id=RUN_ID
            )
            mailbox.submit_delivery.assert_called_once_with(
                run_id=RUN_ID,
                cycle_index=1,
                stage="SELECTION",
                expected_checkpoint_digest=MAILBOX_BEFORE_DIGEST,
                delivered_at="2026-08-08T00:01:01Z",
                payload_utf8='{"selected":"WAIT"}',
            )
            self.assertEqual(result["agent_delivery"], delivery)
            self.assertEqual(
                result["agent_boundary_at"], "2026-08-08T00:01:01Z"
            )
            self.assertEqual(
                result["agent_boundary_completed_at"],
                "2026-08-08T00:01:02Z",
            )
            self.assertEqual(supervisor.load_checkpoint.call_count, 6)
            self.assertEqual(supervisor.load_permit.call_count, 3)
            self.assertEqual(
                supervisor.load_checkpoint_by_digest.call_count, 3
            )
            self.assertEqual(outcome.load_schedule_sets.call_count, 3)
            self.assertFalse(result["account_access"])
            self.assertFalse(result["order_submission"])
            self.assertFalse(result["executable"])

    def test_target_agent_entry_refuses_without_active_analysis_permit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            supervisor_checkpoint, _, _ = _active_analysis_boundary()
            supervisor_checkpoint["status"] = "READY"
            supervisor_checkpoint["active_permit_kind"] = None
            supervisor_checkpoint["active_permit_digest"] = None
            supervisor = mock.Mock()
            supervisor.load_checkpoint.return_value = supervisor_checkpoint
            mailbox_constructor = mock.Mock()
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ) as replay,
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    return_value=supervisor,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    mailbox_constructor,
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    "V32_TARGET_AGENT_ANALYSIS_PERMIT_REQUIRED",
                ):
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project,
                        expected_run_id=RUN_ID,
                    )
            replay.assert_called_once()
            supervisor.load_permit.assert_not_called()
            mailbox_constructor.assert_not_called()

    def test_target_agent_claim_detects_supervisor_change_after_mailbox_write(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project / ".runtime" / "theory-paper-v32" / "runs" / RUN_ID
            )
            run_root.mkdir(parents=True)
            supervisor_checkpoint, permit, predecessor = (
                _active_analysis_boundary()
            )
            changed_checkpoint = open_v32_tick_supervisor_permit(
                checkpoint=predecessor,
                permit=permit,
                schedule_sets=[],
                updated_at="2026-08-08T00:00:03Z",
            )
            supervisor = mock.Mock()
            supervisor.load_checkpoint.side_effect = [
                supervisor_checkpoint,
                supervisor_checkpoint,
                supervisor_checkpoint,
                supervisor_checkpoint,
                changed_checkpoint,
                changed_checkpoint,
            ]
            supervisor.load_permit.return_value = permit
            supervisor.load_checkpoint_by_digest.return_value = predecessor
            outcome = mock.Mock()
            outcome.load_schedule_sets.return_value = []
            pending = _pending_request(stage="PROPOSAL", status="REQUESTED")
            claim = {"claim": "bound"}
            mailbox = mock.Mock()
            mailbox.next_pending_request.return_value = pending
            mailbox.claim_request.return_value = {
                "checkpoint": {
                    "current_root_agent_mailbox_checkpoint_digest": (
                        MAILBOX_AFTER_DIGEST
                    )
                },
                "request": pending["request"],
                "claim": claim,
            }
            chain_before = {
                "stage_status": "REQUESTED",
                "checkpoint_digest": MAILBOX_BEFORE_DIGEST,
                "request": pending["request"],
                "canonical_packet_original": {},
            }
            chain_after = {
                "stage_status": "CLAIMED",
                "checkpoint_digest": MAILBOX_AFTER_DIGEST,
                "request": pending["request"],
                "claim": claim,
                "canonical_packet_original": {},
                "lossless_context_package": {},
                "ordered_agent_input_delivery_units": [],
            }
            mailbox.load_stage_chain.side_effect = [chain_before, chain_after]
            anchor = {"anchor": "stable"}
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ),
                mock.patch.object(
                    composition,
                    "LocalV32TickSupervisorStore",
                    return_value=supervisor,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32CurrentRootAgentMailbox",
                    return_value=mailbox,
                ),
                mock.patch.object(
                    composition,
                    "LocalV32OutcomeTickStore",
                    return_value=outcome,
                ),
                mock.patch.object(
                    composition,
                    "build_v32_system_clock_v1",
                    return_value=_SequenceClock(
                        [
                            "2026-08-08T00:01:00Z",
                            "2026-08-08T00:01:01Z",
                            "2026-08-08T00:01:02Z",
                        ]
                    ),
                ),
                mock.patch.object(
                    composition,
                    "_verify_target_agent_request_anchor",
                    return_value=anchor,
                ),
                mock.patch.object(
                    composition,
                    "_assert_target_agent_anchor_unchanged",
                    return_value=anchor,
                ),
            ):
                with self.assertRaisesRegex(
                    composition.V32TargetWakeCompositionError,
                    "V32_TARGET_AGENT_PERSISTED_POSTCHECK_"
                    "UNRESOLVED_REPLAY_REQUIRED",
                ):
                    composition.read_and_claim_v32_target_agent_request_v1(
                        project_root=project,
                        expected_run_id=RUN_ID,
                    )
            mailbox.claim_request.assert_called_once()

    def test_missing_qualification_audit_blocks_before_public_network(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project
                / ".runtime"
                / "theory-paper-v32"
                / "runs"
                / RUN_ID
            )
            run_root.mkdir(parents=True)
            policy = _policy()
            initialize_v32_prospective_runtime_v1(
                dynamic_store=LocalV32DynamicStore(run_root),
                outcome_store=LocalV32OutcomeTickStore(run_root),
                supervisor_store=LocalV32TickSupervisorStore(run_root),
                run_id=RUN_ID,
                experiment_contract_digest=CONTRACT_DIGEST,
                active_authority_digest=AUTHORITY_DIGEST,
                initial_timeframe_cache_digest=TIMEFRAME_DIGEST,
                cycle_audit_policy=policy,
                created_at=CREATED_AT,
            )
            source_network = mock.Mock(
                side_effect=AssertionError("source network must remain closed")
            )
            outcome_network = mock.Mock(
                side_effect=AssertionError("outcome network must remain closed")
            )
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ),
                mock.patch.object(
                    composition,
                    "_load_verified_analysis_materials",
                    return_value={
                        "theory_semantic_document": {},
                        "theory_semantic_document_binding": {},
                        "support_documents": {},
                        "support_bindings": {},
                    },
                ),
                mock.patch.object(
                    composition,
                    "LocalV32AnalysisMaterialAdapter",
                    return_value=_UnusedMaterial(),
                ),
                mock.patch(
                    "trade_system.theory_paper_v2.infrastructure."
                    "v32_public_source_collector."
                    "V32RawFirstOkxPublicBundleCollector.collect_and_qualify",
                    source_network,
                ),
                mock.patch(
                    "trade_system.theory_paper_v2.infrastructure."
                    "v32_okx_public_outcome_adapter."
                    "V32OkxPublicMarkCaptureAdapter.capture_public_mark",
                    outcome_network,
                ),
            ):
                with self.assertRaisesRegex(
                    V32ProspectiveRuntimeError,
                    "V32_RUNTIME_QUALIFICATION_AUDIT_REQUIRED_BEFORE_ANALYSIS",
                ):
                    composition.run_v32_target_wake_v1(
                        project_root=project, expected_run_id=RUN_ID
                    )
            source_network.assert_not_called()
            outcome_network.assert_not_called()

    def test_terminal_and_supervision_ports_are_fixed_into_router(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project
                / ".runtime"
                / "theory-paper-v32"
                / "runs"
                / RUN_ID
            )
            run_root.mkdir(parents=True)
            replay = _fake_replay(run_root)
            sentinels = {
                name: object()
                for name in (
                    "dynamic",
                    "outcome",
                    "supervisor",
                    "mailbox",
                    "source",
                    "admitted",
                    "revision",
                    "completion",
                    "audit",
                    "supervision",
                    "terminal",
                    "transport",
                    "collector",
                    "material",
                    "analysis",
                    "capture",
                    "outcome_lane",
                )
            }
            clock = _Clock()
            route = mock.Mock(
                return_value={"run_id": RUN_ID, "runtime_status": "NOT_DUE"}
            )
            source_store_constructor = mock.Mock(
                side_effect=[sentinels["source"], sentinels["admitted"]]
            )
            replacements = {
                "_load_verified_analysis_materials": {
                    "theory_semantic_document": {},
                    "theory_semantic_document_binding": {},
                    "support_documents": {},
                    "support_bindings": {},
                },
                "_active_authority_projection": {"active": "projection"},
                "build_v32_system_clock_v1": clock,
                "LocalV32DynamicStore": sentinels["dynamic"],
                "LocalV32OutcomeTickStore": sentinels["outcome"],
                "LocalV32TickSupervisorStore": sentinels["supervisor"],
                "LocalV32CurrentRootAgentMailbox": sentinels["mailbox"],
                "LocalV32AuthorizedRevisionStore": sentinels["revision"],
                "LocalV32CycleAuditCompletionStore": sentinels["completion"],
                "LocalV32BoundaryAuditLane": sentinels["audit"],
                "LocalV32RecoverySupervisionStore": sentinels["supervision"],
                "LocalV32TerminalSealStore": sentinels["terminal"],
                "V32OkxPublicBundleTransport": sentinels["transport"],
                "V32RawFirstOkxPublicBundleCollector": sentinels["collector"],
                "LocalV32AnalysisMaterialAdapter": sentinels["material"],
                "LocalV32AnalysisLane": sentinels["analysis"],
                "V32OkxPublicMarkCaptureAdapter": sentinels["capture"],
                "LocalV32OutcomeLane": sentinels["outcome_lane"],
            }
            with ExitStack() as stack:
                replay_call = stack.enter_context(
                    mock.patch.object(
                        composition,
                        "replay_v32_target_run_from_current_authority_v1",
                        return_value=replay,
                    )
                )
                for attribute, return_value in replacements.items():
                    stack.enter_context(
                        mock.patch.object(
                            composition, attribute, return_value=return_value
                        )
                    )
                stack.enter_context(
                    mock.patch.object(
                        composition,
                        "LocalV32CycleSourceAdmissionStore",
                        source_store_constructor,
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        composition, "route_v32_prospective_wake_v1", route
                    )
                )
                result = composition.run_v32_target_wake_v1(
                    project_root=project, expected_run_id=RUN_ID
                )

            replay_call.assert_called_once_with(
                project_root=project.resolve(), expected_run_id=RUN_ID
            )
            routed = route.call_args.kwargs
            self.assertIs(
                routed["supervisor_alert_port"], sentinels["supervision"]
            )
            self.assertIs(
                routed["supervision_evidence_port"], sentinels["supervision"]
            )
            self.assertIs(routed["terminal_seal_port"], sentinels["terminal"])
            self.assertIs(routed["analysis_port"], sentinels["analysis"])
            self.assertIs(routed["outcome_port"], sentinels["outcome_lane"])
            self.assertIs(routed["clock"], clock)
            self.assertNotIn("wake_runner", routed)
            self.assertEqual(
                source_store_constructor.call_args_list,
                [
                    mock.call(run_root.resolve() / "v32-public-source-store-v1"),
                    mock.call(run_root.resolve()),
                ],
            )
            self.assertEqual(result["runtime_status"], "NOT_DUE")
            self.assertTrue(result["full_authority_and_genesis_replayed"])
            self.assertFalse(result["executable"])


if __name__ == "__main__":
    unittest.main()
