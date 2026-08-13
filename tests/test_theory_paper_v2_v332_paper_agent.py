from __future__ import annotations

import io
import inspect
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.presentation import paper_agent


class V332PaperAgentCliTests(unittest.TestCase):
    def test_parser_exposes_only_run_identity_and_decision_cycle(self) -> None:
        parsed = paper_agent._parser().parse_args(
            [
                "--runtime-root",
                "/tmp/v332-run",
                "--theory-package",
                "/tmp/v332-theory",
                "commit",
                "decision-1",
            ]
        )
        self.assertEqual(
            {
                "runtime_root": Path("/tmp/v332-run"),
                "theory_package": Path("/tmp/v332-theory"),
                "command": "commit",
                "decision_cycle_id": "decision-1",
            },
            vars(parsed),
        )
        forbidden = (
            "action",
            "side",
            "qty",
            "price",
            "account",
            "time",
            "execution-ref",
            "approve",
            "override",
        )
        for option in forbidden:
            with self.subTest(option=option):
                with (
                    mock.patch.object(
                        paper_agent.sys, "stderr", io.StringIO()
                    ),
                    self.assertRaises(SystemExit),
                ):
                    paper_agent._parser().parse_args(
                        [
                            "--runtime-root",
                            "/tmp/v332-run",
                            "commit",
                            "decision-1",
                            f"--{option}",
                            "caller-value",
                        ]
                    )

    def test_public_entrypoint_has_only_identity_inputs(self) -> None:
        signature = inspect.signature(paper_agent.commit_paper_action)
        self.assertEqual(
            ["runtime_root", "theory_package", "decision_cycle_id"],
            list(signature.parameters),
        )
        self.assertTrue(
            all(
                parameter.kind is inspect.Parameter.KEYWORD_ONLY
                for parameter in signature.parameters.values()
            )
        )
        with self.assertRaises(TypeError):
            paper_agent.commit_paper_action(
                runtime_root=Path("/tmp/v332-run"),
                theory_package=Path("/tmp/v332-theory"),
                decision_cycle_id="decision-1",
                action="OPEN",  # type: ignore[call-arg]
            )

    def test_public_entrypoint_uses_replay_policy_and_only_action_port(
        self,
    ) -> None:
        runtime = SimpleNamespace(
            experiment_policy=SimpleNamespace(
                paper_account={"setup_cycle_id": "sealed-paper-setup"}
            )
        )
        paper_runtime = object()
        result = {
            "status": "COMPLETED",
            "dispatch_id": "dispatch-paper-action-1",
            "spawn_execution_ref": "codex:/root/hype-paper-agent",
        }
        port = mock.Mock()
        port.commit_paper_action.return_value = result

        with (
            mock.patch.object(
                paper_agent,
                "build_market_cycle_runtime",
                return_value=runtime,
            ) as build,
            mock.patch.object(
                paper_agent,
                "V332HypePaperRuntime",
                return_value=paper_runtime,
            ) as compose,
            mock.patch.object(
                paper_agent,
                "V332AgentPaperActionPort",
                return_value=port,
            ) as port_type,
        ):
            returned = paper_agent.commit_paper_action(
                runtime_root=Path("/tmp/v332-run"),
                theory_package=Path("/tmp/v332-theory"),
                decision_cycle_id="decision-1",
            )

        self.assertEqual(result, returned)
        build.assert_called_once_with(
            runtime_root=Path("/tmp/v332-run"),
            theory_package=Path("/tmp/v332-theory"),
            expected_theory_identity=V332_THEORY_IDENTITY,
            allow_public_collection=False,
        )
        compose.assert_called_once_with(
            runtime,
            setup_cycle_id="sealed-paper-setup",
        )
        port_type.assert_called_once_with(paper_runtime)
        port.commit_paper_action.assert_called_once_with(
            decision_cycle_id="decision-1"
        )

    def test_main_delegates_to_public_entrypoint_and_writes_canonical_json(
        self,
    ) -> None:
        result = {
            "status": "COMPLETED",
            "dispatch_id": "dispatch-paper-action-1",
        }
        output = SimpleNamespace(buffer=io.BytesIO())
        with (
            mock.patch.object(
                paper_agent,
                "commit_paper_action",
                return_value=result,
            ) as commit,
            mock.patch.object(paper_agent.sys, "stdout", output),
        ):
            returned = paper_agent.main(
                [
                    "--runtime-root",
                    "/tmp/v332-run",
                    "--theory-package",
                    "/tmp/v332-theory",
                    "commit",
                    "decision-1",
                ]
            )

        self.assertEqual(0, returned)
        commit.assert_called_once_with(
            runtime_root=Path("/tmp/v332-run"),
            theory_package=Path("/tmp/v332-theory"),
            decision_cycle_id="decision-1",
        )
        self.assertEqual(
            canonical_bytes(result) + b"\n", output.buffer.getvalue()
        )

    def test_commit_rejects_missing_frozen_paper_account(self) -> None:
        runtime = SimpleNamespace(
            experiment_policy=SimpleNamespace(paper_account=None)
        )
        with (
            mock.patch.object(
                paper_agent,
                "build_market_cycle_runtime",
                return_value=runtime,
            ),
            mock.patch.object(paper_agent, "V332HypePaperRuntime") as compose,
            mock.patch.object(paper_agent, "V332AgentPaperActionPort") as port,
        ):
            with self.assertRaisesRegex(
                ValueError, "V332_PAPER_AGENT_POLICY_ACCOUNT_REQUIRED"
            ):
                paper_agent.main(
                    [
                        "--runtime-root",
                        "/tmp/v332-run",
                        "commit",
                        "decision-1",
                    ]
                )
        compose.assert_not_called()
        port.assert_not_called()


if __name__ == "__main__":
    unittest.main()
