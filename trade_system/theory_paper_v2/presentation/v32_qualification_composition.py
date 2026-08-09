"""Four narrow production entry points for the sole local V3.2 qualification.

The public surface intentionally accepts only run identities and Agent UTF-8
delivery.  Paths, clocks, public adapters, frozen documents and replay
registries are selected inside this composition root.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from ..application.v32_actual_capability_qualification_controller import (
    LocalV32ActualCapabilityQualificationControllerStore,
    advance_v32_actual_capability_qualification_controller_once,
    replay_v32_actual_capability_qualification_controller_v1,
    stable_v32_materialization_failure_codes_v1,
)
from ..domain.governance.v32_experiment_contract import DIGEST_FIELD as CONTRACT_DIGEST_FIELD
from ..domain.governance.v32_qualification_identity import (
    V32QualificationIdentityError,
    validate_v32_active_qualification_identity_v1,
)
from ..domain.v32_current_root_agent_mailbox import (
    CHECKPOINT_DIGEST_FIELD as MAILBOX_CHECKPOINT_DIGEST_FIELD,
    REQUEST_DIGEST_FIELD,
)
from ..domain.v32_cycle_source_admission import build_v32_active_authority_projection
from ..infrastructure.authority.v32_actual_capability_attempt_ports import (
    V32CurrentCodexQualificationAttemptPort,
    V32OutcomeMonitorQualificationAttemptPort,
    V32PublicSourceQualificationAttemptPort,
    verify_v32_current_codex_attempt_time_v1,
)
from ..infrastructure.authority.v32_actual_capability_replay import (
    LocalV32ActualCapabilityEvidenceStore,
)
from ..infrastructure.authority.v32_current_research import (
    V32CurrentResearchAuthorityError,
    load_v32_qualification_phase_a_authority,
)
from ..infrastructure.authority.v32_authority_lifecycle import (
    PRODUCTION_ROOT_PATHS,
    finalize_v32_target_authority,
    load_v32_target_finalization_phase_times_if_started,
    prepare_v32_qualification_authority,
)
from ..infrastructure.authority.v32_qualification_runtime_namespace import (
    RUNTIME_BASE,
    V32QualificationRuntimeNamespaceError,
    assert_v32_qualification_runtime_namespace_v1,
    build_v32_qualification_runtime_paths_v1,
)
from ..infrastructure.authority.v32_qualification_materializer import (
    LocalV32QualificationMaterialStore,
    LocalV32QualificationMaterializer,
)
from ..infrastructure.authority.v32_qualification_monitor_probe_store import (
    LocalV32QualificationMonitorProbeStore,
)
from ..infrastructure.authority.v32_postcommit_regression import (
    V32PostCommitRegressionInfrastructureError,
    run_v32_postcommit_regressions_once_v1,
)
from ..infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
)
from ..infrastructure.v32_cycle_source_admission_store import (
    LocalV32CycleSourceAdmissionStore,
)
from ..infrastructure.v32_okx_public_bundle_transport import V32OkxPublicBundleTransport
from ..infrastructure.v32_okx_public_outcome_adapter import V32OkxPublicMarkCaptureAdapter
from ..infrastructure.v32_public_https_route import (
    V32_PUBLIC_HTTPS_ROUTE_POLICY_ID,
)
from ..infrastructure.v32_runtime_clock import build_v32_system_clock_v1


class V32QualificationCompositionError(ValueError):
    """The fixed production qualification composition failed closed."""


PROJECT_ROOT = Path(__file__).resolve().parents[3]
THEORY_REF = "CURRENT_RESEARCH_THEORY_v3_2_DYNAMIC_AGGRESSIVE.md"
_PUBLIC_HTTPS_LOCALIZATION_ADAPTER = {
    "adapter_id": V32_PUBLIC_HTTPS_ROUTE_POLICY_ID,
    "capability_category": "NETWORK_PUBLIC_SOURCES",
    "reason": (
        "CURRENT_LOCAL_ENVIRONMENT_MAY_REQUIRE_SYSTEM_PUBLIC_HTTPS_ROUTE;"
        "USE_ONE_NON_CREDENTIAL_ROUTE_WITHOUT_REDIRECT_FALLBACK_OR_RETRY"
    ),
    "claim_ceiling": (
        "PUBLIC_HTTPS_TRANSPORT_LOCALIZATION_ONLY_NOT_SOURCE_QUALIFICATION_"
        "OR_NETWORK_RELIABILITY"
    ),
    "test_refs": [
        "tests/test_theory_paper_v2_v32_okx_public_bundle_transport.py",
        "tests/test_theory_paper_v2_v32_okx_public_outcome_adapter.py",
        "tests/test_theory_paper_v2_v32_public_https_route.py",
    ],
    "rollback_plan": (
        "CREATE_NEW_COMMITTED_QUALIFICATION_VERSION;NEVER_MUTATE_SEALED_ATTEMPT"
    ),
    "changes_theory_core": False,
    "changes_evaluation_endpoint": False,
    "changes_data_timing": False,
    "changes_authority_boundary": False,
}


def _ids(target_run_id: str, qualification_run_id: str) -> tuple[str, str]:
    try:
        return validate_v32_active_qualification_identity_v1(
            target_run_id=target_run_id,
            qualification_run_id=qualification_run_id,
        )
    except V32QualificationIdentityError as exc:
        raise V32QualificationCompositionError(str(exc)) from exc


def _runtime_paths(qualification_run_id: str) -> dict[str, str]:
    try:
        return build_v32_qualification_runtime_paths_v1(qualification_run_id)
    except V32QualificationRuntimeNamespaceError as exc:
        raise V32QualificationCompositionError(str(exc)) from exc


def _assert_namespace(qualification_run_id: str) -> dict[str, str]:
    try:
        return dict(
            assert_v32_qualification_runtime_namespace_v1(
                project_root=PROJECT_ROOT,
                qualification_run_id=qualification_run_id,
                require_root=True,
            )
        )
    except V32QualificationRuntimeNamespaceError as exc:
        raise V32QualificationCompositionError(str(exc)) from exc


def _project_store_binding(
    *, store_root: str, binding: Mapping[str, Any] | None
) -> dict[str, str] | None:
    if binding is None:
        return None
    return {
        "path": f"{store_root}/{binding['relative_ref']}",
        "schema_id": str(binding["schema_id"]),
        "digest_field": str(binding["digest_field"]),
        "semantic_digest": str(binding["semantic_digest"]),
        "physical_sha256": str(binding["physical_sha256"]),
    }


def _project_store_inventory(
    *, store_root: str, bindings: list[Mapping[str, Any]]
) -> list[dict[str, str]]:
    return [
        dict(_project_store_binding(store_root=store_root, binding=binding))
        for binding in bindings
    ]


def _prefix_scan_failure_codes(
    prefix: str, exc: BaseException
) -> tuple[str, ...]:
    # The scan exception is raised while handling the original materializer
    # exception, so Python links the latter as ``__context__``.  Persist only
    # the owning scan marker here; the original typed chain is already bound in
    # ``failure_codes`` and must not masquerade as the scan's own cause.
    del exc
    return (f"{prefix}_PREFIX_REPLAY_FAILED",)


def _load_authority(
    *, target_run_id: str, qualification_run_id: str
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any], dict[str, str]]:
    target, qualification = _ids(target_run_id, qualification_run_id)
    try:
        replay = load_v32_qualification_phase_a_authority(
            PROJECT_ROOT,
            expected_target_run_id=target,
            expected_qualification_run_id=qualification,
        )
    except V32CurrentResearchAuthorityError as exc:
        reason = str(exc)
        if "POSTCOMMIT" in reason or "workspace_freeze" in reason:
            reason = f"V32_QUALIFICATION_POSTCOMMIT_REPLAY_FAILED:{reason}"
        raise V32QualificationCompositionError(
            f"V32_QUALIFICATION_PHASE_A_FULL_REPLAY_FAILED:{reason}"
        ) from exc
    return (
        dict(replay["qualification_authority"]),
        dict(replay["qualification_authority_binding"]),
        dict(replay["experiment_contract"]),
        dict(replay["runtime_paths"]),
    )


def _replay_controller_before_agent_v1(
    *,
    authority: Mapping[str, Any],
    authority_binding: Mapping[str, Any],
    contract: Mapping[str, Any],
    paths: Mapping[str, str],
) -> tuple[Mapping[str, Any], LocalV32ActualCapabilityEvidenceStore]:
    clock = build_v32_system_clock_v1()
    evidence = LocalV32ActualCapabilityEvidenceStore(
        PROJECT_ROOT, paths["evidence"]
    )
    projection = build_v32_active_authority_projection(
        run_id=str(authority["run_id"]),
        recorded_at=str(authority["recorded_at"]),
        experiment_contract_digest=str(contract[CONTRACT_DIGEST_FIELD]),
        governing_authority_binding={
            "relative_ref": authority_binding["path"],
            **{
                key: authority_binding[key]
                for key in (
                    "schema_id",
                    "digest_field",
                    "semantic_digest",
                    "physical_sha256",
                )
            },
        },
    )
    capture = V32OkxPublicMarkCaptureAdapter()
    probe_store = LocalV32QualificationMonitorProbeStore(
        PROJECT_ROOT / paths["probe"], capture_port=capture, clock=clock
    )
    ports = {
        "PUBLIC_SOURCE": V32PublicSourceQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            source_store_root=paths["source"],
            run_store_root=paths["run_source"],
            source_qualification_id=f"{authority['run_id']}:public-source",
            active_authority_projection=projection,
            transport=V32OkxPublicBundleTransport(),
            clock=clock,
        ),
        "CURRENT_CODEX": V32CurrentCodexQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            mailbox_store_root=paths["mailbox"],
            clock=clock,
        ),
        "OUTCOME_MONITOR": V32OutcomeMonitorQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            probe_store_root=paths["probe"],
            capture_port=capture,
            clock=clock,
        ),
    }
    checkpoint = replay_v32_actual_capability_qualification_controller_v1(
        controller_store=LocalV32ActualCapabilityQualificationControllerStore(
            PROJECT_ROOT, paths["controller"]
        ),
        evidence_store=evidence,
        controller_id=f"qualification-controller::{authority['run_id']}",
        qualification_id=f"qualification::{authority['run_id']}",
        qualification_authority=authority,
        qualification_authority_binding=authority_binding,
        attempt_ports=ports,
    )
    if checkpoint is None:
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CONTROLLER_MISSING"
        )
    if checkpoint.get("status") == "FAILED_CLOSED":
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CONTROLLER_FAILED_CLOSED"
        )
    states = checkpoint.get("capability_states")
    if (
        checkpoint.get("status") != "RUNNING"
        or not isinstance(states, Mapping)
        or states.get("PUBLIC_SOURCE", {}).get("status") != "COMPLETE"
        or states.get("CURRENT_CODEX", {}).get("status") != "PENDING"
        or states.get("OUTCOME_MONITOR", {}).get("status") != "READY"
    ):
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_AGENT_CONTROLLER_STATE_INVALID"
        )
    reservation = evidence.load_attempt_reservation("CURRENT_CODEX")
    if (
        reservation is None
        or reservation.get("reservation_binding")
        != states["CURRENT_CODEX"].get("reservation_binding")
    ):
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_DRIFT"
        )
    return checkpoint, evidence


def prepare_v32_qualification_from_committed_workspace_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Prepare the fixed qualification authority; no adapter or path injection."""

    target, qualification = _ids(target_run_id, qualification_run_id)
    paths = _runtime_paths(qualification)
    clock = build_v32_system_clock_v1()
    keys = (
        "workspace_observed_at", "support_frozen_at", "runtime_frozen_at",
        "approved_at", "manifest_created_at", "qualification_gate_evaluated_at",
        "qualification_phase_evaluated_at", "qualification_authorization_issued_at",
        "qualification_authority_recorded_at",
    )
    times = {key: clock() for key in keys}
    prepared = prepare_v32_qualification_authority(
        project_root=PROJECT_ROOT,
        runtime_root_relative_ref=paths["root"],
        target_run_id=target,
        qualification_run_id=qualification,
        theory_relative_ref=THEORY_REF,
        phase_times=times,
        fresh_trace_paths=PRODUCTION_ROOT_PATHS,
        public_network_status="UNKNOWN",
        codex_delivery_status="UNKNOWN",
        automation_status="UNKNOWN",
        tool_names=("git",),
        localization_adapters=(_PUBLIC_HTTPS_LOCALIZATION_ADAPTER,),
    )
    _assert_namespace(qualification)
    return prepared


def run_v32_postcommit_regressions_for_qualification_once_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Reserve and run the two fixed post-commit suites exactly once.

    The public composition surface accepts only the exact target and
    qualification identities.  Project root, Python, argv, patterns, timeout,
    environment behavior, system clock, output capture, and write-once store
    are all selected behind this boundary.
    """

    target, qualification = _ids(target_run_id, qualification_run_id)
    try:
        return run_v32_postcommit_regressions_once_v1(
            project_root=PROJECT_ROOT,
            target_run_id=target,
            qualification_run_id=qualification,
        )
    except V32PostCommitRegressionInfrastructureError as exc:
        raise V32QualificationCompositionError(str(exc)) from exc


def advance_v32_qualification_once_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Advance at most one controller/probe boundary using fixed production ports."""

    authority, authority_binding, contract, paths = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    clock = build_v32_system_clock_v1()
    evidence = LocalV32ActualCapabilityEvidenceStore(
        PROJECT_ROOT, paths["evidence"]
    )
    projection = build_v32_active_authority_projection(
        run_id=qualification_run_id,
        recorded_at=str(authority["recorded_at"]),
        experiment_contract_digest=str(contract[CONTRACT_DIGEST_FIELD]),
        governing_authority_binding={
            "relative_ref": authority_binding["path"],
            **{key: authority_binding[key] for key in (
                "schema_id", "digest_field", "semantic_digest", "physical_sha256"
            )},
        },
    )
    controller_store = LocalV32ActualCapabilityQualificationControllerStore(
        PROJECT_ROOT, paths["controller"]
    )
    checkpoint = controller_store.load()
    recovered_material_failure = controller_store.load_materialization_failure()
    if recovered_material_failure is not None:
        receipt, _ = recovered_material_failure
        result = controller_store.seal_materialization_failure(
            materialization_stage=str(receipt["materialization_stage"]),
            failure_codes=tuple(receipt["failure_codes"]),
            failure_time_status=str(receipt["failure_time_status"]),
            failed_at=receipt["failed_at"],
            last_known_at=str(receipt["last_known_at"]),
            qualification_authority_binding=authority_binding,
            attempt_reservation_binding=receipt["attempt_reservation_binding"],
            material_store_root=str(receipt["material_store_root"]),
            material_prefix_status=str(receipt["material_prefix_status"]),
            material_scan_failure_codes=tuple(
                receipt["material_scan_failure_codes"]
            ),
            material_predecessor_bindings=receipt[
                "material_predecessor_bindings"
            ],
            mailbox_store_root=str(receipt["mailbox_store_root"]),
            mailbox_prefix_status=str(receipt["mailbox_prefix_status"]),
            mailbox_scan_failure_codes=tuple(
                receipt["mailbox_scan_failure_codes"]
            ),
            mailbox_prefix_bindings=receipt["mailbox_prefix_bindings"],
            probe_store_root=str(receipt["probe_store_root"]),
            probe_prefix_status=str(receipt["probe_prefix_status"]),
            probe_scan_failure_codes=tuple(
                receipt["probe_scan_failure_codes"]
            ),
            probe_schedule_binding=receipt["probe_schedule_binding"],
        )
        _assert_namespace(qualification_run_id)
        return result
    capture = V32OkxPublicMarkCaptureAdapter()
    probe_store = LocalV32QualificationMonitorProbeStore(
        PROJECT_ROOT / paths["probe"], capture_port=capture, clock=clock
    )
    ports = {
        "PUBLIC_SOURCE": V32PublicSourceQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            source_store_root=paths["source"],
            run_store_root=paths["run_source"],
            source_qualification_id=f"{qualification_run_id}:public-source",
            active_authority_projection=projection,
            transport=V32OkxPublicBundleTransport(),
            clock=clock,
        ),
        "CURRENT_CODEX": V32CurrentCodexQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            mailbox_store_root=paths["mailbox"],
            clock=clock,
        ),
        "OUTCOME_MONITOR": V32OutcomeMonitorQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            probe_store_root=paths["probe"],
            capture_port=capture,
            clock=clock,
        ),
    }
    if (
        checkpoint is not None
        and checkpoint["capability_states"]["PUBLIC_SOURCE"]["status"] == "COMPLETE"
        and checkpoint["capability_states"]["CURRENT_CODEX"]["status"] == "PENDING"
        and checkpoint["capability_states"]["OUTCOME_MONITOR"]["status"] == "READY"
    ):
        current_attempt = evidence.load_attempt_reservation("CURRENT_CODEX")
        if current_attempt is None:
            raise V32QualificationCompositionError(
                "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_MISSING"
            )
        material_stage = "MATERIAL_STORE:OPEN"
        material_predecessors: dict[str, dict[str, str]] = {}
        try:
            material_store = LocalV32QualificationMaterialStore(
                PROJECT_ROOT, paths["material"]
            )
            material_stage = "MATERIAL_PREFIX:REPLAY"
            material_predecessors = material_store.predecessor_bindings()
            material_stage = "MATERIALIZER:CONSTRUCT"
            mailbox = LocalV32CurrentRootAgentMailbox(
                PROJECT_ROOT / paths["mailbox"]
            )
            materializer = LocalV32QualificationMaterializer(
                project_root=PROJECT_ROOT,
                authority_root_relative_ref=paths["root"],
                material_store=material_store,
                source_store=LocalV32CycleSourceAdmissionStore(
                    PROJECT_ROOT / paths["source"]
                ),
                admitted_source_store=LocalV32CycleSourceAdmissionStore(
                    PROJECT_ROOT / paths["run_source"]
                ),
                mailbox=mailbox,
                probe_store=probe_store,
                qualification_authority=authority,
                qualification_authority_binding=authority_binding,
                current_codex_attempt_reservation=current_attempt["reservation"],
                active_authority_projection=projection,
                source_qualification_id=f"{qualification_run_id}:public-source",
                clock=clock,
            )
            material_stage = "MATERIALIZER:ADVANCE"
            material = materializer.advance_once()
        except Exception as exc:
            material_stage = str(
                getattr(
                    exc,
                    "materialization_phase",
                    material_stage,
                )
            )
            # The failed operation may have published a write-once child before
            # raising.  Each recovery scan is isolated: a broken scan is itself
            # durable failure evidence and cannot reopen the same attempt.
            material_predecessors = {}
            material_prefix_status = "UNKNOWN_REPLAY_FAILED"
            material_scan_failure_codes = (
                "MATERIAL_PREFIX_REPLAY_UNAVAILABLE",
            )
            if "material_store" in locals():
                try:
                    material_predecessors = (
                        material_store.predecessor_bindings()
                    )
                    material_prefix_status = "VERIFIED_EXACT"
                    material_scan_failure_codes = ()
                except Exception as scan_exc:
                    material_scan_failure_codes = _prefix_scan_failure_codes(
                        "MATERIAL", scan_exc
                    )

            mailbox_prefix_bindings = []
            mailbox_prefix_status = "UNKNOWN_REPLAY_FAILED"
            mailbox_scan_failure_codes = (
                "MAILBOX_PREFIX_REPLAY_UNAVAILABLE",
            )
            if "mailbox" in locals():
                try:
                    mailbox_prefix_bindings = _project_store_inventory(
                        store_root=paths["mailbox"],
                        bindings=mailbox.json_prefix_inventory_v1(
                            run_id=qualification_run_id, cycle_index=1
                        ),
                    )
                    mailbox_prefix_status = "VERIFIED_EXACT"
                    mailbox_scan_failure_codes = ()
                except Exception as scan_exc:
                    mailbox_scan_failure_codes = _prefix_scan_failure_codes(
                        "MAILBOX", scan_exc
                    )

            probe_schedule_binding = None
            probe_prefix_status = "UNKNOWN_REPLAY_FAILED"
            probe_scan_failure_codes = (
                "PROBE_PREFIX_REPLAY_UNAVAILABLE",
            )
            if "probe_store" in locals():
                try:
                    probe_schedule_binding = _project_store_binding(
                        store_root=paths["probe"],
                        binding=probe_store.schedule_binding_v1(),
                    )
                    probe_prefix_status = "VERIFIED_EXACT"
                    probe_scan_failure_codes = ()
                except Exception as scan_exc:
                    probe_scan_failure_codes = _prefix_scan_failure_codes(
                        "PROBE", scan_exc
                    )
            try:
                failed_at = clock()
                failure_time_status = "OBSERVED"
                last_known_at = failed_at
            except Exception:
                failure_time_status = "UNKNOWN_CLOCK_UNAVAILABLE"
                failed_at = None
                last_known_at = str(checkpoint["updated_at"])
            result = controller_store.seal_materialization_failure(
                materialization_stage=material_stage,
                failure_codes=stable_v32_materialization_failure_codes_v1(exc),
                failure_time_status=failure_time_status,
                failed_at=failed_at,
                last_known_at=last_known_at,
                qualification_authority_binding=authority_binding,
                attempt_reservation_binding=current_attempt[
                    "reservation_binding"
                ],
                material_store_root=paths["material"],
                material_prefix_status=material_prefix_status,
                material_scan_failure_codes=material_scan_failure_codes,
                material_predecessor_bindings=material_predecessors,
                mailbox_store_root=paths["mailbox"],
                mailbox_prefix_status=mailbox_prefix_status,
                mailbox_scan_failure_codes=mailbox_scan_failure_codes,
                mailbox_prefix_bindings=mailbox_prefix_bindings,
                probe_store_root=paths["probe"],
                probe_prefix_status=probe_prefix_status,
                probe_scan_failure_codes=probe_scan_failure_codes,
                probe_schedule_binding=probe_schedule_binding,
            )
            _assert_namespace(qualification_run_id)
            return result
        if material["state_changed"] or material["status"] == "AWAITING_AGENT":
            result = {
                "runtime_status": "PENDING",
                "boundary_kind": material["boundary_kind"],
                "material": material,
                "checkpoint": checkpoint,
            }
            _assert_namespace(qualification_run_id)
            return result
    result = advance_v32_actual_capability_qualification_controller_once(
        controller_store=controller_store,
        evidence_store=evidence,
        controller_id=f"qualification-controller::{qualification_run_id}",
        qualification_id=f"qualification::{qualification_run_id}",
        qualification_authority=authority,
        qualification_authority_binding=authority_binding,
        attempt_ports=ports,
        clock=clock,
    )
    _assert_namespace(qualification_run_id)
    return result


def read_and_claim_v32_qualification_agent_request_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Claim the sole currently queued canonical packet for current Codex."""

    authority, authority_binding, contract, paths = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    controller_checkpoint, evidence = _replay_controller_before_agent_v1(
        authority=authority,
        authority_binding=authority_binding,
        contract=contract,
        paths=paths,
    )
    current_attempt = evidence.load_attempt_reservation("CURRENT_CODEX")
    if (
        current_attempt is None
        or current_attempt.get("reservation_binding")
        != controller_checkpoint["capability_states"]["CURRENT_CODEX"][
            "reservation_binding"
        ]
    ):
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_DRIFT"
        )
    boundary_at = build_v32_system_clock_v1()()
    verify_v32_current_codex_attempt_time_v1(
        qualification_authority=authority,
        reservation=current_attempt["reservation"],
        observed_at=boundary_at,
    )
    mailbox = LocalV32CurrentRootAgentMailbox(
        PROJECT_ROOT / paths["mailbox"]
    )
    checkpoint = mailbox.load_checkpoint(run_id=qualification_run_id, cycle_index=1)
    pending = mailbox.next_pending_request(run_id=qualification_run_id, cycle_index=1)
    if (
        pending is None
        or pending.get("stage_status") != "REQUESTED"
        or pending.get("next_action") != "CURRENT_ROOT_CODEX_CLAIM"
    ):
        raise V32QualificationCompositionError("V32_QUALIFICATION_AGENT_REQUEST_NOT_READY")
    claimed = mailbox.claim_request(
        run_id=qualification_run_id,
        cycle_index=1,
        stage=str(pending["stage"]),
        expected_checkpoint_digest=checkpoint[MAILBOX_CHECKPOINT_DIGEST_FIELD],
        claimed_at=boundary_at,
    )
    chain = mailbox.load_stage_chain(
        run_id=qualification_run_id, cycle_index=1, stage=str(pending["stage"])
    )
    authority_packet = (
        chain["canonical_packet_original"]
        if pending["stage"] == "PROPOSAL"
        else mailbox.load_stage_chain(
            run_id=qualification_run_id, cycle_index=1, stage="PROPOSAL"
        )["canonical_packet_original"]
    )
    if authority_packet.get("authority_document") != authority:
        raise V32QualificationCompositionError("V32_QUALIFICATION_AGENT_AUTHORITY_DRIFT")
    result = {
        **claimed,
        "input_materials": {
            "canonical_packet_original": chain["canonical_packet_original"],
            "lossless_context_package": chain["lossless_context_package"],
            "ordered_delivery_units": chain[
                "ordered_agent_input_delivery_units"
            ],
        },
    }
    _assert_namespace(qualification_run_id)
    return result


def submit_v32_qualification_agent_delivery_v1(
    *,
    target_run_id: str,
    qualification_run_id: str,
    stage: str,
    expected_request_digest: str,
    payload_utf8: str,
) -> Mapping[str, Any]:
    """Submit one current-Codex UTF-8 delivery to the already claimed request."""

    authority, authority_binding, contract, paths = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    controller_checkpoint, evidence = _replay_controller_before_agent_v1(
        authority=authority,
        authority_binding=authority_binding,
        contract=contract,
        paths=paths,
    )
    if stage not in {"PROPOSAL", "SELECTION"}:
        raise V32QualificationCompositionError("V32_QUALIFICATION_AGENT_STAGE_INVALID")
    current_attempt = evidence.load_attempt_reservation("CURRENT_CODEX")
    if (
        current_attempt is None
        or current_attempt.get("reservation_binding")
        != controller_checkpoint["capability_states"]["CURRENT_CODEX"][
            "reservation_binding"
        ]
    ):
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_DRIFT"
        )
    boundary_at = build_v32_system_clock_v1()()
    verify_v32_current_codex_attempt_time_v1(
        qualification_authority=authority,
        reservation=current_attempt["reservation"],
        observed_at=boundary_at,
    )
    mailbox = LocalV32CurrentRootAgentMailbox(
        PROJECT_ROOT / paths["mailbox"]
    )
    checkpoint = mailbox.load_checkpoint(run_id=qualification_run_id, cycle_index=1)
    chain = mailbox.load_stage_chain(
        run_id=qualification_run_id, cycle_index=1, stage=stage
    )
    if chain["request"].get(REQUEST_DIGEST_FIELD) != expected_request_digest:
        raise V32QualificationCompositionError("V32_QUALIFICATION_REQUEST_DIGEST_DRIFT")
    result = mailbox.submit_delivery(
        run_id=qualification_run_id,
        cycle_index=1,
        stage=stage,
        expected_checkpoint_digest=checkpoint[MAILBOX_CHECKPOINT_DIGEST_FIELD],
        delivered_at=boundary_at,
        payload_utf8=payload_utf8,
    )
    _assert_namespace(qualification_run_id)
    return result


def finalize_v32_target_authority_from_completed_qualification_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Retire one COMPLETE qualification through the fixed per-ID namespace."""

    target, qualification = _ids(target_run_id, qualification_run_id)
    _, authority_binding, _, paths = _load_authority(
        target_run_id=target,
        qualification_run_id=qualification,
    )
    controller = LocalV32ActualCapabilityQualificationControllerStore(
        PROJECT_ROOT, paths["controller"]
    ).load()
    if (
        controller is None
        or controller.get("status") != "COMPLETE"
        or controller.get("qualification_run_id") != qualification
        or controller.get("target_run_id") != target
        or controller.get("qualification_authority_binding") != authority_binding
        or not isinstance(controller.get("qualification_receipt_binding"), Mapping)
    ):
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_COMPLETE_CONTROLLER_REQUIRED"
        )
    keys = (
        "retired_at",
        "target_gate_evaluated_at",
        "target_phase_evaluated_at",
        "target_authorization_issued_at",
        "target_authority_recorded_at",
    )
    times = load_v32_target_finalization_phase_times_if_started(
        project_root=PROJECT_ROOT,
        runtime_root_relative_ref=paths["root"],
        expected_target_run_id=target,
        expected_qualification_run_id=qualification,
        qualification_authority_binding=authority_binding,
        qualification_receipt_binding=controller[
            "qualification_receipt_binding"
        ],
    )
    if times is None:
        clock = build_v32_system_clock_v1()
        times = {key: clock() for key in keys}
    result = finalize_v32_target_authority(
        project_root=PROJECT_ROOT,
        runtime_root_relative_ref=paths["root"],
        expected_target_run_id=target,
        expected_qualification_run_id=qualification,
        qualification_authority_binding=authority_binding,
        qualification_receipt_binding=controller[
            "qualification_receipt_binding"
        ],
        phase_times=times,
    )
    _assert_namespace(qualification)
    return result


__all__ = [
    "V32QualificationCompositionError",
    "advance_v32_qualification_once_v1",
    "finalize_v32_target_authority_from_completed_qualification_v1",
    "prepare_v32_qualification_from_committed_workspace_v1",
    "read_and_claim_v32_qualification_agent_request_v1",
    "run_v32_postcommit_regressions_for_qualification_once_v1",
    "submit_v32_qualification_agent_delivery_v1",
]
