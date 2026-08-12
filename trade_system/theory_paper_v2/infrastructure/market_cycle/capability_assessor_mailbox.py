"""Create-once transport for one real V3.3.2 capability assessor Worker.

The mailbox does not judge findings.  It binds the controller task to the
pre-outcome evidence basis and exposes the exact Agent-authored findings file
that the controller completion receipt attests.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import stat
from typing import Any, Mapping

from ...domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    canonical_digest,
    loads_json_strict,
)
from ...v32_durable_json import write_once_json


REQUEST_SCHEMA_ID = "agent-trade-emotion.v332-capability-assessor-request"
RESULT_SCHEMA_ID = "agent-trade-emotion.v332-capability-assessor-findings"
SCHEMA_VERSION = "1.0.0"
REQUEST_NAME = "capability-assessor-request.json"
RESULT_NAME = "capability-assessor-findings.json"
_MAX_BYTES = 8 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUEST_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "packet",
        "packet_sha256",
        "packet_size_bytes",
    }
)
_PACKET_FIELDS = frozenset(
    {
        "cycle_id",
        "task_id",
        "capability_id",
        "policy_sha256",
        "subject_agent_id",
        "evidence_kind",
        "task_basis",
        "task_basis_sha256",
        "capability_task_path",
        "issued_at",
        "assessment_due_at",
        "time_budget_seconds",
        "theory_identity",
        "output_contract",
        "instructions",
    }
)
_RESULT_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "worker_id",
        "capability_id",
        "task_id",
        "task_sha256",
        "assessor_execution_ref",
        "completed_at",
        "findings",
    }
)


class CapabilityAssessorMailboxError(RuntimeError):
    """The assessor request or result failed its exact transport contract."""


def _time(value: object, *, code: str) -> datetime:
    if type(value) is not str or not value:
        raise CapabilityAssessorMailboxError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CapabilityAssessorMailboxError(code) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CapabilityAssessorMailboxError(code)
    return parsed


class LocalCapabilityAssessorMailbox:
    """Own the assessor request/result paths inside the existing cycle root."""

    def __init__(self, runtime_root: Path | str) -> None:
        self._root = Path(runtime_root).absolute()
        self._cycles = self._root / "cycles"

    def _path(self, cycle_id: str, name: str) -> Path:
        if type(cycle_id) is not str or not cycle_id or "/" in cycle_id:
            raise CapabilityAssessorMailboxError("ASSESSOR_CYCLE_ID_INVALID")
        path = self._cycles / cycle_id / "transport" / name
        try:
            transport = path.parent.resolve(strict=True)
            transport.relative_to(self._cycles.resolve(strict=True))
            metadata = transport.lstat()
        except (FileNotFoundError, OSError, ValueError) as exc:
            raise CapabilityAssessorMailboxError(
                "ASSESSOR_TRANSPORT_PATH_INVALID"
            ) from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise CapabilityAssessorMailboxError("ASSESSOR_TRANSPORT_PATH_INVALID")
        return path

    def request_path(self, cycle_id: str) -> Path:
        return self._path(cycle_id, REQUEST_NAME)

    def result_path(self, cycle_id: str) -> Path:
        return self._path(cycle_id, RESULT_NAME)

    @staticmethod
    def _validate_packet(packet: Mapping[str, Any]) -> None:
        if (
            not isinstance(packet, Mapping)
            or frozenset(packet) != _PACKET_FIELDS
            or packet.get("evidence_kind") not in {"GENERAL", "PAPER"}
            or not isinstance(packet.get("task_basis"), Mapping)
            or packet.get("task_basis_sha256")
            != canonical_digest(packet["task_basis"])
            or not isinstance(packet.get("theory_identity"), Mapping)
            or type(packet.get("time_budget_seconds")) is not int
            or not (0 < packet["time_budget_seconds"] <= 86_400)
            or type(packet.get("capability_task_path")) is not str
            or not packet["capability_task_path"]
            or type(packet.get("subject_agent_id")) is not str
            or not packet["subject_agent_id"]
            or packet.get("output_contract") != RESULT_SCHEMA_ID
            or type(packet.get("instructions")) is not str
            or not packet["instructions"].strip()
            or type(packet.get("policy_sha256")) is not str
            or _SHA256_RE.fullmatch(packet["policy_sha256"]) is None
        ):
            raise CapabilityAssessorMailboxError("ASSESSOR_REQUEST_PACKET_INVALID")
        issued = _time(packet.get("issued_at"), code="ASSESSOR_REQUEST_TIME_INVALID")
        due = _time(
            packet.get("assessment_due_at"), code="ASSESSOR_REQUEST_TIME_INVALID"
        )
        if due <= issued:
            raise CapabilityAssessorMailboxError("ASSESSOR_REQUEST_TIME_INVALID")

    def issue(self, *, cycle_id: str, packet: Mapping[str, Any]) -> Path:
        self._validate_packet(packet)
        if packet.get("cycle_id") != cycle_id:
            raise CapabilityAssessorMailboxError("ASSESSOR_REQUEST_CYCLE_MISMATCH")
        packet_document = dict(packet)
        packet_raw = canonical_bytes(packet_document)
        document = {
            "schema_id": REQUEST_SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "cycle_id": cycle_id,
            "packet": packet_document,
            "packet_sha256": canonical_digest(packet_document),
            "packet_size_bytes": len(packet_raw),
        }
        try:
            status = write_once_json(self.request_path(cycle_id), document)
        except (OSError, CanonicalContractError) as exc:
            raise CapabilityAssessorMailboxError(
                "ASSESSOR_REQUEST_WRITE_ONCE_CONFLICT"
            ) from exc
        if status not in {"CREATED", "EXISTING_IDENTICAL"}:
            raise CapabilityAssessorMailboxError(
                "ASSESSOR_REQUEST_WRITE_ONCE_CONFLICT"
            )
        self.load_request(cycle_id)
        return self.request_path(cycle_id).resolve(strict=True)

    @staticmethod
    def _read(path: Path, *, code: str) -> tuple[Mapping[str, Any], bytes]:
        try:
            metadata = path.lstat()
            if (
                stat.S_ISLNK(metadata.st_mode)
                or not stat.S_ISREG(metadata.st_mode)
                or metadata.st_size < 2
                or metadata.st_size > _MAX_BYTES
            ):
                raise OSError
            raw = path.read_bytes()
            value = loads_json_strict(raw)
        except (FileNotFoundError, OSError, CanonicalContractError) as exc:
            raise CapabilityAssessorMailboxError(code) from exc
        if not isinstance(value, Mapping) or canonical_bytes(value) + b"\n" != raw:
            raise CapabilityAssessorMailboxError(code)
        return value, raw

    def load_request(self, cycle_id: str) -> Mapping[str, Any]:
        value, _ = self._read(
            self.request_path(cycle_id), code="ASSESSOR_REQUEST_INVALID"
        )
        packet = value.get("packet")
        if (
            frozenset(value) != _REQUEST_FIELDS
            or value.get("schema_id") != REQUEST_SCHEMA_ID
            or value.get("schema_version") != SCHEMA_VERSION
            or value.get("cycle_id") != cycle_id
            or not isinstance(packet, Mapping)
            or value.get("packet_sha256") != canonical_digest(packet)
            or value.get("packet_size_bytes") != len(canonical_bytes(packet))
        ):
            raise CapabilityAssessorMailboxError("ASSESSOR_REQUEST_INVALID")
        self._validate_packet(packet)
        return value

    def load_result(self, cycle_id: str) -> tuple[Mapping[str, Any], bytes]:
        value, raw = self._read(
            self.result_path(cycle_id), code="ASSESSOR_RESULT_INVALID"
        )
        if (
            frozenset(value) != _RESULT_FIELDS
            or value.get("schema_id") != RESULT_SCHEMA_ID
            or value.get("schema_version") != SCHEMA_VERSION
            or value.get("cycle_id") != cycle_id
            or value.get("worker_id") != "capability-assessor-v1"
            or type(value.get("findings")) is not list
            or not value["findings"]
            or not all(isinstance(item, Mapping) for item in value["findings"])
            or type(value.get("task_sha256")) is not str
            or _SHA256_RE.fullmatch(value["task_sha256"]) is None
            or type(value.get("assessor_execution_ref")) is not str
            or not value["assessor_execution_ref"]
        ):
            raise CapabilityAssessorMailboxError("ASSESSOR_RESULT_INVALID")
        _time(value.get("completed_at"), code="ASSESSOR_RESULT_INVALID")
        return value, raw


__all__ = [
    "CapabilityAssessorMailboxError",
    "LocalCapabilityAssessorMailbox",
    "REQUEST_NAME",
    "REQUEST_SCHEMA_ID",
    "RESULT_NAME",
    "RESULT_SCHEMA_ID",
    "SCHEMA_VERSION",
]
