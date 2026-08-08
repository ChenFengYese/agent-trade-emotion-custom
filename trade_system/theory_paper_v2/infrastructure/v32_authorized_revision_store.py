"""Local write-once storage for the authorized V3.2 revision artifacts."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
import re
from typing import Any, Mapping, Sequence

from ..application.v32_authorized_revision_orchestration import (
    CYCLE_REGISTRY_DIGEST_FIELD,
    CYCLE_REGISTRY_SCHEMA_ID,
    SUPPORT_BUNDLE_DIGEST_FIELD,
    SUPPORT_BUNDLE_SCHEMA_ID,
    verify_v32_authorized_revision_cycle_registry_receipt_v1,
)
from ..domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    load_json_strict,
    verify_self_digest,
    write_once_json,
)
from ..domain.v32_authorized_revision_common import verify_boundary
from ..domain.v32_context_compaction import (
    MANIFEST_DIGEST_FIELD,
    MANIFEST_SCHEMA_ID,
    POLICY_DIGEST_FIELD as CONTEXT_POLICY_DIGEST_FIELD,
    POLICY_SCHEMA_ID as CONTEXT_POLICY_SCHEMA_ID,
    SELECTION_DIGEST_FIELD,
    SELECTION_SCHEMA_ID,
    SHARD_DIGEST_FIELD as CONTEXT_SHARD_DIGEST_FIELD,
    SHARD_SCHEMA_ID as CONTEXT_SHARD_SCHEMA_ID,
    verify_v32_context_compaction_bundle_v1,
)
from ..domain.v32_cycle_audit_narrative import (
    BOUNDARY_TYPES,
    DIRECTORY_DIGEST_FIELD,
    DIRECTORY_SCHEMA_ID,
    POLICY_DIGEST_FIELD as AUDIT_POLICY_DIGEST_FIELD,
    POLICY_SCHEMA_ID as AUDIT_POLICY_SCHEMA_ID,
    SHARD_DIGEST_FIELD as AUDIT_SHARD_DIGEST_FIELD,
    SHARD_SCHEMA_ID as AUDIT_SHARD_SCHEMA_ID,
    verify_v32_cycle_audit_narrative_bundle_v1,
)
from ..domain.v32_data_gap_escalation import (
    ESCALATION_DIGEST_FIELD,
    ESCALATION_SCHEMA_ID,
    MANUAL_REVISION_DIGEST_FIELD,
    MANUAL_REVISION_SCHEMA_ID,
    POLICY_DIGEST_FIELD as DATA_GAP_POLICY_DIGEST_FIELD,
    POLICY_SCHEMA_ID as DATA_GAP_POLICY_SCHEMA_ID,
)
from ..domain.v32_environment_capability import (
    DIGEST_FIELD as ENVIRONMENT_DIGEST_FIELD,
    SCHEMA_ID as ENVIRONMENT_SCHEMA_ID,
)
from ..domain.v32_unknown_assessment import (
    ASSESSMENT_DIGEST_FIELD,
    ASSESSMENT_SCHEMA_ID,
    EVIDENCE_REGISTRY_DIGEST_FIELD,
    EVIDENCE_REGISTRY_SCHEMA_ID,
    OBJECTIVE_DIGEST_FIELD,
    OBJECTIVE_SCHEMA_ID,
    POLICY_DIGEST_FIELD as UNKNOWN_POLICY_DIGEST_FIELD,
    POLICY_SCHEMA_ID as UNKNOWN_POLICY_SCHEMA_ID,
)


STORE_ROOT = "v32-authorized-revisions-v1"
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._:-]+$")
_ROLE_SPECS = {
    "context_compaction_policy": (
        CONTEXT_POLICY_SCHEMA_ID,
        CONTEXT_POLICY_DIGEST_FIELD,
    ),
    "unknown_subjective_policy": (
        UNKNOWN_POLICY_SCHEMA_ID,
        UNKNOWN_POLICY_DIGEST_FIELD,
    ),
    "data_gap_manual_policy": (
        DATA_GAP_POLICY_SCHEMA_ID,
        DATA_GAP_POLICY_DIGEST_FIELD,
    ),
    "cycle_audit_policy": (
        AUDIT_POLICY_SCHEMA_ID,
        AUDIT_POLICY_DIGEST_FIELD,
    ),
    "context_shard_selection": (SELECTION_SCHEMA_ID, SELECTION_DIGEST_FIELD),
    "objective_unknown": (OBJECTIVE_SCHEMA_ID, OBJECTIVE_DIGEST_FIELD),
    "unknown_evidence_registry": (
        EVIDENCE_REGISTRY_SCHEMA_ID,
        EVIDENCE_REGISTRY_DIGEST_FIELD,
    ),
    "unknown_subjective_assessment": (
        ASSESSMENT_SCHEMA_ID,
        ASSESSMENT_DIGEST_FIELD,
    ),
    "data_gap_escalation": (ESCALATION_SCHEMA_ID, ESCALATION_DIGEST_FIELD),
    "manual_public_evidence_revision": (
        MANUAL_REVISION_SCHEMA_ID,
        MANUAL_REVISION_DIGEST_FIELD,
    ),
    "environment_capability_profile": (
        ENVIRONMENT_SCHEMA_ID,
        ENVIRONMENT_DIGEST_FIELD,
    ),
    "authorized_revision_support_bundle": (
        SUPPORT_BUNDLE_SCHEMA_ID,
        SUPPORT_BUNDLE_DIGEST_FIELD,
    ),
    "authorized_revision_cycle_registry": (
        CYCLE_REGISTRY_SCHEMA_ID,
        CYCLE_REGISTRY_DIGEST_FIELD,
    ),
}


class V32AuthorizedRevisionStoreError(ValueError):
    """A write-once artifact conflicted or failed exact readback."""


def _segment(value: Any, code: str) -> str:
    if not isinstance(value, str) or _SAFE_SEGMENT.fullmatch(value) is None:
        raise V32AuthorizedRevisionStoreError(code)
    return value


def _physical(document: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_bytes(dict(document)) + b"\n").hexdigest()


class LocalV32AuthorizedRevisionStore:
    """A local append-only adapter; it has no network or authority capability."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def _path(self, relative_ref: str) -> Path:
        lexical = PurePosixPath(relative_ref)
        if (
            lexical.is_absolute()
            or any(part in {"", ".", ".."} for part in lexical.parts)
            or not relative_ref.startswith(f"{STORE_ROOT}/")
        ):
            raise V32AuthorizedRevisionStoreError("V32_REVISION_STORE_PATH_INVALID")
        target = (self.root / relative_ref).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_PATH_ESCAPE"
            ) from exc
        return target

    def _write(
        self,
        *,
        relative_ref: str,
        document: Mapping[str, Any],
        schema_id: str,
        digest_field: str,
    ) -> dict[str, str]:
        try:
            supplied = verify_self_digest(document, digest_field)
            verify_boundary(document, "V32_REVISION_STORE_BOUNDARY_INVALID")
        except (CanonicalContractError, TypeError, ValueError) as exc:
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_DOCUMENT_INVALID"
            ) from exc
        if document.get("schema_id") != schema_id:
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_SCHEMA_INVALID"
            )
        target = self._path(relative_ref)
        try:
            write_once_json(target, document)
            replay = load_json_strict(target)
        except (CanonicalContractError, OSError) as exc:
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_WRITE_ONCE_FAILED"
            ) from exc
        if (
            replay != dict(document)
            or target.read_bytes() != canonical_bytes(dict(document)) + b"\n"
        ):
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_READBACK_MISMATCH"
            )
        return {
            "relative_ref": relative_ref,
            "schema_id": schema_id,
            "digest_field": digest_field,
            "semantic_digest": supplied,
            "physical_sha256": _physical(document),
        }

    def persist_document(
        self, *, role: str, document: Mapping[str, Any]
    ) -> Mapping[str, str]:
        if role not in _ROLE_SPECS:
            raise V32AuthorizedRevisionStoreError("V32_REVISION_STORE_ROLE_INVALID")
        schema_id, digest_field = _ROLE_SPECS[role]
        run_id = _segment(
            document.get("run_id", document.get("run_scope_id")),
            "V32_REVISION_STORE_RUN_INVALID",
        )
        cycle = document.get("cycle_index", document.get("future_cycle_index", 0))
        if isinstance(cycle, bool) or not isinstance(cycle, int) or not 0 <= cycle <= 16:
            raise V32AuthorizedRevisionStoreError("V32_REVISION_STORE_CYCLE_INVALID")
        try:
            digest_value = verify_self_digest(document, digest_field)
            if role == "authorized_revision_cycle_registry":
                verify_v32_authorized_revision_cycle_registry_receipt_v1(
                    document
                )
        except (CanonicalContractError, TypeError, ValueError) as exc:
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_DOCUMENT_INVALID"
            ) from exc
        relative_ref = (
            f"{STORE_ROOT}/{run_id}/cycles/{cycle:04d}/{role}/"
            f"{digest_value}.json"
        )
        return self._write(
            relative_ref=relative_ref,
            document=document,
            schema_id=schema_id,
            digest_field=digest_field,
        )

    def persist_context_bundle(
        self,
        *,
        manifest: Mapping[str, Any],
        shards: Sequence[Mapping[str, Any]],
        original_documents: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any]:
        verify_v32_context_compaction_bundle_v1(
            manifest, shards, original_documents=original_documents
        )
        run_id = _segment(manifest["run_id"], "V32_REVISION_STORE_RUN_INVALID")
        cycle = manifest["cycle_index"]
        shard_bindings = [
            self._write(
                relative_ref=(
                    f"{STORE_ROOT}/{run_id}/cycles/{cycle:04d}/context-shards/"
                    f"{shard['shard_id']}.json"
                ),
                document=shard,
                schema_id=CONTEXT_SHARD_SCHEMA_ID,
                digest_field=CONTEXT_SHARD_DIGEST_FIELD,
            )
            for shard in shards
        ]
        manifest_binding = self._write(
            relative_ref=(
                f"{STORE_ROOT}/{run_id}/cycles/{cycle:04d}/context-compaction/"
                f"{manifest[MANIFEST_DIGEST_FIELD]}.json"
            ),
            document=manifest,
            schema_id=MANIFEST_SCHEMA_ID,
            digest_field=MANIFEST_DIGEST_FIELD,
        )
        return {
            "manifest_binding": manifest_binding,
            "shard_bindings": shard_bindings,
        }

    def persist_audit_bundle(
        self,
        *,
        directory: Mapping[str, Any],
        shards: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any]:
        verify_v32_cycle_audit_narrative_bundle_v1(directory, shards)
        run_id = _segment(directory["run_id"], "V32_REVISION_STORE_RUN_INVALID")
        cycle = directory["cycle_index"]
        boundary = directory["boundary_type"].lower()
        shard_bindings = [
            self._write(
                relative_ref=(
                    f"{STORE_ROOT}/{run_id}/cycles/{cycle:04d}/audit/{boundary}/"
                    f"shards/{index:04d}.json"
                ),
                document=shard,
                schema_id=AUDIT_SHARD_SCHEMA_ID,
                digest_field=AUDIT_SHARD_DIGEST_FIELD,
            )
            for index, shard in enumerate(shards)
        ]
        directory_binding = self._write(
            relative_ref=(
                f"{STORE_ROOT}/{run_id}/cycles/{cycle:04d}/audit/{boundary}/"
                f"{directory[DIRECTORY_DIGEST_FIELD]}.json"
            ),
            document=directory,
            schema_id=DIRECTORY_SCHEMA_ID,
            digest_field=DIRECTORY_DIGEST_FIELD,
        )
        return {
            "directory_binding": directory_binding,
            "shard_bindings": shard_bindings,
        }

    def load_audit_bundle(
        self, *, run_id: str, cycle_index: int, boundary_type: str
    ) -> Mapping[str, Any] | None:
        """Reopen one exact boundary narrative and replay every shard."""

        run = _segment(run_id, "V32_REVISION_STORE_RUN_INVALID")
        if (
            isinstance(cycle_index, bool)
            or not isinstance(cycle_index, int)
            or not 0 <= cycle_index <= 16
            or boundary_type not in BOUNDARY_TYPES
            or (boundary_type == "QUALIFICATION" and cycle_index != 0)
            or (boundary_type != "QUALIFICATION" and cycle_index == 0)
        ):
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_IDENTITY_INVALID"
            )
        base_ref = (
            f"{STORE_ROOT}/{run}/cycles/{cycle_index:04d}/audit/"
            f"{boundary_type.lower()}"
        )
        base = self._path(base_ref)
        if not base.exists():
            return None
        if not base.is_dir() or base.is_symlink():
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_PATH_INVALID"
            )
        shard_root = base / "shards"
        directory_paths = sorted(
            path for path in base.iterdir() if path.name != "shards"
        )
        if (
            len(directory_paths) != 1
            or not directory_paths[0].is_file()
            or directory_paths[0].is_symlink()
            or not shard_root.is_dir()
            or shard_root.is_symlink()
        ):
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_LAYOUT_INVALID"
            )
        shard_paths = sorted(shard_root.iterdir(), key=lambda path: path.name)
        if not shard_paths or any(
            not path.is_file() or path.is_symlink() for path in shard_paths
        ):
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_LAYOUT_INVALID"
            )
        try:
            directory = load_json_strict(directory_paths[0])
            shards = [load_json_strict(path) for path in shard_paths]
            if any(
                path.read_bytes() != canonical_bytes(document) + b"\n"
                for path, document in [
                    (directory_paths[0], directory),
                    *zip(shard_paths, shards),
                ]
            ):
                raise V32AuthorizedRevisionStoreError(
                    "V32_REVISION_STORE_AUDIT_NONCANONICAL"
                )
            verify_v32_cycle_audit_narrative_bundle_v1(directory, shards)
        except (CanonicalContractError, OSError, TypeError, ValueError) as exc:
            if isinstance(exc, V32AuthorizedRevisionStoreError):
                raise
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_REPLAY_INVALID"
            ) from exc
        if (
            directory.get("run_id") != run
            or directory.get("cycle_index") != cycle_index
            or directory.get("boundary_type") != boundary_type
            or directory_paths[0].name
            != f"{directory[DIRECTORY_DIGEST_FIELD]}.json"
            or len(shards) != directory.get("shard_count")
        ):
            raise V32AuthorizedRevisionStoreError(
                "V32_REVISION_STORE_AUDIT_REPLAY_INVALID"
            )
        return {"directory": directory, "shards": shards}


__all__ = [
    "LocalV32AuthorizedRevisionStore",
    "STORE_ROOT",
    "V32AuthorizedRevisionStoreError",
]
