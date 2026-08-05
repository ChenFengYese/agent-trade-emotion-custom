"""Write-once process ledger for one continuous research cycle.

The ledger is deliberately local and specialized.  It is not a transport or a
generic event platform: it only proves the ordered steps and final artifact
bindings needed by the single-Strategy-Agent experiment.
"""

from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from ..domain.contracts.canonical import (
    canonical_bytes,
    load_json_strict,
    self_digest,
    verify_self_digest,
    write_once_json,
)


class ResearchCycleStoreError(ValueError):
    pass


ZERO_DIGEST = "0" * 64
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
PRE_COMPLETION_EVENT_TYPES = (
    "CYCLE_DUE",
    "COLLECTION_STARTED",
    "COLLECTION_ATTEMPTS_SEALED",
    "COLLECTION_SEALED",
    "PIT_ADMITTED",
    "REPLAY_SEALED",
    "AGENT_CONTEXT_SEALED",
    "AGENT_PROPOSAL_ATTEMPT_SEALED",
    "AGENT_PROPOSAL_SEALED",
    "BELIEF_UPDATE_SEALED",
    "ACTION_EVALUATION_SEALED",
    "DELIBERATION_SEALED",
    "ACTION_SELECTION_SEALED",
    "RISK_DECISION_SEALED",
    "STATE_ACCEPTED",
    "COMPARATOR_SEALED",
    "REPORT_SEALED",
)
REQUIRED_ARTIFACT_BINDINGS = frozenset(
    {
        "market_context_digest",
        "pre_decision_state_digest",
        "agent_context_digest",
        "agent_invocation_receipt_digest",
        "agent_proposal_digest",
        "belief_state_digest",
        "action_evaluation_digest",
        "deliberation_digest",
        "action_selection_digest",
        "risk_decision_digest",
        "decision_digest",
        "accepted_state_digest",
        "action_receipt_digest",
        "comparator_digest",
        "report_sha256",
    }
)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    payload = canonical_bytes(dict(value)) + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class ResearchCycleStore:
    """Append and verify one fixed research-process chronology."""

    def __init__(self, run_root: Path, *, run_id: str, cycle_index: int) -> None:
        if not run_id or cycle_index < 1:
            raise ResearchCycleStoreError("CYCLE_EVENT_IDENTITY_INVALID")
        self.run_root = Path(run_root).resolve()
        self.run_id = run_id
        self.cycle_index = cycle_index
        self.events_root = (
            self.run_root / "process-events" / f"cycle-{cycle_index:04d}"
        )

    @property
    def required_pre_completion_types(self) -> tuple[str, ...]:
        if self.cycle_index % 4 == 0:
            return PRE_COMPLETION_EVENT_TYPES + ("REVIEW_SEALED",)
        return PRE_COMPLETION_EVENT_TYPES

    def read_events(self) -> tuple[dict[str, Any], ...]:
        if not self.events_root.exists():
            return ()
        events: list[dict[str, Any]] = []
        prior = ZERO_DIGEST
        for sequence, path in enumerate(sorted(self.events_root.glob("*.json"))):
            event = load_json_strict(path)
            try:
                verify_self_digest(event, "event_digest")
            except ValueError as exc:
                raise ResearchCycleStoreError("CYCLE_EVENT_DIGEST_INVALID") from exc
            if (
                event.get("run_id") != self.run_id
                or event.get("cycle_index") != self.cycle_index
                or event.get("sequence") != sequence
                or event.get("previous_event_digest") != prior
                or path.name != f"{sequence:04d}-{event.get('event_type')}.json"
            ):
                raise ResearchCycleStoreError("CYCLE_EVENT_CHAIN_BROKEN")
            prior = event["event_digest"]
            events.append(event)
        return tuple(events)

    def next_required_event_type(self) -> str | None:
        events = self.read_events()
        expected = self.required_pre_completion_types + ("CYCLE_COMPLETED",)
        if len(events) >= len(expected):
            return None
        return expected[len(events)]

    def append_event(
        self,
        *,
        event_type: str,
        payload_ref: str,
        payload_digest: str,
        actor: str,
        recorded_at: str,
        evidence_boundary: str,
    ) -> dict[str, Any]:
        if event_type != self.next_required_event_type():
            raise ResearchCycleStoreError("CYCLE_EVENT_ORDER_INVALID")
        if (
            not payload_ref
            or _HEX_64.fullmatch(str(payload_digest or "")) is None
            or not actor
            or not recorded_at
            or not evidence_boundary
        ):
            raise ResearchCycleStoreError("CYCLE_EVENT_FIELDS_INVALID")
        events = self.read_events()
        try:
            event_time = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
            prior_time = (
                None
                if not events
                else datetime.fromisoformat(
                    str(events[-1]["recorded_at"]).replace("Z", "+00:00")
                )
            )
        except ValueError as exc:
            raise ResearchCycleStoreError("CYCLE_EVENT_TIME_INVALID") from exc
        if event_time.tzinfo is None or (
            prior_time is not None and event_time < prior_time
        ):
            raise ResearchCycleStoreError("CYCLE_EVENT_TIME_INVALID")
        sequence = len(events)
        event = self_digest(
            {
                "schema_id": "continuous_research_process_event",
                "schema_version": "1.0.0",
                "run_id": self.run_id,
                "cycle_index": self.cycle_index,
                "sequence": sequence,
                "event_type": event_type,
                "payload_ref": payload_ref,
                "payload_digest": payload_digest,
                "actor": actor,
                "recorded_at": recorded_at,
                "evidence_boundary": evidence_boundary,
                "previous_event_digest": (
                    ZERO_DIGEST if not events else events[-1]["event_digest"]
                ),
                "external_execution_authority": "NONE_LOCAL_SIMULATION",
                "executable": False,
            },
            "event_digest",
        )
        write_once_json(
            self.events_root / f"{sequence:04d}-{event_type}.json", event
        )
        return event

    def seal_completion(
        self,
        *,
        artifact_bindings: Mapping[str, str],
        accepted_state_path: str,
        recorded_at: str,
        review_digest: str | None,
    ) -> dict[str, Any]:
        receipt_path = (
            self.run_root
            / "completion-receipts"
            / f"cycle-{self.cycle_index:04d}.json"
        )
        events = self.read_events()
        if receipt_path.exists():
            existing = load_json_strict(receipt_path)
            try:
                existing_digest = verify_self_digest(
                    existing, "completion_receipt_digest"
                )
            except ValueError as exc:
                raise ResearchCycleStoreError(
                    "CYCLE_COMPLETION_DIGEST_INVALID"
                ) from exc
            if (
                existing.get("artifact_bindings")
                != dict(sorted(artifact_bindings.items()))
                or existing.get("accepted_state_path") != accepted_state_path
                or existing.get("review_digest") != review_digest
            ):
                raise ResearchCycleStoreError("CYCLE_COMPLETION_WRITE_ONCE_CONFLICT")
            if events and events[-1]["event_type"] == "CYCLE_COMPLETED":
                if events[-1]["payload_digest"] != existing_digest:
                    raise ResearchCycleStoreError(
                        "CYCLE_COMPLETION_EVENT_BINDING_INVALID"
                    )
                return {
                    **existing,
                    "completion_event_digest": events[-1]["event_digest"],
                }
            if tuple(event["event_type"] for event in events) != self.required_pre_completion_types:
                raise ResearchCycleStoreError("CYCLE_PRE_COMPLETION_CHAIN_INCOMPLETE")
            completed_event = self.append_event(
                event_type="CYCLE_COMPLETED",
                payload_ref=receipt_path.relative_to(self.run_root).as_posix(),
                payload_digest=existing_digest,
                actor="DETERMINISTIC_CYCLE_COORDINATOR",
                recorded_at=recorded_at,
                evidence_boundary="BINDS_ACCEPTED_STATE_COMPARATOR_REPORT_AND_DUE_REVIEW",
            )
            return {
                **existing,
                "completion_event_digest": completed_event["event_digest"],
            }
        expected = self.required_pre_completion_types
        if tuple(event["event_type"] for event in events) != expected:
            raise ResearchCycleStoreError("CYCLE_PRE_COMPLETION_CHAIN_INCOMPLETE")
        if set(artifact_bindings) != REQUIRED_ARTIFACT_BINDINGS or any(
            _HEX_64.fullmatch(str(value or "")) is None
            for value in artifact_bindings.values()
        ):
            raise ResearchCycleStoreError("CYCLE_COMPLETION_BINDINGS_INCOMPLETE")
        if self.cycle_index % 4 == 0:
            if _HEX_64.fullmatch(str(review_digest or "")) is None:
                raise ResearchCycleStoreError("CYCLE_REVIEW_BINDING_MISSING")
            if events[-1]["payload_digest"] != review_digest:
                raise ResearchCycleStoreError("CYCLE_REVIEW_BINDING_MISMATCH")
        elif review_digest is not None:
            raise ResearchCycleStoreError("CYCLE_REVIEW_UNSCHEDULED")
        by_type = {event["event_type"]: event for event in events}
        event_binding = {
            "COLLECTION_SEALED": "market_context_digest",
            "AGENT_CONTEXT_SEALED": "agent_context_digest",
            "AGENT_PROPOSAL_ATTEMPT_SEALED": "agent_invocation_receipt_digest",
            "AGENT_PROPOSAL_SEALED": "agent_proposal_digest",
            "BELIEF_UPDATE_SEALED": "belief_state_digest",
            "ACTION_EVALUATION_SEALED": "action_evaluation_digest",
            "DELIBERATION_SEALED": "deliberation_digest",
            "ACTION_SELECTION_SEALED": "action_selection_digest",
            "RISK_DECISION_SEALED": "risk_decision_digest",
            "STATE_ACCEPTED": "accepted_state_digest",
            "COMPARATOR_SEALED": "comparator_digest",
            "REPORT_SEALED": "report_sha256",
        }
        for event_type, artifact_name in event_binding.items():
            if by_type[event_type]["payload_digest"] != artifact_bindings[artifact_name]:
                raise ResearchCycleStoreError(
                    f"CYCLE_EVENT_ARTIFACT_BINDING_MISMATCH:{artifact_name}"
                )
        receipt = self_digest(
            {
                "schema_id": "continuous_research_cycle_completion_receipt",
                "schema_version": "1.0.0",
                "run_id": self.run_id,
                "cycle_index": self.cycle_index,
                "recorded_at": recorded_at,
                "pre_completion_event_count": len(events),
                "pre_completion_chain_head_digest": events[-1]["event_digest"],
                "artifact_bindings": dict(sorted(artifact_bindings.items())),
                "accepted_state_path": accepted_state_path,
                "review_digest": review_digest,
                "checkpoint_advance_authorized": True,
                "agent_reinvocation_required_for_recovery": False,
                "external_execution_authority": "NONE_LOCAL_SIMULATION",
                "executable": False,
            },
            "completion_receipt_digest",
        )
        write_once_json(receipt_path, receipt)
        completed_event = self.append_event(
            event_type="CYCLE_COMPLETED",
            payload_ref=receipt_path.relative_to(self.run_root).as_posix(),
            payload_digest=receipt["completion_receipt_digest"],
            actor="DETERMINISTIC_CYCLE_COORDINATOR",
            recorded_at=recorded_at,
            evidence_boundary="BINDS_ACCEPTED_STATE_COMPARATOR_REPORT_AND_DUE_REVIEW",
        )
        return {
            **receipt,
            "completion_event_digest": completed_event["event_digest"],
        }

    def advance_checkpoint(
        self, *, checkpoint_path: Path, completion_receipt: Mapping[str, Any]
    ) -> dict[str, Any]:
        checkpoint = load_json_strict(checkpoint_path)
        events = self.read_events()
        if (
            checkpoint.get("run_id") != self.run_id
            or checkpoint.get("status") != "POST_ACCEPT_FINALIZATION"
            or checkpoint.get("next_cycle_index") != self.cycle_index
            or not events
            or events[-1]["event_type"] != "CYCLE_COMPLETED"
        ):
            raise ResearchCycleStoreError("CHECKPOINT_ADVANCE_PRECONDITION_FAILED")
        receipt_document = dict(completion_receipt)
        completion_event_digest = receipt_document.pop(
            "completion_event_digest", None
        )
        try:
            completion_digest = verify_self_digest(
                receipt_document, "completion_receipt_digest"
            )
        except ValueError as exc:
            raise ResearchCycleStoreError("CYCLE_COMPLETION_DIGEST_INVALID") from exc
        if (
            completion_receipt.get("run_id") != self.run_id
            or completion_receipt.get("cycle_index") != self.cycle_index
            or completion_receipt.get("checkpoint_advance_authorized") is not True
            or events[-1]["payload_digest"] != completion_digest
            or events[-1]["event_digest"] != completion_event_digest
        ):
            raise ResearchCycleStoreError("CHECKPOINT_COMPLETION_BINDING_INVALID")
        accepted_digest = completion_receipt["artifact_bindings"][
            "accepted_state_digest"
        ]
        if checkpoint.get("pending_accepted_state_digest") != accepted_digest:
            raise ResearchCycleStoreError("CHECKPOINT_ACCEPTED_STATE_MISMATCH")
        if (
            checkpoint.get("pending_accepted_state_path")
            != completion_receipt["accepted_state_path"]
        ):
            raise ResearchCycleStoreError("CHECKPOINT_ACCEPTED_STATE_MISMATCH")
        updated = dict(checkpoint)
        updated.update(
            {
                "status": "RUNNING_OUTCOMES_SEALED",
                "completed_cycles": self.cycle_index,
                "next_cycle_index": self.cycle_index + 1,
                "accepted_state_path": completion_receipt["accepted_state_path"],
                "accepted_state_digest": accepted_digest,
                "last_completion_receipt_digest": completion_digest,
                "last_process_chain_head_digest": events[-1]["event_digest"],
                "pending_accepted_state_path": None,
                "pending_accepted_state_digest": None,
                "pending_finalization_cycle": None,
            }
        )
        _atomic_json(Path(checkpoint_path), updated)
        return updated

    def enter_post_accept_checkpoint(
        self,
        *,
        checkpoint_path: Path,
        accepted_state_path: str,
        accepted_state_digest: str,
    ) -> dict[str, Any]:
        checkpoint = load_json_strict(checkpoint_path)
        events = self.read_events()
        if (
            checkpoint.get("run_id") != self.run_id
            or checkpoint.get("next_cycle_index") != self.cycle_index
            or checkpoint.get("status")
            not in {
                "AWAITING_SINGLE_AGENT_DECISION_OUTCOMES_SEALED",
                "POST_ACCEPT_FINALIZATION",
            }
            or not events
            or events[-1]["event_type"] != "STATE_ACCEPTED"
            or events[-1]["payload_digest"] != accepted_state_digest
        ):
            raise ResearchCycleStoreError("POST_ACCEPT_CHECKPOINT_PRECONDITION_FAILED")
        updated = dict(checkpoint)
        updated.update(
            {
                "status": "POST_ACCEPT_FINALIZATION",
                "pending_finalization_cycle": self.cycle_index,
                "pending_accepted_state_path": accepted_state_path,
                "pending_accepted_state_digest": accepted_state_digest,
            }
        )
        _atomic_json(Path(checkpoint_path), updated)
        return updated

    def post_accept_recovery_status(self) -> dict[str, Any]:
        next_event = self.next_required_event_type()
        deterministic_tail = {
            "COMPARATOR_SEALED",
            "REPORT_SEALED",
            "REVIEW_SEALED",
            "CYCLE_COMPLETED",
            None,
        }
        return {
            "run_id": self.run_id,
            "cycle_index": self.cycle_index,
            "next_required_event_type": next_event,
            "agent_reinvocation_forbidden": next_event in deterministic_tail,
            "recovery_mode": (
                "DETERMINISTIC_POST_ACCEPT_FINALIZATION"
                if next_event in deterministic_tail
                else "PRE_ACCEPT_CONTINUE_WITH_EXISTING_SEALED_INPUTS"
            ),
        }
