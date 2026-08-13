from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import hashlib
import tempfile
import unittest

from trade_system.theory_paper_v2.application.market_cycle.paper import (
    PaperTradingService,
)
from trade_system.theory_paper_v2.application.market_cycle.source import (
    capture_input_snapshot,
)
from trade_system.theory_paper_v2.application.market_cycle.data_profiles import (
    AssetDataProfileMarketDataAdapter,
)
from trade_system.theory_paper_v2.domain.market_cycle.contracts import (
    ArtifactRef,
    BehaviorPlan,
    CycleRequest,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    self_digest,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperCostModelV1,
    PaperExecutionIntentV1,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_context import (
    PaperDecisionContextProvider,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.repository import (
    FileCycleRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_CONTRACT_IDENTITY,
    HYPE_OKX_DATA_PROFILE,
    HYPE_OKX_INSTRUMENT_ID,
    build_hype_data_profile_service,
)
from trade_system.theory_paper_v2.infrastructure.market_data.paper_evidence import (
    AdmittedAssetSlicePaperMarketEvidence,
    PaperAssetEvidenceBinding,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)

from tests.test_theory_paper_v2_v332_hype_data import _seal_core, _time
from tests.test_theory_paper_v2_v332_paper_capability_evaluation import (
    _hypothesis as _capability_hypothesis,
    _snapshot as _capability_snapshot,
)


class _PriorCycleRepository(FileCycleRepository):
    def __init__(self, *, stage: str, artifacts: dict[str, dict[str, object]]):
        self._documents = artifacts
        self._state = SimpleNamespace(
            stage=stage,
            artifact_refs=tuple(
                ArtifactRef(
                    artifact_type=kind,
                    artifact_id=f"prior-wait-cycle.{kind.lower()}",
                    path=f"artifacts/{kind}.json",
                    size_bytes=len(canonical_bytes(document)),
                    sha256=hashlib.sha256(canonical_bytes(document)).hexdigest(),
                )
                for kind, document in artifacts.items()
            ),
        )

    def load_state(self, cycle_id: str):
        if cycle_id != "prior-wait-cycle":
            raise AssertionError(cycle_id)
        return self._state

    def load_artifact(self, cycle_id: str, artifact_type: str):
        if cycle_id != "prior-wait-cycle":
            raise AssertionError(cycle_id)
        return self._documents[artifact_type]


def _prior_artifacts(*, complete: bool) -> tuple[dict[str, dict[str, object]], str]:
    snapshot, reference = _capability_snapshot("prior-wait-cycle", 0)
    hypothesis = _capability_hypothesis(
        snapshot,
        reference,
        request_sha256="9" * 64,
        minute=0,
    )
    hypothesis_raw = canonical_bytes(hypothesis.to_dict())
    plan = BehaviorPlan(
        plan_id="prior-wait-cycle.plan",
        cycle_id="prior-wait-cycle",
        hypothesis_record_ref=ArtifactRef(
            artifact_type="HypothesisRecord",
            artifact_id=hypothesis.record_id,
            path="artifacts/HypothesisRecord.json",
            size_bytes=len(hypothesis_raw),
            sha256=hashlib.sha256(hypothesis_raw).hexdigest(),
        ),
        decision_at=hypothesis.decision_at,
        agent_delivered_at=hypothesis.agent_delivered_at,
        sealed_at=hypothesis.sealed_at,
        risk_mode="REFERENCE",
        execution_mapping="NOT_READY",
        executable_quantity=None,
        agent_request_sha256=hypothesis.agent_request_sha256,
        agent_delivery_path=hypothesis.agent_delivery_path,
        agent_delivery_sha256=hypothesis.agent_delivery_sha256,
        agent_decision_text=hypothesis.agent_decision_text,
        agent_decision_size_bytes=hypothesis.agent_decision_size_bytes,
        agent_decision_sha256=hypothesis.agent_decision_sha256,
        projection_status=hypothesis.projection_status,
        projection_reason=hypothesis.projection_reason,
        hypothesis_index=hypothesis.hypothesis_index,
        agent_action_text=hypothesis.agent_action_text,
        agent_position_text=hypothesis.agent_position_text,
        outcome_due_at=snapshot.outcome_due_at,
        outcome_tolerance_seconds=snapshot.outcome_tolerance_seconds,
        theory_identity=hypothesis.theory_identity,
    )
    documents: dict[str, dict[str, object]] = {
        "HypothesisRecord": hypothesis.to_dict(),
        "BehaviorPlan": plan.to_dict(),
    }
    if complete:
        documents.update(
            {
                "Outcome": {"cycle_id": "prior-wait-cycle", "status": "OBSERVED"},
                "Review": {
                    "cycle_id": "prior-wait-cycle",
                    "agent_decision_sha256": hypothesis.agent_decision_sha256,
                },
            }
        )
    return documents, hypothesis.agent_decision_sha256


class V332PaperDecisionContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.raw_store = FileRawCaptureStore(self.root)
        self.cycle_id = "paper-context-cycle"
        _seal_core(self.raw_store, cycle_id=self.cycle_id)
        self.profiles = build_hype_data_profile_service(
            raw_store=self.raw_store
        )
        adapter = AssetDataProfileMarketDataAdapter(
            service=self.profiles,
            profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
        )
        request = CycleRequest(
            request_id="paper-context-request",
            cycle_id=self.cycle_id,
            requested_at=_time(0),
            venue_id="OKX",
            instrument_id=HYPE_OKX_INSTRUMENT_ID,
            contract_identity=HYPE_OKX_CONTRACT_IDENTITY,
            analysis_profile="COLD",
            data_profile=HYPE_OKX_DATA_PROFILE.market_data_profile,
            outcome_horizon_seconds=3600,
            outcome_tolerance_seconds=60,
            lawful_actions=("LONG_REFERENCE", "SHORT_REFERENCE", "WAIT"),
            theory_identity=V332_THEORY_IDENTITY,
        )
        self.snapshot = capture_input_snapshot(
            request, market_data=adapter, clock=lambda: _time(20)
        )
        snapshot_payload = canonical_bytes(self.snapshot.to_dict())
        self.snapshot_ref = ArtifactRef(
            artifact_type="InputSnapshot",
            artifact_id=self.snapshot.snapshot_id,
            path="artifacts/InputSnapshot.json",
            sha256=hashlib.sha256(snapshot_payload).hexdigest(),
            size_bytes=len(snapshot_payload),
        )
        self.ledger = FilePaperLedger(self.root / "paper")
        self.policy = {
            "account_id": "hype-paper-capability",
            "setup_cycle_id": self.cycle_id,
            "logical_agent_id": "hype-capability-agent",
            "agent_generation": 1,
            "account_mode": "LINEAR_PERP",
            "base_currency": "USDT",
            "initial_balance": "10000",
            "max_leverage": "2",
            "max_position_notional": "2000",
            "max_decision_loss": "100",
            "max_observed_drawdown": "500",
            "cost_model": {
                "model_id": "paper-cost-capability-v1",
                "maker_fee_bps": "1",
                "taker_fee_bps": "2",
                "market_impact_bps": "1",
                "funding_status": "UNKNOWN",
                "borrow_status": "NOT_APPLICABLE",
                "effective_from": None,
                "effective_to": None,
            },
        }
        self.provider = PaperDecisionContextProvider(
            ledger=self.ledger,
            profiles=self.profiles,
            profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
            account_id=self.policy["account_id"],
            paper_account_policy=self.policy,
            experiment_policy_sha256="a" * 64,
        )

    def test_unopened_account_is_explicit_and_digest_bound(self) -> None:
        context = self.provider.context(self.snapshot, self.snapshot_ref)

        self.assertEqual("ACCOUNT_NOT_OPENED", context["status"])
        self.assertEqual(0, context["ledger_head"]["revision"])
        self.assertIsNone(context["account"])
        self.assertIn(
            "MARKET", context["paper_action_space"]["standalone_command_types"]
        )
        self.assertEqual(
            ["LIMIT"],
            context["paper_action_space"]["protected_flat_entry"][
                "entry_command_types"
            ],
        )
        self.assertTrue(
            self.provider.verifies_context(
                self.snapshot, self.snapshot_ref, context
            )
        )
        altered = dict(context)
        altered["status"] = "OBSERVED"
        self.assertFalse(
            self.provider.verifies_context(
                self.snapshot, self.snapshot_ref, altered
            )
        )
        altered = dict(context)
        altered["paper_action_space"] = {
            **context["paper_action_space"],
            "standalone_command_types": ["LIMIT"],
        }
        altered.pop("paper_context_sha256")
        altered = self_digest(altered, "paper_context_sha256")
        self.assertFalse(
            self.provider.verifies_context(
                self.snapshot, self.snapshot_ref, altered
            )
        )

    def test_opened_account_context_replays_frozen_prefix_after_later_event(self) -> None:
        evidence = AdmittedAssetSlicePaperMarketEvidence(
            profiles=self.profiles,
            bindings=(
                PaperAssetEvidenceBinding(
                    symbol=HYPE_OKX_INSTRUMENT_ID,
                    profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
                    cycle_ids=(self.cycle_id,),
                ),
            ),
        )
        spec = evidence.latest_instrument_spec(
            HYPE_OKX_INSTRUMENT_ID,
            "LINEAR_PERP",
            available_by=_time(20),
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        service = PaperTradingService(
            self.ledger,
            cost_models=(PaperCostModelV1(**self.policy["cost_model"]),),
            market_evidence=evidence,
        )
        service.open_account(
            account_id=self.policy["account_id"],
            account_mode="LINEAR_PERP",
            owner_logical_agent_id="hype-capability-agent",
            base_currency="USDT",
            permitted_symbol=HYPE_OKX_INSTRUMENT_ID,
            max_leverage=self.policy["max_leverage"],
            initial_balance=self.policy["initial_balance"],
            opened_at=_time(18),
            instrument_spec=spec,
        )
        context = self.provider.context(self.snapshot, self.snapshot_ref)

        self.assertEqual("OBSERVED", context["status"])
        self.assertEqual(1, context["ledger_head"]["revision"])
        self.assertEqual("10000", context["account"]["cash_balance"])
        self.assertEqual("43.125", context["valuation"]["mark"])
        self.assertEqual(
            "UNKNOWN_MARK_PREDATES_CURRENT_ACCOUNT_VERSION",
            context["valuation"]["status"],
        )

        self.ledger.append(
            account_id=self.policy["account_id"],
            expected_revision=1,
            event_id="future-account-event",
            event_type="MARKET_OBSERVED",
            occurred_at=_time(25),
            payload={
                "symbol": HYPE_OKX_INSTRUMENT_ID,
                "observed_at": _time(25),
                "available_at": _time(25),
                "source_sha256": "b" * 64,
                "market": {
                    "symbol": HYPE_OKX_INSTRUMENT_ID,
                    "observed_at": _time(25),
                    "available_at": _time(25),
                    "source_sha256": "b" * 64,
                    "granularity": "MARK",
                    "path_status": "ORDERED",
                    "bid": None,
                    "ask": None,
                    "last": None,
                    "high": None,
                    "low": None,
                    "mark": "44",
                    "available_quantity": None,
                },
            },
        )
        self.assertTrue(
            self.provider.verifies_context(
                self.snapshot, self.snapshot_ref, context
            )
        )
        rebuilt = self.provider.context(self.snapshot, self.snapshot_ref)
        self.assertEqual(context, rebuilt)

    def test_context_carries_forward_commandless_wait_intent(self) -> None:
        pending_artifacts, prior_decision_sha256 = _prior_artifacts(complete=False)
        evidence = AdmittedAssetSlicePaperMarketEvidence(
            profiles=self.profiles,
            bindings=(
                PaperAssetEvidenceBinding(
                    symbol=HYPE_OKX_INSTRUMENT_ID,
                    profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
                    cycle_ids=(self.cycle_id,),
                ),
            ),
        )
        spec = evidence.latest_instrument_spec(
            HYPE_OKX_INSTRUMENT_ID, "LINEAR_PERP", available_by=_time(18)
        )
        self.assertIsNotNone(spec)
        PaperTradingService(
            self.ledger,
            cost_models=(PaperCostModelV1(**self.policy["cost_model"]),),
            market_evidence=evidence,
        ).open_account(
            account_id=self.policy["account_id"],
            account_mode="LINEAR_PERP",
            owner_logical_agent_id=self.policy["logical_agent_id"],
            owner_agent_generation=1,
            base_currency="USDT",
            permitted_symbol=HYPE_OKX_INSTRUMENT_ID,
            max_leverage=self.policy["max_leverage"],
            initial_balance=self.policy["initial_balance"],
            opened_at=_time(18),
            instrument_spec=spec,
        )
        head = self.ledger.load_records(self.policy["account_id"])[-1]
        wait = PaperExecutionIntentV1(
            intent_id="paper-context-wait",
            execution_intent_request_sha256="1" * 64,
            decision_request_sha256="2" * 64,
            paper_context_sha256="3" * 64,
            ledger_head_record_sha256=head.record_sha256,
            decision_cycle_id="prior-wait-cycle",
            decision_sha256=prior_decision_sha256,
            account_id=self.policy["account_id"],
            logical_agent_id=self.policy["logical_agent_id"],
            agent_generation=1,
            expected_account_version=1,
            symbol=HYPE_OKX_INSTRUMENT_ID,
            authored_at=_time(19),
            valid_until=_time(30),
            action="WAIT",
            episode_id="paper-context-episode",
            transition_id="paper-context-wait-transition",
            tranche_id=None,
            role="CASH_FLAT",
            pre_state={"signed_quantity": "0"},
            target_state={"signed_quantity": "0"},
            position_delta={"signed_quantity_change": "0"},
            evidence_delta="No discriminating observation yet.",
            activation="Reassess on the declared next review.",
            hard_invalidation="A new sealed decision supersedes this wait.",
            risk_budget={
                "maximum_loss": "1",
                "notional_cap": "1",
                "max_observed_drawdown": "1",
            },
            command=None,
        )
        self.ledger.append(
            account_id=self.policy["account_id"],
            expected_revision=1,
            event_id="paper-context-wait-recorded",
            event_type="INTENT_RECORDED",
            occurred_at=_time(19),
            payload={"execution_intent": wait.to_dict()},
        )

        context = self.provider.context(self.snapshot, self.snapshot_ref)

        self.assertEqual([wait.to_dict()], context["prior_execution_intents"])
        self.assertEqual(wait.to_dict(), context["latest_transition"])
        self.assertEqual(
            "UNAVAILABLE_CYCLE_REPOSITORY", context["prior_decision_status"]
        )
        self.assertIsNone(context["latest_prior_decision"])
        self.assertEqual(
            "DERIVED_UNAMBIGUOUS",
            context["episode_exposure_projection"]["status"],
        )
        self.assertEqual(
            wait.intent_sha256,
            context["episode_exposure_projection"]["source_refs"][
                "execution_intent_sha256"
            ],
        )
        self.assertEqual((), tuple(context["account"]["orders"]))

        pending_provider = PaperDecisionContextProvider(
            ledger=self.ledger,
            profiles=self.profiles,
            profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
            account_id=self.policy["account_id"],
            paper_account_policy=self.policy,
            experiment_policy_sha256="a" * 64,
            cycle_repository=_PriorCycleRepository(
                stage="BEHAVIOR_PLANNED", artifacts=pending_artifacts
            ),
        )
        pending = pending_provider.context(self.snapshot, self.snapshot_ref)
        self.assertEqual(
            "PRIOR_OUTCOME_REVIEW_PENDING", pending["prior_decision_status"]
        )
        self.assertIsNone(pending["latest_prior_decision"])

        complete_artifacts, _ = _prior_artifacts(complete=True)
        complete_provider = PaperDecisionContextProvider(
            ledger=self.ledger,
            profiles=self.profiles,
            profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
            account_id=self.policy["account_id"],
            paper_account_policy=self.policy,
            experiment_policy_sha256="a" * 64,
            cycle_repository=_PriorCycleRepository(
                stage="COMPLETE", artifacts=complete_artifacts
            ),
        )
        complete = complete_provider.context(self.snapshot, self.snapshot_ref)
        self.assertEqual(
            "PRIOR_COMPLETE_OBSERVED", complete["prior_decision_status"]
        )
        prior = complete["latest_prior_decision"]
        self.assertEqual("prior-wait-cycle", prior["decision_cycle_id"])
        self.assertEqual(wait.intent_sha256, prior["execution_intent_sha256"])
        self.assertEqual(
            {"HypothesisRecord", "BehaviorPlan", "Outcome", "Review"},
            set(prior["artifact_refs"]),
        )


if __name__ == "__main__":
    unittest.main()
