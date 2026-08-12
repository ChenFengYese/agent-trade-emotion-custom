"""Isolated position-calculation boundary, outside the decision hot path.

Agent-owned action and position text is copied into ``BehaviorPlan`` by the
Domain contract.  This module deliberately exposes no planner, action selector,
or business-artifact constructor.  Pure calculation helpers or isolated
benchmarks may be added here only when they have an explicit consumer.
"""

__all__: tuple[str, ...] = ()
