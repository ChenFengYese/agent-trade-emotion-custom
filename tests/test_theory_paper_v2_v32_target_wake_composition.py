from __future__ import annotations

from contextlib import ExitStack
import inspect
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from trade_system.theory_paper_v2.application.v32_prospective_runtime import (
    V32ProspectiveRuntimeError,
    initialize_v32_prospective_runtime_v1,
)
from trade_system.theory_paper_v2.domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
    AUTHORITY_SCHEMA_ID,
)
from trade_system.theory_paper_v2.domain.governance.v32_experiment_contract import (
    DIGEST_FIELD as EXPERIMENT_CONTRACT_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.domain.v32_cycle_audit_narrative import (
    build_v32_cycle_audit_policy_v1,
)
from trade_system.theory_paper_v2.infrastructure.v32_dynamic_store import (
    LocalV32DynamicStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_outcome_tick_store import (
    LocalV32OutcomeTickStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_tick_supervisor_store import (
    LocalV32TickSupervisorStore,
)
from trade_system.theory_paper_v2.presentation import (
    v32_target_wake_composition as composition,
)


RUN_ID = "v32-target-wake-test"
CREATED_AT = "2026-08-08T00:00:00Z"
CONTRACT_DIGEST = "b" * 64
AUTHORITY_DIGEST = "a" * 64
TIMEFRAME_DIGEST = "c" * 64


class _UnusedMaterial:
    @staticmethod
    def _unexpected(*args, **kwargs):
        del args, kwargs
        raise AssertionError("material port must remain unused before audit gate")

    build_timeframe_context = _unexpected
    build_proposal_packet = _unexpected
    lossless_context_package = _unexpected
    build_authorized_revision_cycle_registry = _unexpected
    build_outcome_schedule_set = _unexpected


class _Clock:
    adapter_id = "V32_TEST_INTERNAL_CLOCK"

    def __call__(self) -> str:
        return "2026-08-08T00:01:00Z"

    def monotonic_ns(self) -> int:
        return 1


def _policy() -> dict:
    return build_v32_cycle_audit_policy_v1(
        policy_id="v32-target-wake-test-policy",
        run_scope_id=RUN_ID,
        frozen_at=CREATED_AT,
    )


def _fake_replay(run_root: Path) -> dict:
    return {
        "full_loader_verified": True,
        "replay_only": True,
        "state_mutation_count": 0,
        "network_request_count": 0,
        "run_root": str(run_root),
        "authority_projection": {
            "authority": {
                "run_id": RUN_ID,
                "recorded_at": CREATED_AT,
            },
            "experiment_contract": {
                EXPERIMENT_CONTRACT_DIGEST_FIELD: CONTRACT_DIGEST,
            },
            "manifest": {},
            "theory_approval": {},
            "authorization_receipt": {},
        },
        "global_source_bindings": {
            "authority": {
                "path": "config/test-authority.json",
                "schema_id": AUTHORITY_SCHEMA_ID,
                "digest_field": AUTHORITY_DIGEST_FIELD,
                "semantic_digest": AUTHORITY_DIGEST,
                "physical_sha256": "d" * 64,
            }
        },
        "cycle_audit_policy": _policy(),
    }


class V32TargetWakeCompositionTests(unittest.TestCase):
    def test_public_signature_exposes_no_clock_document_or_adapter_injection(self) -> None:
        signature = inspect.signature(composition.run_v32_target_wake_v1)
        self.assertEqual(
            tuple(signature.parameters), ("project_root", "expected_run_id")
        )
        self.assertTrue(
            all(
                parameter.kind is inspect.Parameter.KEYWORD_ONLY
                for parameter in signature.parameters.values()
            )
        )
        forbidden = {
            "clock",
            "documents",
            "authority",
            "adapter",
            "transport",
            "wake_runner",
            "analysis_port",
            "outcome_port",
        }
        self.assertFalse(forbidden.intersection(signature.parameters))

    def test_missing_qualification_audit_blocks_before_public_network(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project
                / ".runtime"
                / "theory-paper-v32"
                / "runs"
                / RUN_ID
            )
            run_root.mkdir(parents=True)
            policy = _policy()
            initialize_v32_prospective_runtime_v1(
                dynamic_store=LocalV32DynamicStore(run_root),
                outcome_store=LocalV32OutcomeTickStore(run_root),
                supervisor_store=LocalV32TickSupervisorStore(run_root),
                run_id=RUN_ID,
                experiment_contract_digest=CONTRACT_DIGEST,
                active_authority_digest=AUTHORITY_DIGEST,
                initial_timeframe_cache_digest=TIMEFRAME_DIGEST,
                cycle_audit_policy=policy,
                created_at=CREATED_AT,
            )
            source_network = mock.Mock(
                side_effect=AssertionError("source network must remain closed")
            )
            outcome_network = mock.Mock(
                side_effect=AssertionError("outcome network must remain closed")
            )
            with (
                mock.patch.object(
                    composition,
                    "replay_v32_target_run_from_current_authority_v1",
                    return_value=_fake_replay(run_root),
                ),
                mock.patch.object(
                    composition,
                    "_load_verified_analysis_materials",
                    return_value={
                        "theory_semantic_document": {},
                        "theory_semantic_document_binding": {},
                        "support_documents": {},
                        "support_bindings": {},
                    },
                ),
                mock.patch.object(
                    composition,
                    "LocalV32AnalysisMaterialAdapter",
                    return_value=_UnusedMaterial(),
                ),
                mock.patch(
                    "trade_system.theory_paper_v2.infrastructure."
                    "v32_public_source_collector."
                    "V32RawFirstOkxPublicBundleCollector.collect_and_qualify",
                    source_network,
                ),
                mock.patch(
                    "trade_system.theory_paper_v2.infrastructure."
                    "v32_okx_public_outcome_adapter."
                    "V32OkxPublicMarkCaptureAdapter.capture_public_mark",
                    outcome_network,
                ),
            ):
                with self.assertRaisesRegex(
                    V32ProspectiveRuntimeError,
                    "V32_RUNTIME_QUALIFICATION_AUDIT_REQUIRED_BEFORE_ANALYSIS",
                ):
                    composition.run_v32_target_wake_v1(
                        project_root=project, expected_run_id=RUN_ID
                    )
            source_network.assert_not_called()
            outcome_network.assert_not_called()

    def test_terminal_and_supervision_ports_are_fixed_into_router(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            run_root = (
                project
                / ".runtime"
                / "theory-paper-v32"
                / "runs"
                / RUN_ID
            )
            run_root.mkdir(parents=True)
            replay = _fake_replay(run_root)
            sentinels = {
                name: object()
                for name in (
                    "dynamic",
                    "outcome",
                    "supervisor",
                    "mailbox",
                    "source",
                    "admitted",
                    "revision",
                    "completion",
                    "audit",
                    "supervision",
                    "terminal",
                    "transport",
                    "collector",
                    "material",
                    "analysis",
                    "capture",
                    "outcome_lane",
                )
            }
            clock = _Clock()
            route = mock.Mock(
                return_value={"run_id": RUN_ID, "runtime_status": "NOT_DUE"}
            )
            source_store_constructor = mock.Mock(
                side_effect=[sentinels["source"], sentinels["admitted"]]
            )
            replacements = {
                "_load_verified_analysis_materials": {
                    "theory_semantic_document": {},
                    "theory_semantic_document_binding": {},
                    "support_documents": {},
                    "support_bindings": {},
                },
                "_active_authority_projection": {"active": "projection"},
                "build_v32_system_clock_v1": clock,
                "LocalV32DynamicStore": sentinels["dynamic"],
                "LocalV32OutcomeTickStore": sentinels["outcome"],
                "LocalV32TickSupervisorStore": sentinels["supervisor"],
                "LocalV32CurrentRootAgentMailbox": sentinels["mailbox"],
                "LocalV32AuthorizedRevisionStore": sentinels["revision"],
                "LocalV32CycleAuditCompletionStore": sentinels["completion"],
                "LocalV32BoundaryAuditLane": sentinels["audit"],
                "LocalV32RecoverySupervisionStore": sentinels["supervision"],
                "LocalV32TerminalSealStore": sentinels["terminal"],
                "V32OkxPublicBundleTransport": sentinels["transport"],
                "V32RawFirstOkxPublicBundleCollector": sentinels["collector"],
                "LocalV32AnalysisMaterialAdapter": sentinels["material"],
                "LocalV32AnalysisLane": sentinels["analysis"],
                "V32OkxPublicMarkCaptureAdapter": sentinels["capture"],
                "LocalV32OutcomeLane": sentinels["outcome_lane"],
            }
            with ExitStack() as stack:
                replay_call = stack.enter_context(
                    mock.patch.object(
                        composition,
                        "replay_v32_target_run_from_current_authority_v1",
                        return_value=replay,
                    )
                )
                for attribute, return_value in replacements.items():
                    stack.enter_context(
                        mock.patch.object(
                            composition, attribute, return_value=return_value
                        )
                    )
                stack.enter_context(
                    mock.patch.object(
                        composition,
                        "LocalV32CycleSourceAdmissionStore",
                        source_store_constructor,
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        composition, "route_v32_prospective_wake_v1", route
                    )
                )
                result = composition.run_v32_target_wake_v1(
                    project_root=project, expected_run_id=RUN_ID
                )

            replay_call.assert_called_once_with(
                project_root=project.resolve(), expected_run_id=RUN_ID
            )
            routed = route.call_args.kwargs
            self.assertIs(
                routed["supervisor_alert_port"], sentinels["supervision"]
            )
            self.assertIs(
                routed["supervision_evidence_port"], sentinels["supervision"]
            )
            self.assertIs(routed["terminal_seal_port"], sentinels["terminal"])
            self.assertIs(routed["analysis_port"], sentinels["analysis"])
            self.assertIs(routed["outcome_port"], sentinels["outcome_lane"])
            self.assertIs(routed["clock"], clock)
            self.assertNotIn("wake_runner", routed)
            self.assertEqual(
                source_store_constructor.call_args_list,
                [
                    mock.call(run_root.resolve() / "v32-public-source-store-v1"),
                    mock.call(run_root.resolve()),
                ],
            )
            self.assertEqual(result["runtime_status"], "NOT_DUE")
            self.assertTrue(result["full_authority_and_genesis_replayed"])
            self.assertFalse(result["executable"])


if __name__ == "__main__":
    unittest.main()
