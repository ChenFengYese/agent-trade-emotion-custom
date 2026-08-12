"""Write-once local transport for an Agent-authored paper execution intent."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
from pathlib import Path
import re
import stat
from typing import Any, Callable, Mapping

from ...domain.contracts.canonical import (
    canonical_bytes,
    loads_json_strict,
)
from ...domain.market_cycle.paper import (
    PAPER_AGENT_ACTIONS,
    PaperContractError,
    PaperExecutionIntentV1,
)
from ...v32_durable_json import write_once_json


_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_SAFE_TASK_REF = re.compile(r"[A-Za-z0-9/][A-Za-z0-9._:@+\-/]{0,255}\Z")
_AGENT_REQUEST_PATH = Path("transport/agent-request.json")
_INTENT_REQUEST_PATH = Path("transport/paper-execution-intent-request.json")
_INTENT_PATH = Path("transport/paper-execution-intent.json")
_RECEIPT_PATH = Path("transport/paper-execution-intent-receipt.json")


class PaperExecutionIntentMailboxError(ValueError):
    """The local Agent intent transport is absent, unsafe, or inconsistent."""


@dataclass(frozen=True, slots=True)
class ReceivedPaperExecutionIntent:
    intent: PaperExecutionIntentV1
    received_at: str
    intent_document_sha256: str
    receipt_sha256: str


@dataclass(frozen=True, slots=True)
class IssuedPaperExecutionIntentRequest:
    document: Mapping[str, Any]
    request_sha256: str


class LocalPaperExecutionIntentMailbox:
    """Read Agent bytes and create one immutable, trusted-time receipt."""

    def __init__(self, cycles_root: Path, *, clock: Callable[[], str]) -> None:
        if not callable(clock):
            raise PaperExecutionIntentMailboxError("PAPER_INTENT_CLOCK_INVALID")
        self._root = Path(cycles_root)
        self._clock = clock

    @staticmethod
    def _cycle(value: str) -> str:
        if not isinstance(value, str) or _SAFE_ID.fullmatch(value) is None:
            raise PaperExecutionIntentMailboxError("PAPER_INTENT_CYCLE_ID_INVALID")
        return value

    def intent_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _INTENT_PATH

    def intent_request_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _INTENT_REQUEST_PATH

    def receipt_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _RECEIPT_PATH

    @staticmethod
    def _read_document(path: Path) -> tuple[dict[str, object], bytes]:
        try:
            metadata = path.lstat()
        except FileNotFoundError as exc:
            raise PaperExecutionIntentMailboxError(
                "PAPER_EXECUTION_INTENT_PENDING"
            ) from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise PaperExecutionIntentMailboxError("PAPER_INTENT_DOCUMENT_UNSAFE")
        raw = path.read_bytes()
        try:
            document = loads_json_strict(raw)
        except ValueError as exc:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_DOCUMENT_INVALID"
            ) from exc
        if canonical_bytes(document) + b"\n" != raw:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_DOCUMENT_NOT_CANONICAL"
            )
        return document, raw

    @staticmethod
    def _moment(value: object, *, code: str) -> datetime:
        try:
            result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise PaperExecutionIntentMailboxError(code) from exc
        if result.tzinfo is None or result.utcoffset() is None:
            raise PaperExecutionIntentMailboxError(code)
        return result

    def issue_request(
        self,
        cycle_id: str,
        *,
        logical_agent_id: str,
        agent_generation: int,
        physical_task_id: str,
        decision_sha256: str,
        issued_at: str,
        valid_until: str,
    ) -> IssuedPaperExecutionIntentRequest:
        """Freeze the exact Agent output request before accepting an intent."""

        safe_cycle = self._cycle(cycle_id)
        if (
            not isinstance(logical_agent_id, str)
            or _SAFE_ID.fullmatch(logical_agent_id) is None
            or type(agent_generation) is not int
            or agent_generation < 1
            or not isinstance(physical_task_id, str)
            or _SAFE_TASK_REF.fullmatch(physical_task_id) is None
            or not isinstance(decision_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", decision_sha256) is None
            or self._moment(valid_until, code="PAPER_INTENT_REQUEST_TIME_INVALID")
            <= self._moment(issued_at, code="PAPER_INTENT_REQUEST_TIME_INVALID")
        ):
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_REQUEST_BINDING_INVALID"
            )
        agent_request, agent_request_raw = self._read_document(
            self._root / safe_cycle / _AGENT_REQUEST_PATH
        )
        packet = agent_request.get("packet")
        paper_context = (
            packet.get("paper_context") if isinstance(packet, Mapping) else None
        )
        head = (
            paper_context.get("ledger_head")
            if isinstance(paper_context, Mapping)
            else None
        )
        account = (
            paper_context.get("account")
            if isinstance(paper_context, Mapping)
            else None
        )
        packet_sha256 = agent_request.get("packet_sha256")
        if (
            not isinstance(packet, Mapping)
            or hashlib.sha256(canonical_bytes(packet)).hexdigest()
            != packet_sha256
            or packet.get("cycle_id") != safe_cycle
            or not isinstance(paper_context, Mapping)
            or not isinstance(head, Mapping)
            or not isinstance(account, Mapping)
            or head.get("record_sha256") is None
            or type(head.get("revision")) is not int
            or head.get("revision", 0) < 1
            or account.get("account_id") is None
            or account.get("owner_logical_agent_id") != logical_agent_id
            or account.get("owner_agent_generation") != agent_generation
            or paper_context.get("paper_context_sha256") is None
        ):
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_REQUEST_CONTEXT_INVALID"
            )
        document = {
            "schema_id": "agent-trade-emotion.paper-execution-intent-request",
            "schema_version": "1.0.0",
            "cycle_id": safe_cycle,
            "logical_agent_id": logical_agent_id,
            "agent_generation": agent_generation,
            "physical_task_id": physical_task_id,
            "decision_request_sha256": packet_sha256,
            "agent_request_document_sha256": hashlib.sha256(
                agent_request_raw
            ).hexdigest(),
            "paper_context_sha256": paper_context["paper_context_sha256"],
            "ledger_head_record_sha256": head["record_sha256"],
            "expected_account_version": head["revision"],
            "account_id": account["account_id"],
            "symbol": account.get("permitted_symbol"),
            "decision_sha256": decision_sha256,
            "issued_at": issued_at,
            "valid_until": valid_until,
            "allowed_actions": sorted(PAPER_AGENT_ACTIONS),
            "output_schema_id": "agent-trade-emotion.paper-execution-intent",
            "output_schema_version": "1.2.0",
            "output_relative_path": _INTENT_PATH.as_posix(),
            "instructions": (
                "Return one canonical Agent-owned intent. The system may "
                "permit or block it but must not choose its action or size."
            ),
        }
        path = self.intent_request_path(safe_cycle)
        write_once_json(path, document)
        sealed, raw = self._read_document(path)
        if sealed != document:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_REQUEST_WRITE_ONCE_CONFLICT"
            )
        return IssuedPaperExecutionIntentRequest(
            document=sealed,
            request_sha256=hashlib.sha256(raw).hexdigest(),
        )

    def receive(self, cycle_id: str) -> ReceivedPaperExecutionIntent:
        safe_cycle = self._cycle(cycle_id)
        intent_request, intent_request_raw = self._read_document(
            self.intent_request_path(safe_cycle)
        )
        document, raw = self._read_document(self.intent_path(safe_cycle))
        try:
            intent = PaperExecutionIntentV1.from_dict(document)
        except PaperContractError as exc:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_CONTRACT_INVALID"
            ) from exc
        if intent.decision_cycle_id != safe_cycle:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_CYCLE_BINDING_MISMATCH"
            )
        try:
            request_valid_until = self._moment(
                intent_request["valid_until"],
                code="PAPER_INTENT_REQUEST_TIME_INVALID",
            )
            authored_at = self._moment(
                intent.authored_at, code="PAPER_INTENT_REQUEST_TIME_INVALID"
            )
            intent_valid_until = self._moment(
                intent.valid_until, code="PAPER_INTENT_REQUEST_TIME_INVALID"
            )
        except KeyError as exc:
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_REQUEST_BINDING_INVALID"
            ) from exc
        if (
            intent_request.get("schema_id")
            != "agent-trade-emotion.paper-execution-intent-request"
            or intent_request.get("schema_version") != "1.0.0"
            or intent.execution_intent_request_sha256
            != hashlib.sha256(intent_request_raw).hexdigest()
            or intent.decision_request_sha256
            != intent_request.get("decision_request_sha256")
            or intent.paper_context_sha256
            != intent_request.get("paper_context_sha256")
            or intent.ledger_head_record_sha256
            != intent_request.get("ledger_head_record_sha256")
            or intent.decision_sha256
            != intent_request.get("decision_sha256")
            or intent.account_id != intent_request.get("account_id")
            or intent.logical_agent_id
            != intent_request.get("logical_agent_id")
            or intent.agent_generation
            != intent_request.get("agent_generation")
            or intent.expected_account_version
            != intent_request.get("expected_account_version")
            or intent.symbol != intent_request.get("symbol")
            or intent.action not in intent_request.get("allowed_actions", ())
            or authored_at
            < self._moment(
                intent_request.get("issued_at"),
                code="PAPER_INTENT_REQUEST_TIME_INVALID",
            )
            or intent_valid_until > request_valid_until
        ):
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_REQUEST_BINDING_MISMATCH"
            )
        document_sha256 = hashlib.sha256(raw).hexdigest()
        receipt_path = self.receipt_path(safe_cycle)
        try:
            receipt, receipt_raw = self._read_document(receipt_path)
        except PaperExecutionIntentMailboxError as exc:
            if str(exc) != "PAPER_EXECUTION_INTENT_PENDING":
                raise
            receipt = {
                "schema_id": "agent-trade-emotion.paper-execution-intent-receipt",
                "schema_version": "1.0.0",
                "cycle_id": safe_cycle,
                "intent_sha256": intent.intent_sha256,
                "intent_document_sha256": document_sha256,
                "received_at": self._clock(),
            }
            write_once_json(receipt_path, receipt)
            receipt, receipt_raw = self._read_document(receipt_path)
        if (
            frozenset(receipt)
            != {
                "schema_id",
                "schema_version",
                "cycle_id",
                "intent_sha256",
                "intent_document_sha256",
                "received_at",
            }
            or receipt.get("schema_id")
            != "agent-trade-emotion.paper-execution-intent-receipt"
            or receipt.get("schema_version") != "1.0.0"
            or receipt.get("cycle_id") != safe_cycle
            or receipt.get("intent_sha256") != intent.intent_sha256
            or receipt.get("intent_document_sha256") != document_sha256
            or not isinstance(receipt.get("received_at"), str)
        ):
            raise PaperExecutionIntentMailboxError(
                "PAPER_INTENT_RECEIPT_BINDING_INVALID"
            )
        return ReceivedPaperExecutionIntent(
            intent=intent,
            received_at=str(receipt["received_at"]),
            intent_document_sha256=document_sha256,
            receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(),
        )


__all__ = [
    "LocalPaperExecutionIntentMailbox",
    "IssuedPaperExecutionIntentRequest",
    "PaperExecutionIntentMailboxError",
    "ReceivedPaperExecutionIntent",
]
