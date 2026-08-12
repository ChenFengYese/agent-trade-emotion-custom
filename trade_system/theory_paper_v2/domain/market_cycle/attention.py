"""Durable V3.3.2 attention and logical-Agent lifecycle contracts.

The trading Agent owns every market, action, position, and attention choice in
``AttentionRequest``.  A monitor may persist the immutable request, make a
runtime-only admission decision, dispatch it, acknowledge it, or recover its
logical Agent.  It has no contract for rewriting the Agent-owned fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from types import MappingProxyType
from typing import Any, Mapping

from ..contracts.canonical import canonical_bytes, canonical_digest


class AttentionContractError(ValueError):
    """An attention or logical-Agent value violates the frozen contract."""


ATTENTION_MODES = frozenset({"CONTINUE_NOW", "WAKE_AFTER", "RELEASE", "OTHER"})
AGENT_REGISTRY_STATUSES = frozenset(
    {"ACTIVE", "IDLE", "UNAVAILABLE", "RECOVERING", "RELEASED"}
)
WAKE_RECEIPT_DECISIONS = frozenset(
    {"APPROVED", "DEFERRED", "REJECTED", "EXPIRED"}
)
WAKE_DISPATCH_STATUSES = frozenset(
    {"PREPARED", "DISPATCHED", "ACKNOWLEDGED", "COMPLETED", "EXPIRED"}
)

# These names belong to the trading Agent.  Runtime fact envelopes must not
# create a second, monitor-authored decision surface under one of these keys.
MONITOR_FORBIDDEN_AGENT_FIELDS = frozenset(
    {
        "agent_action_text",
        "agent_position_text",
        "attention_decision",
        "behavior_plan",
        "hypothesis_index",
        "market_judgment",
        "market_thesis",
        "reference_action",
        "requested_focus",
        "stop_loss",
        "take_profit",
        "target_position",
    }
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@+\-/]{0,255}$")


def _identifier(value: object, *, field_name: str) -> str:
    if type(value) is not str or _IDENTIFIER_RE.fullmatch(value) is None:
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    return value


def _optional_identifier(value: object, *, field_name: str) -> str | None:
    if value is None:
        return None
    return _identifier(value, field_name=field_name)


def _text(value: object, *, field_name: str, maximum: int = 16_384) -> str:
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    return value


def _optional_text(
    value: object, *, field_name: str, maximum: int = 16_384
) -> str | None:
    if value is None:
        return None
    return _text(value, field_name=field_name, maximum=maximum)


def _reference(value: object, *, field_name: str) -> str:
    reference = _text(value, field_name=field_name, maximum=2_048)
    if any(ord(character) < 32 for character in reference):
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    return reference


def _optional_reference(value: object, *, field_name: str) -> str | None:
    if value is None:
        return None
    return _reference(value, field_name=field_name)


def _positive_int(value: object, *, field_name: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    return value


def _timestamp(value: object, *, field_name: str) -> datetime:
    if type(value) is not str or not value or len(value) > 64:
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttentionContractError(
            f"ATTENTION_{field_name.upper()}_INVALID"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    return parsed


def _exact_keys(
    value: object,
    *,
    required: frozenset[str],
    context: str,
) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or frozenset(value) != required:
        raise AttentionContractError(f"ATTENTION_{context.upper()}_FIELDS_INVALID")
    return value


def _plain_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain_json(item) for item in value]
    if isinstance(value, list):
        return [_plain_json(item) for item in value]
    return value


def _freeze_json(value: object, *, field_name: str) -> Any:
    """Validate the canonical JSON subset and detach it from caller mutation."""

    try:
        canonical_bytes(value)
    except (TypeError, ValueError) as exc:
        raise AttentionContractError(
            f"ATTENTION_{field_name.upper()}_INVALID"
        ) from exc
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(key): _freeze_json(item, field_name=field_name) for key, item in value.items()}
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item, field_name=field_name) for item in value)
    return value


def _monitor_fact_payload(value: object, *, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")

    def walk(item: object) -> None:
        if isinstance(item, Mapping):
            forbidden = set(item).intersection(MONITOR_FORBIDDEN_AGENT_FIELDS)
            if forbidden:
                raise AttentionContractError(
                    "ATTENTION_MONITOR_AGENT_FIELD_FORBIDDEN:"
                    + sorted(forbidden)[0]
                )
            for nested in item.values():
                walk(nested)
        elif isinstance(item, (list, tuple)):
            for nested in item:
                walk(nested)

    walk(value)
    return _freeze_json(value, field_name=field_name)


def _string_tuple(value: object, *, field_name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, (list, tuple)):
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_INVALID")
    result = tuple(
        _text(item, field_name=f"{field_name}_item", maximum=2_048) for item in value
    )
    if len(set(result)) != len(result):
        raise AttentionContractError(f"ATTENTION_{field_name.upper()}_DUPLICATE")
    return result


@dataclass(frozen=True, slots=True)
class AgentRegistry:
    """Current physical binding for one durable logical trading Agent."""

    logical_agent_id: str
    symbol: str
    generation: int
    continuity_nonce: str
    physical_task_id: str | None
    status: str
    registered_at: str
    prior_continuity_nonce: str | None = None
    resume_capsule_ref: str | None = None

    def __post_init__(self) -> None:
        _identifier(self.logical_agent_id, field_name="logical_agent_id")
        _identifier(self.symbol, field_name="symbol")
        _positive_int(self.generation, field_name="generation")
        _identifier(self.continuity_nonce, field_name="continuity_nonce")
        _optional_reference(self.physical_task_id, field_name="physical_task_id")
        _timestamp(self.registered_at, field_name="registered_at")
        if self.status not in AGENT_REGISTRY_STATUSES:
            raise AttentionContractError("ATTENTION_AGENT_STATUS_INVALID")
        if self.status in {"ACTIVE", "IDLE", "RECOVERING"} and self.physical_task_id is None:
            raise AttentionContractError("ATTENTION_AGENT_PHYSICAL_TASK_REQUIRED")
        prior = _optional_identifier(
            self.prior_continuity_nonce, field_name="prior_continuity_nonce"
        )
        capsule = _optional_reference(
            self.resume_capsule_ref, field_name="resume_capsule_ref"
        )
        if self.generation == 1 and (prior is not None or capsule is not None):
            raise AttentionContractError("ATTENTION_AGENT_GENESIS_LINEAGE_INVALID")
        if self.generation > 1 and (prior is None or capsule is None):
            raise AttentionContractError("ATTENTION_AGENT_RECOVERY_LINEAGE_REQUIRED")
        if prior == self.continuity_nonce:
            raise AttentionContractError("ATTENTION_AGENT_CONTINUITY_NOT_ROTATED")

    def to_dict(self) -> dict[str, object]:
        return {
            "logical_agent_id": self.logical_agent_id,
            "symbol": self.symbol,
            "generation": self.generation,
            "continuity_nonce": self.continuity_nonce,
            "physical_task_id": self.physical_task_id,
            "status": self.status,
            "registered_at": self.registered_at,
            "prior_continuity_nonce": self.prior_continuity_nonce,
            "resume_capsule_ref": self.resume_capsule_ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AgentRegistry":
        fields = frozenset(
            {
                "logical_agent_id",
                "symbol",
                "generation",
                "continuity_nonce",
                "physical_task_id",
                "status",
                "registered_at",
                "prior_continuity_nonce",
                "resume_capsule_ref",
            }
        )
        _exact_keys(value, required=fields, context="agent_registry")
        return cls(**{field: value[field] for field in fields})


@dataclass(frozen=True, slots=True)
class AttentionRequest:
    """Immutable trading-Agent choice of when and why to receive attention."""

    request_id: str
    logical_agent_id: str
    agent_generation: int
    continuity_nonce: str
    symbol: str
    mode: str
    issued_at: str
    continue_until: str | None
    earliest_wake_at: str | None
    latest_useful_at: str
    reason_summary: str
    requested_focus: str
    hypothesis_or_episode_ref: str | None
    position_and_open_order_ref: str | None
    data_cursor: str
    supersedes: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("request_id", "logical_agent_id", "continuity_nonce", "symbol"):
            _identifier(getattr(self, field_name), field_name=field_name)
        _positive_int(self.agent_generation, field_name="agent_generation")
        if self.mode not in ATTENTION_MODES:
            raise AttentionContractError("ATTENTION_MODE_INVALID")
        issued = _timestamp(self.issued_at, field_name="issued_at")
        latest = _timestamp(self.latest_useful_at, field_name="latest_useful_at")
        if latest <= issued:
            raise AttentionContractError("ATTENTION_LATEST_NOT_AFTER_ISSUED")
        continue_until = (
            None
            if self.continue_until is None
            else _timestamp(self.continue_until, field_name="continue_until")
        )
        earliest = (
            None
            if self.earliest_wake_at is None
            else _timestamp(self.earliest_wake_at, field_name="earliest_wake_at")
        )
        if (continue_until is None) == (earliest is None):
            raise AttentionContractError("ATTENTION_EARLIEST_OR_CONTINUE_REQUIRED")
        anchor = continue_until if continue_until is not None else earliest
        assert anchor is not None
        if anchor < issued or anchor > latest:
            raise AttentionContractError("ATTENTION_WINDOW_INVALID")
        if self.mode == "CONTINUE_NOW" and continue_until is None:
            raise AttentionContractError("ATTENTION_CONTINUE_UNTIL_REQUIRED")
        if self.mode in {"WAKE_AFTER", "RELEASE"} and earliest is None:
            raise AttentionContractError("ATTENTION_EARLIEST_WAKE_REQUIRED")
        _text(self.reason_summary, field_name="reason_summary")
        _text(self.requested_focus, field_name="requested_focus")
        _optional_reference(
            self.hypothesis_or_episode_ref,
            field_name="hypothesis_or_episode_ref",
        )
        _optional_reference(
            self.position_and_open_order_ref,
            field_name="position_and_open_order_ref",
        )
        _reference(self.data_cursor, field_name="data_cursor")
        supersedes = _optional_identifier(self.supersedes, field_name="supersedes")
        if supersedes == self.request_id:
            raise AttentionContractError("ATTENTION_REQUEST_SELF_SUPERSEDE")

    @property
    def earliest(self) -> str:
        value = self.continue_until or self.earliest_wake_at
        assert value is not None
        return value

    @property
    def latest(self) -> str:
        return self.latest_useful_at

    @property
    def generation(self) -> int:
        return self.agent_generation

    @property
    def agent_owned_sha256(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "logical_agent_id": self.logical_agent_id,
            "agent_generation": self.agent_generation,
            "continuity_nonce": self.continuity_nonce,
            "symbol": self.symbol,
            "mode": self.mode,
            "issued_at": self.issued_at,
            "continue_until": self.continue_until,
            "earliest_wake_at": self.earliest_wake_at,
            "latest_useful_at": self.latest_useful_at,
            "reason_summary": self.reason_summary,
            "requested_focus": self.requested_focus,
            "hypothesis_or_episode_ref": self.hypothesis_or_episode_ref,
            "position_and_open_order_ref": self.position_and_open_order_ref,
            "data_cursor": self.data_cursor,
            "supersedes": self.supersedes,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AttentionRequest":
        fields = frozenset(
            {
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
        )
        _exact_keys(value, required=fields, context="attention_request")
        return cls(**{field: value[field] for field in fields})


@dataclass(frozen=True, slots=True)
class WakeReceipt:
    """Runtime-only admission result; it cannot carry market decision fields."""

    request_id: str
    logical_agent_id: str
    agent_generation: int
    continuity_nonce: str
    decision: str
    decided_at: str
    scheduled_wake_at: str | None
    runtime_reason: str
    dispatch_ref: str | None

    def __post_init__(self) -> None:
        for field_name in ("request_id", "logical_agent_id", "continuity_nonce"):
            _identifier(getattr(self, field_name), field_name=field_name)
        _positive_int(self.agent_generation, field_name="agent_generation")
        if self.decision not in WAKE_RECEIPT_DECISIONS:
            raise AttentionContractError("ATTENTION_RECEIPT_DECISION_INVALID")
        decided = _timestamp(self.decided_at, field_name="decided_at")
        scheduled = (
            None
            if self.scheduled_wake_at is None
            else _timestamp(self.scheduled_wake_at, field_name="scheduled_wake_at")
        )
        _identifier(self.runtime_reason, field_name="runtime_reason")
        dispatch_ref = _optional_identifier(self.dispatch_ref, field_name="dispatch_ref")
        if self.decision in {"APPROVED", "DEFERRED"}:
            if scheduled is None or dispatch_ref is None or scheduled < decided:
                raise AttentionContractError("ATTENTION_RECEIPT_SCHEDULE_INVALID")
        elif scheduled is not None or dispatch_ref is not None:
            raise AttentionContractError("ATTENTION_RECEIPT_TERMINAL_FIELDS_INVALID")

    def to_dict(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "logical_agent_id": self.logical_agent_id,
            "agent_generation": self.agent_generation,
            "continuity_nonce": self.continuity_nonce,
            "decision": self.decision,
            "decided_at": self.decided_at,
            "scheduled_wake_at": self.scheduled_wake_at,
            "runtime_reason": self.runtime_reason,
            "dispatch_ref": self.dispatch_ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "WakeReceipt":
        fields = frozenset(
            {
                "request_id",
                "logical_agent_id",
                "agent_generation",
                "continuity_nonce",
                "decision",
                "decided_at",
                "scheduled_wake_at",
                "runtime_reason",
                "dispatch_ref",
            }
        )
        _exact_keys(value, required=fields, context="wake_receipt")
        return cls(**{field: value[field] for field in fields})


@dataclass(frozen=True, slots=True)
class WakePacket:
    """Fact-only resume packet bound to the current logical-Agent generation."""

    packet_id: str
    request: AttentionRequest
    receipt: WakeReceipt
    registry: AgentRegistry
    last_agent_decision_ref: str | None
    last_agent_review_ref: str | None
    market_delta: Mapping[str, Any]
    paper_state: Mapping[str, Any]
    absence_events: tuple[Mapping[str, Any], ...]
    shared_context: Mapping[str, Any]
    actual_wake_at: str
    runtime_delay_seconds: int
    unknowns: tuple[str, ...]

    def __post_init__(self) -> None:
        _identifier(self.packet_id, field_name="packet_id")
        if not isinstance(self.request, AttentionRequest):
            raise AttentionContractError("ATTENTION_PACKET_REQUEST_INVALID")
        if not isinstance(self.receipt, WakeReceipt):
            raise AttentionContractError("ATTENTION_PACKET_RECEIPT_INVALID")
        if not isinstance(self.registry, AgentRegistry):
            raise AttentionContractError("ATTENTION_PACKET_REGISTRY_INVALID")
        if (
            self.receipt.request_id != self.request.request_id
            or self.receipt.logical_agent_id != self.request.logical_agent_id
            or self.receipt.agent_generation != self.request.agent_generation
            or self.receipt.continuity_nonce != self.request.continuity_nonce
        ):
            raise AttentionContractError("ATTENTION_PACKET_RECEIPT_BINDING_MISMATCH")
        if self.receipt.decision not in {"APPROVED", "DEFERRED"}:
            raise AttentionContractError("ATTENTION_PACKET_REQUEST_NOT_ADMITTED")
        if (
            self.registry.logical_agent_id != self.request.logical_agent_id
            or self.registry.symbol != self.request.symbol
            or self.registry.generation < self.request.agent_generation
        ):
            raise AttentionContractError("ATTENTION_PACKET_AGENT_BINDING_MISMATCH")
        if self.registry.generation == self.request.agent_generation:
            if self.registry.continuity_nonce != self.request.continuity_nonce:
                raise AttentionContractError("ATTENTION_PACKET_CONTINUITY_MISMATCH")
        elif self.registry.resume_capsule_ref is None:
            raise AttentionContractError("ATTENTION_PACKET_RESUME_CAPSULE_REQUIRED")
        _optional_reference(
            self.last_agent_decision_ref, field_name="last_agent_decision_ref"
        )
        _optional_reference(
            self.last_agent_review_ref, field_name="last_agent_review_ref"
        )
        market_delta = _monitor_fact_payload(self.market_delta, field_name="market_delta")
        paper_state = _monitor_fact_payload(self.paper_state, field_name="paper_state")
        shared_context = _monitor_fact_payload(
            self.shared_context, field_name="shared_context"
        )
        if isinstance(self.absence_events, (str, bytes, Mapping)) or not isinstance(
            self.absence_events, (list, tuple)
        ):
            raise AttentionContractError("ATTENTION_ABSENCE_EVENTS_INVALID")
        absence_events = tuple(
            _monitor_fact_payload(item, field_name="absence_event")
            for item in self.absence_events
        )
        actual = _timestamp(self.actual_wake_at, field_name="actual_wake_at")
        scheduled_value = self.receipt.scheduled_wake_at
        assert scheduled_value is not None
        scheduled = _timestamp(scheduled_value, field_name="scheduled_wake_at")
        latest = _timestamp(
            self.request.latest_useful_at, field_name="latest_useful_at"
        )
        if actual < scheduled or actual > latest:
            raise AttentionContractError("ATTENTION_PACKET_WAKE_TIME_INVALID")
        expected_delay = int((actual - scheduled).total_seconds())
        if type(self.runtime_delay_seconds) is not int or self.runtime_delay_seconds != expected_delay:
            raise AttentionContractError("ATTENTION_PACKET_RUNTIME_DELAY_INVALID")
        unknowns = _string_tuple(self.unknowns, field_name="unknowns")
        object.__setattr__(self, "market_delta", market_delta)
        object.__setattr__(self, "paper_state", paper_state)
        object.__setattr__(self, "absence_events", absence_events)
        object.__setattr__(self, "shared_context", shared_context)
        object.__setattr__(self, "unknowns", unknowns)

    @property
    def target_generation(self) -> int:
        return self.registry.generation

    @property
    def sha256(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {
            "packet_id": self.packet_id,
            "request": self.request.to_dict(),
            "receipt": self.receipt.to_dict(),
            "registry": self.registry.to_dict(),
            "last_agent_decision_ref": self.last_agent_decision_ref,
            "last_agent_review_ref": self.last_agent_review_ref,
            "market_delta": _plain_json(self.market_delta),
            "paper_state": _plain_json(self.paper_state),
            "absence_events": _plain_json(self.absence_events),
            "shared_context": _plain_json(self.shared_context),
            "actual_wake_at": self.actual_wake_at,
            "runtime_delay_seconds": self.runtime_delay_seconds,
            "unknowns": list(self.unknowns),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "WakePacket":
        fields = frozenset(
            {
                "packet_id",
                "request",
                "receipt",
                "registry",
                "last_agent_decision_ref",
                "last_agent_review_ref",
                "market_delta",
                "paper_state",
                "absence_events",
                "shared_context",
                "actual_wake_at",
                "runtime_delay_seconds",
                "unknowns",
            }
        )
        _exact_keys(value, required=fields, context="wake_packet")
        return cls(
            packet_id=value["packet_id"],
            request=AttentionRequest.from_dict(value["request"]),
            receipt=WakeReceipt.from_dict(value["receipt"]),
            registry=AgentRegistry.from_dict(value["registry"]),
            last_agent_decision_ref=value["last_agent_decision_ref"],
            last_agent_review_ref=value["last_agent_review_ref"],
            market_delta=value["market_delta"],
            paper_state=value["paper_state"],
            absence_events=tuple(value["absence_events"]),
            shared_context=value["shared_context"],
            actual_wake_at=value["actual_wake_at"],
            runtime_delay_seconds=value["runtime_delay_seconds"],
            unknowns=tuple(value["unknowns"]),
        )


@dataclass(frozen=True, slots=True)
class WakeDispatch:
    """Durable exactly-once dispatch projection for one admitted request."""

    request_id: str
    logical_agent_id: str
    requested_generation: int
    target_generation: int
    dispatch_ref: str
    packet_sha256: str
    status: str
    prepared_at: str
    dispatched_at: str | None = None
    acknowledged_at: str | None = None
    completed_at: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("request_id", "logical_agent_id", "dispatch_ref"):
            _identifier(getattr(self, field_name), field_name=field_name)
        requested = _positive_int(
            self.requested_generation, field_name="requested_generation"
        )
        target = _positive_int(self.target_generation, field_name="target_generation")
        if target < requested:
            raise AttentionContractError("ATTENTION_DISPATCH_GENERATION_REGRESSION")
        if type(self.packet_sha256) is not str or re.fullmatch(
            r"[0-9a-f]{64}", self.packet_sha256
        ) is None:
            raise AttentionContractError("ATTENTION_PACKET_SHA256_INVALID")
        if self.status not in WAKE_DISPATCH_STATUSES:
            raise AttentionContractError("ATTENTION_DISPATCH_STATUS_INVALID")
        prepared = _timestamp(self.prepared_at, field_name="prepared_at")
        dispatched = (
            None
            if self.dispatched_at is None
            else _timestamp(self.dispatched_at, field_name="dispatched_at")
        )
        acknowledged = (
            None
            if self.acknowledged_at is None
            else _timestamp(self.acknowledged_at, field_name="acknowledged_at")
        )
        completed = (
            None
            if self.completed_at is None
            else _timestamp(self.completed_at, field_name="completed_at")
        )
        if dispatched is not None and dispatched < prepared:
            raise AttentionContractError("ATTENTION_DISPATCH_TIME_REGRESSION")
        if acknowledged is not None and (dispatched is None or acknowledged < dispatched):
            raise AttentionContractError("ATTENTION_ACK_TIME_INVALID")
        if completed is not None and (acknowledged is None or completed < acknowledged):
            raise AttentionContractError("ATTENTION_COMPLETE_TIME_INVALID")
        required = {
            "PREPARED": (False, False, False),
            "DISPATCHED": (True, False, False),
            "ACKNOWLEDGED": (True, True, False),
            "COMPLETED": (True, True, True),
        }
        if self.status in required:
            observed = (dispatched is not None, acknowledged is not None, completed is not None)
            if observed != required[self.status]:
                raise AttentionContractError("ATTENTION_DISPATCH_TIMESTAMPS_INVALID")

    def to_dict(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "logical_agent_id": self.logical_agent_id,
            "requested_generation": self.requested_generation,
            "target_generation": self.target_generation,
            "dispatch_ref": self.dispatch_ref,
            "packet_sha256": self.packet_sha256,
            "status": self.status,
            "prepared_at": self.prepared_at,
            "dispatched_at": self.dispatched_at,
            "acknowledged_at": self.acknowledged_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "WakeDispatch":
        fields = frozenset(
            {
                "request_id",
                "logical_agent_id",
                "requested_generation",
                "target_generation",
                "dispatch_ref",
                "packet_sha256",
                "status",
                "prepared_at",
                "dispatched_at",
                "acknowledged_at",
                "completed_at",
            }
        )
        _exact_keys(value, required=fields, context="wake_dispatch")
        return cls(**{field: value[field] for field in fields})


__all__ = [
    "AGENT_REGISTRY_STATUSES",
    "ATTENTION_MODES",
    "MONITOR_FORBIDDEN_AGENT_FIELDS",
    "WAKE_DISPATCH_STATUSES",
    "WAKE_RECEIPT_DECISIONS",
    "AgentRegistry",
    "AttentionContractError",
    "AttentionRequest",
    "WakeDispatch",
    "WakePacket",
    "WakeReceipt",
]
