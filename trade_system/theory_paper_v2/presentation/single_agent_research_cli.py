"""CLI for the local non-executable single-Strategy-Agent research loop."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from ..application.single_agent_research import (
    accept_research_decision,
    evaluate_seen_v1_research,
    finalize_research_run,
    open_research_cycle,
    prepare_seen_v1_research,
    research_status,
)
from ..application.prospective_single_agent import (
    comparator_results,
    collect_next_prospective_cycle,
    evaluate_prospective_research,
    interrupt_prospective_research,
    prepare_prospective_research,
    prepare_prospective_successor,
)


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare-seen-v1")
    prepare.add_argument("--project-root", type=Path, required=True)
    prepare.add_argument("--source-root", type=Path, required=True)
    prepare.add_argument("--runtime-root", type=Path, required=True)
    prepare.add_argument("--contract", type=Path, required=True)
    prepare.add_argument("--run-id", required=True)

    prepare_prospective = sub.add_parser("prepare-prospective")
    prepare_prospective.add_argument("--project-root", type=Path, required=True)
    prepare_prospective.add_argument("--runtime-root", type=Path, required=True)
    prepare_prospective.add_argument("--template", type=Path, required=True)
    prepare_prospective.add_argument("--run-id", required=True)

    recover_prospective = sub.add_parser("recover-prospective")
    recover_prospective.add_argument("--project-root", type=Path, required=True)
    recover_prospective.add_argument("--runtime-root", type=Path, required=True)
    recover_prospective.add_argument(
        "--predecessor-run-root", type=Path, required=True
    )
    recover_prospective.add_argument("--template", type=Path, required=True)
    recover_prospective.add_argument("--run-id", required=True)

    collect_prospective = sub.add_parser("collect-prospective-cycle")
    collect_prospective.add_argument("--run-root", type=Path, required=True)
    collect_prospective.add_argument("--cycle-index", type=int, required=True)

    comparators = sub.add_parser("prospective-comparators")
    comparators.add_argument("--run-root", type=Path, required=True)
    comparators.add_argument("--through-cycle", type=int)

    evaluate_prospective = sub.add_parser("evaluate-prospective")
    evaluate_prospective.add_argument("--run-root", type=Path, required=True)

    interrupt_prospective = sub.add_parser("interrupt-prospective")
    interrupt_prospective.add_argument("--run-root", type=Path, required=True)
    interrupt_prospective.add_argument("--reason-code", required=True)

    open_cycle = sub.add_parser("open-cycle")
    open_cycle.add_argument("--run-root", type=Path, required=True)
    open_cycle.add_argument("--cycle-index", type=int, required=True)

    accept = sub.add_parser("accept")
    accept.add_argument("--run-root", type=Path, required=True)
    accept.add_argument("--decision", type=Path, required=True)

    finalize = sub.add_parser("finalize")
    finalize.add_argument("--run-root", type=Path, required=True)

    evaluate = sub.add_parser("evaluate-seen-v1")
    evaluate.add_argument("--run-root", type=Path, required=True)
    evaluate.add_argument("--artifact-root", type=Path)

    status = sub.add_parser("status")
    status.add_argument("--run-root", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handlers: dict[str, Callable[[], dict[str, Any]]] = {
        "prepare-seen-v1": lambda: prepare_seen_v1_research(
            project_root=args.project_root,
            source_root=args.source_root,
            runtime_root=args.runtime_root,
            contract_path=args.contract,
            run_id=args.run_id,
            prepared_at=datetime.now(UTC),
        ),
        "prepare-prospective": lambda: prepare_prospective_research(
            project_root=args.project_root,
            runtime_root=args.runtime_root,
            template_path=args.template,
            run_id=args.run_id,
            prepared_at=datetime.now(UTC),
        ),
        "recover-prospective": lambda: prepare_prospective_successor(
            project_root=args.project_root,
            runtime_root=args.runtime_root,
            predecessor_run_root=args.predecessor_run_root,
            template_path=args.template,
            run_id=args.run_id,
            prepared_at=datetime.now(UTC),
        ),
        "collect-prospective-cycle": lambda: collect_next_prospective_cycle(
            run_root=args.run_root,
            cycle_index=args.cycle_index,
        ),
        "prospective-comparators": lambda: comparator_results(
            run_root=args.run_root,
            through_cycle=args.through_cycle,
        ),
        "evaluate-prospective": lambda: evaluate_prospective_research(
            run_root=args.run_root,
        ),
        "interrupt-prospective": lambda: interrupt_prospective_research(
            run_root=args.run_root,
            reason_code=args.reason_code,
            recorded_at=datetime.now(UTC),
        ),
        "open-cycle": lambda: open_research_cycle(
            run_root=args.run_root, cycle_index=args.cycle_index
        ),
        "accept": lambda: accept_research_decision(
            run_root=args.run_root, decision_path=args.decision
        ),
        "finalize": lambda: finalize_research_run(run_root=args.run_root),
        "evaluate-seen-v1": lambda: evaluate_seen_v1_research(
            run_root=args.run_root,
            artifact_root=args.artifact_root,
            evaluated_at=datetime.now(UTC),
        ),
        "status": lambda: research_status(run_root=args.run_root),
    }
    _print(handlers[args.command]())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
