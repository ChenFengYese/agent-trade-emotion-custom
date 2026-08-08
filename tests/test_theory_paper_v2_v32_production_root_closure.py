from __future__ import annotations

from pathlib import Path
import unittest

from trade_system.theory_paper_v2.domain.governance.v32_preflight_gate_subject import (
    GATE_IMPLEMENTATION_PATHS,
    PRODUCTION_ROOT_PATHS,
)
from trade_system.theory_paper_v2.infrastructure.authority.v31_runtime_closure_v2 import (
    build_v31_runtime_closure_bindings_v2,
    collect_v31_static_runtime_closure_v2,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_V32_PRODUCTION_ENTRYPOINTS = frozenset(
    {
        "trade_system/theory_paper_v2/infrastructure/authority/v32_current_research.py",
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification_controller.py",
        "trade_system/theory_paper_v2/presentation/v32_qualification_composition.py",
        "trade_system/theory_paper_v2/presentation/v32_target_run_composition.py",
        "trade_system/theory_paper_v2/presentation/v32_target_wake_composition.py",
    }
)

REQUIRED_REACHABLE_V32_PATHS = frozenset(
    {
        "trade_system/theory_paper_v2/application/v32_action_plan_continuity.py",
        "trade_system/theory_paper_v2/application/v32_actual_capability_qualification.py",
        "trade_system/theory_paper_v2/application/v32_dynamic_state_continuity.py",
        "trade_system/theory_paper_v2/application/v32_prospective_runtime.py",
        "trade_system/theory_paper_v2/domain/v32_dynamic_research.py",
        "trade_system/theory_paper_v2/domain/v32_qualification_monitor_probe.py",
        "trade_system/theory_paper_v2/domain/v32_timeframe_cache.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_actual_capability_attempt_ports.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_actual_capability_replay.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_qualification_materializer.py",
        "trade_system/theory_paper_v2/infrastructure/authority/v32_qualification_monitor_probe_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_analysis_material_adapter.py",
        "trade_system/theory_paper_v2/infrastructure/v32_authorized_revision_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_local_audit_lane.py",
        "trade_system/theory_paper_v2/infrastructure/v32_public_market_graph_projection.py",
        "trade_system/theory_paper_v2/infrastructure/v32_recovery_supervision_store.py",
        "trade_system/theory_paper_v2/infrastructure/v32_terminal_seal_store.py",
    }
)


class V32ProductionRootClosureTests(unittest.TestCase):
    def test_every_local_path_reachable_from_real_entrypoints_is_frozen(self):
        self.assertTrue(
            REQUIRED_V32_PRODUCTION_ENTRYPOINTS.issubset(PRODUCTION_ROOT_PATHS)
        )
        self.assertTrue(
            all((PROJECT_ROOT / path).is_file() for path in PRODUCTION_ROOT_PATHS)
        )
        closure = collect_v31_static_runtime_closure_v2(
            project_root=PROJECT_ROOT,
            production_root_paths=PRODUCTION_ROOT_PATHS,
        )
        bindings = build_v31_runtime_closure_bindings_v2(
            project_root=PROJECT_ROOT,
            production_root_paths=PRODUCTION_ROOT_PATHS,
            # A later actual qualification supplies an observed fresh-process
            # trace.  This deterministic regression uses the exact roots as
            # the minimum trace and proves the full AST closure is still bound.
            trace_paths=PRODUCTION_ROOT_PATHS,
        )
        self.assertEqual(closure, tuple(bindings))
        self.assertTrue(REQUIRED_REACHABLE_V32_PATHS.issubset(closure))
        self.assertTrue(
            all(
                path == "trade_system/__init__.py"
                or path.startswith("trade_system/theory_paper_v2/")
                for path in closure
            )
        )
        self.assertNotIn(
            "trade_system/theory_paper_v2/application/bootstrap.py", closure
        )
        self.assertNotIn(
            "trade_system/theory_paper_v2/presentation/report.py", closure
        )

    def test_capability_and_wake_roots_are_bound_to_relevant_preflight_gates(self):
        controller = (
            "trade_system/theory_paper_v2/application/"
            "v32_actual_capability_qualification_controller.py"
        )
        wake = (
            "trade_system/theory_paper_v2/presentation/"
            "v32_target_wake_composition.py"
        )
        for gate_id in ("Q2", "Q3", "Q6", "Q7"):
            with self.subTest(gate_id=gate_id):
                self.assertIn(controller, GATE_IMPLEMENTATION_PATHS[gate_id])
        for gate_id in ("Q5", "Q7"):
            with self.subTest(gate_id=gate_id):
                self.assertIn(wake, GATE_IMPLEMENTATION_PATHS[gate_id])

    def test_legacy_report_apis_remain_available_by_direct_module_import(self):
        from trade_system.theory_paper_v2.presentation.formal_report import (
            build_formal_experiment_markdown_zh,
        )
        from trade_system.theory_paper_v2.presentation.report import (
            MaterializedRound1Report,
            build_round1_markdown_zh,
            materialize_round1_report,
        )

        self.assertTrue(callable(build_formal_experiment_markdown_zh))
        self.assertTrue(callable(build_round1_markdown_zh))
        self.assertTrue(callable(materialize_round1_report))
        self.assertIsNotNone(MaterializedRound1Report)


if __name__ == "__main__":
    unittest.main()
