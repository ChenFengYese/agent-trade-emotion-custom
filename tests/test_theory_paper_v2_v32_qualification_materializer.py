from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import inspect
import json
import os
import shutil
import unittest
from unittest.mock import Mock, patch

from tests import test_theory_paper_v2_v32_agent_semantic_compiler as semantic_fixture
from tests import test_theory_paper_v2_v32_current_research_authority as authority_fixture
from tests import test_theory_paper_v2_v32_public_source_collector as source_fixture
from tests.test_theory_paper_v2_v32_actual_capability_qualification import (
    SequenceClock,
)
from trade_system.theory_paper_v2.application.v32_agent_semantic_compiler import (
    build_v32_proposal_semantic_output_v1,
    build_v32_selection_semantic_output_v1,
    canonical_v32_agent_semantic_json_v1,
)
from trade_system.theory_paper_v2.domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.domain.governance.v32_qualification_identity import (
    FAILED_V32_FUNDING_TIME_QUALIFICATION_RUN_ID,
    FAILED_V32_FUNDING_TIME_TARGET_RUN_ID,
    FAILED_V32_OPENAPI_ROUTE_QUALIFICATION_RUN_ID,
    FAILED_V32_OPENAPI_ROUTE_TARGET_RUN_ID,
    FAILED_V32_QUALIFICATION_RUN_ID,
    FAILED_V32_PUBLIC_SOURCE_QUALIFICATION_RUN_ID,
    FAILED_V32_PUBLIC_SOURCE_TARGET_RUN_ID,
    FAILED_V32_TARGET_RUN_ID,
)
from trade_system.theory_paper_v2.domain.v32_agent_lifecycle import (
    AGENT_INPUT_CONTEXT_DIGEST_FIELD,
    V32_QUALIFICATION_CONTEXT_PROFILE,
)
from trade_system.theory_paper_v2.domain.v32_current_root_agent_mailbox import (
    REQUEST_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.domain.v32_cycle_source_admission import (
    build_v32_active_authority_projection,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_actual_capability_attempt_ports import (
    V32ActualCapabilityAttemptAdapterError,
    V32CurrentCodexQualificationAttemptPort,
    V32PublicSourceQualificationAttemptPort,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_actual_capability_replay import (
    LocalV32ActualCapabilityEvidenceStore,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_qualification_materializer import (
    LocalV32QualificationMaterialStore,
    LocalV32QualificationMaterializer,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_qualification_monitor_probe_store import (
    LocalV32QualificationMonitorProbeStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
)
from trade_system.theory_paper_v2.infrastructure.v32_okx_public_outcome_adapter import (
    OKX_V32_MARK_PRICE_URL,
)
from trade_system.theory_paper_v2.infrastructure.v32_cycle_source_admission_store import (
    LocalV32CycleSourceAdmissionStore,
)
from trade_system.theory_paper_v2.presentation import (
    v32_qualification_composition as qualification_composition,
)


def iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class StepClock:
    def __init__(self, current: datetime) -> None:
        self.current = current
        self.queued: list[datetime] = []

    def __call__(self) -> str:
        if self.queued:
            value = self.queued.pop(0)
        else:
            value = self.current
            self.current += timedelta(seconds=1)
        return iso(value)


class PublicMarkCapture:
    def __init__(self, clock: StepClock) -> None:
        self.clock = clock
        self.calls = 0

    def capture_public_mark(self, *, attempt, requested_at):
        self.calls += 1
        requested = datetime.fromisoformat(requested_at.replace("Z", "+00:00"))
        received = max(self.clock.current, requested + timedelta(seconds=1))
        self.clock.current = received + timedelta(seconds=1)
        provider = received - timedelta(seconds=1)
        raw = json.dumps(
            {
                "code": "0",
                "msg": "",
                "data": [{
                    "instType": "SWAP",
                    "instId": "BTC-USDT-SWAP",
                    "markPx": "60020.1",
                    "ts": str(int(provider.timestamp() * 1000)),
                }],
            },
            separators=(",", ":"),
        ).encode()
        return {
            "transport_status": "RESPONSE_CAPTURED",
            "source_request_id": attempt["source_request_id"],
            "received_at": iso(received),
            "captured_at": iso(self.clock.current),
            "final_url": OKX_V32_MARK_PRICE_URL,
            "http_status": 200,
            "raw_payload": raw,
        }


def normalized_binding(binding: dict) -> dict:
    return {
        "relative_ref": binding["path"],
        "schema_id": binding["schema_id"],
        "digest_field": binding["digest_field"],
        "semantic_digest": binding["semantic_digest"],
        "physical_sha256": binding["physical_sha256"],
    }


LEGACY_FAILED_RUNTIME_ROOT = ".runtime/v32/qualification"


def tree_fingerprint(root: Path) -> tuple[tuple[str, str, str], ...]:
    """Hash a whole tree without following links or normalizing its paths."""

    if not root.exists() and not root.is_symlink():
        return ()
    rows: list[tuple[str, str, str]] = []
    for current, directories, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in sorted((*directories, *files)):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                rows.append((relative, "SYMLINK", os.readlink(path)))
            elif path.is_dir():
                rows.append((relative, "DIRECTORY", ""))
            else:
                rows.append(
                    (
                        relative,
                        "FILE",
                        hashlib.sha256(path.read_bytes()).hexdigest(),
                    )
                )
    return tuple(rows)


class V32QualificationMaterializerEndToEndTests(unittest.TestCase):
    def test_formal_production_api_signatures_expose_no_runtime_injection(self):
        expected = {
            qualification_composition.prepare_v32_qualification_from_committed_workspace_v1: (
                "target_run_id",
                "qualification_run_id",
            ),
            qualification_composition.advance_v32_qualification_once_v1: (
                "target_run_id",
                "qualification_run_id",
            ),
            qualification_composition.read_and_claim_v32_qualification_agent_request_v1: (
                "target_run_id",
                "qualification_run_id",
            ),
            qualification_composition.submit_v32_qualification_agent_delivery_v1: (
                "target_run_id",
                "qualification_run_id",
                "stage",
                "expected_request_digest",
                "payload_utf8",
            ),
            qualification_composition.finalize_v32_target_authority_from_completed_qualification_v1: (
                "target_run_id",
                "qualification_run_id",
            ),
        }
        forbidden = {
            "project_root",
            "runtime_root_relative_ref",
            "controller_store",
            "clock",
            "capability_verifiers",
            "qualification_authority_binding",
            "qualification_receipt_binding",
        }
        for function, names in expected.items():
            with self.subTest(function=function.__name__):
                signature = inspect.signature(function)
                self.assertEqual(names, tuple(signature.parameters))
                self.assertFalse(forbidden.intersection(signature.parameters))
                self.assertTrue(
                    all(
                        parameter.kind is inspect.Parameter.KEYWORD_ONLY
                        and parameter.default is inspect.Parameter.empty
                        for parameter in signature.parameters.values()
                    )
                )

    def test_production_run_ids_cannot_inject_or_reuse_runtime_paths(self):
        invalid = (
            "../qualification",
            "v32/qualification",
            "V32-QUALIFICATION",
            "v32 qualification",
            ".runtime",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaisesRegex(
                qualification_composition.V32QualificationCompositionError,
                "RUN_ID_INVALID",
            ):
                qualification_composition._ids(
                    "v32-production-api-target", value
                )
        first = qualification_composition._runtime_paths(
            "v32-qualification-one"
        )
        second = qualification_composition._runtime_paths(
            "v32-qualification-two"
        )
        self.assertNotEqual(first["root"], second["root"])
        self.assertTrue(first["root"].startswith(".runtime/v32/qualifications/"))
        for target, qualification in (
            (FAILED_V32_TARGET_RUN_ID, "v32-new-qualification"),
            ("v32-new-target", FAILED_V32_QUALIFICATION_RUN_ID),
            (FAILED_V32_QUALIFICATION_RUN_ID, "v32-new-qualification"),
            (
                FAILED_V32_PUBLIC_SOURCE_TARGET_RUN_ID,
                "v32-new-qualification",
            ),
            (
                "v32-new-target",
                FAILED_V32_PUBLIC_SOURCE_QUALIFICATION_RUN_ID,
            ),
            (
                FAILED_V32_PUBLIC_SOURCE_QUALIFICATION_RUN_ID,
                "v32-new-qualification",
            ),
            (
                FAILED_V32_OPENAPI_ROUTE_TARGET_RUN_ID,
                "v32-new-qualification",
            ),
            (
                "v32-new-target",
                FAILED_V32_OPENAPI_ROUTE_QUALIFICATION_RUN_ID,
            ),
            (
                FAILED_V32_OPENAPI_ROUTE_QUALIFICATION_RUN_ID,
                "v32-new-qualification",
            ),
            (
                FAILED_V32_FUNDING_TIME_TARGET_RUN_ID,
                "v32-new-qualification",
            ),
            (
                "v32-new-target",
                FAILED_V32_FUNDING_TIME_QUALIFICATION_RUN_ID,
            ),
            (
                FAILED_V32_FUNDING_TIME_QUALIFICATION_RUN_ID,
                "v32-new-qualification",
            ),
        ):
            with self.subTest(
                target=target, qualification=qualification
            ), self.assertRaisesRegex(
                qualification_composition.V32QualificationCompositionError,
                "RUN_ID_TOMBSTONED",
            ):
                qualification_composition._ids(target, qualification)

    def test_finalize_reentry_reuses_sealed_phase_times_without_new_clock(self):
        target = "v32-target-reentry"
        qualification = "v32-qualification-reentry"
        authority_binding = {
            "path": "runtime/qualification/authority.json",
            "schema_id": "authority",
            "digest_field": "authority_digest",
            "semantic_digest": "a" * 64,
            "physical_sha256": "b" * 64,
        }
        receipt_binding = {
            "path": "runtime/qualification-receipt.json",
            "schema_id": "qualification-receipt",
            "digest_field": "qualification_receipt_digest",
            "semantic_digest": "c" * 64,
            "physical_sha256": "d" * 64,
        }
        paths = {"root": "runtime", "controller": "runtime/controller"}
        controller_document = {
            "status": "COMPLETE",
            "qualification_run_id": qualification,
            "target_run_id": target,
            "qualification_authority_binding": authority_binding,
            "qualification_receipt_binding": receipt_binding,
        }
        sealed_times = {
            "retired_at": "2026-08-07T00:09:00Z",
            "target_gate_evaluated_at": "2026-08-07T00:10:00Z",
            "target_phase_evaluated_at": "2026-08-07T00:10:00Z",
            "target_authorization_issued_at": "2026-08-07T00:11:00Z",
            "target_authority_recorded_at": "2026-08-07T00:12:00Z",
        }
        controller = Mock()
        controller.load.return_value = controller_document
        expected = {"status": "TARGET_AUTHORITY_READY"}
        with patch.object(
            qualification_composition,
            "_ids",
            return_value=(target, qualification),
        ), patch.object(
            qualification_composition,
            "_load_authority",
            return_value=({}, authority_binding, {}, paths),
        ), patch.object(
            qualification_composition,
            "LocalV32ActualCapabilityQualificationControllerStore",
            return_value=controller,
        ), patch.object(
            qualification_composition,
            "load_v32_target_finalization_phase_times_if_started",
            return_value=sealed_times,
        ), patch.object(
            qualification_composition,
            "build_v32_system_clock_v1",
            side_effect=AssertionError("reentry must not allocate a new clock"),
        ), patch.object(
            qualification_composition,
            "finalize_v32_target_authority",
            return_value=expected,
        ) as finalize, patch.object(
            qualification_composition,
            "_assert_namespace",
            return_value=paths,
        ):
            result = qualification_composition.finalize_v32_target_authority_from_completed_qualification_v1(
                target_run_id=target,
                qualification_run_id=qualification,
            )
        self.assertEqual(expected, result)
        self.assertEqual(sealed_times, finalize.call_args.kwargs["phase_times"])

    def test_materializer_revalidates_each_generated_time_at_and_after_hard_boundary(self):
        packet = semantic_fixture.lifecycle_fixture._proposal_packet(
            profile=V32_QUALIFICATION_CONTEXT_PROFILE
        )
        authority = packet["authority_document"]
        with TemporaryDirectory() as folder:
            project = Path(folder)
            evidence = LocalV32ActualCapabilityEvidenceStore(project, "evidence")
            reserved = evidence.reserve_attempt(
                capability="CURRENT_CODEX",
                qualification_run_id=authority["run_id"],
                target_run_id=authority["target_run_id"],
                qualification_authority_digest=authority[AUTHORITY_DIGEST_FIELD],
                reserved_at="2026-08-07T00:15:00Z",
            )["reservation"]
            clock = StepClock(datetime(2026, 8, 7, 0, 26, tzinfo=UTC))
            materializer = object.__new__(LocalV32QualificationMaterializer)
            materializer.authority = authority
            materializer.current_codex_attempt_reservation = reserved
            materializer.clock = clock
            self.assertEqual(
                materializer._current_codex_time(), "2026-08-07T00:26:00Z"
            )
            with self.assertRaisesRegex(
                V32ActualCapabilityAttemptAdapterError, "ATTEMPT_EXPIRED"
            ):
                materializer._current_codex_time()

    def test_public_replay_two_external_agent_stages_final_plan_and_dedicated_probe(self):
        with TemporaryDirectory() as folder:
            project = Path(folder)
            fixture = authority_fixture.build_fixture(project)
            authority = fixture["qualification_authority"]
            authority_binding = fixture["qualification_authority_binding"]
            contract = fixture["contract"]
            projection = build_v32_active_authority_projection(
                run_id=authority["run_id"],
                recorded_at=authority["recorded_at"],
                experiment_contract_digest=fixture["contract_binding"][
                    "semantic_digest"
                ],
                governing_authority_binding=normalized_binding(authority_binding),
            )
            evidence = LocalV32ActualCapabilityEvidenceStore(project, "runtime/evidence")
            public_reservation = evidence.reserve_attempt(
                capability="PUBLIC_SOURCE",
                qualification_run_id=authority["run_id"],
                target_run_id=authority["target_run_id"],
                qualification_authority_digest=authority[AUTHORITY_DIGEST_FIELD],
                reserved_at="2026-08-07T00:13:59Z",
            )
            source_root = "runtime/public-source"
            admitted_root = "runtime/admitted-source"
            source_id = f"{authority['run_id']}:public-source"
            base = datetime(2026, 8, 7, 0, 14, tzinfo=UTC)
            source_times = [
                iso(base + timedelta(seconds=value))
                for value in (1, 2, 4, 5, 6, 7)
            ]
            with patch.object(source_fixture, "BASE", base), patch.object(
                source_fixture,
                "SERVER_MS",
                int((base + timedelta(seconds=3)).timestamp() * 1000),
            ):
                transport = source_fixture.BundleTransport(source_fixture.raw_bundle())
                public = V32PublicSourceQualificationAttemptPort(
                    project_root=project,
                    evidence_store=evidence,
                    source_store_root=source_root,
                    run_store_root=admitted_root,
                    source_qualification_id=source_id,
                    active_authority_projection=projection,
                    transport=transport,
                    clock=SequenceClock(source_times),
                ).advance_once(
                    qualification_authority=authority,
                    reservation=public_reservation["reservation"],
                    reservation_binding=public_reservation["reservation_binding"],
                    resume_token=None,
                    resume_requested_at=None,
                )
            self.assertEqual(public["status"], "COMPLETE")
            self.assertEqual(transport.calls, 1)

            current_reservation = evidence.reserve_attempt(
                capability="CURRENT_CODEX",
                qualification_run_id=authority["run_id"],
                target_run_id=authority["target_run_id"],
                qualification_authority_digest=authority[AUTHORITY_DIGEST_FIELD],
                reserved_at="2026-08-07T00:14:10Z",
            )
            clock = StepClock(datetime(2026, 8, 7, 0, 14, 11, tzinfo=UTC))
            capture = PublicMarkCapture(clock)
            mailbox = LocalV32CurrentRootAgentMailbox(project / "runtime/mailbox")
            probe = LocalV32QualificationMonitorProbeStore(
                project / "runtime/probe", capture_port=capture, clock=clock
            )
            material_store = LocalV32QualificationMaterialStore(
                project, "runtime/material"
            )
            materializer = LocalV32QualificationMaterializer(
                project_root=project,
                authority_root_relative_ref=authority_fixture.AUTHORITY_ROOT,
                material_store=material_store,
                source_store=LocalV32CycleSourceAdmissionStore(project / source_root),
                admitted_source_store=LocalV32CycleSourceAdmissionStore(
                    project / admitted_root
                ),
                mailbox=mailbox,
                probe_store=probe,
                qualification_authority=authority,
                qualification_authority_binding=authority_binding,
                current_codex_attempt_reservation=current_reservation["reservation"],
                active_authority_projection=projection,
                source_qualification_id=source_id,
                clock=clock,
            )

            boundaries: list[str] = []
            while True:
                result = materializer.advance_once()
                boundaries.append(result["boundary_kind"])
                if result["status"] == "AWAITING_AGENT":
                    break
                self.assertTrue(result["state_changed"])
            self.assertEqual(
                mailbox.next_pending_request(
                    run_id=authority["run_id"], cycle_index=1
                )["stage"],
                "PROPOSAL",
            )

            checkpoint = mailbox.load_checkpoint(
                run_id=authority["run_id"], cycle_index=1
            )
            claim = mailbox.claim_request(
                run_id=authority["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=checkpoint[
                    "current_root_agent_mailbox_checkpoint_digest"
                ],
                claimed_at=clock(),
            )
            proposal_chain = mailbox.load_stage_chain(
                run_id=authority["run_id"], cycle_index=1, stage="PROPOSAL"
            )
            proposal_context = claim["request"]["agent_input_context"]
            proposal_packet = proposal_chain["canonical_packet_original"]
            actual_chain = {
                "graph_registry": material_store.load("support_graph_registry"),
                "pit_registry": material_store.load("support_pit_registry"),
                "analysis_bundle": material_store.load(
                    "public_market_analysis_bundle"
                ),
            }
            with patch.object(
                semantic_fixture.lifecycle_fixture,
                "_formal_market_chain",
                return_value=actual_chain,
            ):
                dynamic = semantic_fixture._market_bound_dynamic_state(
                    proposal_packet
                )
            with patch.object(
                semantic_fixture.action_fixture,
                "REENTRY_BUDGET_ID",
                f"instrument-churn::{authority['run_id']}::BTC-USDT-SWAP",
            ):
                variants = semantic_fixture._plan_variants(dynamic)
            proposal_output = build_v32_proposal_semantic_output_v1(
                proposal_input_context=proposal_context,
                current_dynamic_research_state=dynamic,
                reference_context="FLAT_RESEARCH_INTENT",
                risk_arithmetic=semantic_fixture._risk_arithmetic(),
                candidate_rows=semantic_fixture._candidate_rows(
                    variants[0]["dynamic_action_plan"]
                ),
                sealed_plan_variants=variants,
                proposal_lossless_context_package=proposal_chain[
                    "lossless_context_package"
                ],
            )
            checkpoint = mailbox.load_checkpoint(
                run_id=authority["run_id"], cycle_index=1
            )
            mailbox.submit_delivery(
                run_id=authority["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=checkpoint[
                    "current_root_agent_mailbox_checkpoint_digest"
                ],
                delivered_at=clock(),
                payload_utf8=canonical_v32_agent_semantic_json_v1(proposal_output),
            )

            while True:
                result = materializer.advance_once()
                boundaries.append(result["boundary_kind"])
                if result["status"] == "AWAITING_AGENT":
                    break
                self.assertTrue(result["state_changed"])
            pending = mailbox.next_pending_request(
                run_id=authority["run_id"], cycle_index=1
            )
            self.assertEqual(pending["stage"], "SELECTION")
            checkpoint = mailbox.load_checkpoint(
                run_id=authority["run_id"], cycle_index=1
            )
            claim = mailbox.claim_request(
                run_id=authority["run_id"],
                cycle_index=1,
                stage="SELECTION",
                expected_checkpoint_digest=checkpoint[
                    "current_root_agent_mailbox_checkpoint_digest"
                ],
                claimed_at=clock(),
            )
            selection_chain = mailbox.load_stage_chain(
                run_id=authority["run_id"], cycle_index=1, stage="SELECTION"
            )
            selection_output = build_v32_selection_semantic_output_v1(
                selection_input_context=claim["request"]["agent_input_context"],
                selected_candidate_id="open-short",
                selection_lossless_context_package=selection_chain[
                    "lossless_context_package"
                ],
                proposal_lossless_context_package=proposal_chain[
                    "lossless_context_package"
                ],
            )
            checkpoint = mailbox.load_checkpoint(
                run_id=authority["run_id"], cycle_index=1
            )
            mailbox.submit_delivery(
                run_id=authority["run_id"],
                cycle_index=1,
                stage="SELECTION",
                expected_checkpoint_digest=checkpoint[
                    "current_root_agent_mailbox_checkpoint_digest"
                ],
                delivered_at=clock(),
                payload_utf8=canonical_v32_agent_semantic_json_v1(selection_output),
            )

            while True:
                result = materializer.advance_once()
                boundaries.append(result["boundary_kind"])
                if result["status"] == "READY":
                    break
                self.assertTrue(result["state_changed"])
            plan = material_store.load("action_plan")
            self.assertEqual(plan["selected_candidate_id"], "open-short")
            self.assertEqual(
                proposal_context["context_profile"],
                V32_QUALIFICATION_CONTEXT_PROFILE,
            )
            self.assertEqual(
                probe.load_prefix()["schedule"]["outcome_schedule_count"], 0
            )
            self.assertEqual(probe.advance_once()["status"], "NOT_DUE")
            self.assertEqual(capture.calls, 0)

            current = V32CurrentCodexQualificationAttemptPort(
                project_root=project,
                evidence_store=evidence,
                mailbox_store_root="runtime/mailbox",
                clock=clock,
            ).advance_once(
                qualification_authority=authority,
                reservation=current_reservation["reservation"],
                reservation_binding=current_reservation["reservation_binding"],
                resume_token=None,
                resume_requested_at=None,
            )
            self.assertEqual(current["status"], "COMPLETE")
            self.assertIn("QUALIFICATION_PROPOSAL_ENQUEUED", boundaries)
            self.assertIn("QUALIFICATION_SELECTION_ENQUEUED", boundaries)
            self.assertIn(
                "QUALIFICATION_MONITOR_PROBE_SCHEDULED", boundaries
            )

    def test_five_fixed_production_apis_reach_target_authority_without_surface_injection(self):
        with TemporaryDirectory() as folder:
            project = Path(folder)
            production_fixture = authority_fixture.build_fixture(project)
            shutil.rmtree(project / authority_fixture.AUTHORITY_ROOT)
            current_pointer = project / "config/theory_paper_v32.current_research_authority.v1.json"
            if current_pointer.exists():
                current_pointer.unlink()
            (project / ".gitignore").write_text(
                ".runtime/v32/qualification/\n"
                ".runtime/v32/qualifications/\n"
                "config/theory_paper_v32.current_research_authority.v1.json\n",
                encoding="utf-8",
            )
            authority_fixture.git(project, "add", ".")
            authority_fixture.git(project, "commit", "-m", "qualification production fixture")
            legacy_marker = (
                project
                / LEGACY_FAILED_RUNTIME_ROOT
                / "controller/checkpoints/terminal-failed-closed.json"
            )
            legacy_marker.parent.mkdir(parents=True, exist_ok=True)
            legacy_bytes = b'{"historical":"FAILED_CLOSED","retry":false}\n'
            legacy_marker.write_bytes(legacy_bytes)
            legacy_auxiliary = legacy_marker.parent.parent / "receipts/failure.json"
            legacy_auxiliary.parent.mkdir(parents=True, exist_ok=True)
            legacy_auxiliary.write_bytes(b'{"receipt":"permanent"}\n')
            legacy_raw = legacy_marker.parent.parent / "raw/provider.bin"
            legacy_raw.parent.mkdir(parents=True, exist_ok=True)
            legacy_raw.write_bytes(b"frozen-old-runtime\x00\x01")
            legacy_root = project / LEGACY_FAILED_RUNTIME_ROOT
            legacy_before = tree_fingerprint(legacy_root)
            target_run = "v32-production-api-target"
            qualification_run = "v32-production-api-qualification"
            runtime_paths = qualification_composition._runtime_paths(
                qualification_run
            )
            clock = StepClock(datetime(2026, 8, 7, 0, 0, tzinfo=UTC))
            base = datetime(2026, 8, 7, 0, 1, tzinfo=UTC)
            with patch.object(source_fixture, "BASE", base), patch.object(
                source_fixture,
                "SERVER_MS",
                int((base + timedelta(seconds=3)).timestamp() * 1000),
            ):
                transport = source_fixture.BundleTransport(source_fixture.raw_bundle())
            capture = PublicMarkCapture(clock)
            with patch.object(
                qualification_composition, "PROJECT_ROOT", project
            ), patch.object(
                qualification_composition,
                "build_v32_system_clock_v1",
                return_value=clock,
            ), patch.object(
                qualification_composition,
                "V32OkxPublicBundleTransport",
                return_value=transport,
            ), patch.object(
                qualification_composition,
                "V32OkxPublicMarkCaptureAdapter",
                return_value=capture,
            ), patch(
                "trade_system.theory_paper_v2.infrastructure.authority.v32_current_research.load_v31_active_authorization_chain",
                return_value=production_fixture["legacy_chain"],
            ), patch(
                "trade_system.theory_paper_v2.infrastructure.authority.v32_current_research.load_v311_legacy_failure_evidence_v2",
                return_value=production_fixture["legacy_failure"],
            ):
                prepared = qualification_composition.prepare_v32_qualification_from_committed_workspace_v1(
                    target_run_id=target_run,
                    qualification_run_id=qualification_run,
                )
                self.assertEqual(
                    prepared["qualification_authority"]["outcome_schedules"], 0
                )
                self.assertEqual(
                    prepared["qualification_authority"][
                        "qualification_monitor_probes"
                    ],
                    1,
                )
                self.assertTrue(
                    (
                        project
                        / runtime_paths["root"]
                        / "qualification/authority.json"
                    ).is_file()
                )
                self.assertEqual(legacy_bytes, legacy_marker.read_bytes())
                self.assertEqual(
                    qualification_run,
                    prepared["qualification_authority"]["run_id"],
                )
                environment_profile = json.loads(
                    (
                        project
                        / runtime_paths["root"]
                        / "support/revision/environment.json"
                    ).read_text(encoding="utf-8")
                )
                self.assertEqual(
                    [
                        qualification_composition.V32_PUBLIC_HTTPS_ROUTE_POLICY_ID
                    ],
                    [
                        row["adapter_id"]
                        for row in environment_profile["localization_adapters"]
                    ],
                )
                clock.queued = [
                    base - timedelta(seconds=2),
                    base - timedelta(seconds=1),
                    *(base + timedelta(seconds=value) for value in (1, 2, 4, 5, 6, 7)),
                ]
                clock.current = base + timedelta(seconds=8)
                boundaries: list[str] = []
                controller_revisions: list[int] = []

                def advance_until_agent(stage: str) -> dict:
                    for _ in range(80):
                        result = qualification_composition.advance_v32_qualification_once_v1(
                            target_run_id=target_run,
                            qualification_run_id=qualification_run,
                        )
                        boundaries.append(result["boundary_kind"])
                        revision = result["checkpoint"]["revision"]
                        if controller_revisions:
                            self.assertIn(
                                revision - controller_revisions[-1], (0, 1)
                            )
                        controller_revisions.append(revision)
                        if result["runtime_status"] == "FAILED_CLOSED":
                            self.fail(
                                f"qualification failed: {result['checkpoint']['failure_code']} {boundaries}"
                            )
                        if result.get("material", {}).get("status") == "AWAITING_AGENT":
                            claimed = qualification_composition.read_and_claim_v32_qualification_agent_request_v1(
                                target_run_id=target_run,
                                qualification_run_id=qualification_run,
                            )
                            self.assertEqual(
                                claimed["request"]["agent_input_context"]["agent_stage"],
                                stage,
                            )
                            return claimed
                    self.fail(f"{stage} request not reached: {boundaries[-12:]}")

                proposal_claim = advance_until_agent("PROPOSAL")
                proposal_input = proposal_claim["request"]["agent_input_context"]
                proposal_materials = proposal_claim["input_materials"]
                proposal_packet = proposal_materials["canonical_packet_original"]
                material_store = LocalV32QualificationMaterialStore(
                    project, runtime_paths["material"]
                )
                actual_chain = {
                    "graph_registry": material_store.load("support_graph_registry"),
                    "pit_registry": material_store.load("support_pit_registry"),
                    "analysis_bundle": material_store.load(
                        "public_market_analysis_bundle"
                    ),
                }
                with patch.object(
                    semantic_fixture.lifecycle_fixture,
                    "_formal_market_chain",
                    return_value=actual_chain,
                ):
                    dynamic = semantic_fixture._market_bound_dynamic_state(
                        proposal_packet
                    )
                with patch.object(
                    semantic_fixture.action_fixture,
                    "REENTRY_BUDGET_ID",
                    f"instrument-churn::{qualification_run}::BTC-USDT-SWAP",
                ):
                    variants = semantic_fixture._plan_variants(dynamic)
                proposal_output = build_v32_proposal_semantic_output_v1(
                    proposal_input_context=proposal_input,
                    current_dynamic_research_state=dynamic,
                    reference_context="FLAT_RESEARCH_INTENT",
                    risk_arithmetic=semantic_fixture._risk_arithmetic(),
                    candidate_rows=semantic_fixture._candidate_rows(
                        variants[0]["dynamic_action_plan"]
                    ),
                    sealed_plan_variants=variants,
                    proposal_lossless_context_package=proposal_materials[
                        "lossless_context_package"
                    ],
                )
                qualification_composition.submit_v32_qualification_agent_delivery_v1(
                    target_run_id=target_run,
                    qualification_run_id=qualification_run,
                    stage="PROPOSAL",
                    expected_request_digest=proposal_claim["request"][
                        REQUEST_DIGEST_FIELD
                    ],
                    payload_utf8=canonical_v32_agent_semantic_json_v1(
                        proposal_output
                    ),
                )

                selection_claim = advance_until_agent("SELECTION")
                selection_materials = selection_claim["input_materials"]
                selection_output = build_v32_selection_semantic_output_v1(
                    selection_input_context=selection_claim["request"][
                        "agent_input_context"
                    ],
                    selected_candidate_id="open-short",
                    selection_lossless_context_package=selection_materials[
                        "lossless_context_package"
                    ],
                    proposal_lossless_context_package=proposal_materials[
                        "lossless_context_package"
                    ],
                )
                qualification_composition.submit_v32_qualification_agent_delivery_v1(
                    target_run_id=target_run,
                    qualification_run_id=qualification_run,
                    stage="SELECTION",
                    expected_request_digest=selection_claim["request"][
                        REQUEST_DIGEST_FIELD
                    ],
                    payload_utf8=canonical_v32_agent_semantic_json_v1(
                        selection_output
                    ),
                )

                for _ in range(20):
                    result = qualification_composition.advance_v32_qualification_once_v1(
                        target_run_id=target_run,
                        qualification_run_id=qualification_run,
                    )
                    boundaries.append(result["boundary_kind"])
                    revision = result["checkpoint"]["revision"]
                    if controller_revisions:
                        self.assertIn(revision - controller_revisions[-1], (0, 1))
                    controller_revisions.append(revision)
                    schedule_path = (
                        project
                        / runtime_paths["probe"]
                        / "v32-qualification-monitor-probe-v1"
                        / "schedule.json"
                    )
                    if schedule_path.is_file() and result["boundary_kind"] in {
                        "ATTEMPT_PENDING:OUTCOME_MONITOR",
                        "NO_ADVANCE_NOT_DUE",
                    }:
                        break
                else:
                    self.fail(
                        f"dedicated qualification probe did not reach NOT_DUE: {boundaries[-20:]}"
                    )

                probe = LocalV32QualificationMonitorProbeStore(
                    project / runtime_paths["probe"],
                    capture_port=capture,
                    clock=clock,
                )
                prefix = probe.load_prefix()
                self.assertEqual(prefix["schedule"]["outcome_schedule_count"], 0)
                self.assertIsNone(prefix["attempt"])
                self.assertEqual(capture.calls, 0)
                clock.current = datetime.fromisoformat(
                    prefix["schedule"]["due_at"].replace("Z", "+00:00")
                )
                final = None
                for _ in range(20):
                    final = qualification_composition.advance_v32_qualification_once_v1(
                        target_run_id=target_run,
                        qualification_run_id=qualification_run,
                    )
                    boundaries.append(final["boundary_kind"])
                    if final["runtime_status"] in {"COMPLETE", "FAILED_CLOSED"}:
                        break
                self.assertEqual(final["runtime_status"], "COMPLETE")
                self.assertEqual(capture.calls, 1)
                self.assertIn(
                    "QUALIFICATION_MONITOR_PROBE_SCHEDULED", boundaries
                )
                self.assertIn(
                    "QUALIFICATION_RECEIPT_SEALED", boundaries
                )
                target_authority = qualification_composition.finalize_v32_target_authority_from_completed_qualification_v1(
                    target_run_id=target_run,
                    qualification_run_id=qualification_run,
                )
                self.assertEqual(
                    "TARGET_AUTHORITY_READY", target_authority["status"]
                )
                self.assertTrue(target_authority["full_loader_verified"])
                self.assertEqual(
                    target_run,
                    target_authority["application_projection"]["authority"][
                        "run_id"
                    ],
                )
                self.assertEqual(legacy_before, tree_fingerprint(legacy_root))


if __name__ == "__main__":
    unittest.main()
