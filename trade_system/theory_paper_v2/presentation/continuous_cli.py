"""Command line for the minimal continuous P0 research experiment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from ..application.continuous_experiment import (
    ContinuousExperimentError,
    evaluate_continuous_experiment,
    freeze_continuous_experiment,
    run_continuous_decisions,
)


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "theory_paper_v2.continuous_p0.v1.json"
DEFAULT_RUNTIME = PROJECT_ROOT / ".runtime" / "theory-paper-v2" / "continuous-p0"
DEFAULT_ARTIFACTS = PROJECT_ROOT / "artifacts" / "theory-agent-v2-continuous-p0"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Freeze, decide, and evaluate the offline continuous P0 experiment."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    freeze.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    decide = sub.add_parser("decide")
    decide.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    decide.add_argument("--run-id", required=True)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    evaluate.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACTS)
    evaluate.add_argument("--run-id", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "freeze":
            frozen = freeze_continuous_experiment(
                config_path=args.config, runtime_root=args.runtime_root
            )
            value = {
                "phase": "FROZEN",
                "run_id": frozen.run_id,
                "manifest_digest": frozen.manifest_digest,
                "first_decision_at": frozen.first_decision_at,
                "last_decision_at": frozen.last_decision_at,
                "decision_count": frozen.decision_count,
                "outcome_opened": False,
            }
        elif args.command == "decide":
            receipt = run_continuous_decisions(
                runtime_root=args.runtime_root, run_id=args.run_id
            )
            value = {
                "phase": "DECISIONS_TERMINAL",
                "run_id": args.run_id,
                "completed_cycle_count": receipt["completed_cycle_count"],
                "strategy_agent_output_count": receipt[
                    "strategy_agent_output_count"
                ],
                "event_chain_head_digest": receipt["event_chain_head_digest"],
                "terminal_receipt_digest": receipt["terminal_receipt_digest"],
                "outcome_opened": False,
            }
        else:
            result = evaluate_continuous_experiment(
                runtime_root=args.runtime_root,
                run_id=args.run_id,
                artifact_root=args.artifact_root,
            )
            value = {
                "phase": "EVALUATED",
                "run_id": args.run_id,
                "terminal_verdict": result["terminal_verdict"],
                "descriptive_net_leader": result["descriptive_net_leader"],
                "result_digest": result["result_digest"],
                "artifact_root": str(args.artifact_root / args.run_id),
            }
    except ContinuousExperimentError as exc:
        print(json.dumps({"status": "FAILED_CLOSED", "error": str(exc)}))
        return 2
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
