"""Pure builders for V3.3.2 pre-outcome paper capability assessment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
from typing import Any, Mapping, Sequence

from ...domain.contracts.canonical import canonical_bytes, canonical_digest
from ...domain.market_cycle.attention import AgentRegistry, AttentionRequest
from ...domain.market_cycle.contracts import (
    ArtifactRef,
    BehaviorPlan,
    HypothesisRecord,
    InputSnapshot,
)
from ...domain.market_cycle.experiment import ExperimentPolicyV1
from ...domain.market_cycle.paper import (
    PAPER_BRACKET_ELIGIBLE_ACTIONS,
    PAPER_NON_EXECUTABLE_ACTIONS,
    PaperExecutionIntentV1,
    PaperLedgerRecordV1,
)
from ...domain.market_cycle.paper_capability_evaluation import (
    ATTENTION_SCHEDULING_EVIDENCE_SOURCE_KINDS,
    PAPER_ASSESSMENT_VECTOR_KEYS,
    PAPER_BLINDNESS_BASIS,
    PAPER_CAPABILITY_CRITERIA,
    PAPER_EVIDENCE_SOURCE_KINDS,
    BoundAttentionSchedulingPointV1,
    BoundPaperDecisionPointV1,
    PaperCapabilityEvaluationError,
    PaperCapabilityFindingV1,
    PaperEvidenceSpanV1,
    PreOutcomePaperCapabilityAssessmentV1,
    PreOutcomePaperCapabilityTaskV1,
    paper_capability_vector_for,
)


@dataclass(frozen=True, slots=True)
class PaperDecisionEvidenceInputV1:
    """Exact runtime-owned inputs for one Agent-authored paper decision point."""

    snapshot: InputSnapshot
    snapshot_ref: ArtifactRef
    request_document: Mapping[str, Any]
    paper_context: Mapping[str, Any]
    hypothesis: HypothesisRecord
    execution_intent_request_document: Mapping[str, Any]
    execution_intent: PaperExecutionIntentV1
    pre_ledger_head: PaperLedgerRecordV1
    post_ledger_head: PaperLedgerRecordV1
    attention_request: AttentionRequest
    cycle_stage: str = "BEHAVIOR_PLANNED"


@dataclass(frozen=True, slots=True)
class AttentionSchedulingEvidenceInputV1:
    """Exact facts for one Agent attention choice; no paper command is required."""

    snapshot: InputSnapshot
    snapshot_ref: ArtifactRef
    request_document: Mapping[str, Any]
    paper_context: Mapping[str, Any]
    hypothesis: HypothesisRecord
    behavior_plan: BehaviorPlan
    pre_ledger_head: PaperLedgerRecordV1
    attention_decision_request_document: Mapping[str, Any]
    attention_request: AttentionRequest
    attention_receipt_document: Mapping[str, Any]
    current_agent: AgentRegistry


PaperCapabilityEvidenceInputV1 = (
    PaperDecisionEvidenceInputV1 | AttentionSchedulingEvidenceInputV1
)


_ATTENTION_DECISION_REQUEST_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "logical_agent_id",
        "agent_generation",
        "continuity_nonce",
        "symbol",
        "account_id",
        "expected_account_version",
        "ledger_head_record_sha256",
        "paper_context_sha256",
        "decision_request_sha256",
        "agent_request_document_sha256",
        "behavior_plan_id",
        "behavior_plan_sha256",
        "agent_decision_sha256",
        "data_slice_sha256",
        "data_cursor",
        "attention_revision",
        "required_supersedes",
        "issued_at",
        "valid_until",
        "output_contract",
        "output_relative_path",
        "instructions",
    }
)
_ATTENTION_RECEIPT_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "attention_decision_request_sha256",
        "agent_request_document_sha256",
        "behavior_plan_sha256",
        "paper_context_sha256",
        "ledger_head_record_sha256",
        "data_cursor",
        "logical_agent_id",
        "agent_generation",
        "continuity_nonce",
        "symbol",
        "account_id",
        "attention_request_id",
        "attention_request_sha256",
        "attention_document_sha256",
        "received_at",
    }
)


def _time(value: object, *, field: str) -> datetime:
    if type(value) is not str:
        raise PaperCapabilityEvaluationError(
            f"{field} must be an offset ISO-8601 timestamp"
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PaperCapabilityEvaluationError(
            f"{field} must be an offset ISO-8601 timestamp"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperCapabilityEvaluationError(
            f"{field} must be an offset ISO-8601 timestamp"
        )
    return parsed


def _verify_snapshot_ref(snapshot: InputSnapshot, reference: ArtifactRef) -> None:
    if not isinstance(snapshot, InputSnapshot) or not isinstance(reference, ArtifactRef):
        raise PaperCapabilityEvaluationError(
            "snapshot and snapshot_ref must be sealed market-cycle contracts"
        )
    raw = canonical_bytes(snapshot.to_dict())
    if (
        reference.artifact_type != "InputSnapshot"
        or reference.artifact_id != snapshot.snapshot_id
        or reference.size_bytes != len(raw)
        or reference.sha256 != hashlib.sha256(raw).hexdigest()
    ):
        raise PaperCapabilityEvaluationError(
            "snapshot_ref does not bind the supplied InputSnapshot"
        )


def _verify_policy(
    policy: ExperimentPolicyV1, *, capability_id: str, snapshot: InputSnapshot
) -> Mapping[str, Any]:
    if not isinstance(policy, ExperimentPolicyV1):
        raise PaperCapabilityEvaluationError("policy must be ExperimentPolicyV1")
    if (
        policy.phase != "CAPABILITY_PILOT"
        or policy.capability_ids != (capability_id,)
        or capability_id not in PAPER_CAPABILITY_CRITERIA
    ):
        raise PaperCapabilityEvaluationError(
            "paper capability pilot requires one matching singleton policy"
        )
    if not policy.local_paper_authorized or policy.paper_account is None:
        raise PaperCapabilityEvaluationError(
            "paper capability pilot requires an isolated local paper account"
        )
    if (
        policy.venue_id != snapshot.venue_id
        or policy.instrument_id != snapshot.instrument_id
        or policy.market_contract_identity != snapshot.contract_identity
        or policy.data_profile != snapshot.data_profile
        or policy.decision_horizon_seconds != snapshot.outcome_horizon_seconds
        or policy.outcome_tolerance_seconds != snapshot.outcome_tolerance_seconds
    ):
        raise PaperCapabilityEvaluationError(
            "policy and InputSnapshot identity or horizon differ"
        )
    return policy.paper_account


def _verify_request_and_context(
    evidence: PaperCapabilityEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    paper_policy: Mapping[str, Any],
) -> tuple[str, str, tuple[str, ...]]:
    request = evidence.request_document
    context = evidence.paper_context
    if not isinstance(request, Mapping) or not isinstance(context, Mapping):
        raise PaperCapabilityEvaluationError(
            "request_document and paper_context must be objects"
        )
    packet = request.get("packet")
    packet_sha256 = request.get("packet_sha256")
    if (
        not isinstance(packet, Mapping)
        or packet.get("cycle_id") != evidence.snapshot.cycle_id
        or packet.get("paper_context") != context
        or packet_sha256 != canonical_digest(packet)
    ):
        raise PaperCapabilityEvaluationError(
            "Agent request does not bind the exact paper context"
        )
    context_sha256 = context.get("paper_context_sha256")
    candidate = dict(context)
    candidate.pop("paper_context_sha256", None)
    if (
        context.get("schema_id")
        != "agent-trade-emotion.v332-paper-decision-context"
        or context.get("schema_version") != "1.2.0"
        or context.get("status") != "OBSERVED"
        or context.get("cycle_id") != evidence.snapshot.cycle_id
        or context.get("snapshot_ref") != evidence.snapshot_ref.to_dict()
        or context.get("experiment_policy_sha256") != policy.policy_sha256
        or context_sha256 != canonical_digest(candidate)
    ):
        raise PaperCapabilityEvaluationError("paper context binding is invalid")
    action_space = context.get("paper_action_space")
    if (
        not isinstance(action_space, Mapping)
        or action_space.get("schema_id")
        != "agent-trade-emotion.paper-action-space"
        or action_space.get("schema_version") != "1.0.0"
    ):
        raise PaperCapabilityEvaluationError(
            "paper context lacks the published paper action space"
        )
    account = context.get("account")
    head = context.get("ledger_head")
    if not isinstance(account, Mapping) or not isinstance(head, Mapping):
        raise PaperCapabilityEvaluationError("paper context lacks account or ledger head")
    pre = evidence.pre_ledger_head
    if (
        head.get("revision") != pre.revision
        or head.get("record_sha256") != pre.record_sha256
        or account.get("account_id") != paper_policy["account_id"]
        or account.get("version") != pre.revision
        or account.get("owner_logical_agent_id") != paper_policy["logical_agent_id"]
        or account.get("owner_agent_generation") != paper_policy["agent_generation"]
        or account.get("permitted_symbol") != policy.instrument_id
        or account.get("account_mode") != paper_policy["account_mode"]
        or account.get("base_currency") != paper_policy["base_currency"]
    ):
        raise PaperCapabilityEvaluationError(
            "paper context account or pre-ledger binding is invalid"
        )
    context_policy = context.get("paper_account_policy")
    if not isinstance(context_policy, Mapping) or any(
        context_policy.get(field) != paper_policy[field]
        for field in (
            "account_id",
            "logical_agent_id",
            "agent_generation",
            "account_mode",
            "base_currency",
            "max_position_notional",
            "max_decision_loss",
            "max_observed_drawdown",
        )
    ):
        raise PaperCapabilityEvaluationError(
            "paper context does not bind the experiment account policy"
        )
    prior_values = context.get("prior_execution_intents")
    if not isinstance(prior_values, list):
        raise PaperCapabilityEvaluationError(
            "paper context prior_execution_intents must be an array"
        )
    try:
        prior_intents = tuple(
            PaperExecutionIntentV1.from_dict(item) for item in prior_values
        )
    except (TypeError, ValueError) as exc:
        raise PaperCapabilityEvaluationError(
            "paper context contains an invalid prior intent"
        ) from exc
    if any(
        item.account_id != paper_policy["account_id"]
        or item.logical_agent_id != paper_policy["logical_agent_id"]
        or item.agent_generation != paper_policy["agent_generation"]
        or item.symbol != policy.instrument_id
        for item in prior_intents
    ):
        raise PaperCapabilityEvaluationError(
            "paper context prior intent identity is inconsistent"
        )
    latest = context.get("latest_transition")
    if latest != (None if not prior_intents else prior_intents[-1].to_dict()):
        raise PaperCapabilityEvaluationError(
            "paper context latest transition does not bind its prior-intent tail"
        )
    _context_continuity_binding(context, prior_intents=prior_intents)
    return (
        str(packet_sha256),
        canonical_digest(request),
        tuple(item.intent_sha256 for item in prior_intents),
    )


def _context_continuity_binding(
    context: Mapping[str, Any],
    *,
    prior_intents: Sequence[PaperExecutionIntentV1],
) -> tuple[str, str | None, str | None, Mapping[str, str], str, str]:
    status = context.get("prior_decision_status")
    latest = context.get("latest_prior_decision")
    projection = context.get("episode_exposure_projection")
    if not isinstance(projection, Mapping):
        raise PaperCapabilityEvaluationError(
            "paper context lacks an episode exposure projection"
        )
    projection_status = projection.get("status")
    if projection_status not in {
        "NO_PRIOR_INTENT",
        "DERIVED_UNAMBIGUOUS",
        "AMBIGUOUS",
        "UNKNOWN",
    }:
        raise PaperCapabilityEvaluationError(
            "paper context episode exposure projection status is invalid"
        )
    if projection.get("derivation") != "READ_ONLY_FACT_PROJECTION_NOT_AGENT_DECISION":
        raise PaperCapabilityEvaluationError(
            "paper context projection must remain a read-only fact projection"
        )
    projection_sources = projection.get("source_refs")
    head = context.get("ledger_head")
    if prior_intents:
        if (
            projection_status == "NO_PRIOR_INTENT"
            or not isinstance(projection_sources, Mapping)
            or not isinstance(head, Mapping)
            or projection_sources.get("execution_intent_sha256")
            != prior_intents[-1].intent_sha256
            or projection_sources.get("ledger_head_record_sha256")
            != head.get("record_sha256")
            or projection.get("episode_id") != prior_intents[-1].episode_id
            or projection.get("latest_transition_id")
            != prior_intents[-1].transition_id
            or projection.get("role") != prior_intents[-1].role
        ):
            raise PaperCapabilityEvaluationError(
                "paper context projection does not bind the latest intent and account head"
            )
    elif projection_status != "NO_PRIOR_INTENT" or projection_sources != {}:
        raise PaperCapabilityEvaluationError(
            "paper context empty intent history cannot project an episode"
        )
    projection_sha256 = canonical_digest(projection)
    if status == "PRIOR_COMPLETE_OBSERVED":
        if not isinstance(latest, Mapping) or frozenset(latest) != {
            "decision_cycle_id",
            "decision_sha256",
            "execution_intent_sha256",
            "cycle_stage",
            "artifact_refs",
        }:
            raise PaperCapabilityEvaluationError(
                "completed prior decision binding is incomplete"
            )
        if not prior_intents or (
            latest.get("decision_cycle_id") != prior_intents[-1].decision_cycle_id
            or latest.get("decision_sha256") != prior_intents[-1].decision_sha256
            or latest.get("execution_intent_sha256")
            != prior_intents[-1].intent_sha256
            or latest.get("cycle_stage") != "COMPLETE"
        ):
            raise PaperCapabilityEvaluationError(
                "completed prior decision does not bind the latest exact intent"
            )
        raw_refs = latest.get("artifact_refs")
        expected_types = ("HypothesisRecord", "BehaviorPlan", "Outcome", "Review")
        if not isinstance(raw_refs, Mapping) or frozenset(raw_refs) != frozenset(
            expected_types
        ):
            raise PaperCapabilityEvaluationError(
                "completed prior decision artifact refs are incomplete"
            )
        try:
            refs = {
                artifact_type: ArtifactRef.from_dict(raw_refs[artifact_type])
                for artifact_type in expected_types
            }
        except (TypeError, ValueError) as exc:
            raise PaperCapabilityEvaluationError(
                "completed prior decision artifact ref is invalid"
            ) from exc
        if any(refs[kind].artifact_type != kind for kind in expected_types):
            raise PaperCapabilityEvaluationError(
                "completed prior decision artifact type is invalid"
            )
        return (
            str(status),
            str(latest["decision_cycle_id"]),
            str(latest["execution_intent_sha256"]),
            {kind: refs[kind].sha256 for kind in expected_types},
            str(projection_status),
            projection_sha256,
        )
    if status not in {
        "NO_PRIOR_INTENT",
        "UNAVAILABLE_CYCLE_REPOSITORY",
        "UNAVAILABLE_PRIOR_DECISION_ARTIFACT",
        "PRIOR_OUTCOME_REVIEW_PENDING",
    } or latest is not None:
        raise PaperCapabilityEvaluationError(
            "incomplete prior decision status cannot claim completed artifacts"
        )
    if not prior_intents and status != "NO_PRIOR_INTENT":
        raise PaperCapabilityEvaluationError(
            "paper context prior decision status conflicts with empty intent history"
        )
    return (
        str(status),
        None,
        None,
        {},
        str(projection_status),
        projection_sha256,
    )


def _verify_hypothesis(
    evidence: PaperCapabilityEvidenceInputV1,
    *,
    request_sha256: str,
) -> None:
    hypothesis = evidence.hypothesis
    snapshot = evidence.snapshot
    if not isinstance(hypothesis, HypothesisRecord) or (
        hypothesis.cycle_id != snapshot.cycle_id
        or hypothesis.input_snapshot_ref != evidence.snapshot_ref
        or hypothesis.agent_request_sha256 != request_sha256
        or hypothesis.outcome_horizon_seconds != snapshot.outcome_horizon_seconds
        or hypothesis.outcome_tolerance_seconds != snapshot.outcome_tolerance_seconds
        or hypothesis.agent_decision_sha256
        != hashlib.sha256(hypothesis.agent_decision_text.encode("utf-8")).hexdigest()
    ):
        raise PaperCapabilityEvaluationError(
            "HypothesisRecord does not bind the exact request and snapshot"
        )


def _verify_behavior_plan(evidence: AttentionSchedulingEvidenceInputV1) -> None:
    plan = evidence.behavior_plan
    hypothesis = evidence.hypothesis
    if not isinstance(plan, BehaviorPlan):
        raise PaperCapabilityEvaluationError("behavior_plan must be BehaviorPlan")
    hypothesis_raw = canonical_bytes(hypothesis.to_dict())
    reference = plan.hypothesis_record_ref
    if (
        plan.cycle_id != evidence.snapshot.cycle_id
        or reference.artifact_type != "HypothesisRecord"
        or reference.artifact_id != hypothesis.record_id
        or reference.size_bytes != len(hypothesis_raw)
        or reference.sha256 != hashlib.sha256(hypothesis_raw).hexdigest()
        or plan.decision_at != hypothesis.decision_at
        or plan.agent_delivered_at != hypothesis.agent_delivered_at
        or plan.agent_request_sha256 != hypothesis.agent_request_sha256
        or plan.agent_delivery_path != hypothesis.agent_delivery_path
        or plan.agent_delivery_sha256 != hypothesis.agent_delivery_sha256
        or plan.agent_decision_text != hypothesis.agent_decision_text
        or plan.agent_decision_size_bytes != hypothesis.agent_decision_size_bytes
        or plan.agent_decision_sha256 != hypothesis.agent_decision_sha256
        or plan.projection_status != hypothesis.projection_status
        or plan.projection_reason != hypothesis.projection_reason
        or plan.hypothesis_index != hypothesis.hypothesis_index
        or plan.agent_action_text != hypothesis.agent_action_text
        or plan.agent_position_text != hypothesis.agent_position_text
        or plan.outcome_due_at != evidence.snapshot.outcome_due_at
        or plan.outcome_tolerance_seconds
        != evidence.snapshot.outcome_tolerance_seconds
        or plan.theory_identity != hypothesis.theory_identity
        or _time(plan.sealed_at, field="behavior_plan.sealed_at")
        < _time(hypothesis.sealed_at, field="hypothesis.sealed_at")
    ):
        raise PaperCapabilityEvaluationError(
            "BehaviorPlan does not bind the exact sealed hypothesis"
        )


def _verify_attention_scheduling_sidecars(
    evidence: AttentionSchedulingEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    paper_policy: Mapping[str, Any],
    request_sha256: str,
) -> tuple[str, str, str, str]:
    issued = evidence.attention_decision_request_document
    receipt = evidence.attention_receipt_document
    attention = evidence.attention_request
    current = evidence.current_agent
    plan = evidence.behavior_plan
    context = evidence.paper_context
    pre = evidence.pre_ledger_head
    cycle_id = evidence.snapshot.cycle_id
    output_contract = issued.get("output_contract")
    legacy_output_contract = (
        "trade_system.theory_paper_v2.domain.market_cycle.attention."
        "AttentionRequest"
    )
    structured_output_contract_valid = bool(
        isinstance(output_contract, Mapping)
        and output_contract.get("schema_id")
        == "agent-trade-emotion.attention-decision-output-contract"
        and output_contract.get("schema_version") == "1.0.0"
        and output_contract.get("canonical_encoding")
        == "RFC8259_CANONICAL_COMPACT_UTF8_SORTED_KEYS_PLUS_ONE_NEWLINE"
        and output_contract.get("output_relative_path")
        == "transport/attention-decision.json"
        and output_contract.get("fixed_values")
        == {
            "logical_agent_id": current.logical_agent_id,
            "agent_generation": current.generation,
            "continuity_nonce": current.continuity_nonce,
            "symbol": policy.instrument_id,
            "hypothesis_or_episode_ref": cycle_id,
            "position_and_open_order_ref": paper_policy["account_id"],
            "data_cursor": attention.data_cursor,
            "supersedes": attention.supersedes,
        }
        and isinstance(output_contract.get("exact_fields"), list)
        and set(output_contract["exact_fields"])
        == {
            "request_id",
            "logical_agent_id",
            "agent_generation",
            "continuity_nonce",
            "symbol",
            "mode",
            "issued_at",
            "continue_until",
            "earliest_wake_at",
            "latest_useful_at",
            "reason_summary",
            "requested_focus",
            "hypothesis_or_episode_ref",
            "position_and_open_order_ref",
            "data_cursor",
            "supersedes",
        }
        and len(output_contract["exact_fields"]) == 16
        and isinstance(output_contract.get("field_constraints"), Mapping)
        and isinstance(output_contract.get("mode_constraints"), Mapping)
        and isinstance(output_contract.get("global_constraints"), list)
    )
    if (
        not isinstance(issued, Mapping)
        or frozenset(issued) != _ATTENTION_DECISION_REQUEST_FIELDS
        or issued.get("schema_id")
        != "agent-trade-emotion.attention-decision-request"
        or issued.get("schema_version") != "1.0.0"
    ):
        raise PaperCapabilityEvaluationError(
            "attention decision request sidecar is invalid"
        )
    if (
        not isinstance(receipt, Mapping)
        or frozenset(receipt) != _ATTENTION_RECEIPT_FIELDS
        or receipt.get("schema_id")
        != "agent-trade-emotion.attention-decision-receipt"
        or receipt.get("schema_version") != "1.0.0"
    ):
        raise PaperCapabilityEvaluationError("trusted attention receipt is invalid")
    if not isinstance(attention, AttentionRequest) or not isinstance(
        current, AgentRegistry
    ):
        raise PaperCapabilityEvaluationError(
            "attention request and current Agent registry are required"
        )
    if (
        current.physical_task_id is None
        or current.status not in {"ACTIVE", "IDLE"}
        or current.logical_agent_id != attention.logical_agent_id
        or current.generation != attention.agent_generation
        or current.continuity_nonce != attention.continuity_nonce
        or current.symbol != attention.symbol
    ):
        raise PaperCapabilityEvaluationError(
            "attention request does not bind the current physical Agent"
        )

    request_document_sha256 = hashlib.sha256(
        canonical_bytes(evidence.request_document) + b"\n"
    ).hexdigest()
    plan_sha256 = canonical_digest(plan.to_dict())
    issued_sha256 = hashlib.sha256(canonical_bytes(issued) + b"\n").hexdigest()
    attention_document_sha256 = hashlib.sha256(
        canonical_bytes(attention.to_dict()) + b"\n"
    ).hexdigest()
    receipt_sha256 = hashlib.sha256(canonical_bytes(receipt) + b"\n").hexdigest()
    if (
        issued.get("cycle_id") != cycle_id
        or issued.get("logical_agent_id") != current.logical_agent_id
        or issued.get("agent_generation") != current.generation
        or issued.get("continuity_nonce") != current.continuity_nonce
        or issued.get("symbol") != policy.instrument_id
        or issued.get("account_id") != paper_policy["account_id"]
        or issued.get("expected_account_version") != pre.revision
        or issued.get("ledger_head_record_sha256") != pre.record_sha256
        or issued.get("paper_context_sha256")
        != context.get("paper_context_sha256")
        or issued.get("decision_request_sha256") != request_sha256
        or issued.get("agent_request_document_sha256")
        != request_document_sha256
        or issued.get("behavior_plan_id") != plan.plan_id
        or issued.get("behavior_plan_sha256") != plan_sha256
        or issued.get("agent_decision_sha256") != plan.agent_decision_sha256
        or not isinstance(issued.get("data_slice_sha256"), str)
        or issued.get("data_cursor") != attention.data_cursor
        or issued.get("required_supersedes") != attention.supersedes
        or type(issued.get("attention_revision")) is not int
        or issued.get("attention_revision", -1) < 0
        or (
            output_contract != legacy_output_contract
            and not structured_output_contract_valid
        )
        or issued.get("output_relative_path")
        != "transport/attention-decision.json"
        or not isinstance(issued.get("instructions"), str)
        or not issued.get("instructions")
    ):
        raise PaperCapabilityEvaluationError(
            "attention sidecar does not bind context, cursor, plan and current Agent"
        )
    if (
        attention.logical_agent_id != paper_policy["logical_agent_id"]
        or attention.agent_generation != paper_policy["agent_generation"]
        or attention.symbol != policy.instrument_id
        or attention.hypothesis_or_episode_ref != cycle_id
        or attention.position_and_open_order_ref != paper_policy["account_id"]
    ):
        raise PaperCapabilityEvaluationError(
            "attention request does not bind the exact cycle and paper account"
        )
    issued_at = _time(issued.get("issued_at"), field="attention_sidecar.issued_at")
    valid_until = _time(
        issued.get("valid_until"), field="attention_sidecar.valid_until"
    )
    received_at = _time(receipt.get("received_at"), field="attention_receipt.received_at")
    if not (
        _time(plan.sealed_at, field="behavior_plan.sealed_at")
        <= issued_at
        <= _time(attention.issued_at, field="attention.issued_at")
        <= received_at
        <= valid_until
        and _time(attention.latest_useful_at, field="attention.latest_useful_at")
        <= valid_until
        and received_at
        < _time(evidence.snapshot.outcome_due_at, field="snapshot.outcome_due_at")
    ):
        raise PaperCapabilityEvaluationError(
            "attention sidecar or trusted receipt chronology is invalid"
        )
    expected_receipt = {
        "schema_id": "agent-trade-emotion.attention-decision-receipt",
        "schema_version": "1.0.0",
        "cycle_id": cycle_id,
        "attention_decision_request_sha256": issued_sha256,
        "agent_request_document_sha256": request_document_sha256,
        "behavior_plan_sha256": plan_sha256,
        "paper_context_sha256": context["paper_context_sha256"],
        "ledger_head_record_sha256": pre.record_sha256,
        "data_cursor": attention.data_cursor,
        "logical_agent_id": attention.logical_agent_id,
        "agent_generation": attention.agent_generation,
        "continuity_nonce": attention.continuity_nonce,
        "symbol": attention.symbol,
        "account_id": paper_policy["account_id"],
        "attention_request_id": attention.request_id,
        "attention_request_sha256": attention.agent_owned_sha256,
        "attention_document_sha256": attention_document_sha256,
        "received_at": receipt["received_at"],
    }
    if dict(receipt) != expected_receipt:
        raise PaperCapabilityEvaluationError(
            "trusted attention receipt does not bind exact Agent-owned bytes"
        )
    return (
        issued_sha256,
        attention_document_sha256,
        receipt_sha256,
        str(receipt["received_at"]),
    )


def _verify_intent_request(
    evidence: PaperDecisionEvidenceInputV1,
    *,
    request_sha256: str,
) -> None:
    document = evidence.execution_intent_request_document
    intent = evidence.execution_intent
    if not isinstance(document, Mapping):
        raise PaperCapabilityEvaluationError(
            "execution_intent_request_document must be an object"
        )
    request_document_bytes = canonical_bytes(evidence.request_document) + b"\n"
    intent_request_bytes = canonical_bytes(document) + b"\n"
    output_contract = document.get("output_contract")
    readable_text_constraint = {
        "json_type": "STRING",
        "non_empty_after_strip": True,
        "maximum_characters": 16_384,
    }
    output_contract_fields = {
        "schema_id",
        "schema_version",
        "canonical_encoding",
        "write_semantics",
        "canonical_decimal_format",
        "output_relative_path",
        "exact_fields",
        "fixed_values",
        "dynamic_values",
        "allowed_values",
        "field_constraints",
        "paper_action_space",
        "context_values",
        "state_shapes",
        "command_shape",
        "bracket_shape",
        "action_constraints",
        "global_constraints",
    }
    field_constraints = (
        output_contract.get("field_constraints")
        if isinstance(output_contract, Mapping)
        else None
    )
    action_constraints = (
        output_contract.get("action_constraints")
        if isinstance(output_contract, Mapping)
        else None
    )
    expected_fixed_values = {
        "schema_id": "agent-trade-emotion.paper-execution-intent",
        "schema_version": "1.3.0",
        "decision_request_sha256": request_sha256,
        "paper_context_sha256": intent.paper_context_sha256,
        "ledger_head_record_sha256": intent.ledger_head_record_sha256,
        "decision_cycle_id": intent.decision_cycle_id,
        "decision_sha256": intent.decision_sha256,
        "account_id": intent.account_id,
        "logical_agent_id": intent.logical_agent_id,
        "agent_generation": intent.agent_generation,
        "expected_account_version": intent.expected_account_version,
        "symbol": intent.symbol,
    }
    fresh_output_contract_valid = (
        isinstance(output_contract, Mapping)
        and set(output_contract) == output_contract_fields
        and output_contract.get("schema_id")
        == "agent-trade-emotion.paper-execution-intent-output-contract"
        and output_contract.get("schema_version") == "1.2.0"
        and output_contract.get("output_relative_path")
        == "transport/paper-execution-intent.json"
        and output_contract.get("exact_fields") == list(intent.to_dict())
        and output_contract.get("fixed_values") == expected_fixed_values
        and isinstance(field_constraints, Mapping)
        and all(
            field_constraints.get(field_name) == readable_text_constraint
            for field_name in (
                "evidence_delta",
                "activation",
                "hard_invalidation",
            )
        )
        and canonical_bytes(output_contract.get("paper_action_space"))
        == canonical_bytes(evidence.paper_context.get("paper_action_space"))
        and isinstance(action_constraints, Mapping)
        and action_constraints.get("non_executable_actions")
        == sorted(PAPER_NON_EXECUTABLE_ACTIONS)
        and action_constraints.get("bracket_allowed_actions")
        == sorted(PAPER_BRACKET_ELIGIBLE_ACTIONS)
    )
    if (
        document.get("schema_id")
        != "agent-trade-emotion.paper-execution-intent-request"
        or document.get("schema_version") != "1.0.0"
        or hashlib.sha256(intent_request_bytes).hexdigest()
        != intent.execution_intent_request_sha256
        or document.get("cycle_id") != intent.decision_cycle_id
        or document.get("decision_request_sha256") != request_sha256
        or document.get("agent_request_document_sha256")
        != hashlib.sha256(request_document_bytes).hexdigest()
        or document.get("paper_context_sha256") != intent.paper_context_sha256
        or document.get("ledger_head_record_sha256")
        != intent.ledger_head_record_sha256
        or document.get("expected_account_version")
        != intent.expected_account_version
        or document.get("account_id") != intent.account_id
        or document.get("logical_agent_id") != intent.logical_agent_id
        or document.get("agent_generation") != intent.agent_generation
        or not isinstance(document.get("physical_task_id"), str)
        or document.get("symbol") != intent.symbol
        or document.get("decision_sha256") != intent.decision_sha256
        or intent.action not in document.get("allowed_actions", ())
        or document.get("output_schema_id")
        != "agent-trade-emotion.paper-execution-intent"
        or document.get("output_schema_version")
        != intent.wire_schema_version
        or intent.wire_schema_version != "1.3.0"
        or not fresh_output_contract_valid
    ):
        raise PaperCapabilityEvaluationError(
            "execution intent request does not bind the Agent intent"
        )
    if not (
        _time(document.get("issued_at"), field="intent_request.issued_at")
        <= _time(intent.authored_at, field="intent.authored_at")
        < _time(intent.valid_until, field="intent.valid_until")
        <= _time(document.get("valid_until"), field="intent_request.valid_until")
    ):
        raise PaperCapabilityEvaluationError("execution intent request window is invalid")


def _verify_intent_and_heads(
    evidence: PaperDecisionEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    paper_policy: Mapping[str, Any],
    request_sha256: str,
) -> None:
    intent = evidence.execution_intent
    hypothesis = evidence.hypothesis
    pre = evidence.pre_ledger_head
    post = evidence.post_ledger_head
    context = evidence.paper_context
    if not isinstance(intent, PaperExecutionIntentV1):
        raise PaperCapabilityEvaluationError(
            "execution_intent must be PaperExecutionIntentV1"
        )
    if (
        intent.decision_cycle_id != evidence.snapshot.cycle_id
        or intent.decision_sha256 != hypothesis.agent_decision_sha256
        or intent.decision_request_sha256 != request_sha256
        or intent.paper_context_sha256 != context.get("paper_context_sha256")
        or intent.ledger_head_record_sha256 != pre.record_sha256
        or intent.expected_account_version != pre.revision
        or intent.account_id != paper_policy["account_id"]
        or intent.logical_agent_id != paper_policy["logical_agent_id"]
        or intent.agent_generation != paper_policy["agent_generation"]
        or intent.symbol != policy.instrument_id
    ):
        raise PaperCapabilityEvaluationError(
            "execution intent identity or pre-state binding is invalid"
        )
    account = context["account"]
    current_quantity = Decimal("0")
    try:
        for position in account.get("positions", ()):
            if position.get("symbol") == intent.symbol:
                current_quantity = Decimal(str(position["quantity"]))
        pre_quantity = Decimal(str(intent.pre_state["signed_quantity"]))
        maximum_loss = Decimal(str(intent.risk_budget["maximum_loss"]))
        notional_cap = Decimal(str(intent.risk_budget["notional_cap"]))
        drawdown_cap = Decimal(str(intent.risk_budget["max_observed_drawdown"]))
    except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise PaperCapabilityEvaluationError(
            "execution intent state or risk binding is invalid"
        ) from exc
    if (
        pre_quantity != current_quantity
        or maximum_loss > Decimal(str(paper_policy["max_decision_loss"]))
        or notional_cap > Decimal(str(paper_policy["max_position_notional"]))
        or drawdown_cap > Decimal(str(paper_policy["max_observed_drawdown"]))
    ):
        raise PaperCapabilityEvaluationError(
            "execution intent exceeds or disagrees with the paper account state"
        )
    commands = (
        ()
        if intent.command is None
        else (
            intent.bracket.commands
            if intent.bracket is not None
            else (intent.command,)
        )
    )
    if any(
        command.cost_model_id != paper_policy["cost_model"]["model_id"]
        for command in commands
    ):
        raise PaperCapabilityEvaluationError(
            "execution intent commands do not bind the frozen cost model"
        )
    if not isinstance(pre, PaperLedgerRecordV1) or not isinstance(
        post, PaperLedgerRecordV1
    ):
        raise PaperCapabilityEvaluationError(
            "pre and post ledger heads must be PaperLedgerRecordV1"
        )
    expected_event = "INTENT_RECORDED" if intent.command is None else "COMMAND_ACCEPTED"
    try:
        ledger_intent_matches = canonical_bytes(
            post.payload.get("execution_intent")
        ) == canonical_bytes(intent.to_dict())
    except (TypeError, ValueError):
        ledger_intent_matches = False
    if (
        pre.account_id != intent.account_id
        or post.account_id != intent.account_id
        or post.revision != pre.revision + 1
        or post.previous_record_sha256 != pre.record_sha256
        or post.event_type != expected_event
        or not ledger_intent_matches
        or post.occurred_at < pre.occurred_at
    ):
        raise PaperCapabilityEvaluationError(
            "post-ledger head does not record the exact Agent intent"
        )
    _verify_intent_request(evidence, request_sha256=request_sha256)


def _verify_attention(
    evidence: PaperDecisionEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    paper_policy: Mapping[str, Any],
) -> None:
    request = evidence.attention_request
    if not isinstance(request, AttentionRequest) or (
        request.logical_agent_id != paper_policy["logical_agent_id"]
        or request.agent_generation != paper_policy["agent_generation"]
        or request.symbol != policy.instrument_id
        or request.hypothesis_or_episode_ref != evidence.snapshot.cycle_id
        or request.position_and_open_order_ref != paper_policy["account_id"]
        or _time(request.issued_at, field="attention.issued_at")
        < _time(evidence.hypothesis.sealed_at, field="hypothesis.sealed_at")
    ):
        raise PaperCapabilityEvaluationError(
            "attention request does not bind the exact Agent decision and account"
        )


def _source_bytes(
    evidence: PaperCapabilityEvidenceInputV1, source_kind: str
) -> bytes:
    if not isinstance(
        evidence, (PaperDecisionEvidenceInputV1, AttentionSchedulingEvidenceInputV1)
    ):
        raise PaperCapabilityEvaluationError(
            "evidence must be a supported paper capability evidence input"
        )
    if source_kind == "DECISION_TEXT":
        return evidence.hypothesis.agent_decision_text.encode("utf-8", errors="strict")
    if source_kind == "EXECUTION_INTENT":
        if not isinstance(evidence, PaperDecisionEvidenceInputV1):
            raise PaperCapabilityEvaluationError(
                "attention scheduling has no execution-intent evidence source"
            )
        return canonical_bytes(evidence.execution_intent.to_dict())
    if source_kind == "ATTENTION_REQUEST":
        return canonical_bytes(evidence.attention_request.to_dict())
    raise PaperCapabilityEvaluationError("source_kind is unsupported")


def bind_paper_capability_span(
    evidence: PaperCapabilityEvidenceInputV1,
    *,
    source_kind: str,
    exact_excerpt: str,
) -> PaperEvidenceSpanV1:
    """Bind one unique human-selected excerpt to an exact Agent-owned source."""

    if type(exact_excerpt) is not str or not exact_excerpt:
        raise PaperCapabilityEvaluationError("exact_excerpt must be non-empty UTF-8 text")
    raw = _source_bytes(evidence, source_kind)
    selected = exact_excerpt.encode("utf-8", errors="strict")
    start = raw.find(selected)
    if start < 0 or raw.find(selected, start + 1) >= 0:
        raise PaperCapabilityEvaluationError(
            "exact_excerpt must occur exactly once in the selected source"
        )
    return PaperEvidenceSpanV1(
        cycle_id=evidence.snapshot.cycle_id,
        source_kind=source_kind,
        source_sha256=hashlib.sha256(raw).hexdigest(),
        start_byte=start,
        end_byte=start + len(selected),
        selected_utf8_sha256=hashlib.sha256(selected).hexdigest(),
    )


def _bind_point(
    evidence: PaperDecisionEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    capability_id: str,
) -> BoundPaperDecisionPointV1:
    if not isinstance(evidence, PaperDecisionEvidenceInputV1):
        raise PaperCapabilityEvaluationError(
            "decision evidence must be PaperDecisionEvidenceInputV1"
        )
    _verify_snapshot_ref(evidence.snapshot, evidence.snapshot_ref)
    paper_policy = _verify_policy(
        policy, capability_id=capability_id, snapshot=evidence.snapshot
    )
    request_sha256, request_document_sha256, prior_intents = (
        _verify_request_and_context(
            evidence, policy=policy, paper_policy=paper_policy
        )
    )
    (
        prior_decision_status,
        prior_complete_cycle_id,
        prior_complete_intent_sha256,
        prior_complete_artifact_sha256s,
        episode_exposure_projection_status,
        episode_exposure_projection_sha256,
    ) = _context_continuity_binding(
        evidence.paper_context,
        prior_intents=tuple(
            PaperExecutionIntentV1.from_dict(item)
            for item in evidence.paper_context["prior_execution_intents"]
        ),
    )
    if evidence.cycle_stage == "COMPLETE":
        completion_status = "COMPLETE"
    elif evidence.cycle_stage in {
        "BEHAVIOR_PLANNED",
        "PLAN_SEALED",
        "ANALYZED",
    }:
        completion_status = "PRE_OUTCOME"
    else:
        raise PaperCapabilityEvaluationError(
            "paper capability cycle stage is neither complete nor pre-outcome"
        )
    _verify_hypothesis(evidence, request_sha256=request_sha256)
    _verify_intent_and_heads(
        evidence,
        policy=policy,
        paper_policy=paper_policy,
        request_sha256=request_sha256,
    )
    _verify_attention(evidence, policy=policy, paper_policy=paper_policy)
    intent = evidence.execution_intent
    attention = evidence.attention_request
    return BoundPaperDecisionPointV1(
        cycle_id=evidence.snapshot.cycle_id,
        snapshot_id=evidence.snapshot.snapshot_id,
        snapshot_sha256=evidence.snapshot_ref.sha256,
        snapshot_sealed_at=evidence.snapshot.sealed_at,
        outcome_due_at=evidence.snapshot.outcome_due_at,
        request_sha256=request_sha256,
        request_document_sha256=request_document_sha256,
        decision_sha256=evidence.hypothesis.agent_decision_sha256,
        hypothesis_record_sha256=canonical_digest(evidence.hypothesis.to_dict()),
        decision_size_bytes=evidence.hypothesis.agent_decision_size_bytes,
        decision_sealed_at=evidence.hypothesis.sealed_at,
        intent_id=intent.intent_id,
        intent_sha256=intent.intent_sha256,
        intent_request_sha256=intent.execution_intent_request_sha256,
        paper_context_sha256=intent.paper_context_sha256,
        intent_authored_at=intent.authored_at,
        intent_valid_until=intent.valid_until,
        action=intent.action,
        account_id=intent.account_id,
        logical_agent_id=intent.logical_agent_id,
        physical_task_id=str(
            evidence.execution_intent_request_document["physical_task_id"]
        ),
        agent_generation=intent.agent_generation,
        symbol=intent.symbol,
        episode_id=intent.episode_id,
        transition_id=intent.transition_id,
        tranche_id=intent.tranche_id,
        role=intent.role,
        pre_ledger_revision=evidence.pre_ledger_head.revision,
        pre_ledger_head_sha256=evidence.pre_ledger_head.record_sha256,
        post_ledger_revision=evidence.post_ledger_head.revision,
        post_ledger_head_sha256=evidence.post_ledger_head.record_sha256,
        post_ledger_occurred_at=evidence.post_ledger_head.occurred_at,
        attention_request_id=attention.request_id,
        attention_sha256=attention.agent_owned_sha256,
        attention_mode=attention.mode,
        attention_issued_at=attention.issued_at,
        attention_latest_useful_at=attention.latest_useful_at,
        lawful_actions=evidence.snapshot.lawful_actions,
        prior_intent_sha256s=prior_intents,
        cycle_completion_status=completion_status,
        prior_decision_status=prior_decision_status,
        prior_complete_cycle_id=prior_complete_cycle_id,
        prior_complete_intent_sha256=prior_complete_intent_sha256,
        prior_complete_artifact_sha256s=prior_complete_artifact_sha256s,
        episode_exposure_projection_status=episode_exposure_projection_status,
        episode_exposure_projection_sha256=episode_exposure_projection_sha256,
        source_sha256s={
            kind: hashlib.sha256(_source_bytes(evidence, kind)).hexdigest()
            for kind in PAPER_EVIDENCE_SOURCE_KINDS
        },
    )


def _bind_attention_point(
    evidence: AttentionSchedulingEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
) -> BoundAttentionSchedulingPointV1:
    if not isinstance(evidence, AttentionSchedulingEvidenceInputV1):
        raise PaperCapabilityEvaluationError(
            "attention evidence must be AttentionSchedulingEvidenceInputV1"
        )
    _verify_snapshot_ref(evidence.snapshot, evidence.snapshot_ref)
    paper_policy = _verify_policy(
        policy, capability_id="ATTENTION_SCHEDULING", snapshot=evidence.snapshot
    )
    request_sha256, request_document_sha256, _ = _verify_request_and_context(
        evidence, policy=policy, paper_policy=paper_policy
    )
    _verify_hypothesis(evidence, request_sha256=request_sha256)
    _verify_behavior_plan(evidence)
    (
        attention_decision_request_sha256,
        attention_document_sha256,
        attention_receipt_sha256,
        attention_received_at,
    ) = _verify_attention_scheduling_sidecars(
        evidence,
        policy=policy,
        paper_policy=paper_policy,
        request_sha256=request_sha256,
    )
    attention = evidence.attention_request
    issued = evidence.attention_decision_request_document
    current = evidence.current_agent
    return BoundAttentionSchedulingPointV1(
        cycle_id=evidence.snapshot.cycle_id,
        snapshot_id=evidence.snapshot.snapshot_id,
        snapshot_sha256=evidence.snapshot_ref.sha256,
        snapshot_sealed_at=evidence.snapshot.sealed_at,
        outcome_due_at=evidence.snapshot.outcome_due_at,
        request_sha256=request_sha256,
        request_document_sha256=request_document_sha256,
        decision_sha256=evidence.hypothesis.agent_decision_sha256,
        decision_size_bytes=evidence.hypothesis.agent_decision_size_bytes,
        decision_sealed_at=evidence.hypothesis.sealed_at,
        behavior_plan_id=evidence.behavior_plan.plan_id,
        behavior_plan_sha256=canonical_digest(evidence.behavior_plan.to_dict()),
        behavior_plan_sealed_at=evidence.behavior_plan.sealed_at,
        paper_context_sha256=str(evidence.paper_context["paper_context_sha256"]),
        account_id=str(paper_policy["account_id"]),
        logical_agent_id=attention.logical_agent_id,
        physical_task_id=str(current.physical_task_id),
        agent_generation=attention.agent_generation,
        continuity_nonce=attention.continuity_nonce,
        symbol=attention.symbol,
        pre_ledger_revision=evidence.pre_ledger_head.revision,
        pre_ledger_head_sha256=evidence.pre_ledger_head.record_sha256,
        data_slice_sha256=str(issued["data_slice_sha256"]),
        data_cursor=attention.data_cursor,
        attention_decision_request_sha256=(
            attention_decision_request_sha256
        ),
        attention_decision_request_issued_at=str(issued["issued_at"]),
        attention_decision_request_valid_until=str(issued["valid_until"]),
        attention_request_id=attention.request_id,
        attention_sha256=attention.agent_owned_sha256,
        attention_document_sha256=attention_document_sha256,
        attention_mode=attention.mode,
        attention_issued_at=attention.issued_at,
        attention_earliest_at=attention.earliest,
        attention_latest_useful_at=attention.latest_useful_at,
        attention_receipt_sha256=attention_receipt_sha256,
        attention_received_at=attention_received_at,
        source_sha256s={
            kind: hashlib.sha256(_source_bytes(evidence, kind)).hexdigest()
            for kind in ATTENTION_SCHEDULING_EVIDENCE_SOURCE_KINDS
        },
    )


def _bind_capability_point(
    evidence: PaperCapabilityEvidenceInputV1,
    *,
    policy: ExperimentPolicyV1,
    capability_id: str,
) -> BoundPaperDecisionPointV1 | BoundAttentionSchedulingPointV1:
    if capability_id == "ATTENTION_SCHEDULING":
        if not isinstance(evidence, AttentionSchedulingEvidenceInputV1):
            raise PaperCapabilityEvaluationError(
                "ATTENTION_SCHEDULING requires attention-only evidence"
            )
        return _bind_attention_point(evidence, policy=policy)
    if not isinstance(evidence, PaperDecisionEvidenceInputV1):
        raise PaperCapabilityEvaluationError(
            "trading and position capabilities require paper decision evidence"
        )
    return _bind_point(evidence, policy=policy, capability_id=capability_id)


def build_pre_outcome_paper_capability_task(
    *,
    task_id: str,
    capability_id: str,
    policy: ExperimentPolicyV1,
    evidence_points: Sequence[PaperCapabilityEvidenceInputV1],
    subject_agent_id: str,
    assessor_id: str,
    created_at: str,
    assessment_due_at: str,
) -> PreOutcomePaperCapabilityTaskV1:
    """Freeze exact paper evidence and fixed criteria before every Outcome."""

    points = tuple(
        _bind_capability_point(item, policy=policy, capability_id=capability_id)
        for item in evidence_points
    )
    return PreOutcomePaperCapabilityTaskV1(
        task_id=task_id,
        capability_id=capability_id,
        policy_sha256=policy.policy_sha256,
        subject_agent_id=subject_agent_id,
        assessor_id=assessor_id,
        created_at=created_at,
        assessment_due_at=assessment_due_at,
        criteria=PAPER_CAPABILITY_CRITERIA[capability_id],
        decision_points=points,
    )


def _verify_span(
    span: PaperEvidenceSpanV1,
    *,
    source_by_key: Mapping[tuple[str, str], bytes],
) -> None:
    raw = source_by_key.get((span.cycle_id, span.source_kind))
    if (
        raw is None
        or hashlib.sha256(raw).hexdigest() != span.source_sha256
        or span.end_byte > len(raw)
    ):
        raise PaperCapabilityEvaluationError(
            "finding span does not bind a task evidence source"
        )
    selected = raw[span.start_byte : span.end_byte]
    try:
        selected.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise PaperCapabilityEvaluationError(
            "finding span splits a UTF-8 code point"
        ) from exc
    if hashlib.sha256(selected).hexdigest() != span.selected_utf8_sha256:
        raise PaperCapabilityEvaluationError(
            "finding span digest does not bind exact Agent-owned bytes"
        )


def build_pre_outcome_paper_capability_assessment(
    *,
    assessment_id: str,
    task: PreOutcomePaperCapabilityTaskV1,
    policy: ExperimentPolicyV1,
    evidence_points: Sequence[PaperCapabilityEvidenceInputV1],
    assessed_at: str,
    findings: Sequence[PaperCapabilityFindingV1],
) -> PreOutcomePaperCapabilityAssessmentV1:
    """Build one typed semantic assessment; no Outcome argument is accepted."""

    if not isinstance(task, PreOutcomePaperCapabilityTaskV1):
        raise PaperCapabilityEvaluationError(
            "task must be PreOutcomePaperCapabilityTaskV1"
        )
    bound = tuple(
        _bind_capability_point(item, policy=policy, capability_id=task.capability_id)
        for item in evidence_points
    )
    if (
        task.policy_sha256 != policy.policy_sha256
        or tuple(item.to_dict() for item in bound)
        != tuple(item.to_dict() for item in task.decision_points)
    ):
        raise PaperCapabilityEvaluationError(
            "task does not bind the supplied policy and paper evidence"
        )
    assessed = _time(assessed_at, field="assessed_at")
    if assessed < _time(task.created_at, field="task.created_at") or assessed > _time(
        task.assessment_due_at, field="task.assessment_due_at"
    ):
        raise PaperCapabilityEvaluationError(
            "assessment falls outside the preregistered assessor window"
        )
    exact_findings = tuple(findings)
    if tuple(item.criterion_id for item in exact_findings) != task.criteria:
        raise PaperCapabilityEvaluationError(
            "findings must cover the exact fixed criteria in order"
        )
    source_kinds = (
        ATTENTION_SCHEDULING_EVIDENCE_SOURCE_KINDS
        if task.capability_id == "ATTENTION_SCHEDULING"
        else PAPER_EVIDENCE_SOURCE_KINDS
    )
    source_by_key = {
        (item.snapshot.cycle_id, kind): _source_bytes(item, kind)
        for item in evidence_points
        for kind in source_kinds
    }
    for finding in exact_findings:
        if not isinstance(finding, PaperCapabilityFindingV1):
            raise PaperCapabilityEvaluationError(
                "findings must contain PaperCapabilityFindingV1"
            )
        for span in finding.evidence_spans:
            _verify_span(span, source_by_key=source_by_key)
    if (
        task.capability_id == "POSITION_MANAGEMENT"
        and isinstance(bound[-1], BoundPaperDecisionPointV1)
        and bound[-1].episode_exposure_projection_status
        != "DERIVED_UNAMBIGUOUS"
        and not any(item.status == "UNRESOLVED" for item in exact_findings)
    ):
        raise PaperCapabilityEvaluationError(
            "ambiguous episode exposure projection requires an UNRESOLVED finding"
        )
    cutoff_points = (
        (task.decision_points[-1],)
        if task.capability_id == "POSITION_MANAGEMENT"
        else task.decision_points
    )
    outcome_cutoff = min(
        _time(item.outcome_due_at, field="outcome_due_at")
        for item in cutoff_points
    ).isoformat()
    return PreOutcomePaperCapabilityAssessmentV1(
        assessment_id=assessment_id,
        task_id=task.task_id,
        task_sha256=task.task_sha256,
        capability_id=task.capability_id,
        policy_sha256=policy.policy_sha256,
        subject_agent_id=task.subject_agent_id,
        assessor_id=task.assessor_id,
        assessed_at=assessed_at,
        outcome_cutoff_at=outcome_cutoff,
        blindness_basis=PAPER_BLINDNESS_BASIS,
        decision_point_sha256s=tuple(item.point_sha256 for item in bound),
        findings=exact_findings,
        assessment_vector=paper_capability_vector_for(exact_findings),
        limitations=(
            "SEMANTIC_JUDGMENTS_ARE_ASSESSOR_FINDINGS_NOT_SYSTEM_INFERENCE",
            "QUALITY_ASSESSMENT_IS_NOT_PREDICTIVE_ACCURACY",
            "ONE_EPISODE_IS_NOT_GENERALIZATION",
            "NO_OUTCOME_OR_COSTED_RETURN_WAS_EVALUATED",
            "IDENTITY_SEPARATION_IS_NOT_ORGANIZATIONAL_INDEPENDENCE_PROOF",
            "CONTRACT_DOES_NOT_ISOLATE_ASSESSOR_FROM_EXTERNAL_MARKET_INFORMATION",
        ),
    )


__all__ = [
    "AttentionSchedulingEvidenceInputV1",
    "PaperDecisionEvidenceInputV1",
    "bind_paper_capability_span",
    "build_pre_outcome_paper_capability_assessment",
    "build_pre_outcome_paper_capability_task",
]
