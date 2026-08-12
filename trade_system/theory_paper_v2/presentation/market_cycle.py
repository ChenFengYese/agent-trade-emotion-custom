"""Thin local CLI for identity-bound, public, non-executable research cycles."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from ..domain.contracts.canonical import canonical_bytes, loads_json_strict
from ..domain.market_cycle.contracts import (
    LAWFUL_REFERENCE_ACTIONS,
    MARKET_DATA_PROFILES,
    CycleRequest,
)
from ..domain.market_cycle.evidence import (
    EvidencePolicy,
    V332_EVIDENCE_POLICY_ID,
)
from ..domain.market_cycle.experiment import ExperimentPolicyV1
from ..domain.market_cycle.theory import (
    CURRENT_THEORY_IDENTITY,
    V332_THEORY_IDENTITY,
    V332_THEORY_REVISION,
)
from ..infrastructure.market_data.okx_profiles import (
    HYPE_OKX_DATA_PROFILE,
    HYPE_OKX_INSTRUMENT_ID,
)
from ..application.market_cycle.service import (
    CONTROLLER_DECISION_DEADLINE_EXPIRED,
)
from ..infrastructure.market_cycle.clock import SystemUTCMonotonicClock
from ..infrastructure.market_cycle.runtime import (
    DEFAULT_RUNTIME_ROOT,
    DEFAULT_THEORY_PACKAGE,
    build_market_cycle_runtime,
    initialize_v332_run,
)
from ..infrastructure.market_cycle.operational_evaluation_store import (
    FileOperationalEvaluationStore,
)

_DEFAULT_V332_THEORY_PACKAGE = (
    Path(__file__).resolve().parents[3] / "theory" / "versions" / "v3.3.2"
)


def _write(value: Mapping[str, Any]) -> None:
    sys.stdout.buffer.write(canonical_bytes(value) + b"\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="market-cycle",
        description=(
            "Identity-bound public-data, Agent-first research cycle. V3.3.2 public collection "
            "requires a frozen experiment policy; this CLI never grants external account, order, "
            "credential, testnet, live or funds authority."
        ),
    )
    parser.add_argument(
        "--runtime-root",
        type=Path,
        default=DEFAULT_RUNTIME_ROOT,
        help="exact run root containing the controller-owned controller/run.json",
    )
    parser.add_argument(
        "--theory-version",
        choices=("3.3.1", "3.3.2"),
        default="3.3.1",
        help="select the exact supported frozen theory identity",
    )
    parser.add_argument(
        "--allow-public-collection",
        action="store_true",
        help=(
            "explicitly allow V3.3.2 HYPE input collection into the primary raw store; "
            "without this flag V3.3.2 is replay-only"
        ),
    )
    parser.add_argument(
        "--theory-package",
        type=Path,
        default=None,
        help=(
            "frozen V3.3.1 package directory; optional only when running from "
            f"a checkout containing {DEFAULT_THEORY_PACKAGE}"
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)

    initialize = commands.add_parser(
        "initialize-run",
        help=(
            "create one fresh V3.3.2 run and bind its canonical experiment policy; "
            "performs no network, paper, account or order action"
        ),
    )
    initialize.add_argument("policy_file", type=Path)

    create = commands.add_parser("create", help="create a request; performs no network I/O")
    create.add_argument("cycle_id")
    create.add_argument("--instrument")
    create.add_argument("--contract-identity")
    create.add_argument(
        "--analysis-profile",
        choices=("COLD",),
        default="COLD",
    )
    create.add_argument(
        "--data-profile",
        choices=tuple(sorted(MARKET_DATA_PROFILES)),
        default=None,
        help="frozen public-data profile for this cycle; performs no account access",
    )
    create.add_argument("--horizon-seconds", type=int, default=3600)
    create.add_argument("--tolerance-seconds", type=int, default=60)

    next_step = commands.add_parser(
        "next",
        help="perform one durable transition; CAPTURE_INPUT/CAPTURE_OUTCOME may use public OKX HTTPS",
    )
    next_step.add_argument("cycle_id")

    status = commands.add_parser("status", help="read one RunState without advancing")
    status.add_argument("cycle_id")

    evaluate = commands.add_parser(
        "evaluate-operational",
        help=(
            "replay one COMPLETE V3.3.2 cycle, seal its create-once no-score E0 "
            "package, and emit the saved package; performs no network I/O"
        ),
    )
    evaluate.add_argument("cycle_id")
    evaluate.add_argument("--evaluation-id")

    request = commands.add_parser("agent-request", help="read the pending Agent sidecar")
    request.add_argument("cycle_id")

    review_request = commands.add_parser(
        "agent-review-request", help="read the pending Agent review sidecar"
    )
    review_request.add_argument("cycle_id")

    deliver = commands.add_parser(
        "deliver", help="write one verbatim UTF-8 Agent decision bound to a request"
    )
    deliver.add_argument("cycle_id")
    deliver.add_argument("decision_file", type=Path)
    deliver.add_argument(
        "--media-type",
        default="text/markdown",
        help="non-authoritative format hint; readable UTF-8 body admission is content-based",
    )

    deliver_review = commands.add_parser(
        "deliver-review",
        help="write one verbatim UTF-8 Agent review bound to sealed Outcome",
    )
    deliver_review.add_argument("cycle_id")
    deliver_review.add_argument("review_file", type=Path)
    deliver_review.add_argument(
        "--media-type",
        default="text/markdown",
        help="non-authoritative format hint; readable UTF-8 body admission is content-based",
    )

    deliver_worker_result = commands.add_parser(
        "deliver-worker-result",
        help=(
            "V3.3.2 only: validate the controller-materialized result.json "
            "before creating its immutable decision or review delivery"
        ),
    )
    deliver_worker_result.add_argument("cycle_id")
    deliver_worker_result.add_argument(
        "worker_id", choices=("decision-v1", "review-v1")
    )
    deliver_worker_result.add_argument(
        "--media-type",
        default="text/markdown",
        help="media type for the admitted verbatim Worker body",
    )

    commands.add_parser(
        "controller-status",
        help="read the durable earliest-event and dispatch state without advancing",
    )

    schedule = commands.add_parser(
        "controller-schedule-event",
        help="persist one bounded controller event; performs no external wake itself",
    )
    schedule.add_argument("event_id")
    schedule.add_argument(
        "event_type",
        choices=(
            "NEXT_SLOT",
            "OUTCOME_DUE",
            "WORKER_HARD_STOP",
            "REVIEW_DEADLINE",
        ),
    )
    schedule.add_argument("due_at")
    schedule.add_argument("--cycle-id")

    wake_ack = commands.add_parser(
        "controller-ack-wake",
        help="record an external scheduler acknowledgement for one durable event",
    )
    wake_ack.add_argument("event_id")
    wake_ack.add_argument("scheduler_ref")
    wake_ack.add_argument("scheduled_for")

    resolve = commands.add_parser(
        "controller-resolve-event",
        help="resolve one event only after its idempotent controller action completed",
    )
    resolve.add_argument("event_id")

    prepare = commands.add_parser(
        "controller-prepare-worker",
        help="bind one existing Daily, Decision or Review Worker task before spawn",
    )
    prepare.add_argument("cycle_id")
    prepare.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )
    prepare.add_argument("--next-slot-at")

    spawn = commands.add_parser(
        "controller-mark-worker-spawn-requested",
        help="persist spawn intent before asking an external Worker scheduler",
    )
    spawn.add_argument("cycle_id")
    spawn.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )
    spawn.add_argument("dispatch_id")

    spawn_ack = commands.add_parser(
        "controller-ack-worker-spawn",
        help="mark DISPATCHED only after the external scheduler returns an acknowledgement",
    )
    spawn_ack.add_argument("cycle_id")
    spawn_ack.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )
    spawn_ack.add_argument("dispatch_id")
    spawn_ack.add_argument("execution_ref")

    complete = commands.add_parser(
        "controller-complete-worker",
        help="bind one timely Worker output and release the active dispatch lane",
    )
    complete.add_argument("cycle_id")
    complete.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )
    complete.add_argument("dispatch_id")
    complete.add_argument("output_sha256")

    recover = commands.add_parser(
        "controller-recover-worker",
        help="inspect the durable recovery action for one interrupted Worker dispatch",
    )
    recover.add_argument("cycle_id")
    recover.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )

    expire_worker = commands.add_parser(
        "controller-expire-worker",
        help="expire an overdue Worker with its fixed kind-owned reason",
    )
    expire_worker.add_argument("cycle_id")
    expire_worker.add_argument(
        "worker_id", choices=("daily-deep-v1", "decision-v1", "review-v1")
    )

    expire = commands.add_parser(
        "controller-expire-decision",
        help="close an overdue INPUT_SEALED decision with the fixed typed reason",
    )
    expire.add_argument("cycle_id")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    expected_identity = (
        V332_THEORY_IDENTITY
        if args.theory_version == "3.3.2"
        else CURRENT_THEORY_IDENTITY
    )
    theory_package = args.theory_package
    if theory_package is None and expected_identity == V332_THEORY_IDENTITY:
        theory_package = _DEFAULT_V332_THEORY_PACKAGE
    if args.command == "initialize-run":
        if expected_identity != V332_THEORY_IDENTITY:
            raise ValueError("initialize-run is available only for V3.3.2")
        if args.allow_public_collection:
            raise ValueError("initialize-run does not collect public data")
        policy_path = args.policy_file
        if policy_path.is_symlink() or not policy_path.is_file():
            raise ValueError("experiment policy file is not a safe regular file")
        raw = policy_path.read_bytes()
        value = loads_json_strict(raw)
        if canonical_bytes(value) + b"\n" != raw:
            raise ValueError("experiment policy file must be canonical JSON with newline")
        policy = ExperimentPolicyV1.from_dict(value)
        manifest = initialize_v332_run(
            args.runtime_root,
            theory_package=theory_package,
            experiment_policy=policy,
        )
        _write(
            {
                "run_manifest": manifest.to_dict(),
                "run_manifest_identity_sha256": manifest.identity_sha256,
                "experiment_policy_sha256": policy.policy_sha256,
            }
        )
        return 0
    runtime = build_market_cycle_runtime(
        runtime_root=args.runtime_root,
        theory_package=theory_package,
        expected_theory_identity=expected_identity,
        allow_public_collection=args.allow_public_collection,
    )
    if args.command == "create":
        requested_at = SystemUTCMonotonicClock()()
        instrument = args.instrument or (
            HYPE_OKX_INSTRUMENT_ID
            if expected_identity == V332_THEORY_IDENTITY
            else "BTC-USDT-SWAP"
        )
        data_profile = args.data_profile or (
            HYPE_OKX_DATA_PROFILE.market_data_profile
            if expected_identity == V332_THEORY_IDENTITY
            else "BASELINE_PRICE"
        )
        contract_identity = (
            args.contract_identity or runtime.run_manifest.market_contract_identity
        )
        state = runtime.service.create(
            CycleRequest(
                request_id=f"{args.cycle_id}.request",
                cycle_id=args.cycle_id,
                requested_at=requested_at,
                venue_id="OKX",
                instrument_id=instrument,
                contract_identity=contract_identity,
                analysis_profile=args.analysis_profile,
                data_profile=data_profile,
                outcome_horizon_seconds=args.horizon_seconds,
                outcome_tolerance_seconds=args.tolerance_seconds,
                lawful_actions=LAWFUL_REFERENCE_ACTIONS,
                theory_identity=runtime.identity,
            )
        )
        _write(state.to_dict())
        return 0
    if args.command == "next":
        result = runtime.service.run_next(args.cycle_id)
        _write(
            {
                "changed": result.changed,
                "pending_reason": result.pending_reason,
                "pending_ref": result.pending_ref,
                "state": result.state.to_dict(),
            }
        )
        return 0
    if args.command == "status":
        _write(runtime.service.status(args.cycle_id).to_dict())
        return 0
    if args.command == "evaluate-operational":
        if expected_identity != V332_THEORY_IDENTITY:
            raise ValueError("operational evaluation is available only for V3.3.2")
        package = FileOperationalEvaluationStore(runtime).evaluate_and_seal(
            cycle_id=args.cycle_id,
            evaluation_id=(
                args.evaluation_id or f"{args.cycle_id}.e0-operational-evaluation"
            ),
            evidence_policy=EvidencePolicy(
                policy_id=V332_EVIDENCE_POLICY_ID,
                theory_revision=V332_THEORY_REVISION,
            ),
        )
        _write(package)
        return 0
    if args.command == "agent-request":
        runtime.service.verify_cycle_read(args.cycle_id)
        request = runtime.mailbox.request(args.cycle_id)
        if request is None:
            raise ValueError("agent request does not exist")
        _write(request)
        return 0
    if args.command == "agent-review-request":
        runtime.service.verify_cycle_read(args.cycle_id)
        request = runtime.mailbox.review_request(args.cycle_id)
        if request is None:
            raise ValueError("agent review request does not exist")
        _write(request)
        return 0
    if args.command == "deliver":
        status = runtime.service.deliver_agent_decision(
            args.cycle_id,
            args.decision_file.read_bytes(),
            media_type=args.media_type,
        )
        _write({"cycle_id": args.cycle_id, "delivery_status": status})
        return 0
    if args.command == "deliver-review":
        status = runtime.service.deliver_agent_review(
            args.cycle_id,
            args.review_file.read_bytes(),
            media_type=args.media_type,
        )
        _write({"cycle_id": args.cycle_id, "delivery_status": status})
        return 0
    if args.command == "deliver-worker-result":
        _write(
            runtime.service.deliver_worker_result(
                args.cycle_id,
                args.worker_id,
                media_type=args.media_type,
            )
        )
        return 0
    if args.command == "controller-status":
        _write(runtime.service.controller_status())
        return 0
    if args.command == "controller-schedule-event":
        _write(
            runtime.service.controller_schedule_event(
                args.event_id,
                args.event_type,
                args.due_at,
                cycle_id=args.cycle_id,
            )
        )
        return 0
    if args.command == "controller-ack-wake":
        _write(
            runtime.service.controller_acknowledge_wake(
                args.event_id, args.scheduler_ref, args.scheduled_for
            )
        )
        return 0
    if args.command == "controller-resolve-event":
        _write(runtime.service.controller_resolve_event(args.event_id))
        return 0
    if args.command == "controller-prepare-worker":
        _write(
            runtime.service.controller_prepare_worker(
                args.cycle_id,
                args.worker_id,
                next_slot_at=args.next_slot_at,
            )
        )
        return 0
    if args.command == "controller-mark-worker-spawn-requested":
        _write(
            runtime.service.controller_mark_worker_spawn_requested(
                args.cycle_id, args.worker_id, args.dispatch_id
            )
        )
        return 0
    if args.command == "controller-ack-worker-spawn":
        _write(
            runtime.service.controller_acknowledge_worker_spawn(
                args.cycle_id,
                args.worker_id,
                args.dispatch_id,
                args.execution_ref,
            )
        )
        return 0
    if args.command == "controller-complete-worker":
        _write(
            runtime.service.controller_complete_worker(
                args.cycle_id,
                args.worker_id,
                args.dispatch_id,
                args.output_sha256,
            )
        )
        return 0
    if args.command == "controller-recover-worker":
        _write(
            runtime.service.controller_recover_worker(
                args.cycle_id, args.worker_id
            )
        )
        return 0
    if args.command == "controller-expire-worker":
        _write(
            runtime.service.controller_expire_worker(
                args.cycle_id, args.worker_id
            )
        )
        return 0
    if args.command == "controller-expire-decision":
        result = runtime.service.controller_expire_agent_decision(
            args.cycle_id, CONTROLLER_DECISION_DEADLINE_EXPIRED
        )
        _write(
            {
                "changed": result.changed,
                "pending_reason": result.pending_reason,
                "pending_ref": result.pending_ref,
                "state": result.state.to_dict(),
            }
        )
        return 0
    raise AssertionError("unreachable command")


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main"]
