from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from trade_system.theory_paper_v2.application.v32_cycle_acceptance import (
    DIGEST_FIELD as ACCEPTANCE_DIGEST_FIELD,
    SCHEMA_ID as ACCEPTANCE_SCHEMA_ID,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    self_digest,
)
from trade_system.theory_paper_v2.domain.v32_cycle_audit_narrative import (
    build_v32_cycle_audit_policy_v1,
)
from trade_system.theory_paper_v2.infrastructure.v32_authorized_revision_store import (
    LocalV32AuthorizedRevisionStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_cycle_audit_completion_store import (
    LocalV32CycleAuditCompletionStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_local_audit_lane import (
    LocalV32BoundaryAuditLane,
    V32LocalAuditLaneError,
)


RUN_ID = "v32-local-audit-lane-test"


def _binding(relative_ref: str, document: dict, digest_field: str) -> dict:
    return {
        "relative_ref": relative_ref,
        "schema_id": document["schema_id"],
        "digest_field": digest_field,
        "semantic_digest": document[digest_field],
        "physical_sha256": hashlib.sha256(
            canonical_bytes(document) + b"\n"
        ).hexdigest(),
    }


def _acceptance_source() -> dict:
    acceptance = self_digest(
        {
            "schema_id": ACCEPTANCE_SCHEMA_ID,
            "schema_version": "1.0.0",
            "run_id": RUN_ID,
            "cycle_index": 1,
            "accepted_at": "2026-08-08T02:00:00Z",
            "acceptance_status": (
                "ACCEPTED_SINGLE_ANALYSIS_CYCLE_WRITE_ONCE_REQUIRED"
            ),
            "objective_unknown_count": 1,
            "selected_action": "WAIT",
            "runner_up_action": "OPEN_PROBE",
            "outcome_schedule_count": 3,
        },
        ACCEPTANCE_DIGEST_FIELD,
    )
    return {
        "role": "analysis_acceptance",
        "document": acceptance,
        "binding": _binding(
            "cycles/0001/acceptance.json",
            acceptance,
            ACCEPTANCE_DIGEST_FIELD,
        ),
    }


class _Clock:
    def __init__(self, values: list[str]) -> None:
        self.values = iter(values)

    def __call__(self) -> str:
        return next(self.values)


class V32LocalAuditLaneTests(unittest.TestCase):
    def test_acceptance_audit_and_completion_are_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = build_v32_cycle_audit_policy_v1(
                policy_id="audit-policy",
                run_scope_id=RUN_ID,
                frozen_at="2026-08-08T01:59:00Z",
            )
            lane = LocalV32BoundaryAuditLane(
                revision_store=LocalV32AuthorizedRevisionStore(root),
                acceptance_completion_store=LocalV32CycleAuditCompletionStore(root),
                clock=_Clock(
                    ["2026-08-08T02:00:01Z", "2026-08-08T02:00:02Z"]
                ),
            )
            arguments = dict(
                narrative_id="acceptance-audit-cycle-1",
                completion_id="acceptance-audit-completion-cycle-1",
                run_id=RUN_ID,
                cycle_index=1,
                boundary_type="ACCEPTANCE",
                boundary_sealed_at="2026-08-08T02:00:00Z",
                sealed_sources=[_acceptance_source()],
                cycle_audit_policy=policy,
            )
            first = lane.advance_once(**arguments)
            second = lane.advance_once(**arguments)
            self.assertEqual("CREATED", first["audit_status"])
            self.assertEqual("EXISTING_VERIFIED", second["audit_status"])
            self.assertEqual(first["directory"], second["directory"])
            self.assertEqual(
                first["acceptance_audit_completion"],
                second["acceptance_audit_completion"],
            )
            self.assertEqual(0, first["network_request_count"])
            self.assertEqual(0, first["agent_invocation_count"])
            self.assertFalse(first["executable"])

    def test_preboundary_clock_and_wrong_completion_mode_fail(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = build_v32_cycle_audit_policy_v1(
                policy_id="audit-policy",
                run_scope_id=RUN_ID,
                frozen_at="2026-08-08T01:59:00Z",
            )
            lane = LocalV32BoundaryAuditLane(
                revision_store=LocalV32AuthorizedRevisionStore(root),
                acceptance_completion_store=LocalV32CycleAuditCompletionStore(root),
                clock=_Clock(["2026-08-08T01:59:59Z"]),
            )
            with self.assertRaises(V32LocalAuditLaneError):
                lane.advance_once(
                    narrative_id="early",
                    completion_id="completion",
                    run_id=RUN_ID,
                    cycle_index=1,
                    boundary_type="ACCEPTANCE",
                    boundary_sealed_at="2026-08-08T02:00:00Z",
                    sealed_sources=[_acceptance_source()],
                    cycle_audit_policy=policy,
                )

            lane = LocalV32BoundaryAuditLane(
                revision_store=LocalV32AuthorizedRevisionStore(root),
                acceptance_completion_store=LocalV32CycleAuditCompletionStore(root),
                clock=_Clock(["2026-08-08T02:00:01Z"]),
            )
            with self.assertRaisesRegex(
                V32LocalAuditLaneError, "COMPLETION_ID_FORBIDDEN"
            ):
                lane.advance_once(
                    narrative_id="analysis-audit",
                    completion_id="not-allowed",
                    run_id=RUN_ID,
                    cycle_index=1,
                    boundary_type="ANALYSIS",
                    boundary_sealed_at="2026-08-08T02:00:00Z",
                    sealed_sources=[_acceptance_source()],
                    cycle_audit_policy=policy,
                )


if __name__ == "__main__":
    unittest.main()
