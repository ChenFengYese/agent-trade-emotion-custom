"""Create one terminal outcome from the preregistered public mark-price window."""

from __future__ import annotations

from ...domain.market_cycle.contracts import ArtifactRef, BehaviorPlan, Outcome
from .ports import ClockPort, OutcomeObservation, OutcomePort, OutcomeRequest


class MarketCycleOutcomeError(ValueError):
    """An outcome adapter returned a structurally unsafe observation."""


def _terminal_outcome(
    plan: BehaviorPlan,
    plan_ref: ArtifactRef,
    observation: OutcomeObservation,
    *,
    clock: ClockPort,
    sealed_at: str | None = None,
) -> Outcome:
    status = observation.terminal_status
    if status not in {"OBSERVED", "MISSING"}:
        raise MarketCycleOutcomeError(f"unsupported terminal outcome status: {status}")
    raw_refs = (
        ()
        if observation.raw_ref is None
        else (ArtifactRef.from_dict(observation.raw_ref),)
    )
    if status == "OBSERVED":
        if (
            observation.value is None
            or observation.unit is None
            or observation.effective_at is None
            or observation.available_at is None
            or not raw_refs
        ):
            raise MarketCycleOutcomeError(
                "observed outcome lacks value, timing, unit or raw ref"
            )
        endpoint = {
            "value": observation.value,
            "unit": observation.unit,
            "price_field": "MARK_PRICE",
            "effective_at": observation.effective_at,
            "available_at": observation.available_at,
            "raw_sha256": raw_refs[0].sha256,
        }
        terminal_status = "OBSERVED"
        typed_missing = None
    else:
        endpoint = None
        terminal_status = "TYPED_MISSING"
        typed_missing = observation.missing_reason or "UNKNOWN_COVERAGE_LOSS"
    return Outcome(
        outcome_id=f"{plan.cycle_id}.outcome",
        cycle_id=plan.cycle_id,
        behavior_plan_ref=plan_ref,
        due_at=plan.outcome_due_at,
        tolerance_seconds=plan.outcome_tolerance_seconds,
        observed_at=observation.observed_at,
        sealed_at=sealed_at or clock(),
        terminal_status=terminal_status,
        endpoint_observation=endpoint,
        typed_missing=typed_missing,
        path_observations={"source_health": list(observation.source_health)},
        raw_refs=raw_refs,
        theory_identity=plan.theory_identity,
    )


def capture_outcome(
    plan: BehaviorPlan,
    plan_ref: ArtifactRef,
    *,
    venue_id: str,
    instrument_id: str,
    outcome_port: OutcomePort,
    clock: ClockPort,
) -> Outcome | None:
    """Return ``None`` while not due, otherwise seal observed or typed missing."""

    observation = outcome_port.observe(
        OutcomeRequest(
            cycle_id=plan.cycle_id,
            venue_id=venue_id,
            instrument_id=instrument_id,
            price_field="MARK_PRICE",
            due_at=plan.outcome_due_at,
            tolerance_seconds=plan.outcome_tolerance_seconds,
        )
    )
    if observation.terminal_status == "PENDING":
        return None
    return _terminal_outcome(plan, plan_ref, observation, clock=clock)


__all__ = [
    "MarketCycleOutcomeError",
    "capture_outcome",
]
