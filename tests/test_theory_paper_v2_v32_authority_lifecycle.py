from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    load_json_strict,
    self_digest,
)
from trade_system.theory_paper_v2.domain.governance.v311_successor_authority_envelope_v2 import (
    V311_LEGACY_RUN_ID,
)
from trade_system.theory_paper_v2.domain.governance.v32_authorization import (
    AUTHORITY_DIGEST_FIELD,
    CAPABILITY_GATE_MAP,
    CAPABILITY_KEYS,
    QUALIFICATION_RECEIPT_DIGEST_FIELD,
    build_v32_actual_capability_receipt_v1,
    build_v32_fresh_capability_qualification_receipt_v1,
)
from trade_system.theory_paper_v2.domain.governance.v32_preflight_gate_subject import (
    PRODUCTION_ROOT_PATHS,
)
from trade_system.theory_paper_v2.infrastructure.authority.v31_current_research import (
    V31_CURRENT_RESEARCH_AUTHORITY_PATH,
    load_v31_active_authorization_chain,
)
from trade_system.theory_paper_v2.infrastructure.authority.v311_successor_current_research_v2 import (
    load_v311_legacy_failure_evidence_v2,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_authority_lifecycle import (
    V32AuthorityLifecycleComposerError,
    finalize_v32_target_authority,
    prepare_v32_qualification_authority,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_current_research import (
    V32_CURRENT_RESEARCH_AUTHORITY_PATH,
)
from trade_system.theory_paper_v2.infrastructure.authority import (
    v32_secure_write_once_store as secure_store,
)
from trade_system.theory_paper_v2.infrastructure.authority.v32_secure_write_once_store import (
    secure_write_once_json,
)


TARGET_RUN = "v32-target-btcusdt-20260807t001200z"
QUALIFICATION_RUN = "v32-qualification-btcusdt-20260807t000600z"
RUNTIME_ROOT = f".runtime/v32/qualifications/{QUALIFICATION_RUN}"
THEORY_PATH = "CURRENT_RESEARCH_THEORY_v3_2_DYNAMIC_AGGRESSIVE.md"
LOADER_MODULE = (
    "trade_system.theory_paper_v2.infrastructure.authority.v32_current_research"
)


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def legacy_materials(root: Path) -> tuple[dict, dict]:
    authority = self_digest(
        {
            "schema_id": "theory_paper_v31_current_research_authority",
            "authorized_run_id": V311_LEGACY_RUN_ID,
        },
        "authority_digest",
    )
    path = root / V31_CURRENT_RESEARCH_AUTHORITY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_bytes(authority) + b"\n")
    chain = {
        "authority": authority,
        "qualification_receipts": {f"Q{index}": {} for index in range(9)},
        "manifest": {
            "implementation_bindings": {
                f"legacy/path-{index:02d}.py": hashlib.sha256(
                    str(index).encode()
                ).hexdigest()
                for index in range(74)
            }
        },
    }
    failure = {
        "research_checkpoint": {
            "status": "READY_FOR_CYCLE",
            "completed_cycles": 1,
        },
        "monitor_checkpoint": {
            "status": "FAILED_CLOSED",
            "resume_allowed": False,
            "outcome_bindings": [],
        },
        "monitor_failure": {
            "resume_allowed": False,
            "reserved_attempts": 1,
            "resolved_cycles": 0,
        },
        "resolution_attempt": {"attempt_number": 1, "retry_allowed": False},
    }
    return chain, failure


class V32AuthorityLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".gitignore").write_text(
            ".runtime/\n"
            "config/theory_paper_v32.current_research_authority.v1.json\n",
            encoding="utf-8",
        )
        (self.root / THEORY_PATH).write_text(
            "# V3.2\n\npublic-only local non-executable theory\n",
            encoding="utf-8",
        )
        for relative_ref in PRODUCTION_ROOT_PATHS:
            path = self.root / relative_ref
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                f'"""Committed production path {relative_ref}."""\n',
                encoding="utf-8",
            )
        self.legacy_chain, self.legacy_failure = legacy_materials(self.root)
        git(self.root, "init", "-b", "codex/v32-lifecycle-test")
        git(self.root, "config", "user.email", "v32@example.invalid")
        git(self.root, "config", "user.name", "V32 Test")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "committed v32 lifecycle input")

    def phase_a(self):
        return prepare_v32_qualification_authority(
            project_root=self.root,
            runtime_root_relative_ref=RUNTIME_ROOT,
            target_run_id=TARGET_RUN,
            qualification_run_id=QUALIFICATION_RUN,
            theory_relative_ref=THEORY_PATH,
            phase_times={
                "workspace_observed_at": "2026-08-06T23:59:00Z",
                "support_frozen_at": "2026-08-07T00:00:00Z",
                "runtime_frozen_at": "2026-08-07T00:01:00Z",
                "approved_at": "2026-08-07T00:02:00Z",
                "manifest_created_at": "2026-08-07T00:03:00Z",
                "qualification_gate_evaluated_at": "2026-08-07T00:04:00Z",
                "qualification_phase_evaluated_at": "2026-08-07T00:04:00Z",
                "qualification_authorization_issued_at": "2026-08-07T00:05:00Z",
                "qualification_authority_recorded_at": "2026-08-07T00:06:00Z",
            },
            fresh_trace_paths=PRODUCTION_ROOT_PATHS,
            public_network_status="UNKNOWN",
            codex_delivery_status="UNKNOWN",
            automation_status="UNKNOWN",
            tool_names=["git"],
            localization_adapters=[],
        )

    def actual_qualification(self, phase_a: dict) -> tuple[dict, dict]:
        authority = phase_a["qualification_authority"]
        authority_binding = phase_a["qualification_authority_binding"]
        receipt_bindings: dict[str, dict] = {}
        windows = {
            "CURRENT_CODEX": ("2026-08-07T00:07:00Z", "2026-08-07T00:07:15Z"),
            "OUTCOME_MONITOR": ("2026-08-07T00:07:15Z", "2026-08-07T00:07:30Z"),
            "PUBLIC_SOURCE": ("2026-08-07T00:07:30Z", "2026-08-07T00:07:45Z"),
        }
        for capability in CAPABILITY_KEYS:
            evidence = self_digest(
                {
                    "schema_id": f"test_v32_{capability.lower()}_owning_root_v1",
                    "capability": capability,
                    "qualification_run_id": QUALIFICATION_RUN,
                    "qualification_authority_digest": authority[
                        AUTHORITY_DIGEST_FIELD
                    ],
                    "full_replay_verified": True,
                    "replay_network_calls": 0,
                },
                "owning_root_digest",
            )
            slug = capability.lower().replace("_", "-")
            root_ref = f"{RUNTIME_ROOT}/evidence/roots/{slug}.json"
            root_binding = secure_write_once_json(
                self.root,
                root_ref,
                evidence,
                digest_field="owning_root_digest",
            )
            started_at, completed_at = windows[capability]
            receipt = build_v32_actual_capability_receipt_v1(
                capability=capability,
                receipt_id=f"{QUALIFICATION_RUN}:{capability.lower()}:actual",
                qualification_run_id=QUALIFICATION_RUN,
                target_run_id=TARGET_RUN,
                started_at=started_at,
                completed_at=completed_at,
                qualification_authority_binding=authority_binding,
                evidence_root_binding=root_binding,
            )
            receipt_ref = (
                f"{RUNTIME_ROOT}/evidence/seal-bundle/receipts/{slug}.json"
            )
            receipt_bindings[capability] = secure_write_once_json(
                self.root,
                receipt_ref,
                receipt,
                digest_field=next(
                    key for key in receipt if key.endswith("receipt_digest")
                ),
            )
        qualification = build_v32_fresh_capability_qualification_receipt_v1(
            qualification_id=f"{QUALIFICATION_RUN}:actual-capability",
            qualification_run_id=QUALIFICATION_RUN,
            target_run_id=TARGET_RUN,
            started_at="2026-08-07T00:07:00Z",
            completed_at="2026-08-07T00:08:00Z",
            qualification_authority_binding=authority_binding,
            capability_evidence_bindings=receipt_bindings,
        )
        qualification_binding = secure_write_once_json(
            self.root,
            f"{RUNTIME_ROOT}/evidence/seal-bundle/qualification-receipt.json",
            qualification,
            digest_field=QUALIFICATION_RECEIPT_DIGEST_FIELD,
        )
        return qualification, qualification_binding

    def verifiers(self):
        def verifier_for(capability: str):
            def verify(**kwargs):
                receipt = kwargs["capability_receipt"]
                binding = kwargs["evidence_root_binding"]
                authority = kwargs["qualification_authority"]
                document = load_json_strict(kwargs["project_root"] / binding["path"])
                payload = (kwargs["project_root"] / binding["path"]).read_bytes()
                if (
                    receipt.get("capability") != capability
                    or document.get("capability") != capability
                    or document.get("qualification_authority_digest")
                    != authority[AUTHORITY_DIGEST_FIELD]
                    or hashlib.sha256(payload).hexdigest()
                    != binding["physical_sha256"]
                    or document.get("owning_root_digest")
                    != binding["semantic_digest"]
                ):
                    raise ValueError("owning replay invalid")
                return {
                    "capability": capability,
                    "evidence_root_semantic_digest": binding["semantic_digest"],
                    "full_replay_verified": True,
                    "replay_network_calls": 0,
                }

            return verify

        return {capability: verifier_for(capability) for capability in CAPABILITY_KEYS}

    def phase_b(self, phase_a: dict, qualification_binding: dict):
        return finalize_v32_target_authority(
            project_root=self.root,
            runtime_root_relative_ref=RUNTIME_ROOT,
            expected_target_run_id=TARGET_RUN,
            expected_qualification_run_id=QUALIFICATION_RUN,
            qualification_authority_binding=phase_a[
                "qualification_authority_binding"
            ],
            qualification_receipt_binding=qualification_binding,
            phase_times={
                "retired_at": "2026-08-07T00:09:00Z",
                "target_gate_evaluated_at": "2026-08-07T00:10:00Z",
                "target_phase_evaluated_at": "2026-08-07T00:10:00Z",
                "target_authorization_issued_at": "2026-08-07T00:11:00Z",
                "target_authority_recorded_at": "2026-08-07T00:12:00Z",
            },
            capability_verifiers=self.verifiers(),
        )

    def test_two_phase_composer_seals_exact_chain_and_full_loader_projection(self):
        with patch(
            f"{LOADER_MODULE}.load_v31_active_authorization_chain",
            return_value=self.legacy_chain,
        ), patch(
            f"{LOADER_MODULE}.load_v311_legacy_failure_evidence_v2",
            return_value=self.legacy_failure,
        ):
            first = self.phase_a()
            with self.assertRaisesRegex(
                V32AuthorityLifecycleComposerError,
                "NAMESPACE_ALREADY_EXISTS",
            ):
                self.phase_a()
            _, qualification_binding = self.actual_qualification(first)
            target = self.phase_b(first, qualification_binding)
        self.assertTrue(target["full_loader_verified"])
        for capability_key, gate_id in CAPABILITY_GATE_MAP.items():
            self.assertEqual(
                target["qualification_replay"][
                    "actual_capability_receipt_bindings"
                ][capability_key],
                target["target_gates"][gate_id]["subject_bindings"][0],
            )
        self.assertTrue((self.root / V32_CURRENT_RESEARCH_AUTHORITY_PATH).is_file())
        self.assertEqual(
            TARGET_RUN,
            target["application_projection"]["authority"]["run_id"],
        )
        self.assertEqual("", git(self.root, "status", "--porcelain"))

    def test_target_phase_fails_closed_before_pointer_without_actual_receipt(self):
        with patch(
            f"{LOADER_MODULE}.load_v31_active_authorization_chain",
            return_value=self.legacy_chain,
        ), patch(
            f"{LOADER_MODULE}.load_v311_legacy_failure_evidence_v2",
            return_value=self.legacy_failure,
        ):
            phase_a = self.phase_a()
            with self.assertRaises(ValueError):
                self.phase_b(
                    phase_a,
                    {
                        "path": f"{RUNTIME_ROOT}/actual/missing.json",
                        "schema_id": "missing",
                        "digest_field": "missing_digest",
                        "semantic_digest": "0" * 64,
                        "physical_sha256": "0" * 64,
                    },
                )
        self.assertFalse((self.root / V32_CURRENT_RESEARCH_AUTHORITY_PATH).exists())

    def test_phase_a_rejects_dirty_workspace_before_any_runtime_write(self):
        (self.root / "dirty.txt").write_text("dirty", encoding="utf-8")
        with patch(
            f"{LOADER_MODULE}.load_v31_active_authorization_chain",
            return_value=self.legacy_chain,
        ), patch(
            f"{LOADER_MODULE}.load_v311_legacy_failure_evidence_v2",
            return_value=self.legacy_failure,
        ), self.assertRaisesRegex(
            V32AuthorityLifecycleComposerError, "WORKSPACE_NOT_CLEAN"
        ):
            self.phase_a()
        self.assertFalse((self.root / RUNTIME_ROOT).exists())

    def test_phase_a_rejects_symlinked_per_id_root_without_old_tree_write(self):
        old_root = self.root / ".runtime/v32/qualification"
        marker = old_root / "controller/permanent-failure.json"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(b'{"status":"FAILED_CLOSED"}\n')
        before = {
            path.relative_to(old_root).as_posix(): path.read_bytes()
            for path in old_root.rglob("*")
            if path.is_file()
        }
        injected = self.root / RUNTIME_ROOT
        injected.parent.mkdir(parents=True, exist_ok=True)
        injected.symlink_to(old_root, target_is_directory=True)
        with patch(
            f"{LOADER_MODULE}.load_v31_active_authorization_chain",
            return_value=self.legacy_chain,
        ), patch(
            f"{LOADER_MODULE}.load_v311_legacy_failure_evidence_v2",
            return_value=self.legacy_failure,
        ), self.assertRaisesRegex(
            V32AuthorityLifecycleComposerError, "SYMLINK_FORBIDDEN"
        ):
            self.phase_a()
        after = {
            path.relative_to(old_root).as_posix(): path.read_bytes()
            for path in old_root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_dirfd_publication_cannot_be_redirected_by_parent_swap(self):
        old_root = self.root / ".runtime/v32/qualification"
        old_file = old_root / "permanent/state.bin"
        old_file.parent.mkdir(parents=True, exist_ok=True)
        old_file.write_bytes(b"immutable-old-tree")
        old_before = {
            path.relative_to(old_root).as_posix(): path.read_bytes()
            for path in old_root.rglob("*")
            if path.is_file()
        }
        parent = self.root / "race/new-parent"
        parent.mkdir(parents=True)
        parked = self.root / "race/anchored-parent"
        document = self_digest(
            {"schema_id": "v32_dirfd_race_fixture_v1", "value": "new"},
            "fixture_digest",
        )
        real_link = secure_store.os.link
        swapped = False

        def swap_then_link(*args, **kwargs):
            nonlocal swapped
            if not swapped:
                swapped = True
                parent.rename(parked)
                parent.symlink_to(old_root, target_is_directory=True)
            return real_link(*args, **kwargs)

        with patch.object(
            secure_store.os, "link", side_effect=swap_then_link
        ), self.assertRaisesRegex(ValueError, "PARENT_INVALID"):
            secure_write_once_json(
                self.root,
                "race/new-parent/document.json",
                document,
                digest_field="fixture_digest",
            )
        self.assertTrue((parked / "document.json").is_file())
        self.assertFalse((old_root / "document.json").exists())
        old_after = {
            path.relative_to(old_root).as_posix(): path.read_bytes()
            for path in old_root.rglob("*")
            if path.is_file()
        }
        self.assertEqual(old_before, old_after)

    def test_phase_a_binds_the_one_preserved_untracked_user_artifact(self):
        relative_ref = "THEORY_AND_EXPERIMENT_EVOLUTION_AUDIT_2026-08-05_副本.md"
        artifact = self.root / relative_ref
        artifact.write_text("user-owned duplicate\n", encoding="utf-8")
        with patch(
            f"{LOADER_MODULE}.load_v31_active_authorization_chain",
            return_value=self.legacy_chain,
        ), patch(
            f"{LOADER_MODULE}.load_v311_legacy_failure_evidence_v2",
            return_value=self.legacy_failure,
        ):
            phase_a = self.phase_a()
        receipt = phase_a["support_documents"][
            "workspace_freeze_receipt_digest"
        ]
        self.assertEqual(
            [
                {
                    "relative_ref": relative_ref,
                    "physical_sha256": hashlib.sha256(
                        artifact.read_bytes()
                    ).hexdigest(),
                }
            ],
            receipt["allowed_untracked_user_artifacts"],
        )
        self.assertEqual(
            f"?? {relative_ref}",
            git(
                self.root,
                "-c",
                "core.quotePath=false",
                "status",
                "--porcelain",
            ),
        )

    def test_real_repository_legacy_chain_and_failure_replay_without_patch(self):
        project = Path(__file__).resolve().parents[1]
        chain = load_v31_active_authorization_chain(project)
        failure = load_v311_legacy_failure_evidence_v2(
            project, legacy_active_chain=chain
        )
        self.assertEqual(V311_LEGACY_RUN_ID, chain["authority"]["authorized_run_id"])
        self.assertEqual("FAILED_CLOSED", failure["monitor_checkpoint"]["status"])


if __name__ == "__main__":
    unittest.main()
