"""Durable, one-boundary controller for the isolated V3.2 qualification.

Each wake either records one reservation, advances or observes one existing
attempt, or seals the final qualification receipt.  ``PENDING`` is ordinary
durable state and never authorizes a second attempt.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
import fcntl
from pathlib import Path, PurePosixPath
import re
import threading
from typing import Any, Callable, Mapping

from ..domain.contracts.canonical import (
    canonical_bytes,
    load_json_strict,
    self_digest,
    verify_self_digest,
    write_once_json,
)
from ..domain.governance.v32_authorization import (
    CAPABILITY_KEYS,
    QUALIFICATION_PROFILE,
    verify_v32_authority_v1,
)
from ..domain.v32_actual_capability_attempt_progress import (
    verify_v32_actual_capability_attempt_progress_v1,
)
from .v32_actual_capability_ports import (
    V32ActualCapabilityEvidenceStorePort,
    V32DurableQualificationAttemptPort,
)
from .v32_actual_capability_qualification import (
    ATTEMPT_ORDER,
    seal_v32_actual_capability_qualification_from_completed_attempts,
)


class V32ActualCapabilityQualificationControllerError(ValueError):
    """The durable qualification controller failed closed."""

    def __init__(self, failure_code: str) -> None:
        super().__init__(failure_code)
        self.failure_code = failure_code


SCHEMA_ID = "theory_paper_v32_actual_capability_controller_checkpoint_v1"
DIGEST_FIELD = "actual_capability_controller_checkpoint_digest"
SCHEMA_VERSION = "1.1.0"
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_STABLE_FAILURE_CODE = re.compile(r"^[A-Z][A-Z0-9_:.-]{0,159}$")
_BINDING_FIELDS = frozenset(
    {"path", "schema_id", "digest_field", "semantic_digest", "physical_sha256"}
)
_CAPABILITY_STATE_FIELDS = frozenset(
    {
        "status",
        "reservation_binding",
        "evidence_root_binding",
        "resume_token",
        "resume_requested_at",
        "observed_state_digest",
        "pending_reason",
        "adapter_advances",
    }
)
_CHECKPOINT_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "controller_id",
        "qualification_id",
        "qualification_run_id",
        "target_run_id",
        "qualification_authority_digest",
        "qualification_authority_binding",
        "evidence_store_root",
        "revision",
        "predecessor_checkpoint_digest",
        "status",
        "capability_states",
        "qualification_receipt_binding",
        "failure_evidence_binding",
        "created_at",
        "updated_at",
        "last_boundary_kind",
        "failure_code",
        "source_scope",
        "external_execution_authority",
        "executable",
        DIGEST_FIELD,
    }
)
_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}


def _text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise V32ActualCapabilityQualificationControllerError(code)
    return value


def _digest(value: Any, code: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or _HEX_64.fullmatch(value) is None:
        raise V32ActualCapabilityQualificationControllerError(code)
    return value


def _time(value: Any, code: str) -> str:
    text = _text(value, code)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise V32ActualCapabilityQualificationControllerError(code) from exc
    if (
        parsed.tzinfo is None
        or parsed.astimezone(UTC).isoformat().replace("+00:00", "Z") != text
    ):
        raise V32ActualCapabilityQualificationControllerError(code)
    return text


def _stable_exception_failure_chain(exc: BaseException) -> str:
    """Return only typed stable codes; never persist exception prose."""

    codes: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(codes) < 8:
        seen.add(id(current))
        candidate = getattr(current, "failure_code", None)
        if (
            isinstance(candidate, str)
            and _STABLE_FAILURE_CODE.fullmatch(candidate) is not None
            and candidate not in codes
        ):
            codes.append(candidate)
        context = getattr(current, "failure_context", None)
        context_codes = (
            context.get("failure_codes") if isinstance(context, Mapping) else None
        )
        if isinstance(context_codes, (list, tuple)):
            for code in context_codes:
                if (
                    isinstance(code, str)
                    and _STABLE_FAILURE_CODE.fullmatch(code) is not None
                    and code not in codes
                    and len(codes) < 8
                ):
                    codes.append(code)
        current = current.__cause__ or current.__context__
    if not codes:
        return "UNCLASSIFIED_STRUCTURAL_FAILURE"
    return ":".join(codes)


def _moment(value: Any, code: str) -> datetime:
    return datetime.fromisoformat(_time(value, code).replace("Z", "+00:00"))


def _relative(value: Any, code: str) -> str:
    text = _text(value, code)
    path = PurePosixPath(text)
    if (
        "\\" in text
        or path.is_absolute()
        or path.as_posix() != text
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise V32ActualCapabilityQualificationControllerError(code)
    return text


def _binding(value: Any, code: str) -> dict[str, str]:
    if not isinstance(value, Mapping) or set(value) != _BINDING_FIELDS:
        raise V32ActualCapabilityQualificationControllerError(code)
    return {
        "path": _relative(value.get("path"), code),
        "schema_id": _text(value.get("schema_id"), code),
        "digest_field": _text(value.get("digest_field"), code),
        "semantic_digest": str(_digest(value.get("semantic_digest"), code)),
        "physical_sha256": str(_digest(value.get("physical_sha256"), code)),
    }


def _replay_failure_evidence_binding(
    *,
    attempt_port: V32DurableQualificationAttemptPort,
    binding_value: Mapping[str, Any],
) -> dict[str, str]:
    supplied = _binding(
        binding_value,
        "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_INVALID",
    )
    verifier = getattr(
        attempt_port, "verify_failure_evidence_binding", None
    )
    if not callable(verifier):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_REPLAYER_MISSING"
        )
    try:
        replayed = _binding(
            verifier(supplied),
            "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_INVALID",
        )
    except (OSError, TypeError, ValueError) as exc:
        if isinstance(
            exc, V32ActualCapabilityQualificationControllerError
        ):
            raise
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_REPLAY_FAILED"
        ) from exc
    if replayed != supplied:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_REPLAY_MISMATCH"
        )
    return replayed


def _empty_capability_state() -> dict[str, Any]:
    return {
        "status": "READY",
        "reservation_binding": None,
        "evidence_root_binding": None,
        "resume_token": None,
        "resume_requested_at": None,
        "observed_state_digest": None,
        "pending_reason": None,
        "adapter_advances": 0,
    }


def _capability_state(value: Any, code: str) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != _CAPABILITY_STATE_FIELDS:
        raise V32ActualCapabilityQualificationControllerError(code)
    status = value.get("status")
    if status not in {"READY", "PENDING", "COMPLETE"}:
        raise V32ActualCapabilityQualificationControllerError(code)
    advances = value.get("adapter_advances")
    if isinstance(advances, bool) or not isinstance(advances, int) or advances < 0:
        raise V32ActualCapabilityQualificationControllerError(code)
    reservation = value.get("reservation_binding")
    root = value.get("evidence_root_binding")
    resume = _digest(value.get("resume_token"), code, nullable=True)
    requested = value.get("resume_requested_at")
    requested = None if requested is None else _time(requested, code)
    if (resume is None) != (requested is None):
        raise V32ActualCapabilityQualificationControllerError(code)
    observed = _digest(value.get("observed_state_digest"), code, nullable=True)
    reason = value.get("pending_reason")
    if reason is not None:
        reason = _text(reason, code)
    if status == "READY":
        if any(
            item is not None
            for item in (reservation, root, resume, requested, observed, reason)
        ) or advances != 0:
            raise V32ActualCapabilityQualificationControllerError(code)
    elif status == "PENDING":
        if reservation is None or root is not None or reason is None:
            raise V32ActualCapabilityQualificationControllerError(code)
        reservation = _binding(reservation, code)
    else:
        if (
            reservation is None
            or root is None
            or reason is not None
            or resume is not None
            or requested is not None
            or observed is None
            or advances < 1
        ):
            raise V32ActualCapabilityQualificationControllerError(code)
        reservation = _binding(reservation, code)
        root = _binding(root, code)
    return {
        "status": status,
        "reservation_binding": reservation,
        "evidence_root_binding": root,
        "resume_token": resume,
        "resume_requested_at": requested,
        "observed_state_digest": observed,
        "pending_reason": reason,
        "adapter_advances": advances,
    }


def _overall_status(states: Mapping[str, Mapping[str, Any]]) -> str:
    statuses = [states[capability]["status"] for capability in ATTEMPT_ORDER]
    if all(status == "READY" for status in statuses):
        return "READY"
    if all(status == "COMPLETE" for status in statuses):
        return "READY_TO_SEAL"
    return "RUNNING"


def build_v32_actual_capability_controller_genesis_v1(
    *,
    controller_id: str,
    qualification_id: str,
    qualification_authority: Mapping[str, Any],
    qualification_authority_binding: Mapping[str, Any],
    evidence_store_root: str,
    created_at: str,
) -> dict[str, Any]:
    try:
        authority_digest = verify_v32_authority_v1(qualification_authority)
    except (TypeError, ValueError) as exc:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_AUTHORITY_INVALID"
        ) from exc
    if (
        qualification_authority.get("profile") != QUALIFICATION_PROFILE
        or qualification_authority.get("status") != "ACTIVE"
        or qualification_authority.get("authorized_operation")
        != "V32_ISOLATED_QUALIFICATION"
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_AUTHORITY_INVALID"
        )
    when = _time(created_at, "V32_ACTUAL_CONTROLLER_TIME_INVALID")
    return self_digest(
        {
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "controller_id": _text(controller_id, "V32_ACTUAL_CONTROLLER_ID_INVALID"),
            "qualification_id": _text(
                qualification_id, "V32_ACTUAL_CONTROLLER_ID_INVALID"
            ),
            "qualification_run_id": qualification_authority["run_id"],
            "target_run_id": qualification_authority["target_run_id"],
            "qualification_authority_digest": authority_digest,
            "qualification_authority_binding": _binding(
                qualification_authority_binding,
                "V32_ACTUAL_CONTROLLER_AUTHORITY_INVALID",
            ),
            "evidence_store_root": _relative(
                evidence_store_root, "V32_ACTUAL_CONTROLLER_ROOT_INVALID"
            ),
            "revision": 0,
            "predecessor_checkpoint_digest": None,
            "status": "READY",
            "capability_states": {
                capability: _empty_capability_state()
                for capability in ATTEMPT_ORDER
            },
            "qualification_receipt_binding": None,
            "failure_evidence_binding": None,
            "created_at": when,
            "updated_at": when,
            "last_boundary_kind": "CONTROLLER_INITIALIZED",
            "failure_code": None,
            "source_scope": "PUBLIC_NON_ACCOUNT_ONLY",
            "external_execution_authority": "NONE_LOCAL_SIMULATION",
            "executable": False,
        },
        DIGEST_FIELD,
    )


def verify_v32_actual_capability_controller_checkpoint_v1(
    document: Mapping[str, Any],
) -> str:
    if not isinstance(document, Mapping) or set(document) != _CHECKPOINT_FIELDS:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
        )
    try:
        digest = verify_self_digest(document, DIGEST_FIELD)
        if (
            document.get("schema_id") != SCHEMA_ID
            or document.get("schema_version") != SCHEMA_VERSION
            or not isinstance(document.get("capability_states"), Mapping)
            or set(document["capability_states"]) != set(ATTEMPT_ORDER)
        ):
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        states = {
            capability: _capability_state(
                document["capability_states"][capability],
                "V32_ACTUAL_CONTROLLER_CAPABILITY_STATE_INVALID",
            )
            for capability in ATTEMPT_ORDER
        }
        revision = document["revision"]
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        predecessor = _digest(
            document["predecessor_checkpoint_digest"],
            "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID",
            nullable=True,
        )
        status = document["status"]
        if status not in {
            "READY",
            "RUNNING",
            "READY_TO_SEAL",
            "COMPLETE",
            "FAILED_CLOSED",
        }:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        receipt = document["qualification_receipt_binding"]
        failure_binding = document["failure_evidence_binding"]
        failure = document["failure_code"]
        intrinsic = _overall_status(states)
        if status in {"READY", "RUNNING", "READY_TO_SEAL"} and status != intrinsic:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        if status == "COMPLETE":
            if (
                intrinsic != "READY_TO_SEAL"
                or receipt is None
                or failure is not None
                or failure_binding is not None
            ):
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
                )
            receipt = _binding(
                receipt, "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        elif status == "FAILED_CLOSED":
            if receipt is not None or not isinstance(failure, str) or not failure:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
                )
            if failure_binding is not None:
                _binding(
                    failure_binding,
                    "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_INVALID",
                )
        elif (
            receipt is not None
            or failure is not None
            or failure_binding is not None
        ):
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        if (
            (revision == 0) != (predecessor is None)
            or document.get("source_scope") != "PUBLIC_NON_ACCOUNT_ONLY"
            or document.get("external_execution_authority")
            != "NONE_LOCAL_SIMULATION"
            or document.get("executable") is not False
            or _moment(document["updated_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
            < _moment(document["created_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
        ):
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
            )
        _text(document["controller_id"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _text(document["qualification_id"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _text(document["qualification_run_id"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _text(document["target_run_id"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _digest(document["qualification_authority_digest"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _binding(document["qualification_authority_binding"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _relative(document["evidence_store_root"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
        _time(document["created_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
        _time(document["updated_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
        _text(document["last_boundary_kind"], "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID")
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, V32ActualCapabilityQualificationControllerError):
            raise
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_CHECKPOINT_INVALID"
        ) from exc
    return digest


def _verify_transition(before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
    before_digest = verify_v32_actual_capability_controller_checkpoint_v1(before)
    verify_v32_actual_capability_controller_checkpoint_v1(after)
    immutable = (
        "controller_id",
        "qualification_id",
        "qualification_run_id",
        "target_run_id",
        "qualification_authority_digest",
        "qualification_authority_binding",
        "evidence_store_root",
        "created_at",
        "source_scope",
        "external_execution_authority",
        "executable",
    )
    if (
        any(before[field] != after[field] for field in immutable)
        or after["revision"] != before["revision"] + 1
        or after["predecessor_checkpoint_digest"] != before_digest
        or _moment(after["updated_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
        < _moment(before["updated_at"], "V32_ACTUAL_CONTROLLER_TIME_INVALID")
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_TRANSITION_INVALID"
        )
    if after["status"] == "FAILED_CLOSED":
        return
    changed = [
        capability
        for capability in ATTEMPT_ORDER
        if before["capability_states"][capability]
        != after["capability_states"][capability]
    ]
    if before["status"] == "READY_TO_SEAL":
        if after["status"] != "COMPLETE" or changed:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_TRANSITION_INVALID"
            )
        return
    if len(changed) != 1:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_TRANSITION_INVALID"
        )
    capability = changed[0]
    index = ATTEMPT_ORDER.index(capability)
    if any(
        after["capability_states"][prior]["status"] != "COMPLETE"
        for prior in ATTEMPT_ORDER[:index]
    ) or any(
        after["capability_states"][later]["status"] != "READY"
        for later in ATTEMPT_ORDER[index + 1 :]
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_ORDER_INVALID"
        )
    left = before["capability_states"][capability]
    right = after["capability_states"][capability]
    if (left["status"], right["status"]) not in {
        ("READY", "PENDING"),
        ("PENDING", "PENDING"),
        ("PENDING", "COMPLETE"),
    }:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_TRANSITION_INVALID"
        )
    if left["status"] == "PENDING" and (
        left["reservation_binding"] != right["reservation_binding"]
        or right["adapter_advances"] != left["adapter_advances"] + 1
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_RETRY_OR_PROGRESS_INVALID"
        )


class LocalV32ActualCapabilityQualificationControllerStore:
    """Append-only full checkpoints; latest state is replayed from the journal."""

    def __init__(self, project_root: Path, root_relative_ref: str) -> None:
        root = Path(project_root).resolve(strict=True)
        if not root.is_dir():
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_STORE_ROOT_INVALID"
            )
        self.project_root = root
        self.root_relative_ref = _relative(
            root_relative_ref, "V32_ACTUAL_CONTROLLER_STORE_ROOT_INVALID"
        )
        self.root = self._safe_path(self.root_relative_ref)
        self.root.mkdir(parents=True, exist_ok=True)
        self.events = self._safe_path(f"{self.root_relative_ref}/checkpoints")
        self.events.mkdir(parents=True, exist_ok=True)
        self.lock_path = self._safe_path(f"{self.root_relative_ref}/store.lock")

    def _safe_path(self, relative_ref: str) -> Path:
        target = self.project_root
        for part in PurePosixPath(
            _relative(relative_ref, "V32_ACTUAL_CONTROLLER_STORE_PATH_INVALID")
        ).parts:
            target = target / part
            if target.exists() and target.is_symlink():
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_PATH_INVALID"
                )
        try:
            target.resolve(strict=False).relative_to(self.project_root)
        except (OSError, ValueError) as exc:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_STORE_PATH_INVALID"
            ) from exc
        return target

    @contextmanager
    def _lock(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        key = str(self.lock_path)
        with _THREAD_LOCKS_GUARD:
            local = _THREAD_LOCKS.setdefault(key, threading.RLock())
        with local, self.lock_path.open("a+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _documents(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in sorted(self.events.glob("*.json")):
            if path.is_symlink():
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_EVENT_INVALID"
                )
            document = load_json_strict(path)
            digest = verify_v32_actual_capability_controller_checkpoint_v1(document)
            expected = f"{int(document['revision']):06d}-{digest}.json"
            if (
                path.name != expected
                or path.read_bytes() != canonical_bytes(document) + b"\n"
            ):
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_EVENT_INVALID"
                )
            rows.append(document)
        for index, document in enumerate(rows):
            if document["revision"] != index:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_EVENT_GAP"
                )
            if index:
                _verify_transition(rows[index - 1], document)
        return rows

    def load(self) -> dict[str, Any] | None:
        with self._lock():
            rows = self._documents()
            return None if not rows else dict(rows[-1])

    def append(self, document: Mapping[str, Any]) -> dict[str, Any]:
        digest = verify_v32_actual_capability_controller_checkpoint_v1(document)
        with self._lock():
            rows = self._documents()
            if rows:
                _verify_transition(rows[-1], document)
            elif document.get("revision") != 0:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_GENESIS_REQUIRED"
                )
            path = self.events / f"{int(document['revision']):06d}-{digest}.json"
            try:
                write_once_json(path, document)
            except (OSError, TypeError, ValueError) as exc:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_STORE_WRITE_CONFLICT"
                ) from exc
            return dict(document)


def _next_checkpoint(
    before: Mapping[str, Any],
    *,
    updated_at: str,
    states: Mapping[str, Mapping[str, Any]] | None = None,
    status: str | None = None,
    boundary: str,
    qualification_receipt_binding: Mapping[str, Any] | None = None,
    failure_evidence_binding: Mapping[str, Any] | None = None,
    failure_code: str | None = None,
) -> dict[str, Any]:
    candidate = {
        **dict(before),
        "revision": int(before["revision"]) + 1,
        "predecessor_checkpoint_digest": before[DIGEST_FIELD],
        "status": status or _overall_status(states or before["capability_states"]),
        "capability_states": {
            capability: dict((states or before["capability_states"])[capability])
            for capability in ATTEMPT_ORDER
        },
        "qualification_receipt_binding": (
            None
            if qualification_receipt_binding is None
            else dict(qualification_receipt_binding)
        ),
        "failure_evidence_binding": (
            None
            if failure_evidence_binding is None
            else dict(failure_evidence_binding)
        ),
        "updated_at": _time(updated_at, "V32_ACTUAL_CONTROLLER_TIME_INVALID"),
        "last_boundary_kind": boundary,
        "failure_code": failure_code,
    }
    candidate.pop(DIGEST_FIELD, None)
    return self_digest(candidate, DIGEST_FIELD)


def _clock(clock: Callable[[], str]) -> str:
    try:
        value = clock()
    except Exception as exc:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_CLOCK_FAILED"
        ) from exc
    return _time(value, "V32_ACTUAL_CONTROLLER_CLOCK_INVALID")


def advance_v32_actual_capability_qualification_controller_once(
    *,
    controller_store: LocalV32ActualCapabilityQualificationControllerStore,
    evidence_store: V32ActualCapabilityEvidenceStorePort,
    controller_id: str,
    qualification_id: str,
    qualification_authority: Mapping[str, Any],
    qualification_authority_binding: Mapping[str, Any],
    attempt_ports: Mapping[str, V32DurableQualificationAttemptPort],
    clock: Callable[[], str],
) -> Mapping[str, Any]:
    """Advance at most one durable qualification boundary."""

    if (
        controller_store.project_root != evidence_store.project_root
        or not isinstance(attempt_ports, Mapping)
        or set(attempt_ports) != set(CAPABILITY_KEYS)
        or any(
            not callable(getattr(attempt_ports.get(capability), "advance_once", None))
            for capability in CAPABILITY_KEYS
        )
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_PORTS_INVALID"
        )
    authority_digest = verify_v32_authority_v1(qualification_authority)
    durable_authority = evidence_store.load_binding(
        qualification_authority_binding, verifier=verify_v32_authority_v1
    )
    if durable_authority != dict(qualification_authority):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_AUTHORITY_INVALID"
        )
    checkpoint = controller_store.load()
    if checkpoint is None:
        genesis = build_v32_actual_capability_controller_genesis_v1(
            controller_id=controller_id,
            qualification_id=qualification_id,
            qualification_authority=qualification_authority,
            qualification_authority_binding=qualification_authority_binding,
            evidence_store_root=evidence_store.root_relative_ref,
            created_at=_clock(clock),
        )
        controller_store.append(genesis)
        return {"runtime_status": "PENDING", "boundary_kind": "CONTROLLER_INITIALIZED", "checkpoint": genesis}
    if (
        checkpoint.get("controller_id") != controller_id
        or checkpoint.get("qualification_id") != qualification_id
        or checkpoint.get("qualification_run_id") != qualification_authority.get("run_id")
        or checkpoint.get("target_run_id") != qualification_authority.get("target_run_id")
        or checkpoint.get("qualification_authority_digest") != authority_digest
        or checkpoint.get("qualification_authority_binding")
        != dict(qualification_authority_binding)
        or checkpoint.get("evidence_store_root")
        != evidence_store.root_relative_ref
    ):
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_IDENTITY_DRIFT"
        )
    if checkpoint["status"] == "FAILED_CLOSED":
        failure_binding = checkpoint.get("failure_evidence_binding")
        if failure_binding is not None:
            prefix = "ATTEMPT_FAILED_CLOSED:"
            boundary = str(checkpoint.get("last_boundary_kind"))
            if not boundary.startswith(prefix):
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_OWNER_INVALID"
                )
            failed_capability = boundary[len(prefix) :]
            if failed_capability not in attempt_ports:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_OWNER_INVALID"
                )
            replayed = _replay_failure_evidence_binding(
                attempt_port=attempt_ports[failed_capability],
                binding_value=failure_binding,
            )
            if replayed != failure_binding:
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_FAILURE_EVIDENCE_REPLAY_MISMATCH"
                )
        return {"runtime_status": "FAILED_CLOSED", "boundary_kind": "NO_ADVANCE_TERMINAL", "checkpoint": checkpoint}
    if checkpoint["status"] == "COMPLETE":
        return {"runtime_status": "COMPLETE", "boundary_kind": "NO_ADVANCE_TERMINAL", "checkpoint": checkpoint}
    if checkpoint["status"] == "READY_TO_SEAL":
        # Capture the boundary time before sealing.  If any root recovery,
        # validation, replay, path preflight or atomic batch persistence step
        # fails, the same wake records one terminal failure checkpoint.  The
        # terminal guard above guarantees later wakes never call the sealer.
        seal_boundary_at = _clock(clock)
        try:
            completed: dict[str, Mapping[str, Any]] = {}
            for capability in ATTEMPT_ORDER:
                recovered = evidence_store.load_evidence_root(capability)
                if recovered is None:
                    raise V32ActualCapabilityQualificationControllerError(
                        "V32_ACTUAL_CONTROLLER_ROOT_MISSING"
                    )
                completed[capability] = recovered
            sealed = seal_v32_actual_capability_qualification_from_completed_attempts(
                project_root=evidence_store.project_root,
                evidence_store=evidence_store,
                qualification_id=qualification_id,
                qualification_authority=qualification_authority,
                qualification_authority_binding=qualification_authority_binding,
                completed_attempts=completed,
            )
        except Exception as exc:
            failed = _next_checkpoint(
                checkpoint,
                updated_at=seal_boundary_at,
                status="FAILED_CLOSED",
                boundary="QUALIFICATION_SEAL_FAILED_CLOSED",
                failure_code=(
                    "QUALIFICATION_SEAL_FAILED:"
                    f"{_stable_exception_failure_chain(exc)}"
                ),
            )
            controller_store.append(failed)
            return {
                "runtime_status": "FAILED_CLOSED",
                "boundary_kind": "QUALIFICATION_SEAL_FAILED_CLOSED",
                "checkpoint": failed,
            }
        after = _next_checkpoint(
            checkpoint,
            updated_at=seal_boundary_at,
            status="COMPLETE",
            boundary="QUALIFICATION_RECEIPT_SEALED",
            qualification_receipt_binding=sealed["qualification_receipt_binding"],
        )
        controller_store.append(after)
        return {"runtime_status": "COMPLETE", "boundary_kind": "QUALIFICATION_RECEIPT_SEALED", "checkpoint": after, "qualification": sealed}

    capability = next(
        name
        for name in ATTEMPT_ORDER
        if checkpoint["capability_states"][name]["status"] != "COMPLETE"
    )
    state = checkpoint["capability_states"][capability]
    if state["status"] == "READY":
        reserved_at = _clock(clock)
        recovered_reservation = evidence_store.load_attempt_reservation(capability)
        if recovered_reservation is None:
            reserved = evidence_store.reserve_attempt(
                capability=capability,
                qualification_run_id=str(qualification_authority["run_id"]),
                target_run_id=str(qualification_authority["target_run_id"]),
                qualification_authority_digest=authority_digest,
                reserved_at=reserved_at,
            )
        else:
            reserved = recovered_reservation
            reserved_at = str(reserved["reservation"]["reserved_at"])
        states = {name: dict(checkpoint["capability_states"][name]) for name in ATTEMPT_ORDER}
        states[capability] = {
            **_empty_capability_state(),
            "status": "PENDING",
            "reservation_binding": reserved["reservation_binding"],
            "pending_reason": "ATTEMPT_RESERVED_NOT_STARTED",
        }
        after = _next_checkpoint(
            checkpoint,
            updated_at=reserved_at,
            states=states,
            boundary=f"ATTEMPT_RESERVED:{capability}",
        )
        controller_store.append(after)
        return {"runtime_status": "PENDING", "boundary_kind": f"ATTEMPT_RESERVED:{capability}", "checkpoint": after}

    reservation = evidence_store.load_attempt_reservation(capability)
    if reservation is None or reservation["reservation_binding"] != state["reservation_binding"]:
        raise V32ActualCapabilityQualificationControllerError(
            "V32_ACTUAL_CONTROLLER_RESERVATION_MISSING"
        )
    progress_validated = False
    progress_boundary_at: str | None = None
    try:
        progress = attempt_ports[capability].advance_once(
            qualification_authority=qualification_authority,
            reservation=reservation["reservation"],
            reservation_binding=reservation["reservation_binding"],
            resume_token=state["resume_token"],
            resume_requested_at=state["resume_requested_at"],
        )
        verify_v32_actual_capability_attempt_progress_v1(
            progress,
            evidence_root_verifier=evidence_store.verify_evidence_root,
        )
        if progress.get("capability") != capability:
            raise V32ActualCapabilityQualificationControllerError(
                "V32_ACTUAL_CONTROLLER_PORT_CAPABILITY_DRIFT"
            )
        if progress["status"] == "COMPLETE":
            durable_root = evidence_store.load_binding(
                progress["evidence_root_binding"],
                verifier=evidence_store.verify_evidence_root,
            )
            if (
                durable_root != dict(progress["evidence_root"])
                or progress["evidence_root_binding"].get("path")
                != evidence_store.root_ref(capability)
            ):
                raise V32ActualCapabilityQualificationControllerError(
                    "V32_ACTUAL_CONTROLLER_DURABLE_ROOT_MISMATCH"
                )
        progress_validated = True
        if (
            progress["status"] == "PENDING"
            and progress["state_changed"] is False
            and progress["observed_state_digest"] == state["observed_state_digest"]
            and progress["pending_reason"] == state["pending_reason"]
            and progress["resume_token"] == state["resume_token"]
            and progress["resume_requested_at"] == state["resume_requested_at"]
        ):
            return {
                "runtime_status": "PENDING",
                "boundary_kind": "NO_ADVANCE_NOT_DUE",
                "checkpoint": checkpoint,
            }
        states = {
            name: dict(checkpoint["capability_states"][name])
            for name in ATTEMPT_ORDER
        }
        states[capability] = {
            "status": progress["status"],
            "reservation_binding": state["reservation_binding"],
            "evidence_root_binding": progress["evidence_root_binding"],
            "resume_token": progress["resume_token"],
            "resume_requested_at": progress["resume_requested_at"],
            "observed_state_digest": progress["observed_state_digest"],
            "pending_reason": progress["pending_reason"],
            "adapter_advances": int(state["adapter_advances"]) + 1,
        }
        progress_boundary_at = _clock(clock)
        after = _next_checkpoint(
            checkpoint,
            updated_at=progress_boundary_at,
            states=states,
            boundary=(
                f"ATTEMPT_COMPLETED:{capability}"
                if progress["status"] == "COMPLETE"
                else f"ATTEMPT_PENDING:{capability}"
            ),
        )
        controller_store.append(after)
    except Exception as exc:
        failure_at = progress_boundary_at
        if failure_at is None:
            failure_at = (
                str(checkpoint["updated_at"])
                if progress_validated
                else _clock(clock)
            )
        supplied_failure_binding = getattr(
            exc, "failure_evidence_binding", None
        )
        durable_failure_binding = None
        failure_chain = _stable_exception_failure_chain(exc)
        if supplied_failure_binding is not None:
            try:
                durable_failure_binding = _replay_failure_evidence_binding(
                    attempt_port=attempt_ports[capability],
                    binding_value=supplied_failure_binding,
                )
            except V32ActualCapabilityQualificationControllerError as replay_exc:
                failure_chain = (
                    f"{failure_chain}:"
                    f"{_stable_exception_failure_chain(replay_exc)}"
                )
                durable_failure_binding = None
        failed = _next_checkpoint(
            checkpoint,
            updated_at=failure_at,
            status="FAILED_CLOSED",
            boundary=f"ATTEMPT_FAILED_CLOSED:{capability}",
            failure_evidence_binding=durable_failure_binding,
            failure_code=(
                f"ATTEMPT_FAILED:{capability}:"
                f"{failure_chain}"
            ),
        )
        controller_store.append(failed)
        return {"runtime_status": "FAILED_CLOSED", "boundary_kind": f"ATTEMPT_FAILED_CLOSED:{capability}", "checkpoint": failed}
    return {"runtime_status": "PENDING", "boundary_kind": after["last_boundary_kind"], "checkpoint": after}


__all__ = [
    "DIGEST_FIELD",
    "LocalV32ActualCapabilityQualificationControllerStore",
    "SCHEMA_ID",
    "V32ActualCapabilityQualificationControllerError",
    "V32DurableQualificationAttemptPort",
    "advance_v32_actual_capability_qualification_controller_once",
    "build_v32_actual_capability_controller_genesis_v1",
    "verify_v32_actual_capability_controller_checkpoint_v1",
]
