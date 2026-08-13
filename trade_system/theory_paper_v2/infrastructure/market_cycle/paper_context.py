"""Read-only, point-in-time paper context for one Agent decision.

The paper ledger and admitted market-data slice remain the fact owners.  This
adapter freezes an exact ledger prefix into the Agent packet and can later
rebuild that prefix even after newer paper events have been appended.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence

from ...application.market_cycle.data_profiles import (
    AssetDataProfileService,
)
from ...application.market_cycle.paper import replay_paper_account
from ...application.market_cycle.paper_valuation import project_paper_valuation
from ...application.market_cycle.read_models import (
    project_orders_and_fills,
    project_paper_cost_effect,
)
from ...domain.contracts.canonical import (
    canonical_bytes,
    canonical_digest,
    loads_json_strict,
    self_digest,
)
from ...domain.market_cycle.contracts import (
    ArtifactRef,
    BehaviorPlan,
    HypothesisRecord,
    InputSnapshot,
)
from ...domain.market_cycle.paper import PaperLedgerRecordV1, PaperMarketSliceV1
from ...domain.market_cycle.paper import PaperExecutionIntentV1
from ..market_data.paper_evidence import (
    AdmittedAssetSlicePaperMarketEvidence,
    PaperAssetEvidenceBinding,
)
from .paper_ledger import FilePaperLedger
from .paper_intent_mailbox import paper_action_space_contract
from .repository import FileCycleRepository, MarketCycleRepositoryError


PAPER_DECISION_CONTEXT_SCHEMA_ID = (
    "agent-trade-emotion.v332-paper-decision-context"
)
PAPER_DECISION_CONTEXT_SCHEMA_VERSION = "1.2.0"


class PaperDecisionContextError(ValueError):
    """The requested decision-time paper view is not reproducible."""


def _moment(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise PaperDecisionContextError("PAPER_CONTEXT_TIME_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperDecisionContextError("PAPER_CONTEXT_TIME_INVALID")
    return parsed


def _plain(value: Mapping[str, Any]) -> dict[str, Any]:
    return loads_json_strict(canonical_bytes(value))


class PaperDecisionContextProvider:
    """Project and verify one immutable paper-ledger prefix for an Agent."""

    def __init__(
        self,
        *,
        ledger: FilePaperLedger,
        profiles: AssetDataProfileService,
        profile_id: str,
        account_id: str,
        paper_account_policy: Mapping[str, Any],
        experiment_policy_sha256: str,
        cycle_repository: FileCycleRepository | None = None,
    ) -> None:
        if not isinstance(ledger, FilePaperLedger):
            raise PaperDecisionContextError("PAPER_CONTEXT_LEDGER_INVALID")
        if not isinstance(profiles, AssetDataProfileService):
            raise PaperDecisionContextError("PAPER_CONTEXT_PROFILES_INVALID")
        profile = profiles.require_profile(profile_id)
        policy = _plain(paper_account_policy)
        if (
            not isinstance(account_id, str)
            or not account_id
            or policy.get("account_id") != account_id
            or not isinstance(experiment_policy_sha256, str)
            or len(experiment_policy_sha256) != 64
            or any(character not in "0123456789abcdef" for character in experiment_policy_sha256)
        ):
            raise PaperDecisionContextError("PAPER_CONTEXT_POLICY_INVALID")
        self._ledger = ledger
        self._profiles = profiles
        self._profile_id = profile.profile_id
        self._instrument_id = profile.instrument_id
        self._account_id = account_id
        self._paper_account_policy = policy
        self._experiment_policy_sha256 = experiment_policy_sha256
        if cycle_repository is not None and not isinstance(
            cycle_repository, FileCycleRepository
        ):
            raise PaperDecisionContextError("PAPER_CONTEXT_CYCLE_REPOSITORY_INVALID")
        self._cycle_repository = cycle_repository

    @staticmethod
    def _artifact_ref(state: Any, artifact_type: str) -> ArtifactRef:
        matches = tuple(
            item
            for item in getattr(state, "artifact_refs", ())
            if isinstance(item, ArtifactRef) and item.artifact_type == artifact_type
        )
        if len(matches) != 1:
            raise PaperDecisionContextError(
                "PAPER_CONTEXT_PRIOR_COMPLETE_ARTIFACT_REF_INVALID"
            )
        return matches[0]

    def _latest_prior_decision(
        self, intents: Sequence[Mapping[str, Any]]
    ) -> tuple[str, Mapping[str, Any] | None]:
        if not intents:
            return "NO_PRIOR_INTENT", None
        if self._cycle_repository is None:
            return "UNAVAILABLE_CYCLE_REPOSITORY", None
        latest = PaperExecutionIntentV1.from_dict(intents[-1])
        try:
            state = self._cycle_repository.load_state(latest.decision_cycle_id)
            hypothesis = HypothesisRecord.from_dict(
                self._cycle_repository.load_artifact(
                    latest.decision_cycle_id, "HypothesisRecord"
                )
            )
            plan = BehaviorPlan.from_dict(
                self._cycle_repository.load_artifact(
                    latest.decision_cycle_id, "BehaviorPlan"
                )
            )
        except (MarketCycleRepositoryError, TypeError, ValueError):
            return "UNAVAILABLE_PRIOR_DECISION_ARTIFACT", None
        if (
            hypothesis.cycle_id != latest.decision_cycle_id
            or plan.cycle_id != latest.decision_cycle_id
            or hypothesis.agent_decision_sha256 != latest.decision_sha256
            or plan.agent_decision_sha256 != latest.decision_sha256
        ):
            raise PaperDecisionContextError(
                "PAPER_CONTEXT_PRIOR_DECISION_BINDING_MISMATCH"
            )
        if state.stage != "COMPLETE":
            return "PRIOR_OUTCOME_REVIEW_PENDING", None
        try:
            outcome_document = self._cycle_repository.load_artifact(
                latest.decision_cycle_id, "Outcome"
            )
            review_document = self._cycle_repository.load_artifact(
                latest.decision_cycle_id, "Review"
            )
            refs = {
                artifact_type: self._artifact_ref(state, artifact_type).to_dict()
                for artifact_type in (
                    "HypothesisRecord",
                    "BehaviorPlan",
                    "Outcome",
                    "Review",
                )
            }
        except (MarketCycleRepositoryError, TypeError, ValueError):
            raise PaperDecisionContextError(
                "PAPER_CONTEXT_PRIOR_COMPLETE_ARTIFACT_MISSING"
            )
        if (
            outcome_document.get("cycle_id") != latest.decision_cycle_id
            or review_document.get("cycle_id") != latest.decision_cycle_id
            or review_document.get("agent_decision_sha256")
            != latest.decision_sha256
            or canonical_digest(hypothesis.to_dict())
            != refs["HypothesisRecord"]["sha256"]
            or canonical_digest(plan.to_dict()) != refs["BehaviorPlan"]["sha256"]
            or canonical_digest(outcome_document) != refs["Outcome"]["sha256"]
            or canonical_digest(review_document) != refs["Review"]["sha256"]
        ):
            raise PaperDecisionContextError(
                "PAPER_CONTEXT_PRIOR_COMPLETE_ARTIFACT_BINDING_MISMATCH"
            )
        return (
            "PRIOR_COMPLETE_OBSERVED",
            {
                "decision_cycle_id": latest.decision_cycle_id,
                "decision_sha256": latest.decision_sha256,
                "execution_intent_sha256": latest.intent_sha256,
                "cycle_stage": state.stage,
                "artifact_refs": refs,
            },
        )

    @staticmethod
    def _episode_exposure_projection(
        *,
        account: Any,
        ledger_head: Mapping[str, Any],
        intents: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any]:
        if not intents:
            return {
                "status": "NO_PRIOR_INTENT",
                "derivation": "READ_ONLY_FACT_PROJECTION_NOT_AGENT_DECISION",
                "source_refs": {},
                "episode_id": None,
                "latest_transition_id": None,
                "role": None,
                "intended_target_signed_quantity": None,
                "account_signed_quantity": None,
                "open_order_count": None,
                "target_reconciliation": "UNKNOWN",
                "ambiguity_reason": "NO_PRIOR_INTENT",
            }
        latest = PaperExecutionIntentV1.from_dict(intents[-1])
        positions = tuple(
            item for item in account.positions if item.symbol == latest.symbol
        )
        if len(positions) > 1:
            return {
                "status": "AMBIGUOUS",
                "derivation": "READ_ONLY_FACT_PROJECTION_NOT_AGENT_DECISION",
                "source_refs": {
                    "execution_intent_sha256": latest.intent_sha256,
                    "ledger_head_record_sha256": ledger_head["record_sha256"],
                },
                "episode_id": latest.episode_id,
                "latest_transition_id": latest.transition_id,
                "role": latest.role,
                "intended_target_signed_quantity": latest.target_state[
                    "signed_quantity"
                ],
                "account_signed_quantity": None,
                "open_order_count": None,
                "target_reconciliation": "UNKNOWN",
                "ambiguity_reason": "MULTIPLE_POSITIONS_FOR_SYMBOL",
            }
        actual = "0" if not positions else positions[0].quantity
        target = str(latest.target_state["signed_quantity"])
        return {
            "status": "DERIVED_UNAMBIGUOUS",
            "derivation": "READ_ONLY_FACT_PROJECTION_NOT_AGENT_DECISION",
            "source_refs": {
                "execution_intent_sha256": latest.intent_sha256,
                "ledger_head_record_sha256": ledger_head["record_sha256"],
            },
            "episode_id": latest.episode_id,
            "latest_transition_id": latest.transition_id,
            "role": latest.role,
            "intended_target_signed_quantity": target,
            "account_signed_quantity": actual,
            "open_order_count": len(account.orders),
            "target_reconciliation": (
                "MATCHES_INTENT_TARGET" if actual == target else "EXECUTION_DIFFERS"
            ),
            "ambiguity_reason": None,
        }

    def _data_slice(self, snapshot: InputSnapshot):
        if snapshot.instrument_id != self._instrument_id:
            raise PaperDecisionContextError("PAPER_CONTEXT_INSTRUMENT_MISMATCH")
        replay = self._profiles.replay(
            self._profile_id,
            cycle_id=snapshot.cycle_id,
            cutoff_at=snapshot.source_cutoff_at,
        )
        data_slice = replay.data_slice
        if replay.status != "ADMITTED" or data_slice is None:
            raise PaperDecisionContextError("PAPER_CONTEXT_DATA_NOT_ADMITTED")
        document = data_slice.to_dict()
        expected_unknowns = tuple(
            f"{item['component_id']}:{item['missing_reason']}"
            for item in document["typed_unknowns"]
        )
        if (
            data_slice.instrument_identity.venue_symbol != snapshot.instrument_id
            or data_slice.cutoff_at != snapshot.source_cutoff_at
            or data_slice.sealed_at != snapshot.decision_at
            or _moment(data_slice.sealed_at) > _moment(snapshot.sealed_at)
            or canonical_bytes(document["core_observations"])
            != canonical_bytes(snapshot.core_observations)
            or canonical_bytes(document["optional_observations"])
            != canonical_bytes(snapshot.optional_observations)
            or tuple(data_slice.raw_refs) != tuple(snapshot.raw_refs)
            or canonical_bytes(document["source_health"])
            != canonical_bytes(snapshot.source_health)
            or expected_unknowns != tuple(snapshot.unknowns)
        ):
            raise PaperDecisionContextError("PAPER_CONTEXT_SNAPSHOT_MISMATCH")
        return data_slice

    @staticmethod
    def _prefix_available_at(
        records: Sequence[PaperLedgerRecordV1], cutoff_at: str
    ) -> tuple[PaperLedgerRecordV1, ...]:
        cutoff = _moment(cutoff_at)
        prefix: list[PaperLedgerRecordV1] = []
        stopped = False
        for record in records:
            if _moment(record.occurred_at) <= cutoff:
                if stopped:
                    raise PaperDecisionContextError(
                        "PAPER_CONTEXT_LEDGER_TIME_NOT_MONOTONIC"
                    )
                prefix.append(record)
            else:
                stopped = True
        return tuple(prefix)

    @staticmethod
    def _recorded_market_slices(
        records: Sequence[PaperLedgerRecordV1],
    ) -> tuple[PaperMarketSliceV1, ...]:
        slices: list[PaperMarketSliceV1] = []
        for record in records:
            if record.event_type != "MARKET_OBSERVED":
                continue
            payload = record.payload.get("market")
            if not isinstance(payload, Mapping):
                raise PaperDecisionContextError(
                    "PAPER_CONTEXT_MARKET_FACT_INCOMPLETE"
                )
            slices.append(PaperMarketSliceV1(**dict(payload)))
        return tuple(slices)

    def _build(
        self,
        snapshot: InputSnapshot,
        snapshot_ref: ArtifactRef,
        records: Sequence[PaperLedgerRecordV1],
    ) -> dict[str, Any]:
        if (
            not isinstance(snapshot, InputSnapshot)
            or not isinstance(snapshot_ref, ArtifactRef)
            or snapshot_ref.artifact_type != "InputSnapshot"
            or snapshot_ref.artifact_id != snapshot.snapshot_id
        ):
            raise PaperDecisionContextError("PAPER_CONTEXT_SNAPSHOT_REF_INVALID")
        data_slice = self._data_slice(snapshot)
        prefix = tuple(records)
        if prefix and (
            prefix[0].revision != 1
            or prefix[-1].revision != len(prefix)
            or _moment(prefix[-1].occurred_at) > _moment(snapshot.sealed_at)
        ):
            raise PaperDecisionContextError("PAPER_CONTEXT_LEDGER_PREFIX_INVALID")
        head = {
            "revision": len(prefix),
            "record_sha256": None if not prefix else prefix[-1].record_sha256,
        }
        base: dict[str, Any] = {
            "schema_id": PAPER_DECISION_CONTEXT_SCHEMA_ID,
            "schema_version": PAPER_DECISION_CONTEXT_SCHEMA_VERSION,
            "status": "ACCOUNT_NOT_OPENED" if not prefix else "OBSERVED",
            "cycle_id": snapshot.cycle_id,
            "snapshot_ref": snapshot_ref.to_dict(),
            "snapshot_sealed_at": snapshot.sealed_at,
            "experiment_policy_sha256": self._experiment_policy_sha256,
            "paper_account_policy": self._paper_account_policy,
            "ledger_head": head,
            "data_evidence": {
                "profile_id": self._profile_id,
                "slice_sha256": canonical_digest(data_slice.to_dict()),
                "slice_sealed_at": data_slice.sealed_at,
                "raw_refs": [item.to_dict() for item in data_slice.raw_refs],
            },
            "account": None,
            "orders_and_fills": None,
            "valuation": None,
            "cost_effect": None,
            "prior_execution_intents": [],
            "latest_transition": None,
            "prior_decision_status": "NO_PRIOR_INTENT",
            "latest_prior_decision": None,
            "episode_exposure_projection": {
                "status": "NO_PRIOR_INTENT",
                "derivation": "READ_ONLY_FACT_PROJECTION_NOT_AGENT_DECISION",
                "source_refs": {},
                "episode_id": None,
                "latest_transition_id": None,
                "role": None,
                "intended_target_signed_quantity": None,
                "account_signed_quantity": None,
                "open_order_count": None,
                "target_reconciliation": "UNKNOWN",
                "ambiguity_reason": "NO_PRIOR_INTENT",
            },
            "paper_action_space": None,
        }
        if prefix:
            account = replay_paper_account(prefix)
            current_evidence = AdmittedAssetSlicePaperMarketEvidence(
                profiles=self._profiles,
                bindings=(
                    PaperAssetEvidenceBinding(
                        symbol=snapshot.instrument_id,
                        profile_id=self._profile_id,
                        cycle_ids=(snapshot.cycle_id,),
                    ),
                ),
            )
            setup_evidence = AdmittedAssetSlicePaperMarketEvidence(
                profiles=self._profiles,
                bindings=(
                    PaperAssetEvidenceBinding(
                        symbol=snapshot.instrument_id,
                        profile_id=self._profile_id,
                        cycle_ids=(
                            str(self._paper_account_policy["setup_cycle_id"]),
                        ),
                    ),
                ),
            )
            expected_spec = setup_evidence.latest_instrument_spec(
                snapshot.instrument_id,
                "LINEAR_PERP",
                available_by=snapshot.sealed_at,
            )
            if (
                account.account_id != self._account_id
                or account.permitted_symbol != snapshot.instrument_id
                or account.owner_logical_agent_id
                != self._paper_account_policy["logical_agent_id"]
                or account.owner_agent_generation
                != self._paper_account_policy["agent_generation"]
                or account.account_mode != self._paper_account_policy["account_mode"]
                or account.base_currency != self._paper_account_policy["base_currency"]
                or account.max_leverage != self._paper_account_policy["max_leverage"]
                or account.initial_balance
                != self._paper_account_policy["initial_balance"]
                or expected_spec is None
                or not setup_evidence.verifies_instrument_spec(
                    account.instrument_spec,
                    available_by=snapshot.sealed_at,
                )
            ):
                raise PaperDecisionContextError(
                    "PAPER_CONTEXT_ACCOUNT_POLICY_MISMATCH"
                )
            histories = tuple(
                replay_paper_account(prefix[:revision])
                for revision in range(1, len(prefix) + 1)
            )
            prior_intents: list[dict[str, Any]] = []
            for record in prefix:
                if record.event_type not in {
                    "INTENT_RECORDED",
                    "COMMAND_ACCEPTED",
                }:
                    continue
                intent_document = record.payload.get("execution_intent")
                if not isinstance(intent_document, Mapping):
                    raise PaperDecisionContextError(
                        "PAPER_CONTEXT_COMMAND_WITHOUT_EXECUTION_INTENT"
                    )
                intent = PaperExecutionIntentV1.from_dict(intent_document)
                if (
                    intent.account_id != account.account_id
                    or intent.logical_agent_id != account.owner_logical_agent_id
                    or intent.symbol != account.permitted_symbol
                ):
                    raise PaperDecisionContextError(
                        "PAPER_CONTEXT_EXECUTION_INTENT_IDENTITY_MISMATCH"
                    )
                prior_intents.append(intent.to_dict())
            current_marks = tuple(
                item
                for item in current_evidence.derive_slices(snapshot.instrument_id)
                if item.granularity == "MARK"
            )
            if len(current_marks) != 1:
                raise PaperDecisionContextError(
                    "PAPER_CONTEXT_CURRENT_MARK_AMBIGUOUS"
                )
            valuation = project_paper_valuation(
                account,
                self._recorded_market_slices(prefix) + current_marks,
                account_history=histories,
            )
            prior_decision_status, latest_prior_decision = (
                self._latest_prior_decision(prior_intents)
            )
            base.update(
                {
                    "account": account.to_dict(),
                    "orders_and_fills": project_orders_and_fills(
                        account, prefix
                    ).to_dict(),
                    "valuation": valuation.to_dict(),
                    "cost_effect": project_paper_cost_effect(
                        account, prefix
                    ).to_dict(),
                    "prior_execution_intents": prior_intents,
                    "latest_transition": (
                        None if not prior_intents else prior_intents[-1]
                    ),
                    "prior_decision_status": prior_decision_status,
                    "latest_prior_decision": latest_prior_decision,
                    "episode_exposure_projection": (
                        self._episode_exposure_projection(
                            account=account,
                            ledger_head=head,
                            intents=prior_intents,
                        )
                    ),
                }
            )
        base["paper_action_space"] = paper_action_space_contract(
            base, symbol=snapshot.instrument_id
        )
        return self_digest(base, "paper_context_sha256")

    def context(
        self, snapshot: InputSnapshot, snapshot_ref: ArtifactRef
    ) -> Mapping[str, Any]:
        records = self._ledger.load_records(self._account_id)
        prefix = self._prefix_available_at(records, snapshot.sealed_at)
        return self._build(snapshot, snapshot_ref, prefix)

    def verifies_context(
        self,
        snapshot: InputSnapshot,
        snapshot_ref: ArtifactRef,
        context: Mapping[str, Any],
    ) -> bool:
        try:
            if (
                not isinstance(context, Mapping)
                or context.get("schema_id") != PAPER_DECISION_CONTEXT_SCHEMA_ID
                or context.get("schema_version")
                != PAPER_DECISION_CONTEXT_SCHEMA_VERSION
                or context.get("paper_context_sha256")
                != canonical_digest(
                    {
                        key: context[key]
                        for key in context
                        if key != "paper_context_sha256"
                    }
                )
            ):
                return False
            head = context.get("ledger_head")
            if not isinstance(head, Mapping):
                return False
            revision = head.get("revision")
            if type(revision) is not int or revision < 0:
                return False
            all_records = self._ledger.load_records(self._account_id)
            if revision > len(all_records):
                return False
            prefix = all_records[:revision]
            if (
                (not prefix and head.get("record_sha256") is not None)
                or (
                    prefix
                    and head.get("record_sha256") != prefix[-1].record_sha256
                )
            ):
                return False
            expected = self._build(snapshot, snapshot_ref, prefix)
            return canonical_bytes(expected) == canonical_bytes(context)
        except (KeyError, TypeError, ValueError):
            return False


__all__ = [
    "PAPER_DECISION_CONTEXT_SCHEMA_ID",
    "PAPER_DECISION_CONTEXT_SCHEMA_VERSION",
    "PaperDecisionContextError",
    "PaperDecisionContextProvider",
]
