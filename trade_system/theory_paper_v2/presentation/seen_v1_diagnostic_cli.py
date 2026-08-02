"""CLI for the frozen seen-V1 continuous diagnostic replay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from ..application.seen_v1_diagnostic import (
    SeenV1DiagnosticError,
    audit_seen_v1_diagnostic,
    evaluate_seen_v1_diagnostic,
    prepare_seen_v1_diagnostic,
    run_seen_v1_candidates,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE = PROJECT_ROOT / ".runtime" / "theory-paper-v1" / "current"
DEFAULT_RUNTIME = PROJECT_ROOT / ".runtime" / "theory-paper-v2" / "seen-v1-diagnostic"
DEFAULT_ARTIFACTS = PROJECT_ROOT / "artifacts" / "theory-agent-v2-seen-v1-diagnostic"
DEFAULT_PARENT = PROJECT_ROOT / "config" / "theory_paper_v2.seen_v1_diagnostic.v1.json"
DEFAULT_PIT = PROJECT_ROOT / "config" / "theory_paper_v2.seen_v1_diagnostic.v1_1.json"
DEFAULT_EXECUTION = PROJECT_ROOT / "config" / "theory_paper_v2.seen_v1_diagnostic.v1_2.json"
DEFAULT_BINDING = PROJECT_ROOT / "config" / "theory_paper_v2.seen_v1_diagnostic.v1_4.json"
DEFAULT_CONTINUOUS = PROJECT_ROOT / "config" / "theory_paper_v2.continuous_p0.v1.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare, run, and evaluate the seen-V1 offline diagnostic."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE)
    prepare.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    prepare.add_argument("--run-id")
    prepare.add_argument("--parent", type=Path, default=DEFAULT_PARENT)
    prepare.add_argument("--pit-amendment", type=Path, default=DEFAULT_PIT)
    prepare.add_argument("--execution-amendment", type=Path, default=DEFAULT_EXECUTION)
    prepare.add_argument("--implementation-binding", type=Path, default=DEFAULT_BINDING)
    prepare.add_argument("--continuous-config", type=Path, default=DEFAULT_CONTINUOUS)
    run = sub.add_parser("run")
    run.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    run.add_argument("--run-id", required=True)
    run.add_argument("--continuous-config", type=Path, default=DEFAULT_CONTINUOUS)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    evaluate.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACTS)
    evaluate.add_argument("--run-id", required=True)
    audit = sub.add_parser("audit")
    audit.add_argument("--runtime-root", type=Path, default=DEFAULT_RUNTIME)
    audit.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACTS)
    audit.add_argument("--run-id", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare_seen_v1_diagnostic(
                project_root=PROJECT_ROOT,
                source_root=args.source_root,
                runtime_root=args.runtime_root,
                parent_contract_path=args.parent,
                pit_amendment_path=args.pit_amendment,
                execution_amendment_path=args.execution_amendment,
                implementation_binding_path=args.implementation_binding,
                continuous_config_path=args.continuous_config,
                run_id=args.run_id,
            )
            output = {
                "phase": "PREPARED_OUTCOMES_SEALED",
                "run_id": result["run_id"],
                "manifest_digest": result["manifest_digest"],
                "candidate_decision_cycles": result["candidate_decision_cycles"],
                "recorded_v1_outcomes_opened": False,
            }
        elif args.command == "run":
            result = run_seen_v1_candidates(
                runtime_root=args.runtime_root,
                run_id=args.run_id,
                continuous_config_path=args.continuous_config,
            )
            output = {
                "phase": "CANDIDATES_TERMINAL_OUTCOMES_SEALED",
                "run_id": args.run_id,
                "strategy_agent_output_count": result["strategy_agent_output_count"],
                "terminal_receipt_digest": result["terminal_receipt_digest"],
                "recorded_v1_outcomes_opened": False,
            }
        elif args.command == "evaluate":
            result = evaluate_seen_v1_diagnostic(
                runtime_root=args.runtime_root,
                run_id=args.run_id,
                artifact_root=args.artifact_root,
            )
            output = {
                "phase": "EVALUATED",
                "run_id": args.run_id,
                "terminal_verdict": result["terminal_verdict"],
                "descriptive_net_leader_without_funding": result[
                    "descriptive_net_leader_without_funding"
                ],
                "result_digest": result["result_digest"],
                "artifact_root": str(args.artifact_root / args.run_id),
            }
        else:
            result = audit_seen_v1_diagnostic(
                runtime_root=args.runtime_root,
                run_id=args.run_id,
                artifact_root=args.artifact_root,
            )
            output = {
                "phase": "AUDITED",
                "run_id": args.run_id,
                "terminal_verdict": result["terminal_verdict"],
                "audit_digest": result["audit_digest"],
                "artifact_root": str(args.artifact_root / args.run_id),
            }
    except (SeenV1DiagnosticError, OSError, ValueError) as exc:
        print(
            json.dumps(
                {"status": "FAILED_CLOSED", "error": str(exc)},
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 2
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
