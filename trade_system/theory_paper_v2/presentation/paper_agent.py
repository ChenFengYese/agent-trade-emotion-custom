"""Thin replay-only CLI for one Agent-owned V3.3.2 paper action."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from ..domain.contracts.canonical import canonical_bytes
from ..domain.market_cycle.theory import V332_THEORY_IDENTITY
from ..infrastructure.market_cycle.paper_runtime import (
    V332AgentPaperActionPort,
    V332HypePaperRuntime,
)
from ..infrastructure.market_cycle.runtime import build_market_cycle_runtime


_DEFAULT_V332_THEORY_PACKAGE = (
    Path(__file__).resolve().parents[3] / "theory" / "versions" / "v3.3.2"
)


def _write(value: Mapping[str, Any]) -> None:
    """Emit one canonical machine-readable result."""

    sys.stdout.buffer.write(canonical_bytes(value) + b"\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="v332-paper-agent",
        allow_abbrev=False,
        description=(
            "Commit one already-authored Agent paper action through the "
            "frozen V3.3.2 replay-only runtime."
        ),
    )
    parser.add_argument(
        "--runtime-root",
        type=Path,
        required=True,
        help="exact initialized V3.3.2 run root",
    )
    parser.add_argument(
        "--theory-package",
        type=Path,
        default=_DEFAULT_V332_THEORY_PACKAGE,
        help="exact frozen V3.3.2 theory package",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commit = commands.add_parser(
        "commit",
        allow_abbrev=False,
        help="commit the sealed paper-action outputs for one decision cycle",
    )
    commit.add_argument("decision_cycle_id")
    return parser


def commit_paper_action(
    *,
    runtime_root: Path,
    theory_package: Path,
    decision_cycle_id: str,
) -> Mapping[str, Any]:
    """Commit one sealed Agent action through the sole local-paper port."""

    runtime = build_market_cycle_runtime(
        runtime_root=runtime_root,
        theory_package=theory_package,
        expected_theory_identity=V332_THEORY_IDENTITY,
        allow_public_collection=False,
    )
    policy = runtime.experiment_policy
    paper_account = None if policy is None else policy.paper_account
    if not isinstance(paper_account, Mapping):
        raise ValueError("V332_PAPER_AGENT_POLICY_ACCOUNT_REQUIRED")
    setup_cycle_id = paper_account.get("setup_cycle_id")
    if not isinstance(setup_cycle_id, str) or not setup_cycle_id:
        raise ValueError("V332_PAPER_AGENT_SETUP_CYCLE_REQUIRED")

    paper_runtime = V332HypePaperRuntime(
        runtime,
        setup_cycle_id=setup_cycle_id,
    )
    result = V332AgentPaperActionPort(paper_runtime).commit_paper_action(
        decision_cycle_id=decision_cycle_id
    )
    if not isinstance(result, Mapping):
        raise TypeError("V332_PAPER_AGENT_RESULT_INVALID")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    result = commit_paper_action(
        runtime_root=arguments.runtime_root,
        theory_package=arguments.theory_package,
        decision_cycle_id=arguments.decision_cycle_id,
    )
    _write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
