"""Single-call, parameterized OKX public mark outcome adapter."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import re
from typing import Any, Callable, Mapping

from ...application.market_cycle.ports import (
    MarketCyclePortError,
    OutcomeObservation,
    OutcomeRequest,
)
from ..market_data.okx_snapshot import (
    OKX_VENUE_ID,
    OkxSnapshotError,
    parse_okx_mark_response,
    validate_okx_swap_instrument,
)
from ..market_data.okx_transport import (
    MARK_PRICE_PATH,
    OkxPublicTransport,
    OkxPublicTransportError,
)


OUTCOME_PRICE_FIELD = "MARK_PRICE"
OUTCOME_PARSER_VERSION = "okx-public-mark-outcome-v1"
_SAFE_CYCLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


class OkxOutcomeError(MarketCyclePortError):
    """The outcome request or captured datum was structurally invalid."""


def _moment(value: object, *, code: str) -> datetime:
    if not isinstance(value, str) or not value or value != value.strip():
        raise OkxOutcomeError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OkxOutcomeError(code) from exc
    if parsed.tzinfo is None:
        raise OkxOutcomeError(code)
    return parsed.astimezone(UTC)


def _time_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _no_request_health(status: str, reason: str) -> tuple[Mapping[str, Any], ...]:
    return (
        {
            "component_id": "OUTCOME_MARK_PRICE",
            "status": status,
            "requested": False,
            "missing_reason": reason,
            "attempt_number": 0,
            "retry_allowed": False,
            "account_data_accessed": False,
            "credential_used": False,
            "executable": False,
        },
    )


class OkxMarkOutcome:
    """Implement ``OutcomePort`` for one registered mark-price window."""

    def __init__(
        self,
        *,
        transport: OkxPublicTransport,
        clock: Callable[[], str],
        allow_public_collection: bool = True,
    ) -> None:
        if not callable(clock):
            raise OkxOutcomeError("OUTCOME_CLOCK_INVALID")
        if type(allow_public_collection) is not bool:
            raise OkxOutcomeError("OUTCOME_PUBLIC_COLLECTION_MODE_INVALID")
        self._transport = transport
        self._clock = clock
        self._allow_public_collection = allow_public_collection

    @staticmethod
    def _validate_request(request: OutcomeRequest) -> tuple[datetime, datetime]:
        if not isinstance(request, OutcomeRequest):
            raise OkxOutcomeError("OUTCOME_REQUEST_INVALID")
        if (
            not isinstance(request.cycle_id, str)
            or _SAFE_CYCLE_ID.fullmatch(request.cycle_id) is None
        ):
            raise OkxOutcomeError("OUTCOME_CYCLE_ID_INVALID")
        if (
            request.venue_id != OKX_VENUE_ID
            or request.price_field != OUTCOME_PRICE_FIELD
        ):
            raise OkxOutcomeError("OUTCOME_SCOPE_INVALID")
        try:
            validate_okx_swap_instrument(request.instrument_id)
        except OkxSnapshotError as exc:
            raise OkxOutcomeError("OUTCOME_INSTRUMENT_INVALID") from exc
        if (
            type(request.tolerance_seconds) is not int
            or request.tolerance_seconds < 0
        ):
            raise OkxOutcomeError("OUTCOME_TOLERANCE_INVALID")
        due = _moment(request.due_at, code="OUTCOME_DUE_TIME_INVALID")
        try:
            closes = due + timedelta(seconds=request.tolerance_seconds)
        except OverflowError as exc:
            raise OkxOutcomeError("OUTCOME_TOLERANCE_INVALID") from exc
        return due, closes

    def observe(self, request: OutcomeRequest) -> OutcomeObservation:
        due, closes = self._validate_request(request)
        capture_suffix = hashlib.sha256(
            request.due_at.encode("utf-8")
        ).hexdigest()[:16]
        transport_request = {
            "cycle_id": request.cycle_id,
            "capture_id": f"outcome-mark-{capture_suffix}",
            "component_id": "OUTCOME_MARK_PRICE",
            "path": MARK_PRICE_PATH,
            "query": {"instId": request.instrument_id, "instType": "SWAP"},
        }
        observed_text: str | None = None
        try:
            load_sealed = getattr(self._transport, "load_sealed", None)
            response = (
                load_sealed(**transport_request)
                if callable(load_sealed)
                else None
            )
            if response is None:
                observed = _moment(
                    self._clock(), code="OUTCOME_OBSERVED_TIME_INVALID"
                )
                observed_text = _time_text(observed)
                if observed < due:
                    return OutcomeObservation(
                        observed_at=observed_text,
                        effective_at=None,
                        available_at=None,
                        terminal_status="PENDING",
                        value=None,
                        unit=None,
                        missing_reason="OUTCOME_WINDOW_NOT_OPEN",
                        raw_ref=None,
                        source_health=_no_request_health(
                            "PENDING", "OUTCOME_WINDOW_NOT_OPEN"
                        ),
                    )
                if observed > closes:
                    return OutcomeObservation(
                        observed_at=observed_text,
                        effective_at=None,
                        available_at=None,
                        terminal_status="MISSING",
                        value=None,
                        unit=None,
                        missing_reason="OUTCOME_WINDOW_EXPIRED",
                        raw_ref=None,
                        source_health=_no_request_health(
                            "MISSING", "OUTCOME_WINDOW_EXPIRED"
                        ),
                    )
                if not self._allow_public_collection:
                    return OutcomeObservation(
                        observed_at=observed_text,
                        effective_at=None,
                        available_at=None,
                        terminal_status="MISSING",
                        value=None,
                        unit=None,
                        missing_reason="OUTCOME_PUBLIC_COLLECTION_NOT_AUTHORIZED",
                        raw_ref=None,
                        source_health=_no_request_health(
                            "MISSING",
                            "OUTCOME_PUBLIC_COLLECTION_NOT_AUTHORIZED",
                        ),
                    )
                response = self._transport.get_once(**transport_request)
        except OkxPublicTransportError as exc:
            if not exc.coverage_eligible:
                raise
            if exc.failure_at is not None:
                failure_at = exc.failure_at
            elif observed_text is not None:
                failure_at = observed_text
            else:
                failure_at = _time_text(
                    _moment(self._clock(), code="OUTCOME_OBSERVED_TIME_INVALID")
                )
            return OutcomeObservation(
                observed_at=failure_at,
                effective_at=None,
                available_at=None,
                terminal_status="MISSING",
                value=None,
                unit=None,
                missing_reason=exc.failure_code,
                raw_ref=exc.raw_ref,
                source_health=(
                    {
                        "component_id": "OUTCOME_MARK_PRICE",
                        "status": "MISSING",
                        "requested": True,
                        "missing_reason": exc.failure_code,
                        "raw_ref": exc.raw_ref,
                        "attempt_number": 1,
                        "retry_allowed": False,
                        "account_data_accessed": False,
                        "credential_used": False,
                        "executable": False,
                    },
                ),
            )

        response_started = _moment(
            response.request_started_at, code="OUTCOME_CAPTURE_TIME_INVALID"
        )
        response_completed = _moment(
            response.capture_completed_at, code="OUTCOME_CAPTURE_TIME_INVALID"
        )
        if response_started < due or response_completed > closes:
            raw_ref = dict(response.raw_ref)
            return OutcomeObservation(
                observed_at=response.capture_completed_at,
                effective_at=None,
                available_at=None,
                terminal_status="MISSING",
                value=None,
                unit=None,
                missing_reason="OUTCOME_CAPTURE_OUTSIDE_WINDOW",
                raw_ref=raw_ref,
                source_health=(
                    {
                        "component_id": "OUTCOME_MARK_PRICE",
                        "status": "MISSING",
                        "requested": True,
                        "requested_at": response.request_started_at,
                        "responded_at": response.response_received_at,
                        "available_at": response.capture_completed_at,
                        "missing_reason": "OUTCOME_CAPTURE_OUTSIDE_WINDOW",
                        "raw_ref": raw_ref,
                        "parser_version": OUTCOME_PARSER_VERSION,
                        "attempt_number": 1,
                        "retry_allowed": False,
                        "account_data_accessed": False,
                        "credential_used": False,
                        "executable": False,
                    },
                ),
            )

        try:
            mark = parse_okx_mark_response(
                raw=response.body,
                instrument_id=request.instrument_id,
                available_at=response.response_received_at,
            )
        except OkxSnapshotError as exc:
            raise OkxOutcomeError("OUTCOME_MARK_RESPONSE_INVALID") from exc
        raw_ref = dict(response.raw_ref)
        health = (
            {
                "component_id": "OUTCOME_MARK_PRICE",
                "status": mark["status"],
                "requested": True,
                "requested_at": response.request_started_at,
                "responded_at": response.response_received_at,
                "available_at": response.capture_completed_at,
                "raw_ref": raw_ref,
                "parser_version": OUTCOME_PARSER_VERSION,
                "attempt_number": 1,
                "retry_allowed": False,
                "account_data_accessed": False,
                "credential_used": False,
                "executable": False,
            },
        )
        if mark["status"] == "MISSING":
            return OutcomeObservation(
                observed_at=response.capture_completed_at,
                effective_at=None,
                available_at=None,
                terminal_status="MISSING",
                value=None,
                unit=None,
                missing_reason=str(mark["missing_reason"]),
                raw_ref=raw_ref,
                source_health=health,
            )

        mark_effective = _moment(
            mark["observed_at"], code="OUTCOME_MARK_EFFECTIVE_TIME_INVALID"
        )
        if abs((mark_effective - due).total_seconds()) > request.tolerance_seconds:
            missing_health = (
                {
                    **health[0],
                    "status": "MISSING",
                    "missing_reason": (
                        "OUTCOME_MARK_EFFECTIVE_TIME_OUTSIDE_WINDOW"
                    ),
                },
            )
            return OutcomeObservation(
                observed_at=response.capture_completed_at,
                effective_at=None,
                available_at=None,
                terminal_status="MISSING",
                value=None,
                unit=None,
                missing_reason="OUTCOME_MARK_EFFECTIVE_TIME_OUTSIDE_WINDOW",
                raw_ref=raw_ref,
                source_health=missing_health,
            )

        base, quote = validate_okx_swap_instrument(request.instrument_id)
        return OutcomeObservation(
            observed_at=response.capture_completed_at,
            effective_at=str(mark["observed_at"]),
            available_at=response.capture_completed_at,
            terminal_status="OBSERVED",
            value=str(mark["value"]),
            unit=f"{quote}_PER_{base}",
            missing_reason=None,
            raw_ref=raw_ref,
            source_health=health,
        )


OkxMarkOutcomeAdapter = OkxMarkOutcome


__all__ = [
    "OUTCOME_PARSER_VERSION",
    "OUTCOME_PRICE_FIELD",
    "OkxMarkOutcome",
    "OkxMarkOutcomeAdapter",
    "OkxOutcomeError",
]
