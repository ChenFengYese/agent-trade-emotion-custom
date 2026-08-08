"""Pure V3.2 multi-timeframe context and cache-transition contracts.

The contract makes the first cycle a complete context build and later cycles
bounded delta updates.  A slow strategic frame may be carried forward only
while it is point-in-time valid, unexpired, and untouched by a newly available
invalidation event.  The module owns no files, clocks, sources, Agent calls,
portfolio state, or execution.
"""

from __future__ import annotations

from datetime import UTC, datetime
import re
from typing import Any, Mapping, Sequence

from .contracts.canonical import canonical_digest, self_digest, verify_self_digest


class V32TimeframeCacheError(ValueError):
    """A V3.2 timeframe or cache-continuity invariant failed closed."""


SCHEMA_ID = "theory_paper_v32_timeframe_context_state_v1"
SCHEMA_VERSION = "1.0.0"
DIGEST_FIELD = "timeframe_context_state_digest"

FRAME_ROLES = ("STRATEGIC_CONTEXT", "TACTICAL_DELTA", "TRIGGER")
FRAME_UPDATE_MODES = ("REFRESHED", "CARRIED_FORWARD")
STATE_MODES = ("FULL_CONTEXT", "DELTA_UPDATE")
INVALIDATION_EVENT_TYPES = (
    "MACRO_POLICY_RELEASE",
    "REGULATORY_CHANGE",
    "SOURCE_SCHEMA_DRIFT",
    "SOURCE_REVISION",
    "EXTREME_VOLATILITY",
    "CROSS_ASSET_REGIME_BREAK",
    "STRATEGIC_TTL_EXPIRED",
    "AUTHORIZED_FORCED_REBUILD",
)

_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_FRAME_FIELDS = frozenset(
    {
        "frame_id",
        "role",
        "update_mode",
        "created_at",
        "as_of",
        "available_at",
        "expires_at",
        "payload_digest",
        "source_refs",
        "dependency_groups",
        "invalidation_event_types",
        "previous_frame_digest",
        "frame_digest",
    }
)
_EVENT_FIELDS = frozenset(
    {
        "event_id",
        "event_type",
        "occurred_at",
        "available_at",
        "evidence_refs",
    }
)
_STATE_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "cycle_index",
        "decision_time",
        "state_mode",
        "previous_state_digest",
        "frames",
        "observed_invalidation_events",
        "strategic_rebuild_required",
        "analysis_clock_interval_seconds",
        "target_delta_processing_seconds",
        "point_in_time_policy",
        "cache_policy",
        "source_scope",
        "external_execution_authority",
        "executable",
        DIGEST_FIELD,
    }
)


def _text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise V32TimeframeCacheError(code)
    return value


def _time(value: Any, code: str) -> str:
    text = _text(value, code)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise V32TimeframeCacheError(code) from exc
    if parsed.tzinfo is None:
        raise V32TimeframeCacheError(code)
    canonical = parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if canonical != text:
        raise V32TimeframeCacheError(code)
    return text


def _moment(value: Any, code: str) -> datetime:
    return datetime.fromisoformat(_time(value, code).replace("Z", "+00:00")).astimezone(
        UTC
    )


def _digest(value: Any, code: str, *, nullable: bool = False) -> str | None:
    if nullable and value is None:
        return None
    if not isinstance(value, str) or _HEX_64.fullmatch(value) is None:
        raise V32TimeframeCacheError(code)
    return value


def _strings(value: Any, code: str, *, allow_empty: bool = False) -> list[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise V32TimeframeCacheError(code)
    rows = [_text(row, code) for row in value]
    if (not allow_empty and not rows) or len(rows) != len(set(rows)):
        raise V32TimeframeCacheError(code)
    return sorted(rows)


def _positive_int(value: Any, code: str, *, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= upper:
        raise V32TimeframeCacheError(code)
    return value


def _event(row: Any, *, decision_time: datetime) -> dict[str, Any]:
    code = "V32_CACHE_INVALIDATION_EVENT_INVALID"
    if not isinstance(row, Mapping) or set(row) != _EVENT_FIELDS:
        raise V32TimeframeCacheError(code)
    event_type = _text(row["event_type"], code)
    if event_type not in INVALIDATION_EVENT_TYPES:
        raise V32TimeframeCacheError(code)
    occurred = _moment(row["occurred_at"], code)
    available = _moment(row["available_at"], code)
    if occurred > available or available > decision_time:
        raise V32TimeframeCacheError("V32_CACHE_INVALIDATION_EVENT_TIME_INVALID")
    return {
        "event_id": _text(row["event_id"], code),
        "event_type": event_type,
        "occurred_at": _time(row["occurred_at"], code),
        "available_at": _time(row["available_at"], code),
        "evidence_refs": _strings(row["evidence_refs"], code),
    }


def _frame(
    row: Any,
    *,
    decision_time: datetime,
    previous_frame: Mapping[str, Any] | None,
    allow_unresolved_predecessor: bool = False,
) -> dict[str, Any]:
    code = "V32_CACHE_FRAME_INVALID"
    if not isinstance(row, Mapping) or set(row) != _FRAME_FIELDS:
        raise V32TimeframeCacheError(code)
    role = _text(row["role"], code)
    update_mode = _text(row["update_mode"], code)
    if role not in FRAME_ROLES or update_mode not in FRAME_UPDATE_MODES:
        raise V32TimeframeCacheError(code)
    created = _moment(row["created_at"], code)
    as_of = _moment(row["as_of"], code)
    available = _moment(row["available_at"], code)
    expires = _moment(row["expires_at"], code)
    if not (as_of <= available <= created <= decision_time < expires):
        raise V32TimeframeCacheError("V32_CACHE_FRAME_TIME_INVALID")
    invalidation_types = _strings(
        row["invalidation_event_types"], code, allow_empty=role != "STRATEGIC_CONTEXT"
    )
    if any(item not in INVALIDATION_EVENT_TYPES for item in invalidation_types):
        raise V32TimeframeCacheError(code)
    if role == "STRATEGIC_CONTEXT" and not invalidation_types:
        raise V32TimeframeCacheError("V32_CACHE_STRATEGIC_INVALIDATORS_REQUIRED")

    normalized = {
        "frame_id": _text(row["frame_id"], code),
        "role": role,
        "update_mode": update_mode,
        "created_at": _time(row["created_at"], code),
        "as_of": _time(row["as_of"], code),
        "available_at": _time(row["available_at"], code),
        "expires_at": _time(row["expires_at"], code),
        "payload_digest": _digest(row["payload_digest"], code),
        "source_refs": _strings(row["source_refs"], code),
        "dependency_groups": _strings(row["dependency_groups"], code),
        "invalidation_event_types": invalidation_types,
        "previous_frame_digest": _digest(
            row["previous_frame_digest"], code, nullable=True
        ),
    }

    if update_mode == "CARRIED_FORWARD":
        if role != "STRATEGIC_CONTEXT":
            raise V32TimeframeCacheError("V32_CACHE_CARRY_FORWARD_INVALID")
        if previous_frame is None and not allow_unresolved_predecessor:
            raise V32TimeframeCacheError("V32_CACHE_CARRY_FORWARD_INVALID")
        if previous_frame is None:
            if normalized["previous_frame_digest"] is None:
                raise V32TimeframeCacheError(
                    "V32_CACHE_CARRY_FORWARD_BINDING_INVALID"
                )
        else:
            previous_digest = _digest(
                previous_frame.get("frame_digest"), "V32_CACHE_CARRY_FORWARD_INVALID"
            )
            if normalized["previous_frame_digest"] != previous_digest:
                raise V32TimeframeCacheError("V32_CACHE_CARRY_FORWARD_BINDING_INVALID")
            immutable_fields = (
                "frame_id",
                "role",
                "created_at",
                "as_of",
                "available_at",
                "expires_at",
                "payload_digest",
                "source_refs",
                "dependency_groups",
                "invalidation_event_types",
            )
            if any(
                normalized[name] != previous_frame.get(name) for name in immutable_fields
            ):
                raise V32TimeframeCacheError("V32_CACHE_CARRY_FORWARD_MUTATION")
    else:
        if previous_frame is None:
            if (
                normalized["previous_frame_digest"] is not None
                and not allow_unresolved_predecessor
            ):
                raise V32TimeframeCacheError("V32_CACHE_REFRESH_BINDING_INVALID")
        else:
            if normalized["previous_frame_digest"] != previous_frame.get("frame_digest"):
                raise V32TimeframeCacheError("V32_CACHE_REFRESH_BINDING_INVALID")
            if created < _moment(previous_frame["created_at"], code):
                raise V32TimeframeCacheError("V32_CACHE_REFRESH_TIME_REGRESSION")

    expected_frame_digest = canonical_digest(normalized)
    if row["frame_digest"] != expected_frame_digest:
        raise V32TimeframeCacheError("V32_CACHE_FRAME_DIGEST_INVALID")
    normalized["frame_digest"] = expected_frame_digest
    return normalized


def _verify_state_shape_and_digest(document: Mapping[str, Any]) -> str:
    """Validate one state's intrinsic bytes without claiming chain continuity."""

    if not isinstance(document, Mapping) or set(document) != _STATE_FIELDS:
        raise V32TimeframeCacheError("V32_CACHE_DOCUMENT_INVALID")
    try:
        supplied = verify_self_digest(document, DIGEST_FIELD)
    except (TypeError, ValueError) as exc:
        raise V32TimeframeCacheError("V32_CACHE_DOCUMENT_DIGEST_INVALID") from exc
    if (
        document.get("schema_id") != SCHEMA_ID
        or document.get("schema_version") != SCHEMA_VERSION
        or document.get("state_mode") not in STATE_MODES
        or document.get("point_in_time_policy")
        != "FRAME_AS_OF_LE_AVAILABLE_LE_CREATED_LE_DECISION_LT_EXPIRES"
        or document.get("cache_policy")
        != "FULL_GENESIS_FAST_FRAMES_REFRESH_EACH_DELTA_STRATEGIC_CARRY_UNTIL_TTL_OR_EVENT"
        or document.get("source_scope") != "PUBLIC_NON_ACCOUNT_ONLY"
        or document.get("external_execution_authority") != "NONE_LOCAL_SIMULATION"
        or document.get("executable") is not False
    ):
        raise V32TimeframeCacheError("V32_CACHE_DOCUMENT_INVALID")
    _text(document.get("run_id"), "V32_CACHE_RUN_ID_INVALID")
    cycle = _positive_int(
        document.get("cycle_index"), "V32_CACHE_CYCLE_INVALID", upper=1_000_000
    )
    decision = _moment(document.get("decision_time"), "V32_CACHE_DECISION_TIME_INVALID")
    interval = _positive_int(
        document.get("analysis_clock_interval_seconds"),
        "V32_CACHE_ANALYSIS_INTERVAL_INVALID",
        upper=86_400,
    )
    processing = _positive_int(
        document.get("target_delta_processing_seconds"),
        "V32_CACHE_PROCESSING_TARGET_INVALID",
        upper=interval,
    )
    if interval != 900 or processing > 120:
        raise V32TimeframeCacheError("V32_CACHE_FROZEN_SPEED_POLICY_INVALID")
    previous_digest = _digest(
        document.get("previous_state_digest"),
        "V32_CACHE_PREVIOUS_DIGEST_INVALID",
        nullable=True,
    )
    if (cycle == 1) != (previous_digest is None):
        raise V32TimeframeCacheError("V32_CACHE_PREVIOUS_DIGEST_INVALID")
    if (cycle == 1 and document.get("state_mode") != "FULL_CONTEXT") or (
        cycle > 1 and document.get("state_mode") != "DELTA_UPDATE"
    ):
        raise V32TimeframeCacheError("V32_CACHE_STATE_MODE_INVALID")
    frames = [
        _frame(
            row,
            decision_time=decision,
            previous_frame=None,
            allow_unresolved_predecessor=cycle > 1,
        )
        for row in document.get("frames", ())
    ]
    roles = [row["role"] for row in frames]
    if set(roles) != set(FRAME_ROLES) or len(roles) != len(set(roles)):
        raise V32TimeframeCacheError("V32_CACHE_FRAME_ROLE_SET_INVALID")
    frame_by_role = {row["role"]: row for row in frames}
    if cycle == 1 and any(row["update_mode"] != "REFRESHED" for row in frames):
        raise V32TimeframeCacheError("V32_CACHE_GENESIS_REFRESH_REQUIRED")
    if cycle > 1 and any(
        frame_by_role[role]["update_mode"] != "REFRESHED"
        for role in ("TACTICAL_DELTA", "TRIGGER")
    ):
        raise V32TimeframeCacheError("V32_CACHE_FAST_FRAME_REFRESH_REQUIRED")
    events = [
        _event(row, decision_time=decision)
        for row in document.get("observed_invalidation_events", ())
    ]
    event_ids = [row["event_id"] for row in events]
    if len(event_ids) != len(set(event_ids)):
        raise V32TimeframeCacheError("V32_CACHE_INVALIDATION_EVENT_DUPLICATE")
    if not isinstance(document.get("strategic_rebuild_required"), bool):
        raise V32TimeframeCacheError("V32_CACHE_REBUILD_FLAG_INVALID")
    return supplied


def build_v32_context_frame_v1(
    *,
    frame_id: str,
    role: str,
    update_mode: str,
    created_at: str,
    as_of: str,
    available_at: str,
    expires_at: str,
    payload_digest: str,
    source_refs: Sequence[str],
    dependency_groups: Sequence[str],
    invalidation_event_types: Sequence[str],
    previous_frame: Mapping[str, Any] | None,
    decision_time: str,
) -> dict[str, Any]:
    """Build one exact frame with its own semantic digest."""

    code = "V32_CACHE_FRAME_INVALID"
    candidate = {
        "frame_id": _text(frame_id, code),
        "role": _text(role, code),
        "update_mode": _text(update_mode, code),
        "created_at": _time(created_at, code),
        "as_of": _time(as_of, code),
        "available_at": _time(available_at, code),
        "expires_at": _time(expires_at, code),
        "payload_digest": _digest(payload_digest, code),
        "source_refs": _strings(source_refs, code),
        "dependency_groups": _strings(dependency_groups, code),
        "invalidation_event_types": _strings(
            invalidation_event_types,
            code,
            allow_empty=role != "STRATEGIC_CONTEXT",
        ),
        "previous_frame_digest": (
            None if previous_frame is None else previous_frame.get("frame_digest")
        ),
    }
    candidate["frame_digest"] = canonical_digest(candidate)
    return _frame(
        candidate,
        decision_time=_moment(decision_time, "V32_CACHE_DECISION_TIME_INVALID"),
        previous_frame=previous_frame,
    )


def build_v32_timeframe_context_state_v1(
    *,
    run_id: str,
    cycle_index: int,
    decision_time: str,
    state_mode: str,
    previous_state: Mapping[str, Any] | None,
    frames: Sequence[Mapping[str, Any]],
    observed_invalidation_events: Sequence[Mapping[str, Any]],
    analysis_clock_interval_seconds: int = 900,
    target_delta_processing_seconds: int = 120,
) -> dict[str, Any]:
    """Build one full-context or delta-context cache state."""

    run = _text(run_id, "V32_CACHE_RUN_ID_INVALID")
    cycle = _positive_int(cycle_index, "V32_CACHE_CYCLE_INVALID", upper=1_000_000)
    if state_mode not in STATE_MODES:
        raise V32TimeframeCacheError("V32_CACHE_STATE_MODE_INVALID")
    decision_text = _time(decision_time, "V32_CACHE_DECISION_TIME_INVALID")
    decision = _moment(decision_text, "V32_CACHE_DECISION_TIME_INVALID")
    interval = _positive_int(
        analysis_clock_interval_seconds,
        "V32_CACHE_ANALYSIS_INTERVAL_INVALID",
        upper=86_400,
    )
    processing = _positive_int(
        target_delta_processing_seconds,
        "V32_CACHE_PROCESSING_TARGET_INVALID",
        upper=interval,
    )
    if interval != 900 or processing > 120:
        raise V32TimeframeCacheError("V32_CACHE_FROZEN_SPEED_POLICY_INVALID")

    previous_digest: str | None = None
    previous_frames: dict[str, Mapping[str, Any]] = {}
    if cycle == 1:
        if state_mode != "FULL_CONTEXT" or previous_state is not None:
            raise V32TimeframeCacheError("V32_CACHE_GENESIS_INVALID")
    else:
        if state_mode != "DELTA_UPDATE" or previous_state is None:
            raise V32TimeframeCacheError("V32_CACHE_DELTA_PREVIOUS_REQUIRED")
        try:
            previous_digest = _verify_state_shape_and_digest(previous_state)
        except (TypeError, ValueError) as exc:
            raise V32TimeframeCacheError("V32_CACHE_PREVIOUS_STATE_INVALID") from exc
        if (
            previous_state.get("run_id") != run
            or previous_state.get("cycle_index") != cycle - 1
            or _moment(previous_state.get("decision_time"), "V32_CACHE_PREVIOUS_TIME_INVALID")
            >= decision
        ):
            raise V32TimeframeCacheError("V32_CACHE_PREVIOUS_CONTINUITY_INVALID")
        previous_frames = {row["role"]: row for row in previous_state["frames"]}

    normalized_events = [_event(row, decision_time=decision) for row in observed_invalidation_events]
    event_ids = [row["event_id"] for row in normalized_events]
    if len(event_ids) != len(set(event_ids)):
        raise V32TimeframeCacheError("V32_CACHE_INVALIDATION_EVENT_DUPLICATE")

    normalized_frames = [
        _frame(
            row,
            decision_time=decision,
            previous_frame=previous_frames.get(row.get("role")) if previous_frames else None,
        )
        for row in frames
    ]
    roles = [row["role"] for row in normalized_frames]
    if set(roles) != set(FRAME_ROLES) or len(roles) != len(set(roles)):
        raise V32TimeframeCacheError("V32_CACHE_FRAME_ROLE_SET_INVALID")
    frame_by_role = {row["role"]: row for row in normalized_frames}

    if cycle == 1 and any(row["update_mode"] != "REFRESHED" for row in normalized_frames):
        raise V32TimeframeCacheError("V32_CACHE_GENESIS_REFRESH_REQUIRED")
    if cycle > 1 and any(
        frame_by_role[role]["update_mode"] != "REFRESHED"
        for role in ("TACTICAL_DELTA", "TRIGGER")
    ):
        raise V32TimeframeCacheError("V32_CACHE_FAST_FRAME_REFRESH_REQUIRED")

    strategic = frame_by_role["STRATEGIC_CONTEXT"]
    triggering_events = [
        row
        for row in normalized_events
        if row["event_type"] in strategic["invalidation_event_types"]
        and (
            cycle == 1
            or _moment(row["available_at"], "V32_CACHE_INVALIDATION_EVENT_TIME_INVALID")
            > _moment(previous_state["decision_time"], "V32_CACHE_PREVIOUS_TIME_INVALID")
        )
    ]
    rebuild_required = bool(triggering_events)
    if strategic["update_mode"] == "CARRIED_FORWARD" and rebuild_required:
        raise V32TimeframeCacheError("V32_CACHE_STALE_STRATEGIC_CARRY_FORBIDDEN")
    if strategic["update_mode"] == "REFRESHED" and triggering_events:
        latest_available = max(
            _moment(row["available_at"], "V32_CACHE_INVALIDATION_EVENT_TIME_INVALID")
            for row in triggering_events
        )
        if _moment(strategic["created_at"], "V32_CACHE_FRAME_TIME_INVALID") < latest_available:
            raise V32TimeframeCacheError("V32_CACHE_STRATEGIC_REFRESH_PRECEDES_INVALIDATION")

    document = {
        "schema_id": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "run_id": run,
        "cycle_index": cycle,
        "decision_time": decision_text,
        "state_mode": state_mode,
        "previous_state_digest": previous_digest,
        "frames": sorted(normalized_frames, key=lambda row: FRAME_ROLES.index(row["role"])),
        "observed_invalidation_events": sorted(
            normalized_events, key=lambda row: (row["available_at"], row["event_id"])
        ),
        "strategic_rebuild_required": rebuild_required,
        "analysis_clock_interval_seconds": interval,
        "target_delta_processing_seconds": processing,
        "point_in_time_policy": "FRAME_AS_OF_LE_AVAILABLE_LE_CREATED_LE_DECISION_LT_EXPIRES",
        "cache_policy": "FULL_GENESIS_FAST_FRAMES_REFRESH_EACH_DELTA_STRATEGIC_CARRY_UNTIL_TTL_OR_EVENT",
        "source_scope": "PUBLIC_NON_ACCOUNT_ONLY",
        "external_execution_authority": "NONE_LOCAL_SIMULATION",
        "executable": False,
    }
    return self_digest(document, DIGEST_FIELD)


def verify_v32_timeframe_context_state_v1(
    document: Mapping[str, Any], *, previous_state: Mapping[str, Any] | None = None
) -> str:
    supplied = _verify_state_shape_and_digest(document)
    cycle = document.get("cycle_index")
    if cycle == 1:
        if previous_state is not None:
            raise V32TimeframeCacheError("V32_CACHE_GENESIS_INVALID")
        rebuilt = build_v32_timeframe_context_state_v1(
            run_id=document["run_id"],
            cycle_index=cycle,
            decision_time=document["decision_time"],
            state_mode=document["state_mode"],
            previous_state=None,
            frames=document["frames"],
            observed_invalidation_events=document["observed_invalidation_events"],
            analysis_clock_interval_seconds=document["analysis_clock_interval_seconds"],
            target_delta_processing_seconds=document["target_delta_processing_seconds"],
        )
    else:
        if previous_state is None:
            raise V32TimeframeCacheError("V32_CACHE_DELTA_PREVIOUS_REQUIRED")
        rebuilt = build_v32_timeframe_context_state_v1(
            run_id=document["run_id"],
            cycle_index=cycle,
            decision_time=document["decision_time"],
            state_mode=document["state_mode"],
            previous_state=previous_state,
            frames=document["frames"],
            observed_invalidation_events=document["observed_invalidation_events"],
            analysis_clock_interval_seconds=document["analysis_clock_interval_seconds"],
            target_delta_processing_seconds=document["target_delta_processing_seconds"],
        )
    if dict(document) != rebuilt or supplied != rebuilt[DIGEST_FIELD]:
        raise V32TimeframeCacheError("V32_CACHE_RECONSTRUCTION_MISMATCH")
    return supplied


def verify_v32_timeframe_context_transition_v1(
    *, previous_state: Mapping[str, Any], current_state: Mapping[str, Any]
) -> str:
    """Replay and verify one exact predecessor-to-delta transition."""

    previous_digest = _verify_state_shape_and_digest(previous_state)
    if current_state.get("previous_state_digest") != previous_digest:
        raise V32TimeframeCacheError("V32_CACHE_PREVIOUS_BINDING_MISMATCH")
    return verify_v32_timeframe_context_state_v1(
        current_state, previous_state=previous_state
    )


__all__ = [
    "DIGEST_FIELD",
    "FRAME_ROLES",
    "FRAME_UPDATE_MODES",
    "INVALIDATION_EVENT_TYPES",
    "SCHEMA_ID",
    "SCHEMA_VERSION",
    "STATE_MODES",
    "V32TimeframeCacheError",
    "build_v32_context_frame_v1",
    "build_v32_timeframe_context_state_v1",
    "verify_v32_timeframe_context_state_v1",
    "verify_v32_timeframe_context_transition_v1",
]
