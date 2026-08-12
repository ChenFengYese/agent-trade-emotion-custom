"""Read-only paper authority bound to durable Agent and cycle facts.

This adapter does not authorize an action by interpreting Agent prose.  It
only proves that the supplied decision digest belongs to the exact decision
cycle named by the command and already sealed by the existing market-cycle
repository for the current logical-Agent generation.
"""

from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import Mapping, Sequence

from ...application.market_cycle.agent_session import AgentSessionService
from ...application.market_cycle.attention import (
    AttentionApplicationError,
    AttentionService,
)
from ...domain.market_cycle.paper import PaperCommandV1
from .repository import FileCycleRepository, MarketCycleRepositoryError


class PaperDecisionAuthorityConfigurationError(ValueError):
    """The adapter was not given a finite, explicit Agent-to-cycle scope."""


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _bindings(
    value: Mapping[str, Sequence[str]],
) -> Mapping[str, tuple[str, ...]]:
    if not isinstance(value, Mapping) or not value:
        raise PaperDecisionAuthorityConfigurationError(
            "PAPER_DECISION_AGENT_CYCLE_BINDINGS_REQUIRED"
        )
    result: dict[str, tuple[str, ...]] = {}
    for logical_agent_id, cycle_ids in value.items():
        cycles = tuple(cycle_ids)
        if (
            not isinstance(logical_agent_id, str)
            or not logical_agent_id
            or not cycles
            or len(cycles) != len(set(cycles))
            or any(not isinstance(item, str) or not item for item in cycles)
        ):
            raise PaperDecisionAuthorityConfigurationError(
                "PAPER_DECISION_AGENT_CYCLE_BINDING_INVALID"
            )
        result[logical_agent_id] = cycles
    return MappingProxyType(result)


class SealedCyclePaperDecisionAuthority:
    """Implement ``PaperDecisionAuthorityPort`` from existing durable facts.

    A command is accepted only when all three independent bindings agree:

    * ``AgentSessionService.current`` reports the command generation;
    * an immutable AttentionRequest from that generation references the
      command's exact, explicitly admitted cycle and symbol; and
    * the cycle repository exposes a sealed HypothesisRecord (and, when
      present, the derived BehaviorPlan) carrying the exact digest before the
      command submission time.

    The repository remains the sole owner of decision artifacts.  This class
    holds no index, cache, or second copy of them.
    """

    def __init__(
        self,
        *,
        sessions: AgentSessionService,
        attention: AttentionService,
        cycle_repository: FileCycleRepository,
        agent_cycle_bindings: Mapping[str, Sequence[str]],
    ) -> None:
        if not isinstance(sessions, AgentSessionService):
            raise PaperDecisionAuthorityConfigurationError(
                "PAPER_DECISION_AGENT_SESSION_SERVICE_INVALID"
            )
        if not isinstance(attention, AttentionService):
            raise PaperDecisionAuthorityConfigurationError(
                "PAPER_DECISION_ATTENTION_SERVICE_INVALID"
            )
        if not isinstance(cycle_repository, FileCycleRepository):
            raise PaperDecisionAuthorityConfigurationError(
                "PAPER_DECISION_CYCLE_REPOSITORY_INVALID"
            )
        self._sessions = sessions
        self._attention = attention
        self._cycles = cycle_repository
        self._bindings = _bindings(agent_cycle_bindings)

    def current_generation(self, logical_agent_id: str) -> int | None:
        try:
            return self._sessions.current(logical_agent_id).generation
        except AttentionApplicationError as exc:
            if str(exc) == "ATTENTION_AGENT_NOT_REGISTERED":
                return None
            raise

    def verifies_decision(self, command: PaperCommandV1) -> bool:
        if not isinstance(command, PaperCommandV1):
            return False
        admitted_cycles = self._bindings.get(command.logical_agent_id)
        if (
            admitted_cycles is None
            or command.decision_cycle_id not in admitted_cycles
        ):
            return False
        try:
            registry = self._sessions.current(command.logical_agent_id)
            state = self._attention.status(command.logical_agent_id)
        except AttentionApplicationError:
            return False
        if (
            registry.generation != command.agent_generation
            or registry.symbol != command.symbol
        ):
            return False

        # An explicit durable Agent-owned reference closes the otherwise
        # missing identity link between a generic market cycle and its logical
        # trading Agent.  Merely finding the same SHA somewhere is insufficient.
        exact_reference_exists = any(
            request.agent_generation == command.agent_generation
            and request.continuity_nonce == registry.continuity_nonce
            and request.symbol == command.symbol
            and request.hypothesis_or_episode_ref == command.decision_cycle_id
            and _moment(request.issued_at) <= _moment(command.submitted_at)
            for request in state.requests.values()
        )
        return bool(
            exact_reference_exists
            and self._cycle_verifies(
                command,
                cycle_id=command.decision_cycle_id,
            )
        )

    def _cycle_verifies(self, command: PaperCommandV1, *, cycle_id: str) -> bool:
        try:
            cycle_request = self._cycles.load_request(cycle_id)
            if cycle_request.instrument_id != command.symbol:
                return False
            record = self._cycles.load_artifact(cycle_id, "HypothesisRecord")
        except MarketCycleRepositoryError:
            return False
        if (
            record.get("cycle_id") != cycle_id
            or record.get("agent_decision_sha256") != command.decision_sha256
            or not isinstance(record.get("sealed_at"), str)
            or _moment(record["sealed_at"]) > _moment(command.submitted_at)
        ):
            return False

        # Once a BehaviorPlan exists, require it to preserve the exact sealed
        # decision binding as an additional repository-validated fact.  A cycle
        # still between ANALYZED and PLAN_SEALED remains valid because the
        # HypothesisRecord is itself the write-once decision artifact.
        try:
            plan = self._cycles.load_artifact(cycle_id, "BehaviorPlan")
        except MarketCycleRepositoryError as exc:
            if str(exc) == "MARKET_CYCLE_ARTIFACT_NOT_REFERENCED":
                return True
            return False
        return bool(
            plan.get("cycle_id") == cycle_id
            and plan.get("agent_decision_sha256") == command.decision_sha256
            and isinstance(plan.get("sealed_at"), str)
            and _moment(plan["sealed_at"]) <= _moment(command.submitted_at)
        )


__all__ = [
    "PaperDecisionAuthorityConfigurationError",
    "SealedCyclePaperDecisionAuthority",
]
