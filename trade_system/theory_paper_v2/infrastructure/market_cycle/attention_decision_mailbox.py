"""Write-once transport for one Agent-authored attention decision.

The issued sidecar contains only already-sealed facts and transport bounds.
The trading Agent still writes the existing :class:`AttentionRequest` contract
directly, including the mode, timing window, reason, and requested focus.  A
trusted receipt binds those Agent-owned bytes to the exact plan, paper ledger
head, admitted data cursor, and logical-Agent generation that were shown to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
from pathlib import Path
import re
import stat
from typing import Any, Callable, Mapping

from ...application.market_cycle.attention import AttentionService
from ...domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    canonical_digest,
    loads_json_strict,
)
from ...domain.market_cycle.attention import (
    ATTENTION_MODES,
    AttentionContractError,
    AttentionRequest,
)
from ...domain.market_cycle.contracts import (
    BehaviorPlan,
    InputSnapshot,
    MarketCycleContractError,
)
from ...domain.market_cycle.data import AssetDataSliceV1
from ...v32_durable_json import write_once_json
from .repository import MarketCycleRepositoryError


_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_AGENT_REQUEST_PATH = Path("transport/agent-request.json")
_DECISION_REQUEST_PATH = Path("transport/attention-decision-request.json")
_DECISION_PATH = Path("transport/attention-decision.json")
_RECEIPT_PATH = Path("transport/attention-decision-receipt.json")
_REQUEST_SCHEMA_ID = "agent-trade-emotion.attention-decision-request"
_RECEIPT_SCHEMA_ID = "agent-trade-emotion.attention-decision-receipt"
_SCHEMA_VERSION = "1.0.0"
_AGENT_REQUEST_SCHEMA_ID = (
    "agent_trade_emotion_market_cycle_agent_decision_request"
)
_AGENT_REQUEST_SCHEMA_VERSION = "1.0.0"
_PAPER_CONTEXT_SCHEMA_ID = "agent-trade-emotion.v332-paper-decision-context"
_PAPER_CONTEXT_SCHEMA_VERSION = "1.2.0"
_OUTPUT_CONTRACT_SCHEMA_ID = (
    "agent-trade-emotion.attention-decision-output-contract"
)
_OUTPUT_CONTRACT_SCHEMA_VERSION = "1.1.0"
_CANONICAL_ENCODING = (
    "RFC8259_CANONICAL_COMPACT_UTF8_SORTED_KEYS_PLUS_ONE_NEWLINE"
)
_LEGACY_OUTPUT_CONTRACT = (
    "trade_system.theory_paper_v2.domain.market_cycle.attention."
    "AttentionRequest"
)
_ATTENTION_OUTPUT_FIELDS = (
    "request_id",
    "logical_agent_id",
    "agent_generation",
    "continuity_nonce",
    "symbol",
    "mode",
    "issued_at",
    "continue_until",
    "earliest_wake_at",
    "latest_useful_at",
    "reason_summary",
    "requested_focus",
    "hypothesis_or_episode_ref",
    "position_and_open_order_ref",
    "data_cursor",
    "supersedes",
)

_ISSUED_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "logical_agent_id",
        "agent_generation",
        "continuity_nonce",
        "symbol",
        "account_id",
        "expected_account_version",
        "ledger_head_record_sha256",
        "paper_context_sha256",
        "decision_request_sha256",
        "agent_request_document_sha256",
        "behavior_plan_id",
        "behavior_plan_sha256",
        "agent_decision_sha256",
        "data_slice_sha256",
        "data_cursor",
        "attention_revision",
        "required_supersedes",
        "issued_at",
        "valid_until",
        "output_contract",
        "output_relative_path",
        "instructions",
    }
)
_RECEIPT_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "attention_decision_request_sha256",
        "agent_request_document_sha256",
        "behavior_plan_sha256",
        "paper_context_sha256",
        "ledger_head_record_sha256",
        "data_cursor",
        "logical_agent_id",
        "agent_generation",
        "continuity_nonce",
        "symbol",
        "account_id",
        "attention_request_id",
        "attention_request_sha256",
        "attention_document_sha256",
        "received_at",
    }
)


class AttentionDecisionMailboxError(ValueError):
    """The local attention-decision transport is unsafe or inconsistent."""


@dataclass(frozen=True, slots=True)
class IssuedAttentionDecisionRequest:
    document: Mapping[str, Any]
    request_sha256: str


@dataclass(frozen=True, slots=True)
class ReceivedAttentionDecision:
    request: AttentionRequest
    received_at: str
    decision_document_sha256: str
    receipt_sha256: str


@dataclass(frozen=True, slots=True)
class _IssueBindings:
    agent_request_document_sha256: str
    decision_request_sha256: str
    paper_context_sha256: str
    ledger_head_record_sha256: str
    expected_account_version: int
    account: "_PaperAccountBinding"
    plan: BehaviorPlan
    behavior_plan_sha256: str
    data_slice_sha256: str


@dataclass(frozen=True, slots=True)
class _PaperAccountBinding:
    account_id: str
    version: int
    owner_logical_agent_id: str
    owner_agent_generation: int
    permitted_symbol: str


def _moment(value: object, *, code: str) -> datetime:
    if not isinstance(value, str):
        raise AttentionDecisionMailboxError(code)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttentionDecisionMailboxError(code) from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise AttentionDecisionMailboxError(code)
    return result


def _attention_output_contract(
    *,
    cycle_id: str,
    logical_agent_id: str,
    agent_generation: int,
    continuity_nonce: str,
    symbol: str,
    account_id: str,
    data_cursor: str,
    required_supersedes: str | None,
    issued_at: str,
    valid_until: str,
) -> dict[str, Any]:
    """Return the complete Agent-visible output schema for one request.

    The contract deliberately describes JSON and cross-field constraints rather
    than naming a Python class.  A paper-action worker can therefore author the
    document from its task inputs without importing this repository.
    """

    return {
        "schema_id": _OUTPUT_CONTRACT_SCHEMA_ID,
        "schema_version": _OUTPUT_CONTRACT_SCHEMA_VERSION,
        "canonical_encoding": _CANONICAL_ENCODING,
        "output_relative_path": _DECISION_PATH.as_posix(),
        # ``exact_fields`` is the literal wire order, not the domain model's
        # presentation order.  This prevents an external Agent from following
        # the published list while still producing non-canonical bytes.
        "exact_fields": sorted(_ATTENTION_OUTPUT_FIELDS),
        "fixed_values": {
            "logical_agent_id": logical_agent_id,
            "agent_generation": agent_generation,
            "continuity_nonce": continuity_nonce,
            "symbol": symbol,
            "hypothesis_or_episode_ref": cycle_id,
            "position_and_open_order_ref": account_id,
            "data_cursor": data_cursor,
            "supersedes": required_supersedes,
        },
        "field_constraints": {
            "request_id": "SAFE_IDENTIFIER_1_TO_256_CHARS",
            "mode": {"allowed_values": sorted(ATTENTION_MODES)},
            "issued_at": {
                "type": "ISO8601_WITH_EXPLICIT_OFFSET",
                "minimum_inclusive": issued_at,
                "maximum_exclusive": valid_until,
            },
            "latest_useful_at": {
                "type": "ISO8601_WITH_EXPLICIT_OFFSET",
                "after": "issued_at",
                "maximum_inclusive": valid_until,
            },
            "continue_until": {
                "type": "ISO8601_WITH_EXPLICIT_OFFSET_OR_NULL",
                "range_inclusive": ["issued_at", "latest_useful_at"],
            },
            "earliest_wake_at": {
                "type": "ISO8601_WITH_EXPLICIT_OFFSET_OR_NULL",
                "range_inclusive": ["issued_at", "latest_useful_at"],
            },
            "reason_summary": "NON_EMPTY_READABLE_UTF8_MAX_16384_CHARS",
            "requested_focus": "NON_EMPTY_READABLE_UTF8_MAX_16384_CHARS",
        },
        "mode_constraints": {
            "CONTINUE_NOW": {
                "continue_until": "NON_NULL",
                "earliest_wake_at": None,
            },
            "WAKE_AFTER": {
                "continue_until": None,
                "earliest_wake_at": "NON_NULL",
            },
            "RELEASE": {
                "continue_until": None,
                "earliest_wake_at": "NON_NULL",
            },
            "OTHER": {
                "exactly_one_non_null": [
                    "continue_until",
                    "earliest_wake_at",
                ]
            },
        },
        "global_constraints": [
            "EXACT_FIELDS_IS_CANONICAL_WIRE_ORDER_FOR_THIS_OBJECT",
            "ALL_OBJECT_KEYS_RECURSIVELY_ASCENDING_UTF16_CODE_UNITS",
            "EXACTLY_ONE_OF_CONTINUE_UNTIL_OR_EARLIEST_WAKE_AT_IS_NON_NULL",
            "REQUEST_ID_MUST_NOT_EQUAL_SUPERSEDES",
            "AGENT_CHOOSES_MODE_TIMING_REASON_AND_REQUESTED_FOCUS",
        ],
    }


class LocalAttentionDecisionMailbox:
    """Freeze fact bindings, then receive one exact Agent attention request."""

    def __init__(
        self,
        cycles_root: Path,
        *,
        cycle_repository: object,
        attention: AttentionService,
        clock: Callable[[], str],
    ) -> None:
        if not callable(getattr(cycle_repository, "load_artifact", None)):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_CYCLE_REPOSITORY_INVALID"
            )
        if not isinstance(attention, AttentionService):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_SERVICE_INVALID"
            )
        if not callable(clock):
            raise AttentionDecisionMailboxError("ATTENTION_DECISION_CLOCK_INVALID")
        self._root = Path(cycles_root)
        self._cycles = cycle_repository
        self._attention = attention
        self._clock = clock

    @staticmethod
    def _cycle(value: str) -> str:
        if not isinstance(value, str) or _SAFE_ID.fullmatch(value) is None:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_CYCLE_ID_INVALID"
            )
        return value

    def decision_request_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _DECISION_REQUEST_PATH

    def decision_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _DECISION_PATH

    def receipt_path(self, cycle_id: str) -> Path:
        return self._root / self._cycle(cycle_id) / _RECEIPT_PATH

    @staticmethod
    def _read_document(
        path: Path, *, missing_code: str
    ) -> tuple[dict[str, Any], bytes]:
        try:
            metadata = path.lstat()
        except FileNotFoundError as exc:
            raise AttentionDecisionMailboxError(missing_code) from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_DOCUMENT_UNSAFE"
            )
        try:
            raw = path.read_bytes()
            document = loads_json_strict(raw)
        except (OSError, ValueError) as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_DOCUMENT_INVALID"
            ) from exc
        if canonical_bytes(document) + b"\n" != raw:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_DOCUMENT_NOT_CANONICAL"
            )
        return document, raw

    def _agent_request(
        self, cycle_id: str
    ) -> tuple[dict[str, Any], bytes, Mapping[str, Any], InputSnapshot]:
        document, raw = self._read_document(
            self._root / cycle_id / _AGENT_REQUEST_PATH,
            missing_code="ATTENTION_DECISION_AGENT_REQUEST_MISSING",
        )
        packet = document.get("packet")
        if (
            document.get("schema_id") != _AGENT_REQUEST_SCHEMA_ID
            or document.get("schema_version") != _AGENT_REQUEST_SCHEMA_VERSION
            or document.get("cycle_id") != cycle_id
            or not isinstance(packet, Mapping)
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_AGENT_REQUEST_INVALID"
            )
        packet_bytes = canonical_bytes(packet)
        if (
            document.get("packet_sha256")
            != hashlib.sha256(packet_bytes).hexdigest()
            or document.get("packet_size_bytes") != len(packet_bytes)
            or packet.get("cycle_id") != cycle_id
            or packet.get("request_id") != document.get("request_id")
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_AGENT_REQUEST_INVALID"
            )
        try:
            snapshot = InputSnapshot.from_dict(packet["input_snapshot"])
        except (KeyError, TypeError, MarketCycleContractError) as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_SNAPSHOT_INVALID"
            ) from exc
        if snapshot.cycle_id != cycle_id:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_SNAPSHOT_INVALID"
            )
        return document, raw, packet, snapshot

    @staticmethod
    def _paper_bindings(
        packet: Mapping[str, Any], *, cycle_id: str
    ) -> tuple[Mapping[str, Any], Mapping[str, Any], _PaperAccountBinding]:
        context = packet.get("paper_context")
        if (
            not isinstance(context, Mapping)
            or context.get("schema_id") != _PAPER_CONTEXT_SCHEMA_ID
            or context.get("schema_version") != _PAPER_CONTEXT_SCHEMA_VERSION
            or context.get("status") != "OBSERVED"
            or context.get("cycle_id") != cycle_id
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_PAPER_CONTEXT_INVALID"
            )
        expected_context_sha256 = canonical_digest(
            {
                key: context[key]
                for key in context
                if key != "paper_context_sha256"
            }
        )
        if context.get("paper_context_sha256") != expected_context_sha256:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_PAPER_CONTEXT_INVALID"
            )
        head = context.get("ledger_head")
        account_document = context.get("account")
        if (
            not isinstance(head, Mapping)
            or frozenset(head) != {"revision", "record_sha256"}
            or type(head.get("revision")) is not int
            or head.get("revision", 0) < 1
            or not isinstance(head.get("record_sha256"), str)
            or _SHA256.fullmatch(str(head["record_sha256"])) is None
            or not isinstance(account_document, Mapping)
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_LEDGER_HEAD_INVALID"
            )
        account_id = account_document.get("account_id")
        version = account_document.get("version")
        logical_agent_id = account_document.get("owner_logical_agent_id")
        agent_generation = account_document.get("owner_agent_generation")
        permitted_symbol = account_document.get("permitted_symbol")
        if (
            not isinstance(account_id, str)
            or _SAFE_ID.fullmatch(account_id) is None
            or type(version) is not int
            or version < 1
            or not isinstance(logical_agent_id, str)
            or _SAFE_ID.fullmatch(logical_agent_id) is None
            or type(agent_generation) is not int
            or agent_generation < 1
            or not isinstance(permitted_symbol, str)
            or not permitted_symbol
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_ACCOUNT_INVALID"
            )
        account = _PaperAccountBinding(
            account_id=account_id,
            version=version,
            owner_logical_agent_id=logical_agent_id,
            owner_agent_generation=agent_generation,
            permitted_symbol=permitted_symbol,
        )
        if account.version != head["revision"]:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_ACCOUNT_HEAD_MISMATCH"
            )
        return context, head, account

    def _issue_bindings(
        self, cycle_id: str, *, data_slice: AssetDataSliceV1
    ) -> _IssueBindings:
        document, raw, packet, snapshot = self._agent_request(cycle_id)
        context, head, account = self._paper_bindings(packet, cycle_id=cycle_id)
        try:
            plan = BehaviorPlan.from_dict(
                self._cycles.load_artifact(cycle_id, "BehaviorPlan")
            )
        except (MarketCycleRepositoryError, TypeError, ValueError) as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_BEHAVIOR_PLAN_NOT_SEALED"
            ) from exc
        if not isinstance(data_slice, AssetDataSliceV1):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_DATA_SLICE_INVALID"
            )
        data_evidence = context.get("data_evidence")
        data_slice_sha256 = canonical_digest(data_slice.to_dict())
        snapshot_ref = packet.get("input_snapshot_ref")
        if (
            plan.cycle_id != cycle_id
            or plan.agent_request_sha256 != document.get("packet_sha256")
            or not isinstance(snapshot_ref, Mapping)
            or context.get("snapshot_ref") != snapshot_ref
            or not isinstance(data_evidence, Mapping)
            or data_evidence.get("profile_id") != data_slice.asset_profile_id
            or data_evidence.get("slice_sha256") != data_slice_sha256
            or data_evidence.get("raw_refs")
            != [item.to_dict() for item in data_slice.raw_refs]
            or data_slice.instrument_identity.venue_symbol != snapshot.instrument_id
            or data_slice.cutoff_at != snapshot.source_cutoff_at
            or data_slice.sealed_at != snapshot.decision_at
            or canonical_bytes(data_slice.core_observations)
            != canonical_bytes(snapshot.core_observations)
            or canonical_bytes(data_slice.optional_observations)
            != canonical_bytes(snapshot.optional_observations)
            or tuple(data_slice.raw_refs) != tuple(snapshot.raw_refs)
            or account.permitted_symbol != snapshot.instrument_id
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_SEALED_BINDING_MISMATCH"
            )
        return _IssueBindings(
            agent_request_document_sha256=hashlib.sha256(raw).hexdigest(),
            decision_request_sha256=str(document["packet_sha256"]),
            paper_context_sha256=str(context["paper_context_sha256"]),
            ledger_head_record_sha256=str(head["record_sha256"]),
            expected_account_version=int(head["revision"]),
            account=account,
            plan=plan,
            behavior_plan_sha256=canonical_digest(plan.to_dict()),
            data_slice_sha256=data_slice_sha256,
        )

    def issue_request(
        self,
        cycle_id: str,
        *,
        data_slice: AssetDataSliceV1,
        issued_at: str,
        valid_until: str,
    ) -> IssuedAttentionDecisionRequest:
        """Freeze current facts without selecting an attention mode or time."""

        safe_cycle = self._cycle(cycle_id)
        issued = _moment(issued_at, code="ATTENTION_DECISION_REQUEST_TIME_INVALID")
        valid = _moment(
            valid_until, code="ATTENTION_DECISION_REQUEST_TIME_INVALID"
        )
        if valid <= issued:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_TIME_INVALID"
            )
        bindings = self._issue_bindings(safe_cycle, data_slice=data_slice)
        if _moment(
            bindings.plan.sealed_at,
            code="ATTENTION_DECISION_BEHAVIOR_PLAN_TIME_INVALID",
        ) > issued:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_BEFORE_PLAN"
            )
        account = bindings.account
        state = self._attention.status(account.owner_logical_agent_id)
        registry = state.registry
        if (
            registry is None
            or registry.logical_agent_id != account.owner_logical_agent_id
            or registry.generation != account.owner_agent_generation
            or registry.symbol != account.permitted_symbol
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_AGENT_REGISTRY_MISMATCH"
            )
        document = {
            "schema_id": _REQUEST_SCHEMA_ID,
            "schema_version": _SCHEMA_VERSION,
            "cycle_id": safe_cycle,
            "logical_agent_id": registry.logical_agent_id,
            "agent_generation": registry.generation,
            "continuity_nonce": registry.continuity_nonce,
            "symbol": registry.symbol,
            "account_id": account.account_id,
            "expected_account_version": bindings.expected_account_version,
            "ledger_head_record_sha256": bindings.ledger_head_record_sha256,
            "paper_context_sha256": bindings.paper_context_sha256,
            "decision_request_sha256": bindings.decision_request_sha256,
            "agent_request_document_sha256": (
                bindings.agent_request_document_sha256
            ),
            "behavior_plan_id": bindings.plan.plan_id,
            "behavior_plan_sha256": bindings.behavior_plan_sha256,
            "agent_decision_sha256": bindings.plan.agent_decision_sha256,
            "data_slice_sha256": bindings.data_slice_sha256,
            "data_cursor": data_slice.data_cursor,
            "attention_revision": state.revision,
            "required_supersedes": state.active_request_id,
            "issued_at": issued_at,
            "valid_until": valid_until,
            "output_contract": _attention_output_contract(
                cycle_id=safe_cycle,
                logical_agent_id=registry.logical_agent_id,
                agent_generation=registry.generation,
                continuity_nonce=registry.continuity_nonce,
                symbol=registry.symbol,
                account_id=account.account_id,
                data_cursor=data_slice.data_cursor,
                required_supersedes=state.active_request_id,
                issued_at=issued_at,
                valid_until=valid_until,
            ),
            "output_relative_path": _DECISION_PATH.as_posix(),
            "instructions": (
                "Read output_contract and build all final bytes before the "
                "create-once write. Treat exact_fields as the canonical wire "
                "order for that object; recursively order every JSON object "
                "by ascending UTF-16 code units, use compact UTF-8, and write "
                "exactly one trailing LF. Never rewrite the file. You alone "
                "choose mode, timing, reason, and requested_focus; the system "
                "only checks frozen identity, account, data, and time bounds."
            ),
        }
        try:
            write_once_json(self.decision_request_path(safe_cycle), document)
        except CanonicalContractError as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_WRITE_ONCE_CONFLICT"
            ) from exc
        sealed, raw = self._read_document(
            self.decision_request_path(safe_cycle),
            missing_code="ATTENTION_DECISION_REQUEST_MISSING",
        )
        if sealed != document:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_WRITE_ONCE_CONFLICT"
            )
        return IssuedAttentionDecisionRequest(
            document=sealed,
            request_sha256=hashlib.sha256(raw).hexdigest(),
        )

    def _verify_issued_binding(
        self,
        cycle_id: str,
        issued: Mapping[str, Any],
    ) -> None:
        if (
            frozenset(issued) != _ISSUED_FIELDS
            or issued.get("schema_id") != _REQUEST_SCHEMA_ID
            or issued.get("schema_version") != _SCHEMA_VERSION
            or issued.get("cycle_id") != cycle_id
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_INVALID"
            )
        document, raw, packet, _ = self._agent_request(cycle_id)
        context, head, account = self._paper_bindings(packet, cycle_id=cycle_id)
        try:
            plan = BehaviorPlan.from_dict(
                self._cycles.load_artifact(cycle_id, "BehaviorPlan")
            )
        except (MarketCycleRepositoryError, TypeError, ValueError) as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_BEHAVIOR_PLAN_NOT_SEALED"
            ) from exc
        state = self._attention.status(account.owner_logical_agent_id)
        registry = state.registry
        expected_output_contract = _attention_output_contract(
            cycle_id=cycle_id,
            logical_agent_id=account.owner_logical_agent_id,
            agent_generation=account.owner_agent_generation,
            continuity_nonce=str(issued.get("continuity_nonce")),
            symbol=account.permitted_symbol,
            account_id=account.account_id,
            data_cursor=str(issued.get("data_cursor")),
            required_supersedes=(
                issued.get("required_supersedes")
                if isinstance(issued.get("required_supersedes"), str)
                else None
            ),
            issued_at=str(issued.get("issued_at")),
            valid_until=str(issued.get("valid_until")),
        )
        if (
            registry is None
            or registry.logical_agent_id != account.owner_logical_agent_id
            or registry.generation != account.owner_agent_generation
            or registry.continuity_nonce != issued.get("continuity_nonce")
            or registry.symbol != account.permitted_symbol
            or issued.get("decision_request_sha256")
            != document.get("packet_sha256")
            or issued.get("agent_request_document_sha256")
            != hashlib.sha256(raw).hexdigest()
            or issued.get("paper_context_sha256")
            != context.get("paper_context_sha256")
            or issued.get("ledger_head_record_sha256")
            != head.get("record_sha256")
            or issued.get("expected_account_version") != head.get("revision")
            or issued.get("account_id") != account.account_id
            or issued.get("logical_agent_id")
            != account.owner_logical_agent_id
            or issued.get("agent_generation")
            != account.owner_agent_generation
            or issued.get("symbol") != account.permitted_symbol
            or issued.get("behavior_plan_id") != plan.plan_id
            or issued.get("behavior_plan_sha256")
            != canonical_digest(plan.to_dict())
            or issued.get("agent_decision_sha256")
            != plan.agent_decision_sha256
            or (
                issued.get("output_contract") != expected_output_contract
                and issued.get("output_contract") != _LEGACY_OUTPUT_CONTRACT
            )
            or issued.get("output_relative_path") != _DECISION_PATH.as_posix()
            or not isinstance(issued.get("instructions"), str)
            or not str(issued["instructions"]).strip()
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_REQUEST_BINDING_MISMATCH"
            )

    def receive(self, cycle_id: str) -> ReceivedAttentionDecision:
        """Validate Agent bytes and create or replay one trusted receipt."""

        safe_cycle = self._cycle(cycle_id)
        issued, issued_raw = self._read_document(
            self.decision_request_path(safe_cycle),
            missing_code="ATTENTION_DECISION_REQUEST_MISSING",
        )
        self._verify_issued_binding(safe_cycle, issued)
        decision, decision_raw = self._read_document(
            self.decision_path(safe_cycle),
            missing_code="ATTENTION_DECISION_PENDING",
        )
        try:
            request = AttentionRequest.from_dict(decision)
        except (AttentionContractError, TypeError) as exc:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_CONTRACT_INVALID"
            ) from exc
        issued_at = _moment(
            issued["issued_at"], code="ATTENTION_DECISION_REQUEST_TIME_INVALID"
        )
        valid_until = _moment(
            issued["valid_until"], code="ATTENTION_DECISION_REQUEST_TIME_INVALID"
        )
        request_issued = _moment(
            request.issued_at, code="ATTENTION_DECISION_REQUEST_TIME_INVALID"
        )
        request_latest = _moment(
            request.latest_useful_at,
            code="ATTENTION_DECISION_REQUEST_TIME_INVALID",
        )
        if (
            request.logical_agent_id != issued.get("logical_agent_id")
            or request.agent_generation != issued.get("agent_generation")
            or request.continuity_nonce != issued.get("continuity_nonce")
            or request.symbol != issued.get("symbol")
            or request.hypothesis_or_episode_ref != safe_cycle
            or request.position_and_open_order_ref != issued.get("account_id")
            or request.data_cursor != issued.get("data_cursor")
            or request.supersedes != issued.get("required_supersedes")
            or request_issued < issued_at
            or request_latest > valid_until
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_OUTPUT_BINDING_MISMATCH"
            )
        state = self._attention.status(request.logical_agent_id)
        registry = state.registry
        existing = state.requests.get(request.request_id)
        if (
            registry is None
            or registry.generation != request.agent_generation
            or registry.continuity_nonce != request.continuity_nonce
            or registry.symbol != request.symbol
            or (
                existing is None
                and (
                    state.revision != issued.get("attention_revision")
                    or state.active_request_id
                    != issued.get("required_supersedes")
                )
            )
            or (existing is not None and existing != request)
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_CURRENT_AGENT_STATE_MISMATCH"
            )
        decision_document_sha256 = hashlib.sha256(decision_raw).hexdigest()
        issued_request_sha256 = hashlib.sha256(issued_raw).hexdigest()
        receipt_path = self.receipt_path(safe_cycle)
        try:
            receipt, receipt_raw = self._read_document(
                receipt_path,
                missing_code="ATTENTION_DECISION_RECEIPT_MISSING",
            )
        except AttentionDecisionMailboxError as exc:
            if str(exc) != "ATTENTION_DECISION_RECEIPT_MISSING":
                raise
            received_at = self._clock()
            received = _moment(
                received_at, code="ATTENTION_DECISION_RECEIVED_AT_INVALID"
            )
            if received < request_issued or received > valid_until:
                raise AttentionDecisionMailboxError(
                    "ATTENTION_DECISION_RECEIVED_OUTSIDE_WINDOW"
                )
            receipt = {
                "schema_id": _RECEIPT_SCHEMA_ID,
                "schema_version": _SCHEMA_VERSION,
                "cycle_id": safe_cycle,
                "attention_decision_request_sha256": issued_request_sha256,
                "agent_request_document_sha256": issued[
                    "agent_request_document_sha256"
                ],
                "behavior_plan_sha256": issued["behavior_plan_sha256"],
                "paper_context_sha256": issued["paper_context_sha256"],
                "ledger_head_record_sha256": issued[
                    "ledger_head_record_sha256"
                ],
                "data_cursor": issued["data_cursor"],
                "logical_agent_id": request.logical_agent_id,
                "agent_generation": request.agent_generation,
                "continuity_nonce": request.continuity_nonce,
                "symbol": request.symbol,
                "account_id": issued["account_id"],
                "attention_request_id": request.request_id,
                "attention_request_sha256": request.agent_owned_sha256,
                "attention_document_sha256": decision_document_sha256,
                "received_at": received_at,
            }
            try:
                write_once_json(receipt_path, receipt)
            except CanonicalContractError as exc:
                raise AttentionDecisionMailboxError(
                    "ATTENTION_DECISION_RECEIPT_WRITE_ONCE_CONFLICT"
                ) from exc
            receipt, receipt_raw = self._read_document(
                receipt_path,
                missing_code="ATTENTION_DECISION_RECEIPT_MISSING",
            )
        expected_receipt = {
            "schema_id": _RECEIPT_SCHEMA_ID,
            "schema_version": _SCHEMA_VERSION,
            "cycle_id": safe_cycle,
            "attention_decision_request_sha256": issued_request_sha256,
            "agent_request_document_sha256": issued[
                "agent_request_document_sha256"
            ],
            "behavior_plan_sha256": issued["behavior_plan_sha256"],
            "paper_context_sha256": issued["paper_context_sha256"],
            "ledger_head_record_sha256": issued["ledger_head_record_sha256"],
            "data_cursor": issued["data_cursor"],
            "logical_agent_id": request.logical_agent_id,
            "agent_generation": request.agent_generation,
            "continuity_nonce": request.continuity_nonce,
            "symbol": request.symbol,
            "account_id": issued["account_id"],
            "attention_request_id": request.request_id,
            "attention_request_sha256": request.agent_owned_sha256,
            "attention_document_sha256": decision_document_sha256,
            "received_at": receipt.get("received_at"),
        }
        if (
            frozenset(receipt) != _RECEIPT_FIELDS
            or receipt != expected_receipt
            or not isinstance(receipt.get("received_at"), str)
        ):
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_RECEIPT_BINDING_INVALID"
            )
        received_at = str(receipt["received_at"])
        received = _moment(
            received_at, code="ATTENTION_DECISION_RECEIVED_AT_INVALID"
        )
        if received < request_issued or received > valid_until:
            raise AttentionDecisionMailboxError(
                "ATTENTION_DECISION_RECEIPT_TIME_INVALID"
            )
        return ReceivedAttentionDecision(
            request=request,
            received_at=received_at,
            decision_document_sha256=decision_document_sha256,
            receipt_sha256=hashlib.sha256(receipt_raw).hexdigest(),
        )


__all__ = [
    "AttentionDecisionMailboxError",
    "IssuedAttentionDecisionRequest",
    "LocalAttentionDecisionMailbox",
    "ReceivedAttentionDecision",
]
