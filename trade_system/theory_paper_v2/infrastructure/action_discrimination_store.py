"""Frozen PIT adapter and digest store for action-discrimination E0."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from ..application.formal_e0_batch import _load_dataset
from ..domain.action_discrimination.engine import build_decision_context
from ..domain.action_discrimination.model import (
    EVIDENCE_CLASS,
    EXECUTION_AUTHORITY,
    OUTPUT_SPECS,
    SAMPLE_INDICES,
    SEMANTIC_OUTPUT_SCHEMA,
    SYSTEM_MODE,
    ActionDiscriminationError,
    profile_for_index,
)
from ..domain.action_discrimination.validation import (
    arm_preoutcome_score,
    validate_semantic_output,
)
from ..domain.contracts.canonical import (
    canonical_bytes,
    canonical_digest,
    load_json_strict,
    self_digest,
    verify_self_digest,
    write_once_json,
)
from .formal_e0_batch_store import load_prepared_formal_e0_run


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_MUTABLE_NAMES = {"current", "latest"}
EXPECTED_ROLE_KEYS = tuple(OUTPUT_SPECS)
INITIAL_EVENT_HEAD = "0" * 64


class ActionExperimentStoreError(ValueError):
    """A frozen binding, write-once or checkpoint failure."""


def _safe_id(value: str, code: str) -> str:
    if (
        not isinstance(value, str)
        or _SAFE_ID.fullmatch(value) is None
        or value.casefold() in _MUTABLE_NAMES
    ):
        raise ActionExperimentStoreError(code)
    return value


def _physical_digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError as exc:
        raise ActionExperimentStoreError(f"ARTIFACT_MISSING:{path}") from exc


def _verify_context_self_digest(value: Mapping[str, Any]) -> str:
    supplied = value.get("context_digest")
    candidate = dict(value)
    candidate.pop("context_digest", None)
    if not isinstance(supplied, str) or canonical_digest(candidate) != supplied:
        raise ActionExperimentStoreError("CONTEXT_SELF_DIGEST_INVALID")
    return supplied


def _atomic_checkpoint(path: Path, value: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_bytes(value) + b"\n"
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        directory_descriptor = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        if temporary.exists():
            temporary.unlink()


class FrozenActionDatasetAdapter:
    """Expose decision views only; this class deliberately has no outcome API."""

    def __init__(self, source_run_root: Path) -> None:
        self.prepared = load_prepared_formal_e0_run(Path(source_run_root))
        self._dataset = _load_dataset(self.prepared)

    @property
    def source_bindings(self) -> dict[str, Any]:
        return {
            "source_run_id": self.prepared.run_id,
            "source_run_bindings_digest": self.prepared.run_bindings_digest,
            "dataset_manifest_digest": self.prepared.dataset_manifest_digest,
            "dataset_payload_digest": self.prepared.dataset_payload_digest,
        }

    def decision_context(self, sample_index: int) -> dict[str, Any]:
        if sample_index not in SAMPLE_INDICES:
            raise ActionExperimentStoreError("SAMPLE_OUTSIDE_FROZEN_WINDOW")
        profile, supervision = profile_for_index(sample_index)
        slot = self._dataset.decision_slot(sample_index)
        decision_at = str(slot.get("decision_at", ""))
        visible_1h = self._dataset.bars[sample_index - 95 : sample_index + 1]
        if len(visible_1h) != 96 or visible_1h[-1].get("bar_id") != slot.get(
            "visible_through_bar_id"
        ):
            raise ActionExperimentStoreError("DECISION_VISIBLE_WINDOW_INVALID")
        visible_4h = tuple(
            item
            for item in self._dataset.derived_4h
            if str(item.get("available_at", "")) <= decision_at
        )
        visible_1d = tuple(
            item
            for item in self._dataset.derived_1d
            if str(item.get("available_at", "")) <= decision_at
        )
        return build_decision_context(
            sample_index=sample_index,
            profile=profile,
            supervision=supervision,
            decision_slot=slot,
            visible_1h=visible_1h,
            visible_4h=visible_4h,
            visible_1d=visible_1d,
            source_bindings=self.source_bindings,
        )



class FrozenOutcomeDatasetAdapter:
    """Outcome reader admitted only by a verified terminal event chain."""

    def __init__(self, source_run_root: Path, completed_run_root: Path) -> None:
        status = verify_action_experiment(Path(completed_run_root))
        if (
            status.get("integrity") != "PASS"
            or status.get("completed_count") != len(SAMPLE_INDICES)
            or status.get("role_output_count") != 192
            or status.get("terminal") is not True
        ):
            raise ActionExperimentStoreError(
                "OUTCOME_ACCESS_BEFORE_TERMINAL_CHAIN"
            )
        decision_adapter = FrozenActionDatasetAdapter(source_run_root)
        self._dataset = decision_adapter._dataset

    def outcome_bars(
        self, sample_index: int
    ) -> tuple[Mapping[str, Any], ...]:
        if sample_index not in SAMPLE_INDICES:
            raise ActionExperimentStoreError("SAMPLE_OUTSIDE_FROZEN_WINDOW")
        rows = self._dataset.bars[sample_index + 1 : sample_index + 25]
        if len(rows) != 24:
            raise ActionExperimentStoreError("OUTCOME_WINDOW_INCOMPLETE")
        return rows


def _load_config(path: Path) -> dict[str, Any]:
    value = load_json_strict(path)
    verify_self_digest(value, "config_digest")
    if (
        value.get("schema_id") != "action_discrimination_experiment_config"
        or value.get("schema_version") not in {"1.0.0", "1.1.0"}
        or value.get("decision_indices_inclusive") != [128, 159]
        or value.get("system_mode") != SYSTEM_MODE
        or value.get("external_execution_authority") != EXECUTION_AUTHORITY
        or value.get("executable") is not False
    ):
        raise ActionExperimentStoreError("ACTION_CONFIG_INVALID")
    return value


def prepare_action_experiment(
    *,
    runtime_root: Path,
    run_id: str,
    source_run_root: Path,
    config_path: Path,
    design_path: Path,
    frozen_at: str,
) -> Path:
    """Freeze all contexts and bindings before any Agent role output exists."""

    run_id = _safe_id(run_id, "ACTION_RUN_ID_INVALID")
    if not isinstance(frozen_at, str) or not frozen_at.endswith("Z"):
        raise ActionExperimentStoreError("FROZEN_AT_INVALID")
    try:
        datetime.fromisoformat(frozen_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ActionExperimentStoreError("FROZEN_AT_INVALID") from exc
    run_root = Path(runtime_root).resolve() / run_id
    if any(part.casefold() in _MUTABLE_NAMES for part in run_root.parts):
        raise ActionExperimentStoreError("MUTABLE_RUN_PATH_FORBIDDEN")
    config = _load_config(Path(config_path))
    role_contract = config.get("role_contract")
    if not isinstance(role_contract, Mapping):
        raise ActionExperimentStoreError("ROLE_CONTRACT_INVALID")
    adapter = FrozenActionDatasetAdapter(Path(source_run_root))
    design_path = Path(design_path).resolve()
    if not design_path.is_file():
        raise ActionExperimentStoreError("DESIGN_DOCUMENT_MISSING")
    outputs_root = run_root / "outputs"
    if outputs_root.exists() and any(outputs_root.rglob("*.json")):
        raise ActionExperimentStoreError("OUTPUT_EXISTS_BEFORE_PREPARE")

    frozen_root = run_root / "frozen"
    contexts_root = frozen_root / "contexts"
    context_rows: list[dict[str, Any]] = []
    profile_counts: Counter[str] = Counter()
    supervision_counts: Counter[str] = Counter()
    registered_actions: set[str] = set()
    choice_actions: set[str] = set()
    singleton_rows: list[dict[str, Any]] = []
    for sample_index in SAMPLE_INDICES:
        context = adapter.decision_context(sample_index)
        context_path = contexts_root / f"sample-{sample_index:03d}.json"
        write_once_json(context_path, context)
        profile_id = str(context["state"]["profile_id"])
        supervision = str(context["state"]["supervision_mode"])
        profile_counts[profile_id] += 1
        supervision_counts[supervision] += 1
        candidate_rows = context["candidate_calculations"]["candidate_rows"]
        registered_actions.update(str(row["action_id"]) for row in candidate_rows)
        choice = context["candidate_calculations"]["selector_choice_set"]
        choice_actions.update(str(item) for item in choice)
        if len(choice) == 1:
            singleton_rows.append(
                {
                    "sample_index": sample_index,
                    "profile_id": profile_id,
                    "supervision_mode": supervision,
                    "selected_by_kernel": choice[0],
                    "reason": (
                        "HARD_POLICY_SINGLETON"
                        if profile_id == "HARD_INVALIDATED_CONTROL"
                        else "SUPERVISION_SINGLETON"
                    ),
                }
            )
        context_rows.append(
            {
                "sample_index": sample_index,
                "profile_id": profile_id,
                "supervision_mode": supervision,
                "context_digest": context["context_digest"],
                "state_digest": context["state"]["state_digest"],
                "calculation_digest": context["candidate_calculations"][
                    "calculation_digest"
                ],
                "matrix_digest": context["path_payoff_matrix"]["matrix_digest"],
                "physical_sha256": _physical_digest(context_path),
                "selector_choice_set": choice,
            }
        )
    if sorted(profile_counts.values()) != [4] * 8:
        raise ActionExperimentStoreError("PROFILE_COVERAGE_INVALID")
    if len(registered_actions) != 11 or len(choice_actions) != 11:
        raise ActionExperimentStoreError("ACTION_COVERAGE_INVALID")

    write_once_json(frozen_root / "semantic-output.schema.json", SEMANTIC_OUTPUT_SCHEMA)
    write_once_json(frozen_root / "config.json", config)
    source_receipt = self_digest(
        {
            "schema_id": "action_experiment_source_receipt",
            "schema_version": "1.0.0",
            **adapter.source_bindings,
            "source_run_root": str(Path(source_run_root).resolve()),
            "config_source_path": str(Path(config_path).resolve()),
            "config_digest": config["config_digest"],
            "design_source_path": str(design_path),
            "design_physical_sha256": _physical_digest(design_path),
            "outcome_access_during_prepare": False,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "receipt_digest",
    )
    write_once_json(frozen_root / "source-receipt.json", source_receipt)
    manifest = self_digest(
        {
            "schema_id": "action_discrimination_manifest",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "frozen_at": frozen_at,
            "frozen_before_first_role_output": True,
            "evidence_class": EVIDENCE_CLASS,
            "decision_indices_inclusive": [128, 159],
            "sample_count": 32,
            "expected_role_outputs_per_sample": 6,
            "expected_role_output_count": 192,
            "profile_counts": dict(sorted(profile_counts.items())),
            "supervision_counts": dict(sorted(supervision_counts.items())),
            "registered_action_ids": sorted(registered_actions),
            "choice_set_action_ids": sorted(choice_actions),
            "deterministic_singletons": singleton_rows,
            "context_rows": context_rows,
            "source_receipt_digest": source_receipt["receipt_digest"],
            "config_digest": config["config_digest"],
            "semantic_schema_digest": canonical_digest(SEMANTIC_OUTPUT_SCHEMA),
            "role_transport": {
                "kind": role_contract.get("transport"),
                "delivery_protocol": role_contract.get(
                    "delivery_protocol", "LEGACY_UNSPECIFIED"
                ),
                "clean_fork_turns": role_contract.get(
                    "clean_fork_turns", "UNSPECIFIED"
                ),
                "invocation_receipt_required": role_contract.get(
                    "invocation_receipt_required", False
                ),
                "transport_preflight": role_contract.get(
                    "transport_preflight"
                ),
                "served_model_attestation": "UNAVAILABLE",
                "exact_token_budget_attestation": "UNAVAILABLE",
                "workspace_tool_use_attestation": "CONTROLLER_OBSERVED_ONLY",
                "strict_transport_evidence": False,
            },
            "outcome_reader_authorization": (
                "EVALUATE_AFTER_ALL_ROLE_OUTPUTS_FROZEN"
            ),
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "manifest_digest",
    )
    write_once_json(frozen_root / "manifest.json", manifest)
    checkpoint = self_digest(
        {
            "schema_id": "action_experiment_checkpoint",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "manifest_digest": manifest["manifest_digest"],
            "completed_count": 0,
            "next_sample_index": SAMPLE_INDICES[0],
            "role_output_count": 0,
            "event_head_digest": INITIAL_EVENT_HEAD,
            "terminal": False,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "checkpoint_digest",
    )
    _atomic_checkpoint(run_root / "checkpoint.json", checkpoint)
    return run_root


def _manifest(run_root: Path) -> dict[str, Any]:
    value = load_json_strict(run_root / "frozen" / "manifest.json")
    verify_self_digest(value, "manifest_digest")
    return value


def _context(run_root: Path, sample_index: int) -> dict[str, Any]:
    value = load_json_strict(
        run_root / "frozen" / "contexts" / f"sample-{sample_index:03d}.json"
    )
    _verify_context_self_digest(value)
    return value


def _checkpoint_value(run_root: Path) -> dict[str, Any]:
    value = load_json_strict(run_root / "checkpoint.json")
    verify_self_digest(value, "checkpoint_digest")
    return value


_INVOCATION_RECEIPT_KEYS = frozenset(
    {
        "role_key",
        "agent_task_id",
        "delivery_protocol",
        "fork_turns",
        "packet_digest",
        "packet_byte_length",
        "context_digest",
        "tool_use_status",
        "external_data_status",
        "served_model_attestation",
        "token_budget_attestation",
        "formal_role_call",
        "response_json_only",
    }
)


def _validate_invocation_receipt(
    *,
    role_key: str,
    receipt: Mapping[str, Any],
    context_digest: str,
) -> None:
    if not isinstance(receipt, Mapping) or frozenset(receipt) != _INVOCATION_RECEIPT_KEYS:
        raise ActionExperimentStoreError("INVOCATION_RECEIPT_SHAPE_INVALID")
    if (
        receipt.get("role_key") != role_key
        or not isinstance(receipt.get("agent_task_id"), str)
        or not str(receipt["agent_task_id"]).strip()
        or receipt.get("delivery_protocol")
        != "INITIAL_MESSAGE_DIRECT_INLINE_CANONICAL_PACKET_V1"
        or receipt.get("fork_turns") != "none"
        or not isinstance(receipt.get("packet_digest"), str)
        or _DIGEST.fullmatch(str(receipt["packet_digest"])) is None
        or type(receipt.get("packet_byte_length")) is not int
        or int(receipt["packet_byte_length"]) <= 0
        or receipt.get("context_digest") != context_digest
        or receipt.get("tool_use_status") != "NO_TOOL_CALL_OBSERVED"
        or receipt.get("external_data_status")
        != "NO_EXTERNAL_DATA_OBSERVED"
        or receipt.get("served_model_attestation") != "UNATTESTED"
        or receipt.get("token_budget_attestation") != "UNATTESTED"
        or receipt.get("formal_role_call") is not True
        or receipt.get("response_json_only") is not True
    ):
        raise ActionExperimentStoreError("INVOCATION_RECEIPT_INVALID")


def record_action_case(
    *,
    run_root: Path,
    sample_index: int,
    semantic_outputs: Mapping[str, Mapping[str, Any]],
    invocation_receipts: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate all six outputs, then append one immutable case event."""

    run_root = Path(run_root).resolve()
    manifest = _manifest(run_root)
    checkpoint = _checkpoint_value(run_root)
    if checkpoint.get("terminal") is not False:
        raise ActionExperimentStoreError("RUN_ALREADY_TERMINAL")
    if sample_index != checkpoint.get("next_sample_index"):
        raise ActionExperimentStoreError("SAMPLE_NOT_NEXT")
    if frozenset(semantic_outputs) != frozenset(EXPECTED_ROLE_KEYS):
        raise ActionExperimentStoreError("ROLE_OUTPUT_KEYS_INVALID")
    context = _context(run_root, sample_index)
    direct_transport = (
        manifest.get("role_transport", {}).get("delivery_protocol")
        == "INITIAL_MESSAGE_DIRECT_INLINE_CANONICAL_PACKET_V1"
    )
    receipts = invocation_receipts or {}
    if direct_transport:
        if frozenset(receipts) != frozenset(EXPECTED_ROLE_KEYS):
            raise ActionExperimentStoreError(
                "DIRECT_INLINE_INVOCATION_RECEIPTS_REQUIRED"
            )
        for role_key in EXPECTED_ROLE_KEYS:
            _validate_invocation_receipt(
                role_key=role_key,
                receipt=receipts[role_key],
                context_digest=str(context["context_digest"]),
            )
    validations = {
        role_key: validate_semantic_output(
            role_key=role_key,
            output=semantic_outputs[role_key],
            context=context,
        )
        for role_key in EXPECTED_ROLE_KEYS
    }
    single_score = arm_preoutcome_score(
        arm="SINGLE_STRONG",
        validations=tuple(
            validations[key]
            for key in (
                "single-proposal",
                "single-self-review",
                "single-selection",
            )
        ),
    )
    cluster_score = arm_preoutcome_score(
        arm="BLIND_THREE_ROLE_CLUSTER",
        validations=tuple(
            validations[key]
            for key in (
                "cluster-proposal",
                "cluster-challenge",
                "cluster-selection",
            )
        ),
    )
    output_digests: dict[str, str] = {}
    for role_key in EXPECTED_ROLE_KEYS:
        receipt = receipts.get(role_key, {})
        envelope = self_digest(
            {
                "schema_id": "action_role_output",
                "schema_version": "1.0.0",
                "sample_index": sample_index,
                "role_key": role_key,
                "context_digest": context["context_digest"],
                "semantic_output": dict(semantic_outputs[role_key]),
                "semantic_digest": validations[role_key].semantic_digest,
                "validation": validations[role_key].document(),
                "invocation_receipt": dict(receipt),
                "system_mode": SYSTEM_MODE,
                "external_execution_authority": EXECUTION_AUTHORITY,
                "executable": False,
            },
            "output_digest",
        )
        output_path = (
            run_root
            / "outputs"
            / f"sample-{sample_index:03d}"
            / f"{role_key}.json"
        )
        write_once_json(output_path, envelope)
        output_digests[role_key] = str(envelope["output_digest"])
    event = self_digest(
        {
            "schema_id": "action_case_event",
            "schema_version": "1.0.0",
            "run_id": manifest["run_id"],
            "manifest_digest": manifest["manifest_digest"],
            "sample_index": sample_index,
            "previous_event_digest": checkpoint["event_head_digest"],
            "context_digest": context["context_digest"],
            "output_digests": output_digests,
            "single_arm_score": single_score,
            "cluster_arm_score": cluster_score,
            "selected_actions": {
                "single": single_score["selected_action"],
                "cluster": cluster_score["selected_action"],
            },
            "future_outcome_used": False,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "event_digest",
    )
    write_once_json(
        run_root / "events" / f"sample-{sample_index:03d}.json", event
    )
    completed = int(checkpoint["completed_count"]) + 1
    next_index = sample_index + 1 if sample_index < SAMPLE_INDICES[-1] else None
    next_checkpoint = self_digest(
        {
            "schema_id": "action_experiment_checkpoint",
            "schema_version": "1.0.0",
            "run_id": manifest["run_id"],
            "manifest_digest": manifest["manifest_digest"],
            "completed_count": completed,
            "next_sample_index": next_index,
            "role_output_count": completed * len(EXPECTED_ROLE_KEYS),
            "event_head_digest": event["event_digest"],
            "terminal": completed == len(SAMPLE_INDICES),
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "checkpoint_digest",
    )
    _atomic_checkpoint(run_root / "checkpoint.json", next_checkpoint)
    return event


def verify_action_experiment(run_root: Path) -> dict[str, Any]:
    """Recompute the immutable event chain and compare the mutable checkpoint."""

    run_root = Path(run_root).resolve()
    manifest = _manifest(run_root)
    previous = INITIAL_EVENT_HEAD
    completed = 0
    for sample_index in SAMPLE_INDICES:
        event_path = run_root / "events" / f"sample-{sample_index:03d}.json"
        if not event_path.exists():
            break
        event = load_json_strict(event_path)
        verify_self_digest(event, "event_digest")
        if (
            event.get("sample_index") != sample_index
            or event.get("previous_event_digest") != previous
            or event.get("manifest_digest") != manifest["manifest_digest"]
            or event.get("future_outcome_used") is not False
        ):
            raise ActionExperimentStoreError("EVENT_CHAIN_INVALID")
        context = _context(run_root, sample_index)
        if event.get("context_digest") != context["context_digest"]:
            raise ActionExperimentStoreError("EVENT_CONTEXT_BINDING_INVALID")
        for role_key in EXPECTED_ROLE_KEYS:
            output_path = (
                run_root
                / "outputs"
                / f"sample-{sample_index:03d}"
                / f"{role_key}.json"
            )
            output = load_json_strict(output_path)
            output_digest = verify_self_digest(output, "output_digest")
            if output_digest != event["output_digests"].get(role_key):
                raise ActionExperimentStoreError("EVENT_OUTPUT_BINDING_INVALID")
            validate_semantic_output(
                role_key=role_key,
                output=output["semantic_output"],
                context=context,
            )
            if (
                manifest.get("role_transport", {}).get("delivery_protocol")
                == "INITIAL_MESSAGE_DIRECT_INLINE_CANONICAL_PACKET_V1"
            ):
                _validate_invocation_receipt(
                    role_key=role_key,
                    receipt=output.get("invocation_receipt", {}),
                    context_digest=str(context["context_digest"]),
                )
        previous = str(event["event_digest"])
        completed += 1
    checkpoint = _checkpoint_value(run_root)
    expected_next = (
        SAMPLE_INDICES[completed] if completed < len(SAMPLE_INDICES) else None
    )
    if (
        checkpoint.get("manifest_digest") != manifest["manifest_digest"]
        or checkpoint.get("completed_count") != completed
        or checkpoint.get("next_sample_index") != expected_next
        or checkpoint.get("role_output_count") != completed * len(EXPECTED_ROLE_KEYS)
        or checkpoint.get("event_head_digest") != previous
        or checkpoint.get("terminal") is not (completed == len(SAMPLE_INDICES))
    ):
        raise ActionExperimentStoreError("CHECKPOINT_DOES_NOT_MATCH_EVENT_CHAIN")
    return {
        "run_id": manifest["run_id"],
        "manifest_digest": manifest["manifest_digest"],
        "completed_count": completed,
        "next_sample_index": expected_next,
        "role_output_count": completed * len(EXPECTED_ROLE_KEYS),
        "event_head_digest": previous,
        "terminal": completed == len(SAMPLE_INDICES),
        "integrity": "PASS",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }


def utc_now_z() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


__all__ = [
    "ActionExperimentStoreError",
    "EXPECTED_ROLE_KEYS",
    "FrozenActionDatasetAdapter",
    "FrozenOutcomeDatasetAdapter",
    "prepare_action_experiment",
    "record_action_case",
    "utc_now_z",
    "verify_action_experiment",
]
