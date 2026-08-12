from __future__ import annotations

from dataclasses import replace
import hashlib
import inspect
import unittest
from unittest.mock import patch

from tests import test_theory_paper_v2_v332_paper_runtime as paper_fixture
from tests.test_theory_paper_v2_v332_experiment_runtime import _policy as base_policy
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    loads_json_strict,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import AttentionRequest
from trade_system.theory_paper_v2.domain.market_cycle.paper_capability_evaluation import (
    PAPER_CAPABILITY_CRITERIA,
    PaperCapabilityFindingV1,
    PaperEvidenceSpanV1,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_capability_evaluation_store import (
    FilePaperCapabilityEvaluationStore,
    PaperCapabilityEvaluationStoreError,
)


_PHYSICAL_TASK = "scripted-agent:v332-offline-decision-v1"


def _singleton_policy(run_id: str, **kwargs: object):  # noqa: ANN201
    policy = base_policy(run_id, **kwargs)
    return replace(
        policy,
        capability_ids=("TRADING_DECISION",),
        decision_horizon_seconds=900,
        outcome_tolerance_seconds=30,
    )


def _attention_policy(run_id: str, **kwargs: object):  # noqa: ANN201
    return replace(
        _singleton_policy(run_id, **kwargs),
        capability_ids=("ATTENTION_SCHEDULING",),
    )


class V332PaperCapabilityStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        policy_patch = patch.object(paper_fixture, "_policy", _singleton_policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)
        self.fixture = paper_fixture.V332HypePaperRuntimeTests(methodName="runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.paper.setup(
            physical_task_id=_PHYSICAL_TASK,
            continuity_nonce="hype-paper-agent-continuity-g1",
            registered_at="2026-08-13T12:00:11Z",
            opened_at="2026-08-13T12:00:11.500000Z",
        )
        self.cycle_id = self.fixture._seal_decision()
        mailbox, issued = self.fixture._issue_intent_request(self.cycle_id)
        self.intent = self.fixture._intent(
            self.cycle_id, intent_request_sha256=issued.request_sha256
        )
        self.fixture._write_intent(mailbox, self.intent)
        self.fixture.paper.receive_and_submit_intent(
            mailbox, decision_cycle_id=self.cycle_id
        )

    def _findings(self) -> tuple[PaperCapabilityFindingV1, ...]:
        raw = canonical_bytes(self.intent.to_dict())
        selected = raw[:32]
        selected.decode("utf-8")
        span = PaperEvidenceSpanV1(
            cycle_id=self.cycle_id,
            source_kind="EXECUTION_INTENT",
            source_sha256=hashlib.sha256(raw).hexdigest(),
            start_byte=0,
            end_byte=len(selected),
            selected_utf8_sha256=hashlib.sha256(selected).hexdigest(),
        )
        return tuple(
            PaperCapabilityFindingV1(
                criterion_id=criterion,
                status="DEMONSTRATED",
                rationale="Typed assessor finding over exact Agent intent bytes.",
                evidence_spans=(span,),
            )
            for criterion in PAPER_CAPABILITY_CRITERIA["TRADING_DECISION"]
        )

    def test_store_rebuilds_facts_and_write_once_round_trips_same_digests(self) -> None:
        times = iter(
            (
                "2026-08-13T12:00:28+00:00",
                "2026-08-13T12:00:29+00:00",
            )
        )
        store = FilePaperCapabilityEvaluationStore(
            self.fixture.runtime, clock=lambda: next(times)
        )
        task = store.preregister(
            cycle_ids=(self.cycle_id,),
            task_id="trading-paper-task-001",
            capability_id="TRADING_DECISION",
            assessor_id="independent-assessor",
            assessment_due_at="2026-08-13T12:14:00+00:00",
        )
        assessment = store.seal_assessment(
            cycle_ids=(self.cycle_id,),
            capability_id="TRADING_DECISION",
            assessment_id="trading-paper-assessment-001",
            assessor_id="independent-assessor",
            findings=self._findings(),
        )
        self.assertEqual(_PHYSICAL_TASK, task.subject_agent_id)
        self.assertEqual(task.task_sha256, store.load_task("TRADING_DECISION").task_sha256)
        self.assertEqual(
            assessment.assessment_sha256,
            store.load_assessment("TRADING_DECISION").assessment_sha256,
        )
        self.assertEqual(
            "NOT_EVALUATED_PRE_OUTCOME",
            assessment.assessment_vector["prediction"],
        )

    def test_api_accepts_no_caller_heads_or_digests_and_checks_assessor(self) -> None:
        parameters = inspect.signature(
            FilePaperCapabilityEvaluationStore.preregister
        ).parameters
        forbidden = {
            "snapshot_sha256",
            "intent_sha256",
            "pre_ledger_head",
            "post_ledger_head",
            "physical_task_id",
        }
        self.assertTrue(forbidden.isdisjoint(parameters))
        times = iter(
            (
                "2026-08-13T12:00:28+00:00",
                "2026-08-13T12:00:29+00:00",
            )
        )
        store = FilePaperCapabilityEvaluationStore(
            self.fixture.runtime, clock=lambda: next(times)
        )
        store.preregister(
            cycle_ids=(self.cycle_id,),
            task_id="trading-paper-task-assessor",
            capability_id="TRADING_DECISION",
            assessor_id="independent-assessor",
            assessment_due_at="2026-08-13T12:14:00+00:00",
        )
        with self.assertRaisesRegex(
            PaperCapabilityEvaluationStoreError, "ASSESSOR_MISMATCH"
        ):
            store.seal_assessment(
                cycle_ids=(self.cycle_id,),
                capability_id="TRADING_DECISION",
                assessment_id="forged-assessor",
                assessor_id="subject-or-other-assessor",
                findings=self._findings(),
            )


class V332PositionCapabilityFactRoutingTests(unittest.TestCase):
    def test_position_fact_rebuild_requires_completed_history_and_pre_outcome_tail(self) -> None:
        store = object.__new__(FilePaperCapabilityEvaluationStore)
        policy = replace(
            _singleton_policy("position-fact-routing"),
            capability_ids=("POSITION_MANAGEMENT",),
        )
        calls: list[tuple[str, bool]] = []

        def fake_evidence(cycle_id: str, **kwargs: object):
            calls.append((cycle_id, bool(kwargs["require_complete"])))
            return cycle_id

        with patch.object(store, "_evidence", side_effect=fake_evidence):
            facts = store._facts(
                ("position-d0", "position-d1"),
                capability_id="POSITION_MANAGEMENT",
                policy=policy,
            )
        self.assertEqual(("position-d0", "position-d1"), facts)
        self.assertEqual(
            [("position-d0", True), ("position-d1", False)], calls
        )


class V332AttentionCapabilityStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        policy_patch = patch.object(paper_fixture, "_policy", _attention_policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)
        self.fixture = paper_fixture.V332HypePaperRuntimeTests(methodName="runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.paper.setup(
            physical_task_id=_PHYSICAL_TASK,
            continuity_nonce="hype-paper-agent-continuity-g1",
            registered_at="2026-08-13T12:00:11Z",
            opened_at="2026-08-13T12:00:11.500000Z",
        )
        self.cycle_id = self.fixture._seal_decision()

    def _findings(self) -> tuple[PaperCapabilityFindingV1, ...]:
        path = (
            self.fixture.runtime_root
            / "cycles"
            / self.cycle_id
            / "transport"
            / "attention-decision.json"
        )
        request = AttentionRequest.from_dict(loads_json_strict(path.read_bytes()))
        raw = canonical_bytes(request.to_dict())
        excerpt = request.requested_focus.encode("utf-8")
        start = raw.index(excerpt)
        span = PaperEvidenceSpanV1(
            cycle_id=self.cycle_id,
            source_kind="ATTENTION_REQUEST",
            source_sha256=hashlib.sha256(raw).hexdigest(),
            start_byte=start,
            end_byte=start + len(excerpt),
            selected_utf8_sha256=hashlib.sha256(excerpt).hexdigest(),
        )
        return tuple(
            PaperCapabilityFindingV1(
                criterion_id=criterion,
                status="UNRESOLVED",
                rationale=(
                    "Exact Agent attention text is available; semantic sufficiency "
                    "requires the independent assessor's judgment."
                ),
                evidence_spans=(span,),
            )
            for criterion in PAPER_CAPABILITY_CRITERIA["ATTENTION_SCHEDULING"]
        )

    def test_store_seals_fresh_attention_cycle_without_paper_intent(self) -> None:
        times = iter(
            (
                "2026-08-13T12:00:28+00:00",
                "2026-08-13T12:00:29+00:00",
            )
        )
        store = FilePaperCapabilityEvaluationStore(
            self.fixture.runtime, clock=lambda: next(times)
        )
        task = store.preregister(
            cycle_ids=(self.cycle_id,),
            task_id="attention-paper-task-001",
            capability_id="ATTENTION_SCHEDULING",
            assessor_id="independent-assessor",
            assessment_due_at="2026-08-13T12:14:00+00:00",
        )
        assessment = store.seal_assessment(
            cycle_ids=(self.cycle_id,),
            capability_id="ATTENTION_SCHEDULING",
            assessment_id="attention-paper-assessment-001",
            assessor_id="independent-assessor",
            findings=self._findings(),
        )
        point = task.decision_points[0]
        self.assertEqual(_PHYSICAL_TASK, task.subject_agent_id)
        self.assertEqual("WAKE_AFTER", point.attention_mode)
        self.assertNotIn("intent_id", point.to_dict())
        self.assertEqual(
            "UNRESOLVED_ON_THIS_SAMPLE",
            assessment.assessment_vector["capability"],
        )
        self.assertEqual(
            task.task_sha256,
            store.load_task("ATTENTION_SCHEDULING").task_sha256,
        )


if __name__ == "__main__":
    unittest.main()
