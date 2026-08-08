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
    prepare_v32_qualification_authority,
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
from ..infrastructure.v32_runtime_clock import build_v32_system_clock_v1
from ..domain.contracts.canonical import canonical_bytes, load_json_strict
import hashlib


class V32QualificationCompositionError(ValueError):
    """The fixed production qualification composition failed closed."""


PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_ROOT = ".runtime/v32/qualification"
EVIDENCE_ROOT = f"{RUNTIME_ROOT}/evidence"
CONTROLLER_ROOT = f"{RUNTIME_ROOT}/controller"
SOURCE_ROOT = f"{RUNTIME_ROOT}/public-source"
RUN_SOURCE_ROOT = f"{RUNTIME_ROOT}/admitted-source"
MAILBOX_ROOT = f"{RUNTIME_ROOT}/mailbox"
PROBE_ROOT = f"{RUNTIME_ROOT}/monitor-probe"
MATERIAL_ROOT = f"{RUNTIME_ROOT}/material"
THEORY_REF = "CURRENT_RESEARCH_THEORY_v3_2_DYNAMIC_AGGRESSIVE.md"


def _ids(target_run_id: str, qualification_run_id: str) -> tuple[str, str]:
    if (
        not isinstance(target_run_id, str)
        or not target_run_id.strip()
        or target_run_id != target_run_id.strip()
        or not isinstance(qualification_run_id, str)
        or not qualification_run_id.strip()
        or qualification_run_id != qualification_run_id.strip()
        or target_run_id == qualification_run_id
    ):
        raise V32QualificationCompositionError("V32_QUALIFICATION_RUN_ID_INVALID")
    return target_run_id, qualification_run_id


def _authority_path() -> Path:
    return PROJECT_ROOT / RUNTIME_ROOT / "qualification/authority.json"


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
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    target, qualification = _ids(target_run_id, qualification_run_id)
    path = _authority_path()
    authority = load_json_strict(path)
    verify_v32_authority_v1(authority)
    if (
        authority.get("run_id") != qualification
        or authority.get("target_run_id") != target
        or authority.get("profile") != QUALIFICATION_PROFILE
    ):
        raise V32QualificationCompositionError("V32_QUALIFICATION_AUTHORITY_DRIFT")
    authority_binding = _binding(path, authority, AUTHORITY_DIGEST_FIELD)
    contract_path = PROJECT_ROOT / RUNTIME_ROOT / "experiment-contract.json"
    contract = load_json_strict(contract_path)
    return authority, authority_binding, contract


def prepare_v32_qualification_from_committed_workspace_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Prepare the fixed qualification authority; no adapter or path injection."""

    target, qualification = _ids(target_run_id, qualification_run_id)
    clock = build_v32_system_clock_v1()
    keys = (
        "workspace_observed_at", "support_frozen_at", "runtime_frozen_at",
        "approved_at", "manifest_created_at", "qualification_gate_evaluated_at",
        "qualification_phase_evaluated_at", "qualification_authorization_issued_at",
        "qualification_authority_recorded_at",
    )
    times = {key: clock() for key in keys}
    return prepare_v32_qualification_authority(
        project_root=PROJECT_ROOT,
        runtime_root_relative_ref=RUNTIME_ROOT,
        target_run_id=target,
        qualification_run_id=qualification,
        theory_relative_ref=THEORY_REF,
        phase_times=times,
        fresh_trace_paths=PRODUCTION_ROOT_PATHS,
        public_network_status="UNKNOWN",
        codex_delivery_status="UNKNOWN",
        automation_status="UNKNOWN",
        tool_names=("git",),
        localization_adapters=(),
    )


def advance_v32_qualification_once_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Advance at most one controller/probe boundary using fixed production ports."""

    authority, authority_binding, contract = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    clock = build_v32_system_clock_v1()
    evidence = LocalV32ActualCapabilityEvidenceStore(PROJECT_ROOT, EVIDENCE_ROOT)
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
        PROJECT_ROOT / PROBE_ROOT, capture_port=capture, clock=clock
    )
    ports = {
        "PUBLIC_SOURCE": V32PublicSourceQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            source_store_root=SOURCE_ROOT,
            run_store_root=RUN_SOURCE_ROOT,
            source_qualification_id=f"{qualification_run_id}:public-source",
            active_authority_projection=projection,
            transport=V32OkxPublicBundleTransport(),
            clock=clock,
        ),
        "CURRENT_CODEX": V32CurrentCodexQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            mailbox_store_root=MAILBOX_ROOT,
            clock=clock,
        ),
        "OUTCOME_MONITOR": V32OutcomeMonitorQualificationAttemptPort(
            project_root=PROJECT_ROOT,
            evidence_store=evidence,
            probe_store_root=PROBE_ROOT,
            capture_port=capture,
            clock=clock,
        ),
    }
    controller_store = LocalV32ActualCapabilityQualificationControllerStore(
        PROJECT_ROOT, CONTROLLER_ROOT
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
            authority_root_relative_ref=RUNTIME_ROOT,
            material_store=LocalV32QualificationMaterialStore(
                PROJECT_ROOT, MATERIAL_ROOT
            ),
            source_store=LocalV32CycleSourceAdmissionStore(
                PROJECT_ROOT / SOURCE_ROOT
            ),
            admitted_source_store=LocalV32CycleSourceAdmissionStore(
                PROJECT_ROOT / RUN_SOURCE_ROOT
            ),
            mailbox=LocalV32CurrentRootAgentMailbox(PROJECT_ROOT / MAILBOX_ROOT),
            probe_store=probe_store,
            qualification_authority=authority,
            qualification_authority_binding=authority_binding,
            current_codex_attempt_reservation=current_attempt["reservation"],
            active_authority_projection=projection,
            source_qualification_id=f"{qualification_run_id}:public-source",
            clock=clock,
        ).advance_once()
        if material["state_changed"] or material["status"] == "AWAITING_AGENT":
            return {
                "runtime_status": "PENDING",
                "boundary_kind": material["boundary_kind"],
                "material": material,
                "checkpoint": checkpoint,
            }
    return advance_v32_actual_capability_qualification_controller_once(
        controller_store=controller_store,
        evidence_store=evidence,
        controller_id=f"qualification-controller::{qualification_run_id}",
        qualification_id=f"qualification::{qualification_run_id}",
        qualification_authority=authority,
        qualification_authority_binding=authority_binding,
        attempt_ports=ports,
        clock=clock,
    )


def read_and_claim_v32_qualification_agent_request_v1(
    *, target_run_id: str, qualification_run_id: str
) -> Mapping[str, Any]:
    """Claim the sole currently queued canonical packet for current Codex."""

    authority, _, _ = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    evidence = LocalV32ActualCapabilityEvidenceStore(PROJECT_ROOT, EVIDENCE_ROOT)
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
    mailbox = LocalV32CurrentRootAgentMailbox(PROJECT_ROOT / MAILBOX_ROOT)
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
    return {
        **claimed,
        "input_materials": {
            "canonical_packet_original": chain["canonical_packet_original"],
            "lossless_context_package": chain["lossless_context_package"],
            "ordered_delivery_units": chain[
                "ordered_agent_input_delivery_units"
            ],
        },
    }


def submit_v32_qualification_agent_delivery_v1(
    *,
    target_run_id: str,
    qualification_run_id: str,
    stage: str,
    expected_request_digest: str,
    payload_utf8: str,
) -> Mapping[str, Any]:
    """Submit one current-Codex UTF-8 delivery to the already claimed request."""

    authority, _, _ = _load_authority(
        target_run_id=target_run_id, qualification_run_id=qualification_run_id
    )
    if stage not in {"PROPOSAL", "SELECTION"}:
        raise V32QualificationCompositionError("V32_QUALIFICATION_AGENT_STAGE_INVALID")
    evidence = LocalV32ActualCapabilityEvidenceStore(PROJECT_ROOT, EVIDENCE_ROOT)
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
    mailbox = LocalV32CurrentRootAgentMailbox(PROJECT_ROOT / MAILBOX_ROOT)
    checkpoint = mailbox.load_checkpoint(run_id=qualification_run_id, cycle_index=1)
    chain = mailbox.load_stage_chain(
        run_id=qualification_run_id, cycle_index=1, stage=stage
    )
    if chain["request"].get(REQUEST_DIGEST_FIELD) != expected_request_digest:
        raise V32QualificationCompositionError("V32_QUALIFICATION_REQUEST_DIGEST_DRIFT")
    return mailbox.submit_delivery(
        run_id=qualification_run_id,
        cycle_index=1,
        stage=stage,
        expected_checkpoint_digest=checkpoint[MAILBOX_CHECKPOINT_DIGEST_FIELD],
        delivered_at=boundary_at,
        payload_utf8=payload_utf8,
    )


__all__ = [
    "V32QualificationCompositionError",
    "advance_v32_qualification_once_v1",
    "prepare_v32_qualification_from_committed_workspace_v1",
    "read_and_claim_v32_qualification_agent_request_v1",
    "submit_v32_qualification_agent_delivery_v1",
]
