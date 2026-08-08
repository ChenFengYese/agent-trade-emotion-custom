"""Sole production composition for one V3.2 prospective wake.

The public entry point deliberately accepts only the project root and the
expected target-run identity.  It first replays the complete current authority
chain and the already-published sole genesis through the owning production
composition.  Only then does it reopen the exact theory/support bytes and
construct the fixed local stores, system clock, public OKX adapters, current
root Codex mailbox, audit lane, read-only supervisor projection, and terminal
seal owner.

Construction performs no network request.  The only objects with a public
network capability are the source collector and outcome capture adapter, and
the Application router can invoke only the lane selected by the durable
Supervisor checkpoint.  This module has no account, credential, order,
portfolio, paper-trading, live-trading, or execution adapter.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from ..application.v32_prospective_runtime import route_v32_prospective_wake_v1
from ..domain.contracts.canonical import load_json_strict, verify_self_digest
from ..domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
    THEORY_SEMANTIC_DOCUMENT_DIGEST_FIELD,
    THEORY_SEMANTIC_DOCUMENT_SCHEMA_ID,
)
from ..domain.governance.v32_experiment_contract import (
    DIGEST_FIELD as EXPERIMENT_CONTRACT_DIGEST_FIELD,
)
from ..domain.v32_agent_lifecycle import PROPOSAL_SUPPORT_SPECS
from ..domain.v32_cycle_source_admission import (
    build_v32_active_authority_projection,
)
from ..infrastructure.v32_analysis_material_adapter import (
    LocalV32AnalysisMaterialAdapter,
)
from ..infrastructure.v32_authorized_revision_store import (
    LocalV32AuthorizedRevisionStore,
)
from ..infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
)
from ..infrastructure.v32_cycle_audit_completion_store import (
    LocalV32CycleAuditCompletionStore,
)
from ..infrastructure.v32_cycle_source_admission_store import (
    LocalV32CycleSourceAdmissionStore,
)
from ..infrastructure.v32_dynamic_store import LocalV32DynamicStore
from ..infrastructure.v32_local_analysis_lane import LocalV32AnalysisLane
from ..infrastructure.v32_local_audit_lane import LocalV32BoundaryAuditLane
from ..infrastructure.v32_local_outcome_lane import LocalV32OutcomeLane
from ..infrastructure.v32_okx_public_bundle_transport import (
    V32OkxPublicBundleTransport,
)
from ..infrastructure.v32_okx_public_outcome_adapter import (
    V32OkxPublicMarkCaptureAdapter,
)
from ..infrastructure.v32_outcome_tick_store import LocalV32OutcomeTickStore
from ..infrastructure.v32_public_source_collector import (
    V32RawFirstOkxPublicBundleCollector,
)
from ..infrastructure.v32_recovery_supervision_store import (
    LocalV32RecoverySupervisionStore,
)
from ..infrastructure.v32_runtime_clock import build_v32_system_clock_v1
from ..infrastructure.v32_terminal_seal_store import LocalV32TerminalSealStore
from ..infrastructure.v32_tick_supervisor_store import (
    LocalV32TickSupervisorStore,
)
from .v32_target_run_composition import (
    replay_v32_target_run_from_current_authority_v1,
)


class V32TargetWakeCompositionError(ValueError):
    """The sole target wake could not be composed from frozen local state."""


_GLOBAL_BINDING_FIELDS = frozenset(
    {"path", "schema_id", "digest_field", "semantic_digest", "physical_sha256"}
)
_RELATIVE_BINDING_FIELDS = frozenset(
    {
        "relative_ref",
        "schema_id",
        "digest_field",
        "semantic_digest",
        "physical_sha256",
    }
)
_DIRECT_SUPPORT_ROLES = {
    "association_preregistration_digest": "association_preregistration",
    "authorized_revision_support_bundle_digest": (
        "authorized_revision_support_bundle"
    ),
    "clock_policy_digest": "clock_and_tick_policy",
    "evaluation_contract_digest": "evaluation_contract",
    "outcome_adapter_contract_digest": "outcome_adapter_contract",
    "recovery_supervision_policy_digest": "recovery_supervision_policy",
    "twelve_axis_source_registry_digest": "twelve_axis_source_registry",
}
_REVISION_COMPONENT_ROLES = frozenset(
    {
        "context_compaction_policy",
        "unknown_subjective_policy",
        "data_gap_manual_policy",
        "cycle_audit_policy",
        "environment_capability_profile",
    }
)
_DYNAMIC_SUPPORT_ROLES = frozenset(
    {
        "active_authority_projection",
        "experiment_contract",
        "timeframe_context_state",
        "agent_market_graph_view",
        "cycle_source_admission",
    }
)
_STATIC_SUPPORT_ROLES = frozenset(PROPOSAL_SUPPORT_SPECS).difference(
    _DYNAMIC_SUPPORT_ROLES
)
_SOURCE_STORE_DIRECTORY = "v32-public-source-store-v1"


def _project_root(value: Path) -> Path:
    supplied = Path(value)
    try:
        if supplied.is_symlink():
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_PROJECT_ROOT_SYMLINK_FORBIDDEN"
            )
        project = supplied.resolve(strict=True)
    except (OSError, ValueError) as exc:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_PROJECT_ROOT_INVALID"
        ) from exc
    if not project.is_dir():
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_PROJECT_ROOT_INVALID"
        )
    return project


def _contained_file(project: Path, relative_ref: Any, code: str) -> Path:
    if not isinstance(relative_ref, str) or not relative_ref:
        raise V32TargetWakeCompositionError(code)
    lexical = PurePosixPath(relative_ref)
    if (
        "\\" in relative_ref
        or lexical.is_absolute()
        or lexical.as_posix() != relative_ref
        or any(part in {"", ".", ".."} for part in lexical.parts)
    ):
        raise V32TargetWakeCompositionError(code)
    current = project
    try:
        for part in lexical.parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise V32TargetWakeCompositionError(code)
        target = current.resolve(strict=True)
        target.relative_to(project)
    except V32TargetWakeCompositionError:
        raise
    except (OSError, ValueError) as exc:
        raise V32TargetWakeCompositionError(code) from exc
    if target.is_symlink() or not target.is_file():
        raise V32TargetWakeCompositionError(code)
    return target


def _read_exact_bound_document(
    *,
    project: Path,
    binding_value: Any,
    schema_id: str,
    digest_field: str,
    code: str,
) -> tuple[dict[str, Any], dict[str, str]]:
    if not isinstance(binding_value, Mapping):
        raise V32TargetWakeCompositionError(code)
    fields = set(binding_value)
    if fields == _GLOBAL_BINDING_FIELDS:
        relative_ref = binding_value.get("path")
        reference_field = "path"
    elif fields == _RELATIVE_BINDING_FIELDS:
        relative_ref = binding_value.get("relative_ref")
        reference_field = "relative_ref"
    else:
        raise V32TargetWakeCompositionError(code)
    if (
        binding_value.get("schema_id") != schema_id
        or binding_value.get("digest_field") != digest_field
    ):
        raise V32TargetWakeCompositionError(code)
    path = _contained_file(project, relative_ref, code)
    payload = path.read_bytes()
    try:
        document = load_json_strict(path)
        semantic_digest = verify_self_digest(document, digest_field)
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        raise V32TargetWakeCompositionError(code) from exc
    if (
        not isinstance(document, dict)
        or document.get("schema_id") != schema_id
        or semantic_digest != binding_value.get("semantic_digest")
        or hashlib.sha256(payload).hexdigest()
        != binding_value.get("physical_sha256")
    ):
        raise V32TargetWakeCompositionError(code)
    binding = {
        reference_field: str(relative_ref),
        "schema_id": schema_id,
        "digest_field": digest_field,
        "semantic_digest": semantic_digest,
        "physical_sha256": hashlib.sha256(payload).hexdigest(),
    }
    return document, binding


def _load_verified_analysis_materials(
    *, project: Path, replay: Mapping[str, Any]
) -> Mapping[str, Any]:
    """Reopen exact bytes only after the complete authority loader succeeded."""

    projection = replay.get("authority_projection")
    if not isinstance(projection, Mapping):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_AUTHORITY_PROJECTION_MISSING"
        )
    manifest = projection.get("manifest")
    if not isinstance(manifest, Mapping):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_MANIFEST_MISSING"
        )
    theory, theory_binding = _read_exact_bound_document(
        project=project,
        binding_value=manifest.get("theory_semantic_document_binding"),
        schema_id=THEORY_SEMANTIC_DOCUMENT_SCHEMA_ID,
        digest_field=THEORY_SEMANTIC_DOCUMENT_DIGEST_FIELD,
        code="V32_TARGET_WAKE_THEORY_MATERIAL_INVALID",
    )
    manifest_supports = manifest.get("support_document_bindings")
    if not isinstance(manifest_supports, Mapping):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_SUPPORT_BINDINGS_INVALID"
        )

    documents: dict[str, dict[str, Any]] = {}
    bindings: dict[str, dict[str, str]] = {}
    for manifest_role, analysis_role in _DIRECT_SUPPORT_ROLES.items():
        try:
            schema_id, digest_field = PROPOSAL_SUPPORT_SPECS[analysis_role]
        except KeyError as exc:
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_SUPPORT_SPEC_INVALID"
            ) from exc
        document, binding = _read_exact_bound_document(
            project=project,
            binding_value=manifest_supports.get(manifest_role),
            schema_id=schema_id,
            digest_field=digest_field,
            code=f"V32_TARGET_WAKE_SUPPORT_INVALID:{analysis_role}",
        )
        documents[analysis_role] = document
        bindings[analysis_role] = binding

    rows = documents["authorized_revision_support_bundle"].get("components")
    if not isinstance(rows, list):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_REVISION_SUPPORT_SET_INVALID"
        )
    component_bindings: dict[str, Any] = {}
    for row in rows:
        if (
            not isinstance(row, Mapping)
            or set(row) != {"role", "binding"}
            or row.get("role") in component_bindings
        ):
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_REVISION_SUPPORT_SET_INVALID"
            )
        component_bindings[str(row["role"])] = row["binding"]
    if set(component_bindings) != _REVISION_COMPONENT_ROLES:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_REVISION_SUPPORT_SET_INVALID"
        )
    for role in sorted(_REVISION_COMPONENT_ROLES):
        schema_id, digest_field = PROPOSAL_SUPPORT_SPECS[role]
        document, binding = _read_exact_bound_document(
            project=project,
            binding_value=component_bindings[role],
            schema_id=schema_id,
            digest_field=digest_field,
            code=f"V32_TARGET_WAKE_REVISION_SUPPORT_INVALID:{role}",
        )
        documents[role] = document
        bindings[role] = binding
    if set(documents) != _STATIC_SUPPORT_ROLES or set(bindings) != _STATIC_SUPPORT_ROLES:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_ANALYSIS_SUPPORT_SET_INVALID"
        )
    if replay.get("cycle_audit_policy") != documents["cycle_audit_policy"]:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_AUDIT_POLICY_REPLAY_MISMATCH"
        )
    return {
        "theory_semantic_document": theory,
        "theory_semantic_document_binding": theory_binding,
        "support_documents": documents,
        "support_bindings": bindings,
    }


def _active_authority_projection(replay: Mapping[str, Any]) -> Mapping[str, Any]:
    projection = replay["authority_projection"]
    authority = projection["authority"]
    contract = projection["experiment_contract"]
    global_binding = replay["global_source_bindings"]["authority"]
    if not isinstance(global_binding, Mapping) or set(global_binding) != _GLOBAL_BINDING_FIELDS:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_GOVERNING_AUTHORITY_BINDING_INVALID"
        )
    return build_v32_active_authority_projection(
        run_id=str(authority["run_id"]),
        recorded_at=str(authority["recorded_at"]),
        experiment_contract_digest=str(
            contract[EXPERIMENT_CONTRACT_DIGEST_FIELD]
        ),
        governing_authority_binding={
            "relative_ref": str(global_binding["path"]),
            "schema_id": str(global_binding["schema_id"]),
            "digest_field": str(global_binding["digest_field"]),
            "semantic_digest": str(global_binding["semantic_digest"]),
            "physical_sha256": str(global_binding["physical_sha256"]),
        },
    )


class _AnalysisSystemClock:
    """Translate the one internal SystemUTC clock to the analysis-lane port."""

    __slots__ = ("_clock",)

    def __init__(self, clock: Any) -> None:
        self._clock = clock

    def timestamp(self, *, boundary: str, permit: Mapping[str, Any]) -> str:
        if not isinstance(boundary, str) or not isinstance(permit, Mapping):
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_ANALYSIS_CLOCK_REQUEST_INVALID"
            )
        return str(self._clock())


class _OutcomeDatetimeSystemClock:
    """Expose the internal SystemUTC clock in the outcome adapter's type."""

    __slots__ = ("_clock",)

    def __init__(self, clock: Any) -> None:
        self._clock = clock

    def __call__(self) -> datetime:
        value = str(self._clock())
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_OUTCOME_CLOCK_INVALID"
            ) from exc
        if parsed.tzinfo is None:
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_OUTCOME_CLOCK_INVALID"
            )
        return parsed


def _qualification_id(*, run_id: str, cycle_index: int) -> str:
    identity = hashlib.sha256(run_id.encode("utf-8", errors="strict")).hexdigest()
    return f"v32-source-q-{identity}-{cycle_index:04d}"


def run_v32_target_wake_v1(
    *,
    project_root: Path,
    expected_run_id: str,
) -> Mapping[str, Any]:
    """Route at most one V3.2 wake from the sole frozen target run.

    No authority document, clock, store, model/Agent adapter, transport,
    outcome adapter, wake runner, or execution capability is caller-injectable.
    A missing cycle-zero qualification audit therefore fails inside the
    Application router before either public network lane can be invoked.
    """

    project = _project_root(project_root)

    # This public helper runs the complete old+current authority loader, exact
    # five-source byte replay, sole pointer replay, and genesis replay.  It is
    # deliberately the first dependency touched by this composition.
    replay = replay_v32_target_run_from_current_authority_v1(
        project_root=project,
        expected_run_id=expected_run_id,
    )
    if (
        replay.get("full_loader_verified") is not True
        or replay.get("replay_only") is not True
        or replay.get("state_mutation_count") != 0
        or replay.get("network_request_count") != 0
    ):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_GENESIS_PREFLIGHT_INVALID"
        )
    projection = replay.get("authority_projection")
    if (
        not isinstance(projection, Mapping)
        or projection.get("authority", {}).get("run_id") != expected_run_id
    ):
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_RUN_SCOPE_INVALID"
        )
    try:
        supplied_run_root = Path(str(replay["run_root"])).absolute()
        if supplied_run_root.is_symlink():
            raise V32TargetWakeCompositionError(
                "V32_TARGET_WAKE_RUN_ROOT_INVALID"
            )
        run_root = supplied_run_root.resolve(strict=True)
        run_root.relative_to(project)
        expected_root = (
            project
            / ".runtime"
            / "theory-paper-v32"
            / "runs"
            / expected_run_id
        ).resolve(strict=True)
    except (KeyError, OSError, ValueError) as exc:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_RUN_ROOT_INVALID"
        ) from exc
    if not run_root.is_dir() or run_root != expected_root:
        raise V32TargetWakeCompositionError(
            "V32_TARGET_WAKE_RUN_ROOT_INVALID"
        )

    materials = _load_verified_analysis_materials(project=project, replay=replay)
    active_authority = _active_authority_projection(replay)
    clock = build_v32_system_clock_v1()

    dynamic_store = LocalV32DynamicStore(run_root)
    outcome_store = LocalV32OutcomeTickStore(run_root)
    supervisor_store = LocalV32TickSupervisorStore(run_root)
    mailbox = LocalV32CurrentRootAgentMailbox(run_root)
    source_store = LocalV32CycleSourceAdmissionStore(
        run_root / _SOURCE_STORE_DIRECTORY
    )
    admitted_source_store = LocalV32CycleSourceAdmissionStore(run_root)
    revision_store = LocalV32AuthorizedRevisionStore(run_root)
    audit_completion_store = LocalV32CycleAuditCompletionStore(run_root)
    audit_lane = LocalV32BoundaryAuditLane(
        revision_store=revision_store,
        acceptance_completion_store=audit_completion_store,
        clock=clock,
    )
    supervision_store = LocalV32RecoverySupervisionStore(run_root)
    terminal_store = LocalV32TerminalSealStore(run_root)

    source_collector = V32RawFirstOkxPublicBundleCollector(
        transport=V32OkxPublicBundleTransport(clock=clock),
        clock=clock,
        store=source_store,
    )
    material_port = LocalV32AnalysisMaterialAdapter(
        verified_target_authority_bundle=projection,
        active_authority_projection=active_authority,
        theory_semantic_document=materials["theory_semantic_document"],
        theory_semantic_document_binding=materials[
            "theory_semantic_document_binding"
        ],
        frozen_support_documents=materials["support_documents"],
        frozen_support_bindings=materials["support_bindings"],
    )
    analysis_lane = LocalV32AnalysisLane(
        dynamic_store=dynamic_store,
        outcome_store=outcome_store,
        source_store=source_store,
        admitted_source_store=admitted_source_store,
        source_collector=source_collector,
        mailbox=mailbox,
        active_authority_projection=active_authority,
        qualification_id_factory=_qualification_id,
        clock=_AnalysisSystemClock(clock),
        material_port=material_port,
    )
    outcome_lane = LocalV32OutcomeLane(
        store=outcome_store,
        capture_port=V32OkxPublicMarkCaptureAdapter(
            clock=_OutcomeDatetimeSystemClock(clock)
        ),
    )

    result = route_v32_prospective_wake_v1(
        supervisor_store=supervisor_store,
        dynamic_store=dynamic_store,
        outcome_store=outcome_store,
        mailbox=mailbox,
        revision_store=revision_store,
        audit_completion_store=audit_completion_store,
        audit_lane=audit_lane,
        analysis_port=analysis_lane,
        outcome_port=outcome_lane,
        cycle_audit_policy=replay["cycle_audit_policy"],
        run_id=expected_run_id,
        clock=clock,
        supervisor_alert_port=supervision_store,
        supervision_evidence_port=supervision_store,
        terminal_seal_port=terminal_store,
    )
    return {
        **dict(result),
        "target_wake_composition": "V32_SOLE_PRODUCTION_WAKE_V1",
        "full_authority_and_genesis_replayed": True,
        "production_clock_adapter": clock.adapter_id,
        "public_network_scope": "ROUTED_SOURCE_OR_OUTCOME_LANE_ONLY",
        "account_access": False,
        "order_submission": False,
        "executable": False,
    }


__all__ = ["V32TargetWakeCompositionError", "run_v32_target_wake_v1"]
