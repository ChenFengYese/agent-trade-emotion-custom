"""Application owner for V3.3.2 attention admission and wake dispatch.

The service reduces the generic durable journal into a lifecycle projection.
It may admit, defer, reject, expire, dispatch, acknowledge, and recover.  It
never accepts a patch to the immutable trading-Agent ``AttentionRequest``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping, Protocol

from ...domain.market_cycle.attention import (
    AgentRegistry,
    AttentionContractError,
    AttentionRequest,
    WakeDispatch,
    WakePacket,
    WakeReceipt,
)


class AttentionApplicationError(RuntimeError):
    """A monitor operation is illegal for the current durable projection."""


MONITOR_RUNTIME_REASONS = frozenset(
    {
        "REQUEST_ADMITTED",
        "AGENT_ALREADY_RUNNING",
        "CAPACITY_UNAVAILABLE",
        "EXPERIMENT_PAUSED",
        "IDENTITY_INVALID",
        "DUPLICATE_REQUEST",
        "PERMISSION_NOT_GRANTED",
        "REQUEST_EXPIRED",
        "EXTERNAL_REACTIVATION_REQUIRED",
    }
)

_EVENT_AGENT_REGISTERED = "AGENT_REGISTERED"
_EVENT_AGENT_RECOVERED = "AGENT_GENERATION_RECOVERED"
_EVENT_REQUEST_SUBMITTED = "ATTENTION_REQUEST_SUBMITTED"
_EVENT_RECEIPT_RECORDED = "WAKE_RECEIPT_RECORDED"
_EVENT_DISPATCH_PREPARED = "WAKE_DISPATCH_PREPARED"
_EVENT_DISPATCHED = "WAKE_DISPATCH_SENT"
_EVENT_ACKNOWLEDGED = "WAKE_DISPATCH_ACKNOWLEDGED"
_EVENT_COMPLETED = "WAKE_DISPATCH_COMPLETED"


class AttentionEvent(Protocol):
    revision: int
    event_id: str
    event_type: str
    occurred_at: str
    payload: Mapping[str, Any]


class AttentionRepositoryPort(Protocol):
    def load(self, logical_agent_id: str) -> Any: ...

    def compare_and_swap(
        self,
        logical_agent_id: str,
        *,
        expected_revision: int,
        event_id: str,
        event_type: str,
        occurred_at: str,
        payload: Mapping[str, Any],
    ) -> AttentionEvent: ...

    def replay(self, logical_agent_id: str) -> tuple[AttentionEvent, ...]: ...


class WakeTransport(Protocol):
    """Transport must deduplicate the stable ``dispatch_ref`` idempotency key."""

    def dispatch(self, packet: WakePacket, *, dispatch_ref: str) -> None: ...


def _timestamp(value: str, *, code: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise AttentionApplicationError(code) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AttentionApplicationError(code)
    return parsed


def _runtime_reason(value: str) -> str:
    if value not in MONITOR_RUNTIME_REASONS:
        raise AttentionApplicationError("ATTENTION_MONITOR_REASON_NOT_RUNTIME_ONLY")
    return value


@dataclass(frozen=True, slots=True)
class AttentionProjection:
    logical_agent_id: str
    revision: int
    registry: AgentRegistry | None
    requests: Mapping[str, AttentionRequest]
    request_accepted_ats: Mapping[str, str]
    request_statuses: Mapping[str, str]
    receipts: Mapping[str, WakeReceipt]
    dispatches: Mapping[str, WakeDispatch]
    packets: Mapping[str, WakePacket]
    active_request_id: str | None

    def request(self, request_id: str) -> AttentionRequest:
        try:
            return self.requests[request_id]
        except KeyError as exc:
            raise AttentionApplicationError("ATTENTION_REQUEST_NOT_FOUND") from exc

    def receipt(self, request_id: str) -> WakeReceipt:
        try:
            return self.receipts[request_id]
        except KeyError as exc:
            raise AttentionApplicationError("ATTENTION_RECEIPT_NOT_FOUND") from exc

    def dispatch(self, request_id: str) -> WakeDispatch:
        try:
            return self.dispatches[request_id]
        except KeyError as exc:
            raise AttentionApplicationError("ATTENTION_DISPATCH_NOT_FOUND") from exc


@dataclass(frozen=True, slots=True)
class DispatchRecovery:
    request_id: str
    dispatch_ref: str | None
    action: str
    target_generation: int | None


def _empty_projection(logical_agent_id: str) -> AttentionProjection:
    empty: Mapping[str, Any] = MappingProxyType({})
    return AttentionProjection(
        logical_agent_id=logical_agent_id,
        revision=0,
        registry=None,
        requests=empty,
        request_accepted_ats=empty,
        request_statuses=empty,
        receipts=empty,
        dispatches=empty,
        packets=empty,
        active_request_id=None,
    )


def _replay_attention_projection(
    repository: AttentionRepositoryPort, logical_agent_id: str
) -> AttentionProjection:
    """Reduce physical events while failing closed on every illegal transition."""

    events = repository.replay(logical_agent_id)
    registry: AgentRegistry | None = None
    requests: dict[str, AttentionRequest] = {}
    request_accepted_ats: dict[str, str] = {}
    statuses: dict[str, str] = {}
    receipts: dict[str, WakeReceipt] = {}
    dispatches: dict[str, WakeDispatch] = {}
    packets: dict[str, WakePacket] = {}
    active_request_id: str | None = None
    revision = 0

    for event in events:
        if event.revision != revision + 1:
            raise AttentionApplicationError("ATTENTION_REPLAY_REVISION_INVALID")
        revision = event.revision
        payload = event.payload

        if event.event_type == _EVENT_AGENT_REGISTERED:
            if registry is not None or frozenset(payload) != {"registry"}:
                raise AttentionApplicationError("ATTENTION_AGENT_REGISTER_REPLAY_INVALID")
            candidate = AgentRegistry.from_dict(payload["registry"])
            if candidate.logical_agent_id != logical_agent_id or candidate.generation != 1:
                raise AttentionApplicationError("ATTENTION_AGENT_REGISTER_REPLAY_INVALID")
            registry = candidate
            continue

        if event.event_type == _EVENT_AGENT_RECOVERED:
            if registry is None or frozenset(payload) != {"registry"}:
                raise AttentionApplicationError("ATTENTION_AGENT_RECOVERY_REPLAY_INVALID")
            candidate = AgentRegistry.from_dict(payload["registry"])
            if (
                candidate.logical_agent_id != registry.logical_agent_id
                or candidate.symbol != registry.symbol
                or candidate.generation != registry.generation + 1
                or candidate.prior_continuity_nonce != registry.continuity_nonce
            ):
                raise AttentionApplicationError("ATTENTION_AGENT_RECOVERY_REPLAY_INVALID")
            registry = candidate
            continue

        if registry is None:
            raise AttentionApplicationError("ATTENTION_AGENT_REGISTRY_REQUIRED")

        if event.event_type == _EVENT_REQUEST_SUBMITTED:
            if frozenset(payload) not in (
                frozenset({"request"}),
                frozenset({"request", "accepted_at"}),
            ):
                raise AttentionApplicationError("ATTENTION_REQUEST_REPLAY_INVALID")
            request = AttentionRequest.from_dict(payload["request"])
            accepted_at = payload.get("accepted_at", request.issued_at)
            accepted = _timestamp(
                accepted_at, code="ATTENTION_REQUEST_ACCEPTED_AT_INVALID"
            )
            issued = _timestamp(
                request.issued_at, code="ATTENTION_ISSUED_AT_INVALID"
            )
            latest = _timestamp(
                request.latest, code="ATTENTION_LATEST_TIME_INVALID"
            )
            if (
                event.occurred_at != accepted_at
                or accepted < issued
                or accepted > latest
            ):
                raise AttentionApplicationError(
                    "ATTENTION_REQUEST_RECEIPT_TIME_INVALID"
                )
            if (
                request.logical_agent_id != logical_agent_id
                or request.symbol != registry.symbol
                or request.agent_generation != registry.generation
                or request.continuity_nonce != registry.continuity_nonce
                or request.request_id in requests
            ):
                raise AttentionApplicationError("ATTENTION_REQUEST_AGENT_BINDING_INVALID")
            if active_request_id is None:
                if request.supersedes is not None:
                    raise AttentionApplicationError("ATTENTION_SUPERSEDES_NO_ACTIVE_REQUEST")
            else:
                if request.supersedes != active_request_id:
                    raise AttentionApplicationError("ATTENTION_ACTIVE_REQUEST_REQUIRES_SUPERSEDES")
                active_dispatch = dispatches.get(active_request_id)
                if active_dispatch is not None and active_dispatch.status in {
                    "PREPARED",
                    "DISPATCHED",
                }:
                    raise AttentionApplicationError("ATTENTION_ACTIVE_DISPATCH_NOT_SUPERSEDABLE")
                statuses[active_request_id] = "SUPERSEDED"
            requests[request.request_id] = request
            request_accepted_ats[request.request_id] = accepted_at
            statuses[request.request_id] = "PENDING"
            active_request_id = request.request_id
            continue

        if event.event_type == _EVENT_RECEIPT_RECORDED:
            if frozenset(payload) != {"receipt"}:
                raise AttentionApplicationError("ATTENTION_RECEIPT_REPLAY_INVALID")
            receipt = WakeReceipt.from_dict(payload["receipt"])
            request = requests.get(receipt.request_id)
            if request is None or (
                receipt.logical_agent_id != request.logical_agent_id
                or receipt.agent_generation != request.agent_generation
                or receipt.continuity_nonce != request.continuity_nonce
            ):
                raise AttentionApplicationError("ATTENTION_RECEIPT_BINDING_INVALID")
            _runtime_reason(receipt.runtime_reason)
            decided = _timestamp(
                receipt.decided_at, code="ATTENTION_DECIDED_AT_INVALID"
            )
            issued = _timestamp(
                request.issued_at, code="ATTENTION_ISSUED_AT_INVALID"
            )
            accepted = _timestamp(
                request_accepted_ats[receipt.request_id],
                code="ATTENTION_REQUEST_ACCEPTED_AT_INVALID",
            )
            latest = _timestamp(
                request.latest, code="ATTENTION_LATEST_TIME_INVALID"
            )
            if decided < issued or decided < accepted:
                raise AttentionApplicationError("ATTENTION_RECEIPT_BEFORE_REQUEST")
            if receipt.decision == "EXPIRED":
                if decided <= latest:
                    raise AttentionApplicationError("ATTENTION_REQUEST_NOT_EXPIRED")
            elif decided > latest:
                raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
            previous_receipt = receipts.get(receipt.request_id)
            if previous_receipt is not None:
                if not (
                    previous_receipt.decision in {"APPROVED", "DEFERRED"}
                    and receipt.decision == "EXPIRED"
                    and receipt.request_id not in dispatches
                ):
                    raise AttentionApplicationError("ATTENTION_RECEIPT_ALREADY_RECORDED")
            if receipt.decision in {"APPROVED", "DEFERRED"}:
                scheduled = receipt.scheduled_wake_at
                assert scheduled is not None
                if (
                    _timestamp(scheduled, code="ATTENTION_SCHEDULE_TIME_INVALID")
                    < _timestamp(request.earliest, code="ATTENTION_EARLIEST_TIME_INVALID")
                    or _timestamp(scheduled, code="ATTENTION_SCHEDULE_TIME_INVALID")
                    < accepted
                    or _timestamp(scheduled, code="ATTENTION_SCHEDULE_TIME_INVALID")
                    < decided
                    or _timestamp(scheduled, code="ATTENTION_SCHEDULE_TIME_INVALID")
                    > _timestamp(request.latest, code="ATTENTION_LATEST_TIME_INVALID")
                    or active_request_id != request.request_id
                ):
                    raise AttentionApplicationError("ATTENTION_RECEIPT_WINDOW_INVALID")
                statuses[request.request_id] = receipt.decision
            else:
                statuses[request.request_id] = receipt.decision
                if active_request_id == request.request_id:
                    active_request_id = None
            receipts[receipt.request_id] = receipt
            continue

        if event.event_type == _EVENT_DISPATCH_PREPARED:
            if frozenset(payload) != {"dispatch", "packet"}:
                raise AttentionApplicationError("ATTENTION_DISPATCH_REPLAY_INVALID")
            dispatch = WakeDispatch.from_dict(payload["dispatch"])
            packet = WakePacket.from_dict(payload["packet"])
            request = requests.get(dispatch.request_id)
            receipt = receipts.get(dispatch.request_id)
            if (
                request is None
                or receipt is None
                or receipt.decision not in {"APPROVED", "DEFERRED"}
                or dispatch.request_id in dispatches
                or active_request_id != dispatch.request_id
                or dispatch.logical_agent_id != logical_agent_id
                or dispatch.dispatch_ref != receipt.dispatch_ref
                or dispatch.packet_sha256 != packet.sha256
                or packet.request != request
                or packet.receipt != receipt
                or packet.registry != registry
                or dispatch.target_generation != registry.generation
                or _timestamp(
                    dispatch.prepared_at, code="ATTENTION_PREPARED_AT_INVALID"
                )
                < _timestamp(
                    packet.actual_wake_at, code="ATTENTION_ACTUAL_WAKE_INVALID"
                )
                or _timestamp(
                    dispatch.prepared_at, code="ATTENTION_PREPARED_AT_INVALID"
                )
                > _timestamp(request.latest, code="ATTENTION_LATEST_TIME_INVALID")
            ):
                raise AttentionApplicationError("ATTENTION_DISPATCH_BINDING_INVALID")
            dispatches[dispatch.request_id] = dispatch
            packets[dispatch.request_id] = packet
            statuses[dispatch.request_id] = "PREPARED"
            continue

        if event.event_type in {_EVENT_DISPATCHED, _EVENT_ACKNOWLEDGED, _EVENT_COMPLETED}:
            required = {
                _EVENT_DISPATCHED: frozenset({"request_id", "dispatch_ref", "dispatched_at"}),
                _EVENT_ACKNOWLEDGED: frozenset(
                    {"request_id", "dispatch_ref", "acknowledged_at"}
                ),
                _EVENT_COMPLETED: frozenset(
                    {"request_id", "dispatch_ref", "completed_at"}
                ),
            }[event.event_type]
            if frozenset(payload) != required:
                raise AttentionApplicationError("ATTENTION_DISPATCH_TRANSITION_INVALID")
            request_id = payload["request_id"]
            dispatch = dispatches.get(request_id)
            if dispatch is None or dispatch.dispatch_ref != payload["dispatch_ref"]:
                raise AttentionApplicationError("ATTENTION_DISPATCH_TRANSITION_INVALID")
            if event.event_type == _EVENT_DISPATCHED:
                if dispatch.status != "PREPARED":
                    raise AttentionApplicationError("ATTENTION_DISPATCH_TRANSITION_INVALID")
                dispatch = replace(
                    dispatch,
                    status="DISPATCHED",
                    dispatched_at=payload["dispatched_at"],
                )
            elif event.event_type == _EVENT_ACKNOWLEDGED:
                if dispatch.status != "DISPATCHED":
                    raise AttentionApplicationError("ATTENTION_ACK_TRANSITION_INVALID")
                dispatch = replace(
                    dispatch,
                    status="ACKNOWLEDGED",
                    acknowledged_at=payload["acknowledged_at"],
                )
                if active_request_id == request_id:
                    active_request_id = None
            else:
                if dispatch.status != "ACKNOWLEDGED":
                    raise AttentionApplicationError("ATTENTION_COMPLETE_TRANSITION_INVALID")
                dispatch = replace(
                    dispatch,
                    status="COMPLETED",
                    completed_at=payload["completed_at"],
                )
            dispatches[request_id] = dispatch
            statuses[request_id] = dispatch.status
            continue

        raise AttentionApplicationError(f"ATTENTION_EVENT_TYPE_UNKNOWN:{event.event_type}")

    return AttentionProjection(
        logical_agent_id=logical_agent_id,
        revision=revision,
        registry=registry,
        requests=MappingProxyType(dict(requests)),
        request_accepted_ats=MappingProxyType(dict(request_accepted_ats)),
        request_statuses=MappingProxyType(dict(statuses)),
        receipts=MappingProxyType(dict(receipts)),
        dispatches=MappingProxyType(dict(dispatches)),
        packets=MappingProxyType(dict(packets)),
        active_request_id=active_request_id,
    )


class AttentionService:
    """Runtime-only monitor use cases over one generic durable repository."""

    def __init__(self, repository: AttentionRepositoryPort) -> None:
        if not all(
            callable(getattr(repository, name, None))
            for name in ("load", "compare_and_swap", "replay")
        ):
            raise AttentionApplicationError("ATTENTION_REPOSITORY_PORT_INVALID")
        self._repository = repository

    def status(self, logical_agent_id: str) -> AttentionProjection:
        return _replay_attention_projection(self._repository, logical_agent_id)

    @staticmethod
    def _expected(state: AttentionProjection, supplied: int | None) -> int:
        if supplied is None:
            return state.revision
        if type(supplied) is not int or supplied < 0:
            raise AttentionApplicationError("ATTENTION_EXPECTED_REVISION_INVALID")
        return supplied

    def submit_request(
        self,
        request: AttentionRequest,
        *,
        received_at: str | None = None,
        expected_revision: int | None = None,
    ) -> AttentionRequest:
        if not isinstance(request, AttentionRequest):
            raise AttentionApplicationError("ATTENTION_REQUEST_INVALID")
        state = self.status(request.logical_agent_id)
        trusted_received_at = request.issued_at if received_at is None else received_at
        accepted = _timestamp(
            trusted_received_at, code="ATTENTION_REQUEST_ACCEPTED_AT_INVALID"
        )
        issued = _timestamp(request.issued_at, code="ATTENTION_ISSUED_AT_INVALID")
        latest = _timestamp(request.latest, code="ATTENTION_LATEST_TIME_INVALID")
        if accepted < issued:
            raise AttentionApplicationError("ATTENTION_REQUEST_RECEIPT_BEFORE_ISSUED")
        if accepted > latest:
            raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
        existing = state.requests.get(request.request_id)
        if existing is not None:
            if existing != request:
                raise AttentionApplicationError("ATTENTION_REQUEST_ID_CONFLICT")
            if state.request_accepted_ats[request.request_id] != trusted_received_at:
                raise AttentionApplicationError(
                    "ATTENTION_REQUEST_RECEIPT_TIME_CONFLICT"
                )
            return existing
        if state.registry is None:
            raise AttentionApplicationError("ATTENTION_AGENT_REGISTRY_REQUIRED")
        if (
            request.symbol != state.registry.symbol
            or request.agent_generation != state.registry.generation
            or request.continuity_nonce != state.registry.continuity_nonce
        ):
            raise AttentionApplicationError("ATTENTION_REQUEST_AGENT_BINDING_INVALID")
        if state.active_request_id is None:
            if request.supersedes is not None:
                raise AttentionApplicationError("ATTENTION_SUPERSEDES_NO_ACTIVE_REQUEST")
        elif request.supersedes != state.active_request_id:
            raise AttentionApplicationError("ATTENTION_ACTIVE_REQUEST_REQUIRES_SUPERSEDES")
        elif state.active_request_id in state.dispatches:
            raise AttentionApplicationError("ATTENTION_ACTIVE_DISPATCH_NOT_SUPERSEDABLE")

        self._repository.compare_and_swap(
            request.logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"request:{request.request_id}",
            event_type=_EVENT_REQUEST_SUBMITTED,
            occurred_at=trusted_received_at,
            payload={
                "request": request.to_dict(),
                "accepted_at": trusted_received_at,
            },
        )
        return request

    def admit_request(
        self,
        logical_agent_id: str,
        request_id: str,
        *,
        decision: str,
        decided_at: str,
        scheduled_wake_at: str | None,
        runtime_reason: str,
        dispatch_ref: str | None,
        expected_revision: int | None = None,
    ) -> WakeReceipt:
        _runtime_reason(runtime_reason)
        state = self.status(logical_agent_id)
        request = state.request(request_id)
        existing = state.receipts.get(request_id)
        receipt = WakeReceipt(
            request_id=request.request_id,
            logical_agent_id=request.logical_agent_id,
            agent_generation=request.agent_generation,
            continuity_nonce=request.continuity_nonce,
            decision=decision,
            decided_at=decided_at,
            scheduled_wake_at=scheduled_wake_at,
            runtime_reason=runtime_reason,
            dispatch_ref=dispatch_ref,
        )
        if existing is not None:
            if existing != receipt:
                raise AttentionApplicationError("ATTENTION_RECEIPT_ALREADY_RECORDED")
            return existing
        if state.active_request_id != request_id:
            raise AttentionApplicationError("ATTENTION_REQUEST_NOT_ACTIVE")
        decided = _timestamp(decided_at, code="ATTENTION_DECIDED_AT_INVALID")
        issued = _timestamp(request.issued_at, code="ATTENTION_ISSUED_AT_INVALID")
        accepted = _timestamp(
            state.request_accepted_ats[request_id],
            code="ATTENTION_REQUEST_ACCEPTED_AT_INVALID",
        )
        latest = _timestamp(request.latest, code="ATTENTION_LATEST_TIME_INVALID")
        if decided < issued or decided < accepted:
            raise AttentionApplicationError("ATTENTION_RECEIPT_BEFORE_REQUEST")
        if decision == "EXPIRED":
            if decided <= latest:
                raise AttentionApplicationError("ATTENTION_REQUEST_NOT_EXPIRED")
        elif decided > latest:
            raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
        if decision in {"APPROVED", "DEFERRED"}:
            assert scheduled_wake_at is not None
            scheduled = _timestamp(
                scheduled_wake_at, code="ATTENTION_SCHEDULE_TIME_INVALID"
            )
            if (
                scheduled
                < _timestamp(
                    request.earliest, code="ATTENTION_EARLIEST_TIME_INVALID"
                )
                or scheduled < accepted
                or scheduled < decided
                or scheduled > latest
            ):
                raise AttentionApplicationError("ATTENTION_RECEIPT_WINDOW_INVALID")

        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"receipt:{request_id}:{decision}",
            event_type=_EVENT_RECEIPT_RECORDED,
            occurred_at=decided_at,
            payload={"receipt": receipt.to_dict()},
        )
        return receipt

    def expire_request(
        self,
        logical_agent_id: str,
        request_id: str,
        *,
        expired_at: str,
        expected_revision: int | None = None,
    ) -> WakeReceipt:
        state = self.status(logical_agent_id)
        request = state.request(request_id)
        existing = state.receipts.get(request_id)
        if existing is not None and existing.decision == "EXPIRED":
            return existing
        if state.active_request_id != request_id:
            raise AttentionApplicationError("ATTENTION_REQUEST_NOT_ACTIVE")
        if existing is not None and existing.decision not in {"APPROVED", "DEFERRED"}:
            raise AttentionApplicationError("ATTENTION_RECEIPT_ALREADY_TERMINAL")
        if request_id in state.dispatches:
            raise AttentionApplicationError("ATTENTION_DISPATCH_CANNOT_EXPIRE")
        if _timestamp(expired_at, code="ATTENTION_EXPIRED_AT_INVALID") <= _timestamp(
            request.latest, code="ATTENTION_LATEST_TIME_INVALID"
        ):
            raise AttentionApplicationError("ATTENTION_REQUEST_NOT_EXPIRED")
        receipt = WakeReceipt(
            request_id=request.request_id,
            logical_agent_id=request.logical_agent_id,
            agent_generation=request.agent_generation,
            continuity_nonce=request.continuity_nonce,
            decision="EXPIRED",
            decided_at=expired_at,
            scheduled_wake_at=None,
            runtime_reason="REQUEST_EXPIRED",
            dispatch_ref=None,
        )
        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"receipt:{request_id}:EXPIRED",
            event_type=_EVENT_RECEIPT_RECORDED,
            occurred_at=expired_at,
            payload={"receipt": receipt.to_dict()},
        )
        return receipt

    def prepare_dispatch(
        self,
        packet: WakePacket,
        *,
        prepared_at: str,
        expected_revision: int | None = None,
    ) -> WakeDispatch:
        if not isinstance(packet, WakePacket):
            raise AttentionApplicationError("ATTENTION_WAKE_PACKET_INVALID")
        logical_agent_id = packet.request.logical_agent_id
        request_id = packet.request.request_id
        state = self.status(logical_agent_id)
        existing = state.dispatches.get(request_id)
        if existing is not None:
            if existing.packet_sha256 != packet.sha256:
                raise AttentionApplicationError("ATTENTION_DISPATCH_PACKET_CONFLICT")
            return existing
        if (
            state.active_request_id != request_id
            or state.requests.get(request_id) != packet.request
            or state.receipts.get(request_id) != packet.receipt
            or state.registry != packet.registry
        ):
            raise AttentionApplicationError("ATTENTION_WAKE_PACKET_NOT_CURRENT")
        prepared = _timestamp(prepared_at, code="ATTENTION_PREPARED_AT_INVALID")
        actual = _timestamp(packet.actual_wake_at, code="ATTENTION_ACTUAL_WAKE_INVALID")
        if prepared < actual:
            raise AttentionApplicationError("ATTENTION_PREPARED_BEFORE_ACTUAL_WAKE")
        if prepared > _timestamp(
            packet.request.latest, code="ATTENTION_LATEST_TIME_INVALID"
        ):
            raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
        dispatch_ref = packet.receipt.dispatch_ref
        assert dispatch_ref is not None
        dispatch = WakeDispatch(
            request_id=request_id,
            logical_agent_id=logical_agent_id,
            requested_generation=packet.request.agent_generation,
            target_generation=packet.registry.generation,
            dispatch_ref=dispatch_ref,
            packet_sha256=packet.sha256,
            status="PREPARED",
            prepared_at=prepared_at,
        )
        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"dispatch-prepared:{dispatch_ref}",
            event_type=_EVENT_DISPATCH_PREPARED,
            occurred_at=prepared_at,
            payload={"dispatch": dispatch.to_dict(), "packet": packet.to_dict()},
        )
        return dispatch

    def mark_dispatched(
        self,
        logical_agent_id: str,
        request_id: str,
        *,
        dispatch_ref: str,
        dispatched_at: str,
        expected_revision: int | None = None,
    ) -> WakeDispatch:
        state = self.status(logical_agent_id)
        dispatch = state.dispatch(request_id)
        if dispatch.dispatch_ref != dispatch_ref:
            raise AttentionApplicationError("ATTENTION_DISPATCH_REF_MISMATCH")
        if dispatch.status in {"DISPATCHED", "ACKNOWLEDGED", "COMPLETED"}:
            return dispatch
        if dispatch.status != "PREPARED":
            raise AttentionApplicationError("ATTENTION_DISPATCH_NOT_PREPARED")
        dispatched_time = _timestamp(
            dispatched_at, code="ATTENTION_DISPATCHED_AT_INVALID"
        )
        if dispatched_time > _timestamp(
            state.request(request_id).latest,
            code="ATTENTION_LATEST_TIME_INVALID",
        ):
            raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"dispatch-sent:{dispatch_ref}",
            event_type=_EVENT_DISPATCHED,
            occurred_at=dispatched_at,
            payload={
                "request_id": request_id,
                "dispatch_ref": dispatch_ref,
                "dispatched_at": dispatched_at,
            },
        )
        return self.status(logical_agent_id).dispatch(request_id)

    def dispatch_once(
        self,
        packet: WakePacket,
        transport: WakeTransport,
        *,
        prepared_at: str,
        dispatched_at: str | None = None,
        expected_revision: int | None = None,
    ) -> WakeDispatch:
        """Persist PREPARED, call an idempotent transport, then persist SENT.

        A crash after the transport call leaves PREPARED.  Recovery repeats the
        same ``dispatch_ref``; the transport contract deduplicates that key.
        Once SENT is durable, repeated calls never invoke the transport again.
        """

        if not callable(getattr(transport, "dispatch", None)):
            raise AttentionApplicationError("ATTENTION_WAKE_TRANSPORT_INVALID")
        effective_dispatched_at = dispatched_at or prepared_at
        if _timestamp(
            effective_dispatched_at, code="ATTENTION_DISPATCHED_AT_INVALID"
        ) > _timestamp(
            packet.request.latest, code="ATTENTION_LATEST_TIME_INVALID"
        ):
            raise AttentionApplicationError("ATTENTION_REQUEST_EXPIRED")
        dispatch = self.prepare_dispatch(
            packet,
            prepared_at=prepared_at,
            expected_revision=expected_revision,
        )
        if dispatch.status != "PREPARED":
            return dispatch
        transport.dispatch(packet, dispatch_ref=dispatch.dispatch_ref)
        return self.mark_dispatched(
            packet.request.logical_agent_id,
            packet.request.request_id,
            dispatch_ref=dispatch.dispatch_ref,
            dispatched_at=effective_dispatched_at,
        )

    def acknowledge_dispatch(
        self,
        logical_agent_id: str,
        request_id: str,
        *,
        dispatch_ref: str,
        acknowledged_at: str,
        expected_revision: int | None = None,
    ) -> WakeDispatch:
        state = self.status(logical_agent_id)
        dispatch = state.dispatch(request_id)
        if dispatch.dispatch_ref != dispatch_ref:
            raise AttentionApplicationError("ATTENTION_DISPATCH_REF_MISMATCH")
        if dispatch.status in {"ACKNOWLEDGED", "COMPLETED"}:
            return dispatch
        if dispatch.status != "DISPATCHED":
            raise AttentionApplicationError("ATTENTION_DISPATCH_NOT_SENT")
        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"dispatch-ack:{dispatch_ref}",
            event_type=_EVENT_ACKNOWLEDGED,
            occurred_at=acknowledged_at,
            payload={
                "request_id": request_id,
                "dispatch_ref": dispatch_ref,
                "acknowledged_at": acknowledged_at,
            },
        )
        return self.status(logical_agent_id).dispatch(request_id)

    def complete_dispatch(
        self,
        logical_agent_id: str,
        request_id: str,
        *,
        dispatch_ref: str,
        completed_at: str,
        expected_revision: int | None = None,
    ) -> WakeDispatch:
        state = self.status(logical_agent_id)
        dispatch = state.dispatch(request_id)
        if dispatch.dispatch_ref != dispatch_ref:
            raise AttentionApplicationError("ATTENTION_DISPATCH_REF_MISMATCH")
        if dispatch.status == "COMPLETED":
            return dispatch
        if dispatch.status != "ACKNOWLEDGED":
            raise AttentionApplicationError("ATTENTION_DISPATCH_NOT_ACKNOWLEDGED")
        self._repository.compare_and_swap(
            logical_agent_id,
            expected_revision=self._expected(state, expected_revision),
            event_id=f"dispatch-complete:{dispatch_ref}",
            event_type=_EVENT_COMPLETED,
            occurred_at=completed_at,
            payload={
                "request_id": request_id,
                "dispatch_ref": dispatch_ref,
                "completed_at": completed_at,
            },
        )
        return self.status(logical_agent_id).dispatch(request_id)

    def recover_dispatch(
        self, logical_agent_id: str, request_id: str
    ) -> DispatchRecovery:
        """Return the sole legal restart action without performing a market act."""

        state = self.status(logical_agent_id)
        dispatch = state.dispatches.get(request_id)
        if dispatch is None:
            receipt = state.receipts.get(request_id)
            if receipt is not None and receipt.decision in {"APPROVED", "DEFERRED"}:
                return DispatchRecovery(request_id, receipt.dispatch_ref, "PREPARE", None)
            return DispatchRecovery(request_id, None, "NONE", None)
        actions = {
            "PREPARED": "REDISPATCH_SAME_REF",
            "DISPATCHED": "AWAIT_ACK",
            "ACKNOWLEDGED": "NONE",
            "COMPLETED": "NONE",
            "EXPIRED": "NONE",
        }
        return DispatchRecovery(
            request_id=request_id,
            dispatch_ref=dispatch.dispatch_ref,
            action=actions[dispatch.status],
            target_generation=dispatch.target_generation,
        )


# Explicit name for callers that prefer the architecture's Monitor vocabulary.
AttentionMonitor = AttentionService


__all__ = [
    "AttentionApplicationError",
    "AttentionMonitor",
    "AttentionProjection",
    "AttentionRepositoryPort",
    "AttentionService",
    "DispatchRecovery",
    "MONITOR_RUNTIME_REASONS",
    "WakeTransport",
]
