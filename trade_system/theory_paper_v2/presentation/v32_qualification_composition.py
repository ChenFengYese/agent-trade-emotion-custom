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
)
from ..domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
    AUTHORITY_SCHEMA_ID,
    QUALIFICATION_PROFILE,
    verify_v32_authority_v1,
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
from ..domain.contracts.canonical import canonical_bytes, load_json_strict
import hashlib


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


def _authority_path(qualification_run_id: str) -> Path:
    paths = _runtime_paths(qualification_run_id)
    return PROJECT_ROOT / paths["root"] / "qualification/authority.json"


def _binding(path: Path, document: Mapping[str, Any], digest_field: str) -> dict[str, str]:
    relative = path.relative_to(PROJECT_ROOT).as_posix()
    payload = path.read_bytes()
    if payload != canonical_bytes(document) + b"\n":
        raise V32QualificationCompositionError("V32_QUALIFICATION_BYTES_INVALID")
    return {
        "path": relative,
        "schema_id": str(document["schema_id"]),
        "digest_field": digest_field,
        "semantic_digest": str(document[digest_field]),
        "physical_sha256": hashlib.sha256(payload).hexdigest(),
    }


def _load_authority(
    *, target_run_id: str, qualification_run_id: str
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any], dict[str, str]]:
    target, qualification = _ids(target_run_id, qualification_run_id)
    paths = _assert_namespace(qualification)
    path = _authority_path(qualification)
    authority = load_json_strict(path)
    verify_v32_authority_v1(authority)
    if (
        authority.get("run_id") != qualification
        or authority.get("target_run_id") != target
        or authority.get("profile") != QUALIFICATION_PROFILE
    ):
        raise V32QualificationCompositionError("V32_QUALIFICATION_AUTHORITY_DRIFT")
    authority_binding = _binding(path, authority, AUTHORITY_DIGEST_FIELD)
    contract_path = PROJECT_ROOT / paths["root"] / "experiment-contract.json"
    contract = load_json_strict(contract_path)
    return authority, authority_binding, contract, paths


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
    controller_store = LocalV32ActualCapabilityQualificationControllerStore(
        PROJECT_ROOT, paths["controller"]
    )
    checkpoint = controller_store.load()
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
        material = LocalV32QualificationMaterializer(
            project_root=PROJECT_ROOT,
            authority_root_relative_ref=paths["root"],
            material_store=LocalV32QualificationMaterialStore(
                PROJECT_ROOT, paths["material"]
            ),
            source_store=LocalV32CycleSourceAdmissionStore(
                PROJECT_ROOT / paths["source"]
            ),
            admitted_source_store=LocalV32CycleSourceAdmissionStore(
                PROJECT_ROOT / paths["run_source"]
            ),
            mailbox=LocalV32CurrentRootAgentMailbox(
                PROJECT_ROOT / paths["mailbox"]
            ),
            probe_store=probe_store,
            qualification_authority=authority,
            qualification_authority_binding=authority_binding,
            current_codex_attempt_reservation=current_attempt["reservation"],
            active_authority_projection=projection,
            source_qualification_id=f"{qualification_run_id}:public-source",
            clock=clock,
        ).advance_once()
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

    authority, _, _, paths = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    evidence = LocalV32ActualCapabilityEvidenceStore(
        PROJECT_ROOT, paths["evidence"]
    )
    current_attempt = evidence.load_attempt_reservation("CURRENT_CODEX")
    if current_attempt is None:
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_MISSING"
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

    authority, _, _, paths = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    if stage not in {"PROPOSAL", "SELECTION"}:
        raise V32QualificationCompositionError("V32_QUALIFICATION_AGENT_STAGE_INVALID")
    evidence = LocalV32ActualCapabilityEvidenceStore(
        PROJECT_ROOT, paths["evidence"]
    )
    current_attempt = evidence.load_attempt_reservation("CURRENT_CODEX")
    if current_attempt is None:
        raise V32QualificationCompositionError(
            "V32_QUALIFICATION_CURRENT_CODEX_RESERVATION_MISSING"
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
    "submit_v32_qualification_agent_delivery_v1",
]
