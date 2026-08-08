"""Typed, capability-limited subjects for V3.2 Q0-Q8 preflight gates.

These subjects do not claim that a public source, Codex delivery, or outcome
monitor was exercised.  They bind a fixed set of production implementation
files and already typed authority/support documents so Infrastructure can
replay readiness without accepting a free-form ``PASS`` document.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import PurePosixPath
import re
from typing import Any, Mapping

from ..contracts.canonical import self_digest, verify_self_digest


class V32PreflightGateSubjectError(ValueError):
    """A typed V3.2 preflight subject failed an exact invariant."""


SCHEMA_ID = "theory_paper_v32_typed_preflight_gate_subject_v1"
DIGEST_FIELD = "typed_preflight_gate_subject_digest"
SCHEMA_VERSION = "1.0.0"
QUALIFICATION_PROFILE = "QUALIFICATION_PHASE_A"
TARGET_PROFILE = "TARGET_PHASE_A"
GATE_IDS = tuple(f"Q{index}" for index in range(9))
ACTUAL_CAPABILITY_GATE_IDS = frozenset({"Q2", "Q3", "Q6"})

# These are explicit production roots, not test evidence.  A path change is an
# authority change and therefore requires a newly committed workspace freeze.
GATE_IMPLEMENTATION_PATHS = {
    "Q0": (
        "trade_system/theory_paper_v2/infrastructure/authority/v311_successor_current_research_v2.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v31_current_research.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_current_research.py",
    ),
    "Q1": (
        "trade_system/theory_paper_v2/infrastructure/authority/v31_runtime_closure_v2.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_workspace_freeze.py",
    ),
    "Q2": (
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification_controller.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_actual_capability_attempt_ports.py",
        "trade_system/theory_paper_v2/infrastructure/v32_okx_public_bundle_transport.py",
        "trade_system/theory_paper_v2/infrastructure/v32_public_source_collector.py",
        "trade_system/theory_paper_v2/presentation/v32_qualification_composition.py",
    ),
    "Q3": (
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification_controller.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_actual_capability_attempt_ports.py",
        "trade_system/theory_paper_v2/infrastructure/v32_current_root_agent_mailbox.py",
        "trade_system/theory_paper_v2/presentation/v32_qualification_composition.py",
    ),
    "Q4": (
        "trade_system/theory_paper_v2/application/v32_agent_semantic_compiler.py",
        "trade_system/theory_paper_v2/domain/v32_dynamic_action_plan.py",
    ),
    "Q5": (
        "trade_system/theory_paper_v2/application/v32_cycle_acceptance.py",
        "trade_system/theory_paper_v2/application/v32_prospective_runtime.py",
        "trade_system/theory_paper_v2/domain/v32_run_genesis.py",
        "trade_system/theory_paper_v2/infrastructure/v32_analysis_material_adapter.py",
        "trade_system/theory_paper_v2/infrastructure/v32_authorized_revision_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_cycle_audit_completion_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_dynamic_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_analysis_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_audit_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_run_control_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_runtime_clock.py",
        "trade_system/theory_paper_v2/presentation/v32_target_run_composition.py",
        "trade_system/theory_paper_v2/presentation/v32_target_wake_composition.py",
    ),
    "Q6": (
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification_controller.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_actual_capability_attempt_ports.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_outcome_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_okx_public_outcome_adapter.py",
        "trade_system/theory_paper_v2/infrastructure/v32_outcome_tick_store.py",
        "trade_system/theory_paper_v2/presentation/v32_qualification_composition.py",
    ),
    "Q7": (
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification_controller.py",
        "trade_system/theory_paper_v2/application/v32_prospective_runtime.py",
        "trade_system/theory_paper_v2/domain/v32_agent_lifecycle.py",
        "trade_system/theory_paper_v2/domain/v32_run_genesis.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_current_research.py",
        "trade_system/theory_paper_v2/infrastructure/v32_analysis_material_adapter.py",
        "trade_system/theory_paper_v2/infrastructure/v32_authorized_revision_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_cycle_audit_completion_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_analysis_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_audit_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_run_control_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_runtime_clock.py",
        "trade_system/theory_paper_v2/presentation/v32_target_run_composition.py",
        "trade_system/theory_paper_v2/presentation/v32_target_wake_composition.py",
    ),
    "Q8": (
        "trade_system/theory_paper_v2/domain/governance/v32_authorization.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_current_research.py",
    ),
}
_QUALIFICATION_COMPOSITION_PATH = (
    "trade_system/theory_paper_v2/presentation/v32_qualification_composition.py"
)
# Read-only compatibility for already sealed V3.2 preflight subjects.  New
# authority preparation always supplies the current paths above; the legacy
# shape is accepted only so its historical self-digest remains replayable.
LEGACY_GATE_IMPLEMENTATION_PATHS = {
    gate_id: tuple(
        path for path in paths if path != _QUALIFICATION_COMPOSITION_PATH
    )
    for gate_id, paths in GATE_IMPLEMENTATION_PATHS.items()
}

GATE_ANCHOR_ROLES = {
    "Q0": ("predecessor_authority",),
    "Q1": ("runtime_manifest",),
    "Q2": ("experiment_contract", "runtime_manifest"),
    "Q3": ("experiment_contract", "runtime_manifest"),
    "Q4": ("experiment_contract", "runtime_manifest"),
    "Q5": ("experiment_contract", "runtime_manifest"),
    "Q6": ("clock_policy", "outcome_adapter_contract", "runtime_manifest"),
    "Q7": ("experiment_contract", "runtime_manifest"),
    "Q8": ("experiment_contract", "runtime_manifest", "theory_approval"),
}

GATE_VERIFICATION_KINDS = {
    "Q0": "LEGACY_OR_PREDECESSOR_AUTHORITY_FULL_REPLAY_ANCHOR",
    "Q1": "RUNTIME_CLOSURE_AND_WORKSPACE_PHYSICAL_REPLAY_ANCHOR",
    "Q2": "PUBLIC_SOURCE_RAW_FIRST_PATH_PREFLIGHT_ONLY",
    "Q3": "CURRENT_CODEX_DURABLE_MAILBOX_PATH_PREFLIGHT_ONLY",
    "Q4": "SEMANTIC_COMPILER_AND_ACTION_PATH_REPLAY_ANCHOR",
    "Q5": "ACCEPTANCE_STORE_AND_RECOVERY_PATH_REPLAY_ANCHOR",
    "Q6": "FIXED_OUTCOME_MONITOR_PATH_PREFLIGHT_ONLY",
    "Q7": "APPLICATION_PROJECTION_AND_TYPED_BUNDLE_PATH_REPLAY_ANCHOR",
    "Q8": "PUBLIC_ONLY_NON_EXECUTION_BOUNDARY_REPLAY_ANCHOR",
}

PRODUCTION_ROOT_PATHS = tuple(
    sorted(
        {
            "trade_system/theory_paper_v2/infrastructure/authority/v32_authority_lifecycle.py",
            *(
                path
                for paths in GATE_IMPLEMENTATION_PATHS.values()
                for path in paths
            ),
        }
    )
)

_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_BINDING_FIELDS = frozenset(
    {"path", "schema_id", "digest_field", "semantic_digest", "physical_sha256"}
)
_BOUNDARY_FIELDS = frozenset(
    {
        "source_scope",
        "external_execution_authority",
        "executable",
        "account_access",
        "account_data_accessed",
        "paper_trading",
        "live_trading",
        "order_submission",
        "order_data_accessed",
        "credential_access",
        "funds_access",
        "portfolio_mutation",
    }
)
_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "subject_id",
        "gate_id",
        "profile",
        "run_id",
        "target_run_id",
        "evaluated_at",
        "verification_kind",
        "implementation_bindings",
        "implementation_path_count",
        "anchor_bindings",
        "anchor_count",
        "fresh_process_required",
        "network_probe_performed",
        "actual_capability_claimed",
        "subject_status",
        "claim_ceiling",
        *_BOUNDARY_FIELDS,
        DIGEST_FIELD,
    }
)


def _text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise V32PreflightGateSubjectError(code)
    return value


def _digest(value: Any, code: str) -> str:
    if not isinstance(value, str) or _HEX_64.fullmatch(value) is None:
        raise V32PreflightGateSubjectError(code)
    return value


def _time(value: Any, code: str) -> str:
    text = _text(value, code)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise V32PreflightGateSubjectError(code) from exc
    if (
        parsed.tzinfo is None
        or parsed.astimezone(UTC).isoformat().replace("+00:00", "Z") != text
    ):
        raise V32PreflightGateSubjectError(code)
    return text


def _relative(value: Any, code: str, *, python_only: bool = False) -> str:
    text = _text(value, code)
    path = PurePosixPath(text)
    if (
        "\\" in text
        or path.is_absolute()
        or path.as_posix() != text
        or any(part in {"", ".", ".."} for part in path.parts)
        or (python_only and path.suffix != ".py")
    ):
        raise V32PreflightGateSubjectError(code)
    return text


def _binding(value: Any, code: str) -> dict[str, str]:
    if not isinstance(value, Mapping) or set(value) != _BINDING_FIELDS:
        raise V32PreflightGateSubjectError(code)
    return {
        "path": _relative(value.get("path"), code),
        "schema_id": _text(value.get("schema_id"), code),
        "digest_field": _text(value.get("digest_field"), code),
        "semantic_digest": _digest(value.get("semantic_digest"), code),
        "physical_sha256": _digest(value.get("physical_sha256"), code),
    }


def _boundary() -> dict[str, Any]:
    return {
        "source_scope": "PUBLIC_NON_ACCOUNT_ONLY",
        "external_execution_authority": "NONE_LOCAL_SIMULATION",
        "executable": False,
        "account_access": False,
        "account_data_accessed": False,
        "paper_trading": False,
        "live_trading": False,
        "order_submission": False,
        "order_data_accessed": False,
        "credential_access": False,
        "funds_access": False,
        "portfolio_mutation": False,
    }


def build_v32_typed_preflight_gate_subject_v1(
    *,
    subject_id: str,
    gate_id: str,
    profile: str,
    run_id: str,
    target_run_id: str,
    evaluated_at: str,
    implementation_bindings: Mapping[str, str],
    anchor_bindings: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    if gate_id not in GATE_IDS or profile not in {
        QUALIFICATION_PROFILE,
        TARGET_PROFILE,
    }:
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_IDENTITY_INVALID")
    run = _text(run_id, "V32_PREFLIGHT_SUBJECT_RUN_INVALID")
    target = _text(target_run_id, "V32_PREFLIGHT_SUBJECT_RUN_INVALID")
    if (
        (profile == QUALIFICATION_PROFILE and run == target)
        or (profile == TARGET_PROFILE and run != target)
        or (profile == TARGET_PROFILE and gate_id in ACTUAL_CAPABILITY_GATE_IDS)
    ):
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_RUN_INVALID")
    supplied_paths = (
        tuple(implementation_bindings)
        if isinstance(implementation_bindings, Mapping)
        else ()
    )
    required_paths = GATE_IMPLEMENTATION_PATHS[gate_id]
    if supplied_paths == LEGACY_GATE_IMPLEMENTATION_PATHS[gate_id]:
        required_paths = LEGACY_GATE_IMPLEMENTATION_PATHS[gate_id]
    if (
        not isinstance(implementation_bindings, Mapping)
        or tuple(implementation_bindings) != required_paths
    ):
        raise V32PreflightGateSubjectError(
            "V32_PREFLIGHT_SUBJECT_IMPLEMENTATION_INVALID"
        )
    implementations = {
        _relative(path, "V32_PREFLIGHT_SUBJECT_IMPLEMENTATION_INVALID", python_only=True): _digest(
            implementation_bindings[path],
            "V32_PREFLIGHT_SUBJECT_IMPLEMENTATION_INVALID",
        )
        for path in required_paths
    }
    roles = GATE_ANCHOR_ROLES[gate_id]
    if not isinstance(anchor_bindings, Mapping) or tuple(anchor_bindings) != roles:
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_ANCHOR_INVALID")
    anchors = {
        role: _binding(
            anchor_bindings[role], "V32_PREFLIGHT_SUBJECT_ANCHOR_INVALID"
        )
        for role in roles
    }
    return self_digest(
        {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "subject_id": _text(subject_id, "V32_PREFLIGHT_SUBJECT_ID_INVALID"),
            "gate_id": gate_id,
            "profile": profile,
            "run_id": run,
            "target_run_id": target,
            "evaluated_at": _time(
                evaluated_at, "V32_PREFLIGHT_SUBJECT_TIME_INVALID"
            ),
            "verification_kind": GATE_VERIFICATION_KINDS[gate_id],
            "implementation_bindings": implementations,
            "implementation_path_count": len(implementations),
            "anchor_bindings": anchors,
            "anchor_count": len(anchors),
            "fresh_process_required": True,
            "network_probe_performed": False,
            "actual_capability_claimed": False,
            "subject_status": "TYPED_PREFLIGHT_READY",
            "claim_ceiling": "PREFLIGHT_ONLY_NOT_ACTUAL_CAPABILITY_OR_RUN_RESULT",
            **_boundary(),
        },
        DIGEST_FIELD,
    )


def verify_v32_typed_preflight_gate_subject_v1(
    document: Mapping[str, Any],
) -> str:
    if not isinstance(document, Mapping) or set(document) != _FIELDS:
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_INVALID")
    try:
        supplied = verify_self_digest(document, DIGEST_FIELD)
        rebuilt = build_v32_typed_preflight_gate_subject_v1(
            subject_id=document["subject_id"],
            gate_id=document["gate_id"],
            profile=document["profile"],
            run_id=document["run_id"],
            target_run_id=document["target_run_id"],
            evaluated_at=document["evaluated_at"],
            implementation_bindings=document["implementation_bindings"],
            anchor_bindings=document["anchor_bindings"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, V32PreflightGateSubjectError):
            raise
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_INVALID") from exc
    if dict(document) != rebuilt or supplied != rebuilt[DIGEST_FIELD]:
        raise V32PreflightGateSubjectError("V32_PREFLIGHT_SUBJECT_INVALID")
    return supplied


__all__ = [
    "ACTUAL_CAPABILITY_GATE_IDS",
    "DIGEST_FIELD",
    "GATE_ANCHOR_ROLES",
    "GATE_IDS",
    "GATE_IMPLEMENTATION_PATHS",
    "PRODUCTION_ROOT_PATHS",
    "SCHEMA_ID",
    "V32PreflightGateSubjectError",
    "build_v32_typed_preflight_gate_subject_v1",
    "verify_v32_typed_preflight_gate_subject_v1",
]
