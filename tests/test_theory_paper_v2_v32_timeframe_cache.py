from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import re
import unittest

from trade_system.theory_paper_v2.domain.contracts.canonical import self_digest
from trade_system.theory_paper_v2.domain.v32_timeframe_cache import (
    DIGEST_FIELD,
    V32TimeframeCacheError,
    build_v32_context_frame_v1,
    build_v32_timeframe_context_state_v1,
    verify_v32_timeframe_context_state_v1,
    verify_v32_timeframe_context_transition_v1,
)


RUN_ID = "v32-timeframe-test"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64


@contextmanager
def _raises(error_type: type[Exception], pattern: str | None = None):
    try:
        yield
    except error_type as exc:
        if pattern is not None and re.search(pattern, str(exc)) is None:
            raise AssertionError(f"{exc!s} does not match {pattern!r}") from exc
    else:
        raise AssertionError(f"{error_type.__name__} was not raised")


def _frame(
    *,
    role: str,
    decision_time: str,
    previous: dict | None = None,
    update_mode: str = "REFRESHED",
    as_of: str,
    available_at: str,
    created_at: str,
    expires_at: str,
    payload_digest: str,
) -> dict:
    return build_v32_context_frame_v1(
        frame_id=f"frame-{role.lower()}",
        role=role,
        update_mode=update_mode,
        created_at=created_at,
        as_of=as_of,
        available_at=available_at,
        expires_at=expires_at,
        payload_digest=payload_digest,
        source_refs=[f"source:{role.lower()}"],
        dependency_groups=[f"dep:{role.lower()}"],
        invalidation_event_types=(
            [
                "MACRO_POLICY_RELEASE",
                "REGULATORY_CHANGE",
                "SOURCE_SCHEMA_DRIFT",
                "EXTREME_VOLATILITY",
            ]
            if role == "STRATEGIC_CONTEXT"
            else []
        ),
        previous_frame=previous,
        decision_time=decision_time,
    )


def _genesis() -> dict:
    decision = "2026-08-07T00:15:00Z"
    return build_v32_timeframe_context_state_v1(
        run_id=RUN_ID,
        cycle_index=1,
        decision_time=decision,
        state_mode="FULL_CONTEXT",
        previous_state=None,
        frames=[
            _frame(
                role="STRATEGIC_CONTEXT",
                decision_time=decision,
                as_of="2026-08-07T00:00:00Z",
                available_at="2026-08-07T00:02:00Z",
                created_at="2026-08-07T00:05:00Z",
                expires_at="2026-08-08T00:05:00Z",
                payload_digest=DIGEST_A,
            ),
            _frame(
                role="TACTICAL_DELTA",
                decision_time=decision,
                as_of="2026-08-07T00:00:00Z",
                available_at="2026-08-07T00:01:00Z",
                created_at="2026-08-07T00:04:00Z",
                expires_at="2026-08-07T01:04:00Z",
                payload_digest=DIGEST_B,
            ),
            _frame(
                role="TRIGGER",
                decision_time=decision,
                as_of="2026-08-07T00:00:00Z",
                available_at="2026-08-07T00:01:00Z",
                created_at="2026-08-07T00:04:00Z",
                expires_at="2026-08-07T00:34:00Z",
                payload_digest=DIGEST_C,
            ),
        ],
        observed_invalidation_events=[],
    )


def _delta(
    previous: dict, *, strategic_refresh: bool = False, events: list[dict] | None = None
) -> dict:
    decision = "2026-08-07T00:30:00Z"
    old = {row["role"]: row for row in previous["frames"]}
    if strategic_refresh:
        strategic = _frame(
            role="STRATEGIC_CONTEXT",
            decision_time=decision,
            previous=old["STRATEGIC_CONTEXT"],
            as_of="2026-08-07T00:20:00Z",
            available_at="2026-08-07T00:22:00Z",
            created_at="2026-08-07T00:24:00Z",
            expires_at="2026-08-08T00:24:00Z",
            payload_digest="d" * 64,
        )
    else:
        prior = old["STRATEGIC_CONTEXT"]
        strategic = build_v32_context_frame_v1(
            frame_id=prior["frame_id"],
            role=prior["role"],
            update_mode="CARRIED_FORWARD",
            created_at=prior["created_at"],
            as_of=prior["as_of"],
            available_at=prior["available_at"],
            expires_at=prior["expires_at"],
            payload_digest=prior["payload_digest"],
            source_refs=prior["source_refs"],
            dependency_groups=prior["dependency_groups"],
            invalidation_event_types=prior["invalidation_event_types"],
            previous_frame=prior,
            decision_time=decision,
        )
    return build_v32_timeframe_context_state_v1(
        run_id=RUN_ID,
        cycle_index=2,
        decision_time=decision,
        state_mode="DELTA_UPDATE",
        previous_state=previous,
        frames=[
            strategic,
            _frame(
                role="TACTICAL_DELTA",
                decision_time=decision,
                previous=old["TACTICAL_DELTA"],
                as_of="2026-08-07T00:15:00Z",
                available_at="2026-08-07T00:16:00Z",
                created_at="2026-08-07T00:20:00Z",
                expires_at="2026-08-07T01:20:00Z",
                payload_digest="e" * 64,
            ),
            _frame(
                role="TRIGGER",
                decision_time=decision,
                previous=old["TRIGGER"],
                as_of="2026-08-07T00:15:00Z",
                available_at="2026-08-07T00:16:00Z",
                created_at="2026-08-07T00:20:00Z",
                expires_at="2026-08-07T00:50:00Z",
                payload_digest="f" * 64,
            ),
        ],
        observed_invalidation_events=events or [],
    )


def _macro_event() -> dict:
    return {
        "event_id": "event-fed-release",
        "event_type": "MACRO_POLICY_RELEASE",
        "occurred_at": "2026-08-07T00:20:00Z",
        "available_at": "2026-08-07T00:22:00Z",
        "evidence_refs": ["public:official-release"],
    }


def _case_full_then_delta_carries_only_strategic_frame() -> None:
    genesis = _genesis()
    assert verify_v32_timeframe_context_state_v1(genesis) == genesis[DIGEST_FIELD]

    delta = _delta(genesis)
    assert (
        verify_v32_timeframe_context_transition_v1(
            previous_state=genesis, current_state=delta
        )
        == delta[DIGEST_FIELD]
    )
    modes = {row["role"]: row["update_mode"] for row in delta["frames"]}
    assert modes == {
        "STRATEGIC_CONTEXT": "CARRIED_FORWARD",
        "TACTICAL_DELTA": "REFRESHED",
        "TRIGGER": "REFRESHED",
    }
    assert delta["strategic_rebuild_required"] is False


def _case_delta_full_verification_requires_exact_predecessor() -> None:
    genesis = _genesis()
    delta = _delta(genesis)
    with _raises(V32TimeframeCacheError, "DELTA_PREVIOUS_REQUIRED"):
        verify_v32_timeframe_context_state_v1(delta)

    wrong = deepcopy(genesis)
    wrong["run_id"] = "other-run"
    wrong = self_digest(wrong, DIGEST_FIELD)
    with _raises(V32TimeframeCacheError):
        verify_v32_timeframe_context_state_v1(delta, previous_state=wrong)


def _case_new_invalidation_event_forces_strategic_refresh() -> None:
    genesis = _genesis()
    with _raises(V32TimeframeCacheError, "STALE_STRATEGIC_CARRY"):
        _delta(genesis, events=[_macro_event()])

    refreshed = _delta(genesis, strategic_refresh=True, events=[_macro_event()])
    assert refreshed["strategic_rebuild_required"] is True
    verify_v32_timeframe_context_transition_v1(
        previous_state=genesis, current_state=refreshed
    )


def _case_fast_frame_carry_forward_is_forbidden() -> None:
    genesis = _genesis()
    old = {row["role"]: row for row in genesis["frames"]}
    decision = "2026-08-07T00:30:00Z"
    prior = old["TRIGGER"]
    with _raises(V32TimeframeCacheError, "CARRY_FORWARD_INVALID"):
        build_v32_context_frame_v1(
            frame_id=prior["frame_id"],
            role="TRIGGER",
            update_mode="CARRIED_FORWARD",
            created_at=prior["created_at"],
            as_of=prior["as_of"],
            available_at=prior["available_at"],
            expires_at=prior["expires_at"],
            payload_digest=prior["payload_digest"],
            source_refs=prior["source_refs"],
            dependency_groups=prior["dependency_groups"],
            invalidation_event_types=[],
            previous_frame=prior,
            decision_time=decision,
        )


def _case_expired_strategic_frame_cannot_be_carried() -> None:
    genesis = _genesis()
    prior = next(
        row for row in genesis["frames"] if row["role"] == "STRATEGIC_CONTEXT"
    )
    with _raises(V32TimeframeCacheError, "FRAME_TIME_INVALID"):
        build_v32_context_frame_v1(
            frame_id=prior["frame_id"],
            role=prior["role"],
            update_mode="CARRIED_FORWARD",
            created_at=prior["created_at"],
            as_of=prior["as_of"],
            available_at=prior["available_at"],
            expires_at=prior["expires_at"],
            payload_digest=prior["payload_digest"],
            source_refs=prior["source_refs"],
            dependency_groups=prior["dependency_groups"],
            invalidation_event_types=prior["invalidation_event_types"],
            previous_frame=prior,
            decision_time="2026-08-08T00:05:00Z",
        )


def _case_point_in_time_and_frozen_speed_policy_fail_closed() -> None:
    with _raises(V32TimeframeCacheError, "FRAME_TIME_INVALID"):
        _frame(
            role="TRIGGER",
            decision_time="2026-08-07T00:15:00Z",
            as_of="2026-08-07T00:10:00Z",
            available_at="2026-08-07T00:16:00Z",
            created_at="2026-08-07T00:16:00Z",
            expires_at="2026-08-07T00:30:00Z",
            payload_digest=DIGEST_A,
        )
    with _raises(V32TimeframeCacheError, "FROZEN_SPEED_POLICY"):
        build_v32_timeframe_context_state_v1(
            run_id=RUN_ID,
            cycle_index=1,
            decision_time="2026-08-07T00:15:00Z",
            state_mode="FULL_CONTEXT",
            previous_state=None,
            frames=_genesis()["frames"],
            observed_invalidation_events=[],
            analysis_clock_interval_seconds=3600,
        )


def _case_frame_and_state_tampering_are_detected() -> None:
    genesis = _genesis()
    tampered = deepcopy(genesis)
    tampered["frames"][0]["payload_digest"] = "9" * 64
    tampered = self_digest(tampered, DIGEST_FIELD)
    with _raises(V32TimeframeCacheError, "FRAME_DIGEST_INVALID"):
        verify_v32_timeframe_context_state_v1(tampered)


class V32TimeframeCacheTests(unittest.TestCase):
    def test_full_then_delta_carries_only_strategic_frame(self) -> None:
        _case_full_then_delta_carries_only_strategic_frame()

    def test_delta_full_verification_requires_exact_predecessor(self) -> None:
        _case_delta_full_verification_requires_exact_predecessor()

    def test_new_invalidation_event_forces_strategic_refresh(self) -> None:
        _case_new_invalidation_event_forces_strategic_refresh()

    def test_fast_frame_carry_forward_is_forbidden(self) -> None:
        _case_fast_frame_carry_forward_is_forbidden()

    def test_expired_strategic_frame_cannot_be_carried(self) -> None:
        _case_expired_strategic_frame_cannot_be_carried()

    def test_point_in_time_and_frozen_speed_policy_fail_closed(self) -> None:
        _case_point_in_time_and_frozen_speed_policy_fail_closed()

    def test_frame_and_state_tampering_are_detected(self) -> None:
        _case_frame_and_state_tampering_are_detected()


if __name__ == "__main__":
    unittest.main()
