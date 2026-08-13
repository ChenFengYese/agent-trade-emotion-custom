"""Minimal local-paper composition for one V3.3.2 HYPE trading Agent.

This module is deliberately a thin use-case layer over the existing market
cycle, attention, admitted-data, and paper-ledger owners.  It has no exchange
order transport and cannot turn a paper intent into an external side effect.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
from typing import Any, Mapping

from ...application.market_cycle.agent_session import AgentSessionService
from ...application.market_cycle.attention import AttentionService
from ...application.market_cycle.paper import (
    PaperTradingService,
    replay_paper_account,
)
from ...domain.contracts.canonical import (
    CanonicalContractError,
    loads_json_strict,
)
from ...domain.market_cycle.attention import AgentRegistry, AttentionRequest
from ...domain.market_cycle.paper import (
    FundingSettlementModelV1,
    PaperAccountVersionV1,
    PaperCostModelV1,
    PaperExecutionIntentV1,
)
from ...domain.market_cycle.theory import V332_THEORY_IDENTITY
from ...v32_durable_json import write_once_json
from ..market_data.okx_profiles import (
    HYPE_OKX_CONTRACT_IDENTITY,
    HYPE_OKX_DATA_PROFILE,
    HYPE_OKX_INSTRUMENT_ID,
    HYPE_OKX_PROFILE_ID,
    build_hype_data_profile_service,
)
from ..market_data.paper_evidence import (
    AdmittedAssetSlicePaperMarketEvidence,
    PaperAssetEvidenceBinding,
)
from ..market_data.raw_capture import FileRawCaptureStore
from .attention_repository import FileAttentionRepository
from .attention_decision_mailbox import (
    IssuedAttentionDecisionRequest,
    LocalAttentionDecisionMailbox,
)
from .paper_authority import SealedCyclePaperDecisionAuthority
from .paper_intent_mailbox import (
    IssuedPaperExecutionIntentRequest,
    LocalPaperExecutionIntentMailbox,
)
from .paper_ledger import FilePaperLedger
from .funding_scheduler import (
    AdmittedSliceFundingScheduler,
    FundingScheduleResultV1,
)
from .repository import MarketCycleRepositoryError
from .runtime import MarketCycleRuntime


class V332PaperRuntimeError(RuntimeError):
    """The local-paper composition cannot prove an exact required binding."""


def _moment(value: str, *, code: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise V332PaperRuntimeError(code) from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise V332PaperRuntimeError(code)
    return result


def _decimal(value: object, *, code: str) -> Decimal:
    if not isinstance(value, str):
        raise V332PaperRuntimeError(code)
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise V332PaperRuntimeError(code) from exc
    if not result.is_finite():
        raise V332PaperRuntimeError(code)
    return result


class V332HypePaperRuntime:
    """Compose one policy-bound HYPE paper account inside a market-cycle run.

    The setup cycle is an already sealed/admitted data slice used only to bind
    product economics before the first decision cycle.  Every executable
    intent is later checked against one exact sealed decision cycle and one
    exact durable AttentionRequest.
    """

    external_orders_supported = False

    def __init__(self, runtime: MarketCycleRuntime, *, setup_cycle_id: str) -> None:
        if not isinstance(runtime, MarketCycleRuntime):
            raise V332PaperRuntimeError("V332_PAPER_RUNTIME_INVALID")
        policy = runtime.experiment_policy
        if (
            runtime.identity != V332_THEORY_IDENTITY
            or policy is None
            or runtime.run_manifest.experiment_identity != policy.policy_sha256
            or policy.run_id != runtime.run_manifest.run_id
            or policy.venue_id != "OKX"
            or policy.instrument_id != HYPE_OKX_INSTRUMENT_ID
            or policy.market_contract_identity != HYPE_OKX_CONTRACT_IDENTITY
            or policy.data_profile != HYPE_OKX_DATA_PROFILE.market_data_profile
        ):
            raise V332PaperRuntimeError("V332_PAPER_POLICY_IDENTITY_MISMATCH")
        if (
            not policy.local_paper_authorized
            or policy.paper_account is None
            or policy.testnet_authorized
            or policy.live_authorized
            or policy.private_credentials_authorized
            or policy.external_orders_authorized
            or policy.funds_authorized
        ):
            raise V332PaperRuntimeError("V332_PAPER_AUTHORITY_FORBIDDEN")
        if not isinstance(setup_cycle_id, str) or not setup_cycle_id:
            raise V332PaperRuntimeError("V332_PAPER_SETUP_CYCLE_INVALID")

        account_policy = policy.paper_account
        if (
            account_policy["setup_cycle_id"] != setup_cycle_id
            or account_policy["account_mode"] != "LINEAR_PERP"
            or account_policy["base_currency"] != "USDT"
            or account_policy["agent_generation"] != 1
        ):
            raise V332PaperRuntimeError("V332_PAPER_ACCOUNT_POLICY_UNSUPPORTED")
        try:
            cost_model = PaperCostModelV1(**dict(account_policy["cost_model"]))
        except (TypeError, ValueError) as exc:
            raise V332PaperRuntimeError("V332_PAPER_COST_MODEL_INVALID") from exc

        profiles = build_hype_data_profile_service(
            raw_store=FileRawCaptureStore(runtime.runtime_root)
        )
        setup_replay = profiles.replay(
            HYPE_OKX_PROFILE_ID,
            cycle_id=setup_cycle_id,
        )
        if setup_replay.status != "ADMITTED" or setup_replay.data_slice is None:
            raise V332PaperRuntimeError("V332_PAPER_SETUP_SLICE_NOT_ADMITTED")
        setup_slice = setup_replay.data_slice
        if (
            setup_slice.instrument_identity.venue_symbol
            != HYPE_OKX_INSTRUMENT_ID
            or setup_slice.instrument_identity.venue != "OKX"
            or setup_slice.instrument_identity.contract_semantics
            != "LINEAR_PERPETUAL_SWAP"
        ):
            raise V332PaperRuntimeError("V332_PAPER_SETUP_PRODUCT_MISMATCH")

        attention_repository = FileAttentionRepository(
            runtime.runtime_root / "attention"
        )
        self._runtime = runtime
        self._policy = policy
        self._account_policy = account_policy
        self._cost_model = cost_model
        self._profiles = profiles
        self._setup_cycle_id = setup_cycle_id
        self._setup_slice = setup_slice
        self._ledger = FilePaperLedger(runtime.runtime_root / "paper")
        self._attention_repository = attention_repository
        self._sessions = AgentSessionService(attention_repository)
        self._attention = AttentionService(attention_repository)

    @property
    def account_id(self) -> str:
        return str(self._account_policy["account_id"])

    @property
    def logical_agent_id(self) -> str:
        return str(self._account_policy["logical_agent_id"])

    @property
    def agent_generation(self) -> int:
        return int(self._account_policy["agent_generation"])

    def _evidence(self, *cycle_ids: str) -> AdmittedAssetSlicePaperMarketEvidence:
        unique = tuple(dict.fromkeys((self._setup_cycle_id, *cycle_ids)))
        return AdmittedAssetSlicePaperMarketEvidence(
            profiles=self._profiles,
            bindings=(
                PaperAssetEvidenceBinding(
                    symbol=HYPE_OKX_INSTRUMENT_ID,
                    profile_id=HYPE_OKX_PROFILE_ID,
                    cycle_ids=unique,
                ),
            ),
        )

    def setup(
        self,
        *,
        physical_task_id: str,
        continuity_nonce: str,
        registered_at: str | None = None,
        opened_at: str | None = None,
    ) -> PaperAccountVersionV1:
        """Register the sole Agent and open its raw-bound LINEAR_PERP account."""

        trusted_now = self._runtime.controller_state.trusted_now()
        # Retained parameters are non-authoritative declarations for callers
        # migrating from the earlier API. They never influence registry or
        # account chronology; only the runtime/controller clock is persisted.
        del registered_at, opened_at
        registered_at = trusted_now
        opened_at = trusted_now
        registered = _moment(
            registered_at, code="V332_PAPER_REGISTERED_AT_INVALID"
        )
        opened = _moment(opened_at, code="V332_PAPER_OPENED_AT_INVALID")
        if (
            registered > opened
            or opened < _moment(
                self._setup_slice.sealed_at,
                code="V332_PAPER_SETUP_SLICE_TIME_INVALID",
            )
            or opened < _moment(
                self._policy.starts_at,
                code="V332_PAPER_POLICY_START_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_SETUP_TIME_ORDER_INVALID")

        evidence = self._evidence()
        instrument_spec = evidence.latest_instrument_spec(
            HYPE_OKX_INSTRUMENT_ID,
            "LINEAR_PERP",
            available_by=opened_at,
        )
        if (
            instrument_spec is None
            or instrument_spec.parameter_status != "OBSERVED_RAW_BOUND"
            or not evidence.verifies_instrument_spec(
                instrument_spec, available_by=opened_at
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_INSTRUMENT_SPEC_UNVERIFIED")

        registry = AgentRegistry(
            logical_agent_id=self.logical_agent_id,
            symbol=HYPE_OKX_INSTRUMENT_ID,
            generation=self.agent_generation,
            continuity_nonce=continuity_nonce,
            physical_task_id=physical_task_id,
            status="ACTIVE",
            registered_at=registered_at,
        )
        # All policy, time, data, product and model checks above are read-only.
        # Registration is idempotent, so an interrupted setup can be retried.
        self._sessions.register(registry)
        paper = PaperTradingService(
            self._ledger,
            cost_models=(self._cost_model,),
            market_evidence=evidence,
            carry_evidence=evidence,
            require_execution_intent=True,
            max_position_notional=self._account_policy[
                "max_position_notional"
            ],
        )
        account = paper.open_account(
            account_id=self.account_id,
            account_mode="LINEAR_PERP",
            owner_logical_agent_id=self.logical_agent_id,
            owner_agent_generation=self.agent_generation,
            base_currency="USDT",
            permitted_symbol=HYPE_OKX_INSTRUMENT_ID,
            max_leverage=str(self._account_policy["max_leverage"]),
            initial_balance=str(self._account_policy["initial_balance"]),
            opened_at=opened_at,
            instrument_spec=instrument_spec,
        )
        self._require_account(account)
        return account

    def _policy_end_at(self) -> str:
        return (
            _moment(self._policy.starts_at, code="V332_PAPER_POLICY_START_INVALID")
            + timedelta(seconds=self._policy.duration_seconds)
        ).isoformat()

    def _paper_action_hard_stop(self, decision_cycle_id: str) -> str:
        try:
            plan = self._runtime.repository.load_artifact(
                decision_cycle_id, "BehaviorPlan"
            )
        except MarketCycleRepositoryError as exc:
            raise V332PaperRuntimeError("V332_PAPER_PLAN_NOT_SEALED") from exc
        outcome_due_at = plan.get("outcome_due_at")
        if not isinstance(outcome_due_at, str):
            raise V332PaperRuntimeError("V332_PAPER_PLAN_TIME_INVALID")
        return min(
            (outcome_due_at, self._policy_end_at()),
            key=lambda value: _moment(
                value, code="V332_PAPER_ACTION_HARD_STOP_INVALID"
            ),
        )

    def _require_action_window(
        self,
        decision_cycle_id: str,
        *,
        valid_until: str | None = None,
        received_at: str | None = None,
    ) -> str:
        hard_stop = self._paper_action_hard_stop(decision_cycle_id)
        trusted_now = self._runtime.controller_state.trusted_now()
        now = _moment(trusted_now, code="V332_PAPER_TRUSTED_CLOCK_INVALID")
        stop = _moment(hard_stop, code="V332_PAPER_ACTION_HARD_STOP_INVALID")
        if now >= stop:
            raise V332PaperRuntimeError("V332_PAPER_ACTION_WINDOW_EXPIRED")
        if valid_until is not None and _moment(
            valid_until, code="V332_PAPER_ACTION_WINDOW_INVALID"
        ) > stop:
            raise V332PaperRuntimeError("V332_PAPER_ACTION_WINDOW_EXCEEDS_HARD_STOP")
        if received_at is not None and _moment(
            received_at, code="V332_PAPER_RECEIPT_TIME_INVALID"
        ) >= stop:
            raise V332PaperRuntimeError("V332_PAPER_ACTION_RECEIVED_AFTER_HARD_STOP")
        return trusted_now

    @staticmethod
    def _recover_issued_at(
        request_path: Path,
        *,
        decision_cycle_id: str,
        valid_until: str,
        invalid_code: str,
    ) -> str | None:
        """Recover create-once request chronology without trusting a caller.

        A restarted issuer must reproduce the existing immutable document, so
        it reuses only the issued_at already sealed beside the same cycle and
        requested expiry.  The owning mailbox performs the complete contract
        and canonical-file validation when issue_request is called below.
        """

        if not request_path.exists():
            return None
        try:
            document = loads_json_strict(request_path.read_bytes())
        except (OSError, ValueError) as exc:
            raise V332PaperRuntimeError(invalid_code) from exc
        issued_at = document.get("issued_at")
        if (
            document.get("cycle_id") != decision_cycle_id
            or document.get("valid_until") != valid_until
            or not isinstance(issued_at, str)
        ):
            raise V332PaperRuntimeError(invalid_code)
        _moment(issued_at, code=invalid_code)
        return issued_at

    def _require_account(
        self, account: PaperAccountVersionV1 | None = None
    ) -> PaperAccountVersionV1:
        records = self._ledger.load_records(self.account_id)
        if not records:
            raise V332PaperRuntimeError("V332_PAPER_ACCOUNT_NOT_OPENED")
        replayed = replay_paper_account(records) if account is None else account
        if (
            replayed.account_id != self.account_id
            or replayed.account_mode != "LINEAR_PERP"
            or replayed.owner_logical_agent_id != self.logical_agent_id
            or replayed.owner_agent_generation != self.agent_generation
            or replayed.base_currency != "USDT"
            or replayed.permitted_symbol != HYPE_OKX_INSTRUMENT_ID
            or replayed.initial_balance
            != str(self._account_policy["initial_balance"])
            or replayed.max_leverage != str(self._account_policy["max_leverage"])
        ):
            raise V332PaperRuntimeError("V332_PAPER_ACCOUNT_POLICY_MISMATCH")
        evidence = self._evidence()
        if not evidence.verifies_instrument_spec(
            replayed.instrument_spec,
            available_by=replayed.last_fact_at,
        ):
            raise V332PaperRuntimeError("V332_PAPER_ACCOUNT_SPEC_DRIFT")
        registry = self._sessions.current(self.logical_agent_id)
        if (
            registry.symbol != HYPE_OKX_INSTRUMENT_ID
            or registry.generation != self.agent_generation
        ):
            raise V332PaperRuntimeError("V332_PAPER_AGENT_GENERATION_DRIFT")
        return replayed

    def _require_decision_worker_identity(self, decision_cycle_id: str) -> str:
        """Bind paper-side Agent actions to the actual controller dispatch."""

        try:
            dispatch = self._runtime.controller_state.recover_worker(
                decision_cycle_id, "decision-v1"
            )
        except (OSError, RuntimeError, ValueError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_DECISION_WORKER_NOT_PROVEN"
            ) from exc
        execution_ref = dispatch.get("spawn_execution_ref")
        registry = self._sessions.current(self.logical_agent_id)
        if (
            dispatch.get("status") != "COMPLETED"
            or not isinstance(execution_ref, str)
            or not execution_ref
            or registry.physical_task_id != execution_ref
            or registry.generation != self.agent_generation
            or registry.symbol != HYPE_OKX_INSTRUMENT_ID
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_DECISION_WORKER_IDENTITY_MISMATCH"
            )
        return execution_ref

    def _persist_decision_attention(
        self,
        decision_cycle_id: str,
        request: AttentionRequest,
        *,
        received_at: str,
    ) -> AttentionRequest:
        """Persist the Agent's exact attention reference to one sealed decision."""

        self._validate_decision_attention(decision_cycle_id, request)
        return self._attention.submit_request(request, received_at=received_at)

    def _validate_decision_attention(
        self, decision_cycle_id: str, request: AttentionRequest
    ) -> None:
        """Validate one prospective attention fact without persisting it."""

        account = self._require_account()
        if not isinstance(request, AttentionRequest):
            raise V332PaperRuntimeError("V332_PAPER_ATTENTION_REQUEST_INVALID")
        registry = self._sessions.current(self.logical_agent_id)
        if (
            decision_cycle_id == self._setup_cycle_id
            or request.logical_agent_id != self.logical_agent_id
            or request.agent_generation != self.agent_generation
            or request.continuity_nonce != registry.continuity_nonce
            or request.symbol != HYPE_OKX_INSTRUMENT_ID
            or request.hypothesis_or_episode_ref != decision_cycle_id
            or request.position_and_open_order_ref != self.account_id
        ):
            raise V332PaperRuntimeError("V332_PAPER_ATTENTION_BINDING_MISMATCH")
        try:
            cycle_request = self._runtime.repository.load_request(decision_cycle_id)
            hypothesis = self._runtime.repository.load_artifact(
                decision_cycle_id, "HypothesisRecord"
            )
        except MarketCycleRepositoryError as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_DECISION_NOT_SEALED"
            ) from exc
        if (
            cycle_request.instrument_id != HYPE_OKX_INSTRUMENT_ID
            or cycle_request.contract_identity != HYPE_OKX_CONTRACT_IDENTITY
            or _moment(cycle_request.requested_at, code="V332_PAPER_CYCLE_TIME_INVALID")
            <= _moment(account.last_fact_at, code="V332_PAPER_ACCOUNT_TIME_INVALID")
            or hypothesis.get("cycle_id") != decision_cycle_id
            or not isinstance(hypothesis.get("sealed_at"), str)
            or _moment(request.issued_at, code="V332_PAPER_ATTENTION_TIME_INVALID")
            < _moment(
                str(hypothesis["sealed_at"]),
                code="V332_PAPER_HYPOTHESIS_TIME_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_DECISION_BINDING_INVALID")
        replay = self._profiles.replay(
            HYPE_OKX_PROFILE_ID,
            cycle_id=decision_cycle_id,
        )
        if (
            replay.status != "ADMITTED"
            or replay.data_slice is None
            or request.data_cursor != replay.data_slice.data_cursor
        ):
            raise V332PaperRuntimeError("V332_PAPER_DECISION_DATA_NOT_ADMITTED")

    def _issue_attention_decision_request(
        self,
        mailbox: LocalAttentionDecisionMailbox,
        *,
        decision_cycle_id: str,
        valid_until: str,
    ) -> IssuedAttentionDecisionRequest:
        """Freeze facts for the Agent without choosing its attention policy."""

        self._require_account()
        self._require_decision_worker_identity(decision_cycle_id)
        expected_root = (
            self._runtime.runtime_root / "cycles" / decision_cycle_id / "transport"
        )
        if (
            not isinstance(mailbox, LocalAttentionDecisionMailbox)
            or mailbox.decision_request_path(decision_cycle_id)
            != expected_root / "attention-decision-request.json"
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ATTENTION_MAILBOX_SCOPE_MISMATCH"
            )
        request_path = mailbox.decision_request_path(decision_cycle_id)
        recovered_issued_at = self._recover_issued_at(
            request_path,
            decision_cycle_id=decision_cycle_id,
            valid_until=valid_until,
            invalid_code="V332_PAPER_ATTENTION_REQUEST_INVALID",
        )
        trusted_now = self._require_action_window(
            decision_cycle_id,
            valid_until=valid_until,
        )
        issued_at = recovered_issued_at or trusted_now
        replay = self._profiles.replay(
            HYPE_OKX_PROFILE_ID, cycle_id=decision_cycle_id
        )
        if replay.status != "ADMITTED" or replay.data_slice is None:
            raise V332PaperRuntimeError("V332_PAPER_DECISION_DATA_NOT_ADMITTED")
        return mailbox.issue_request(
            decision_cycle_id,
            data_slice=replay.data_slice,
            issued_at=issued_at,
            valid_until=valid_until,
        )

    def _receive_and_bind_attention(
        self,
        mailbox: LocalAttentionDecisionMailbox,
        *,
        decision_cycle_id: str,
    ) -> AttentionRequest:
        """Persist only an Agent-authored, trusted-receipt attention request."""

        self._require_decision_worker_identity(decision_cycle_id)
        expected_root = (
            self._runtime.runtime_root / "cycles" / decision_cycle_id / "transport"
        )
        if (
            not isinstance(mailbox, LocalAttentionDecisionMailbox)
            or mailbox.decision_request_path(decision_cycle_id)
            != expected_root / "attention-decision-request.json"
            or mailbox.decision_path(decision_cycle_id)
            != expected_root / "attention-decision.json"
            or mailbox.receipt_path(decision_cycle_id)
            != expected_root / "attention-decision-receipt.json"
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ATTENTION_MAILBOX_SCOPE_MISMATCH"
            )
        self._require_action_window(decision_cycle_id)
        received = mailbox.receive(decision_cycle_id)
        self._require_action_window(
            decision_cycle_id, received_at=received.received_at
        )
        return self._persist_decision_attention(
            decision_cycle_id,
            received.request,
            received_at=received.received_at,
        )

    def _authority(
        self, decision_cycle_id: str
    ) -> SealedCyclePaperDecisionAuthority:
        return SealedCyclePaperDecisionAuthority(
            sessions=self._sessions,
            attention=self._attention,
            cycle_repository=self._runtime.repository,
            agent_cycle_bindings={
                self.logical_agent_id: (decision_cycle_id,)
            },
        )

    def _receive_and_submit_intent(
        self,
        mailbox: LocalPaperExecutionIntentMailbox,
        *,
        decision_cycle_id: str,
    ) -> PaperAccountVersionV1:
        """Receive one write-once local intent and apply its trusted receipt.

        Accepting the mailbox rather than a caller-constructed domain object
        prevents the composition from treating a supplied ``received_at`` as
        trusted.  Both mailbox paths must be the exact current run/cycle paths.
        """

        self._require_decision_worker_identity(decision_cycle_id)
        if not isinstance(mailbox, LocalPaperExecutionIntentMailbox):
            raise V332PaperRuntimeError("V332_PAPER_INTENT_MAILBOX_INVALID")
        expected_root = (
            self._runtime.runtime_root / "cycles" / decision_cycle_id / "transport"
        )
        if (
            mailbox.intent_request_path(decision_cycle_id)
            != expected_root / "paper-execution-intent-request.json"
            or mailbox.intent_path(decision_cycle_id)
            != expected_root / "paper-execution-intent.json"
            or mailbox.receipt_path(decision_cycle_id)
            != expected_root / "paper-execution-intent-receipt.json"
        ):
            raise V332PaperRuntimeError("V332_PAPER_INTENT_MAILBOX_SCOPE_MISMATCH")
        self._require_action_window(decision_cycle_id)
        received = mailbox.receive(decision_cycle_id)
        self._require_action_window(
            decision_cycle_id, received_at=received.received_at
        )
        if (
            received.intent.decision_cycle_id != decision_cycle_id
            or len(received.intent_document_sha256) != 64
            or len(received.receipt_sha256) != 64
        ):
            raise V332PaperRuntimeError("V332_PAPER_INTENT_RECEIPT_INVALID")
        return self._submit_received_intent(
            received.intent,
            received_at=received.received_at,
        )

    def _issue_execution_intent_request(
        self,
        mailbox: LocalPaperExecutionIntentMailbox,
        *,
        decision_cycle_id: str,
        valid_until: str,
    ) -> IssuedPaperExecutionIntentRequest:
        """Freeze the mailbox-owned request after the BehaviorPlan is sealed."""

        account = self._require_account()
        physical_task_id = self._require_decision_worker_identity(
            decision_cycle_id
        )
        expected_root = (
            self._runtime.runtime_root / "cycles" / decision_cycle_id / "transport"
        )
        if (
            not isinstance(mailbox, LocalPaperExecutionIntentMailbox)
            or mailbox.intent_request_path(decision_cycle_id)
            != expected_root / "paper-execution-intent-request.json"
        ):
            raise V332PaperRuntimeError("V332_PAPER_INTENT_MAILBOX_SCOPE_MISMATCH")
        request_path = mailbox.intent_request_path(decision_cycle_id)
        recovered_issued_at = self._recover_issued_at(
            request_path,
            decision_cycle_id=decision_cycle_id,
            valid_until=valid_until,
            invalid_code="V332_PAPER_INTENT_REQUEST_INVALID",
        )
        trusted_now = self._require_action_window(
            decision_cycle_id,
            valid_until=valid_until,
        )
        issued_at = recovered_issued_at or trusted_now
        try:
            hypothesis = self._runtime.repository.load_artifact(
                decision_cycle_id, "HypothesisRecord"
            )
            plan = self._runtime.repository.load_artifact(
                decision_cycle_id, "BehaviorPlan"
            )
        except MarketCycleRepositoryError as exc:
            raise V332PaperRuntimeError("V332_PAPER_PLAN_NOT_SEALED") from exc
        if (
            account.version < 1
            or not isinstance(hypothesis.get("agent_decision_sha256"), str)
            or plan.get("cycle_id") != decision_cycle_id
            or plan.get("agent_decision_sha256")
            != hypothesis.get("agent_decision_sha256")
            or _moment(issued_at, code="V332_PAPER_INTENT_REQUEST_TIME_INVALID")
            < _moment(
                str(plan.get("sealed_at")),
                code="V332_PAPER_PLAN_TIME_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_INTENT_REQUEST_INVALID")
        return mailbox.issue_request(
            decision_cycle_id,
            logical_agent_id=self.logical_agent_id,
            agent_generation=self.agent_generation,
            physical_task_id=physical_task_id,
            decision_sha256=str(hypothesis["agent_decision_sha256"]),
            issued_at=issued_at,
            valid_until=valid_until,
        )

    def materialize_paper_action_worker(
        self, *, decision_cycle_id: str
    ) -> Mapping[str, Any]:
        """Create and prepare the sole controller-authored post-plan task.

        The controller derives the common request ceiling from the sealed
        plan and experiment policy, then creates both Agent-facing requests.
        No supervisor caller can choose a deadline, action, account, path,
        identity, or write boundary.
        """

        self._require_decision_worker_identity(decision_cycle_id)
        self._require_action_window(decision_cycle_id)
        valid_until = self._paper_action_hard_stop(decision_cycle_id)
        attention_mailbox = self._attention_mailbox()
        intent_mailbox = self._intent_mailbox()
        self._issue_attention_decision_request(
            attention_mailbox,
            decision_cycle_id=decision_cycle_id,
            valid_until=valid_until,
        )
        self._issue_execution_intent_request(
            intent_mailbox,
            decision_cycle_id=decision_cycle_id,
            valid_until=valid_until,
        )
        prepared = self._runtime.service.controller_prepare_worker(
            decision_cycle_id, "paper-action-v1"
        )
        return prepared

    def _attention_mailbox(self) -> LocalAttentionDecisionMailbox:
        return LocalAttentionDecisionMailbox(
            self._runtime.runtime_root / "cycles",
            cycle_repository=self._runtime.repository,
            attention=self._attention,
            clock=self._runtime.controller_state.trusted_now,
        )

    def _intent_mailbox(self) -> LocalPaperExecutionIntentMailbox:
        return LocalPaperExecutionIntentMailbox(
            self._runtime.runtime_root / "cycles",
            clock=self._runtime.controller_state.trusted_now,
        )

    def _submit_received_intent(
        self,
        execution_intent: PaperExecutionIntentV1,
        *,
        received_at: str,
    ) -> PaperAccountVersionV1:
        """Apply one verified Agent intent to the local paper ledger only."""

        account = self._require_account()
        if not isinstance(execution_intent, PaperExecutionIntentV1):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_INTENT_INVALID")
        records = self._ledger.load_records(self.account_id)
        prior_intents = tuple(
            record.payload.get("execution_intent")
            for record in records
            if record.event_type in {"INTENT_RECORDED", "COMMAND_ACCEPTED"}
            and isinstance(record.payload.get("execution_intent"), Mapping)
            and record.payload["execution_intent"].get("intent_id")
            == execution_intent.intent_id
        )
        if prior_intents:
            if len(prior_intents) != 1 or prior_intents[0] != execution_intent.to_dict():
                raise V332PaperRuntimeError("V332_PAPER_EXECUTION_INTENT_CONFLICT")
            return account
        command = execution_intent.command
        commands = (
            ()
            if command is None
            else (
                execution_intent.bracket.commands
                if execution_intent.bracket is not None
                else (command,)
            )
        )
        if (
            execution_intent.account_id != self.account_id
            or execution_intent.logical_agent_id != self.logical_agent_id
            or execution_intent.agent_generation != self.agent_generation
            or execution_intent.expected_account_version != account.version
            or execution_intent.symbol != HYPE_OKX_INSTRUMENT_ID
            or any(
                item.cost_model_id != self._cost_model.model_id
                for item in commands
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_POLICY_MISMATCH")
        if (
            not records
            or records[-1].record_sha256
            != execution_intent.ledger_head_record_sha256
        ):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_LEDGER_HEAD_STALE")
        risk = execution_intent.risk_budget
        if (
            _decimal(risk.get("maximum_loss"), code="V332_PAPER_RISK_INVALID")
            > _decimal(
                self._account_policy["max_decision_loss"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
            or _decimal(risk.get("notional_cap"), code="V332_PAPER_RISK_INVALID")
            > _decimal(
                self._account_policy["max_position_notional"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
            or _decimal(
                risk.get("max_observed_drawdown"),
                code="V332_PAPER_RISK_INVALID",
            )
            > _decimal(
                self._account_policy["max_observed_drawdown"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_RISK_POLICY_EXCEEDED")

        self._require_recomputed_target_risk(account, execution_intent)

        evidence = self._evidence(execution_intent.decision_cycle_id)
        paper = PaperTradingService(
            self._ledger,
            cost_models=(self._cost_model,),
            decision_authority=self._authority(
                execution_intent.decision_cycle_id
            ),
            market_evidence=evidence,
            carry_evidence=evidence,
            require_execution_intent=True,
            max_position_notional=self._account_policy[
                "max_position_notional"
            ],
        )
        return paper.submit_intent(
            execution_intent,
            received_at=received_at,
        )

    def _validate_received_intent(
        self,
        execution_intent: PaperExecutionIntentV1,
        *,
        received_at: str,
    ) -> None:
        """Prove policy, risk and authority before either owner is mutated."""

        account = self._require_account()
        if not isinstance(execution_intent, PaperExecutionIntentV1):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_INTENT_INVALID")
        records = self._ledger.load_records(self.account_id)
        command = execution_intent.command
        commands = (
            ()
            if command is None
            else (
                execution_intent.bracket.commands
                if execution_intent.bracket is not None
                else (command,)
            )
        )
        if (
            execution_intent.account_id != self.account_id
            or execution_intent.logical_agent_id != self.logical_agent_id
            or execution_intent.agent_generation != self.agent_generation
            or execution_intent.expected_account_version != account.version
            or execution_intent.symbol != HYPE_OKX_INSTRUMENT_ID
            or any(
                item.cost_model_id != self._cost_model.model_id
                for item in commands
            )
            or not records
            or records[-1].record_sha256
            != execution_intent.ledger_head_record_sha256
        ):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_POLICY_MISMATCH")
        if not (
            _moment(
                execution_intent.authored_at,
                code="V332_PAPER_INTENT_TIME_INVALID",
            )
            <= _moment(received_at, code="V332_PAPER_RECEIPT_TIME_INVALID")
            <= _moment(
                execution_intent.valid_until,
                code="V332_PAPER_INTENT_TIME_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_EXECUTION_INTENT_EXPIRED")
        risk = execution_intent.risk_budget
        if (
            _decimal(risk.get("maximum_loss"), code="V332_PAPER_RISK_INVALID")
            > _decimal(
                self._account_policy["max_decision_loss"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
            or _decimal(
                risk.get("notional_cap"), code="V332_PAPER_RISK_INVALID"
            )
            > _decimal(
                self._account_policy["max_position_notional"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
            or _decimal(
                risk.get("max_observed_drawdown"),
                code="V332_PAPER_RISK_INVALID",
            )
            > _decimal(
                self._account_policy["max_observed_drawdown"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
        ):
            raise V332PaperRuntimeError("V332_PAPER_RISK_POLICY_EXCEEDED")
        self._require_recomputed_target_risk(account, execution_intent)

        authority = self._authority(execution_intent.decision_cycle_id)
        # Attention has not been persisted yet. Validate authority against the
        # exact prospective request through a temporary read-only service is
        # impossible because authority intentionally reads the fact owner.
        # Every authority-independent invariant is therefore proven here; the
        # exact attention/decision binding is separately validated above and
        # the final append remains the only stateful authority check.
        if (
            authority.current_generation(execution_intent.logical_agent_id)
            != execution_intent.agent_generation
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_EXECUTION_AUTHORITY_INVALID"
            )

    def _require_recomputed_target_risk(
        self,
        account: PaperAccountVersionV1,
        execution_intent: PaperExecutionIntentV1,
    ) -> None:
        """Recompute exposure from admitted MARK and raw product economics."""

        replay = self._profiles.replay(
            HYPE_OKX_PROFILE_ID,
            cycle_id=execution_intent.decision_cycle_id,
        )
        if replay.status != "ADMITTED" or replay.data_slice is None:
            raise V332PaperRuntimeError("V332_PAPER_RISK_MARK_NOT_ADMITTED")
        mark_value = replay.data_slice.core_observations.get("mark_price", {}).get(
            "value"
        )
        mark = _decimal(mark_value, code="V332_PAPER_RISK_MARK_INVALID")
        command = execution_intent.command
        prices = [mark]
        if command is not None:
            for candidate in (command.limit_price, command.trigger_price):
                if candidate is not None:
                    prices.append(
                        _decimal(
                            candidate,
                            code="V332_PAPER_RISK_COMMAND_PRICE_INVALID",
                        )
                    )
        conservative_price = max(prices)
        target_quantity = _decimal(
            execution_intent.target_state.get("signed_quantity"),
            code="V332_PAPER_RISK_TARGET_INVALID",
        )
        pre_quantity = _decimal(
            execution_intent.pre_state.get("signed_quantity"),
            code="V332_PAPER_RISK_PRE_STATE_INVALID",
        )
        actual_position = next(
            (
                item
                for item in account.positions
                if item.symbol == execution_intent.symbol
            ),
            None,
        )
        actual_quantity = Decimal(
            "0" if actual_position is None else actual_position.quantity
        )
        if pre_quantity != actual_quantity:
            raise V332PaperRuntimeError("V332_PAPER_RISK_PRE_STATE_STALE")
        increases_exposure = abs(target_quantity) > abs(actual_quantity)
        if (
            target_quantity < min(actual_quantity, Decimal("0"))
            and execution_intent.bracket is None
        ):
            # A newly increased net short remains forbidden unless the exact
            # intent also carries the verified atomic protective bracket.
            raise V332PaperRuntimeError(
                "V332_PAPER_UNBOUNDED_SHORT_RISK_FORBIDDEN"
            )
        multiplier = Decimal(account.instrument_spec.contract_multiplier)
        target_notional = abs(target_quantity) * multiplier * conservative_price
        intent_notional_cap = _decimal(
            execution_intent.risk_budget.get("notional_cap"),
            code="V332_PAPER_RISK_INVALID",
        )
        policy_notional_cap = _decimal(
            self._account_policy["max_position_notional"],
            code="V332_PAPER_POLICY_RISK_INVALID",
        )
        if target_notional > min(intent_notional_cap, policy_notional_cap):
            raise V332PaperRuntimeError(
                "V332_PAPER_RECOMPUTED_NOTIONAL_CAP_EXCEEDED"
            )
        if increases_exposure and execution_intent.bracket is not None:
            bracket = execution_intent.bracket
            entry = bracket.entry
            stop = bracket.protective_stop
            quantity = _decimal(
                entry.quantity,
                code="V332_PAPER_BRACKET_QUANTITY_INVALID",
            )
            entry_price = _decimal(
                entry.limit_price,
                code="V332_PAPER_BRACKET_ENTRY_PRICE_INVALID",
            )
            stop_price = _decimal(
                stop.trigger_price,
                code="V332_PAPER_BRACKET_STOP_PRICE_INVALID",
            )
            impact_rate = _decimal(
                self._cost_model.market_impact_bps,
                code="V332_PAPER_BRACKET_IMPACT_INVALID",
            ) / Decimal("10000")
            fee_rate = _decimal(
                self._cost_model.taker_fee_bps,
                code="V332_PAPER_BRACKET_FEE_INVALID",
            ) / Decimal("10000")
            entry_execution = entry_price * (
                Decimal("1") + impact_rate
                if entry.side == "BUY"
                else Decimal("1") - impact_rate
            )
            stop_execution = stop_price * (
                Decimal("1") + impact_rate
                if stop.side == "BUY"
                else Decimal("1") - impact_rate
            )
            price_loss_per_unit = (
                stop_execution - entry_execution
                if entry.side == "SELL"
                else entry_execution - stop_execution
            )
            modeled_price_loss = (
                max(price_loss_per_unit, Decimal("0"))
                * quantity
                * multiplier
            )
            modeled_fees = (
                (entry_execution + stop_execution)
                * quantity
                * multiplier
                * fee_rate
            )
            modeled_loss = modeled_price_loss + modeled_fees
            maximum_loss = _decimal(
                execution_intent.risk_budget.get("maximum_loss"),
                code="V332_PAPER_RISK_INVALID",
            )
            policy_loss_cap = _decimal(
                self._account_policy["max_decision_loss"],
                code="V332_PAPER_POLICY_RISK_INVALID",
            )
            # This is a frozen local-paper stress using the declared entry and
            # stop plus the existing fee/impact model.  It is not a claim that
            # a real stop has a hard maximum loss under gaps or missing fills.
            if modeled_loss > min(maximum_loss, policy_loss_cap):
                raise V332PaperRuntimeError(
                    "V332_PAPER_BRACKET_MODELED_LOSS_CAP_EXCEEDED"
                )
        elif increases_exposure:
            maximum_loss = _decimal(
                execution_intent.risk_budget.get("maximum_loss"),
                code="V332_PAPER_RISK_INVALID",
            )
            # No verified stop-fill model exists in the first probe. Treat the
            # full target notional as the only defensible loss stress bound.
            if target_notional > maximum_loss:
                raise V332PaperRuntimeError(
                    "V332_PAPER_FULL_NOTIONAL_STRESS_CAP_EXCEEDED"
                )

    def _advance_funding(
        self, *, cycle_id: str, coverage_end_at: str
    ) -> FundingScheduleResultV1:
        """Advance funding only from one already-admitted immutable slice."""

        account = self._require_account()
        replay = self._profiles.replay(HYPE_OKX_PROFILE_ID, cycle_id=cycle_id)
        if replay.status != "ADMITTED" or replay.data_slice is None:
            raise V332PaperRuntimeError("V332_PAPER_FUNDING_SLICE_NOT_ADMITTED")
        if (
            self._cost_model.effective_from is None
            or self._cost_model.effective_to is None
        ):
            raise V332PaperRuntimeError("V332_PAPER_FUNDING_MODEL_WINDOW_UNKNOWN")
        evidence = self._evidence(cycle_id)
        service = PaperTradingService(
            self._ledger,
            cost_models=(self._cost_model,),
            market_evidence=evidence,
            carry_evidence=evidence,
            require_execution_intent=True,
            max_position_notional=self._account_policy[
                "max_position_notional"
            ],
        )
        model = FundingSettlementModelV1(
            model_id="v332-okx-realized-funding-v1",
            model_version="v1",
            price_proxy_method=(
                "LAST_CONFIRMED_15M_CLOSE_NOT_AFTER_EFFECTIVE_AT"
            ),
            cost_model_id=self._cost_model.model_id,
            cost_model_digest=self._cost_model.model_digest,
            effective_from=self._cost_model.effective_from,
            effective_to=self._cost_model.effective_to,
        )
        return AdmittedSliceFundingScheduler(
            ledger=self._ledger, service=service
        ).run(
            account_id=account.account_id,
            coverage_end_at=coverage_end_at,
            data_slice=replay.data_slice,
            settlement_model=model,
        )

    def _observe_latest(
        self, *, cycle_id: str, granularity: str
    ) -> PaperAccountVersionV1:
        """Advance the ledger with the latest admitted QUOTE or MARK slice."""

        account = self._require_account()
        if granularity not in {"QUOTE", "MARK"}:
            raise V332PaperRuntimeError("V332_PAPER_OBSERVATION_KIND_INVALID")
        evidence = self._evidence(cycle_id)
        market = (
            evidence.latest_order_book_slice(HYPE_OKX_INSTRUMENT_ID)
            if granularity == "QUOTE"
            else evidence.latest_mark_slice(HYPE_OKX_INSTRUMENT_ID)
        )
        if market is None:
            raise V332PaperRuntimeError("V332_PAPER_OBSERVATION_NOT_ADMITTED")
        paper = PaperTradingService(
            self._ledger,
            cost_models=(self._cost_model,),
            market_evidence=evidence,
            carry_evidence=evidence,
            require_execution_intent=True,
            max_position_notional=self._account_policy[
                "max_position_notional"
            ],
        )
        return paper.observe(
            account_id=self.account_id,
            expected_account_version=account.version,
            market=market,
        )

    def status(self) -> Mapping[str, Any]:
        """Return a read-only operational view without creating missing facts."""

        records = self._ledger.load_records(self.account_id)
        account = None if not records else self._require_account().to_dict()
        projection = self._sessions.status(self.logical_agent_id)
        return {
            "schema_id": "agent-trade-emotion.v332-hype-paper-runtime-status",
            "schema_version": "1.0.0",
            "run_id": self._runtime.run_manifest.run_id,
            "experiment_policy_sha256": self._policy.policy_sha256,
            "setup_cycle_id": self._setup_cycle_id,
            "setup_slice_sealed_at": self._setup_slice.sealed_at,
            "external_orders_supported": False,
            "account": account,
            "agent_registry": (
                None
                if projection.registry is None
                else projection.registry.to_dict()
            ),
            "attention_request_ids": sorted(projection.requests),
            "ledger_revision": len(records),
            "ledger_head_record_sha256": (
                None if not records else records[-1].record_sha256
            ),
            "cost_model": self._cost_model.to_dict(),
            "cost_model_sha256": self._cost_model.model_digest,
        }


class V332AgentPaperActionPort:
    """Agent-only transaction port for one dispatched local-paper action.

    The caller supplies only the sealed decision-cycle identity.  Dispatch,
    physical Agent identity, account, action, prices, quantity, timestamps,
    mailbox paths and the execution capability are recovered from immutable
    controller and Agent-authored facts.  This port has no external-order
    transport and cannot elevate the experiment policy.
    """

    def __init__(self, paper_runtime: V332HypePaperRuntime) -> None:
        if not isinstance(paper_runtime, V332HypePaperRuntime):
            raise V332PaperRuntimeError("V332_PAPER_AGENT_PORT_INVALID")
        self._paper = paper_runtime

    @staticmethod
    def _validate_committed_ledger_suffix(
        *,
        before_records: tuple[Any, ...],
        suffix: tuple[Any, ...],
        intent: PaperExecutionIntentV1,
        received_at: str,
    ) -> None:
        """Prove the current head is exactly the prior intent transaction."""

        if (
            not suffix
            or suffix[0].revision != len(before_records) + 1
            or any(record.occurred_at != received_at for record in suffix)
            or suffix[0].payload.get("execution_intent") != intent.to_dict()
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_RECOVERY_LEDGER_DRIFT"
            )
        command = intent.command
        if command is None:
            expected_types = ("INTENT_RECORDED",)
            valid = tuple(record.event_type for record in suffix) == expected_types
        elif intent.bracket is not None:
            commands = intent.bracket.commands
            expected_types = (
                "COMMAND_ACCEPTED",
                "ORDER_OPENED",
                *("ORDER_HELD" for _ in commands[1:]),
            )
            order_ids = tuple(
                record.payload.get("order", {}).get("order_id")
                for record in suffix[1:]
            )
            valid = (
                tuple(record.event_type for record in suffix) == expected_types
                and order_ids == tuple(item.command_id for item in commands)
            )
        elif command.command_type == "CANCEL":
            prior_account = replay_paper_account(before_records)
            prior_order_ids = {item.order_id for item in prior_account.orders}
            cancelled_ids = tuple(
                record.payload.get("order", {}).get("order_id")
                for record in suffix[1:]
            )
            valid = (
                len(suffix) >= 2
                and suffix[0].event_type == "COMMAND_ACCEPTED"
                and all(
                    record.event_type == "ORDER_CANCELLED"
                    for record in suffix[1:]
                )
                and cancelled_ids[0] == command.target_order_id
                and len(cancelled_ids) == len(set(cancelled_ids))
                and set(cancelled_ids).issubset(prior_order_ids)
            )
        else:
            order = (
                suffix[1].payload.get("order")
                if len(suffix) == 2
                else None
            )
            valid = (
                len(suffix) == 2
                and suffix[0].event_type == "COMMAND_ACCEPTED"
                and suffix[1].event_type
                in {"ORDER_OPENED", "ORDER_REJECTED"}
                and isinstance(order, Mapping)
                and order.get("order_id") == command.command_id
            )
        if not valid:
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_RECOVERY_LEDGER_DRIFT"
            )

    def commit_paper_action(
        self, *, decision_cycle_id: str
    ) -> Mapping[str, Any]:
        """Commit one exact Agent-authored action and complete its dispatch."""

        if not isinstance(decision_cycle_id, str) or not decision_cycle_id:
            raise V332PaperRuntimeError("V332_PAPER_DECISION_CYCLE_INVALID")
        runtime = self._paper._runtime
        try:
            dispatch = runtime.controller_state.recover_worker(
                decision_cycle_id, "paper-action-v1"
            )
        except (OSError, RuntimeError, ValueError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_DISPATCH_NOT_PROVEN"
            ) from exc
        dispatch_id = dispatch.get("dispatch_id")
        execution_ref = dispatch.get("spawn_execution_ref")
        if (
            dispatch.get("status") not in {"DISPATCHED", "COMPLETED"}
            or not isinstance(dispatch_id, str)
            or not dispatch_id
            or not isinstance(execution_ref, str)
            or not execution_ref
            or execution_ref
            != self._paper._require_decision_worker_identity(
                decision_cycle_id
            )
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_DISPATCH_IDENTITY_MISMATCH"
            )
        if dispatch.get("status") == "COMPLETED":
            try:
                completed = runtime.controller_state.complete_direct_paper_action(
                    decision_cycle_id, dispatch_id
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_COMPLETION_FAILED"
                ) from exc
            return completed
        existing_execution_receipt = (
            runtime.runtime_root
            / "cycles"
            / decision_cycle_id
            / "transport"
            / "paper-action-execution-receipt.json"
        )
        if existing_execution_receipt.exists():
            try:
                return runtime.controller_state.complete_direct_paper_action(
                    decision_cycle_id, dispatch_id
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_COMPLETION_FAILED"
                ) from exc

        # Validate the immutable Worker result and capability before any
        # receipt, attention-owner or paper-ledger mutation.
        try:
            admission = dict(
                runtime.controller_state.validate_direct_paper_action_submission(
                    decision_cycle_id, dispatch_id
                )
            )
        except (OSError, RuntimeError, ValueError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_SUBMISSION_NOT_ADMITTED"
            ) from exc
        trusted_now = runtime.controller_state.trusted_now()
        if _moment(
            trusted_now, code="V332_PAPER_TRUSTED_CLOCK_INVALID"
        ) < _moment(
            str(admission.get("result_completed_at")),
            code="V332_PAPER_ACTION_RESULT_TIME_INVALID",
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_RESULT_COMPLETED_IN_FUTURE"
            )

        attention_mailbox = self._paper._attention_mailbox()
        intent_mailbox = self._paper._intent_mailbox()
        records_current = self._paper._ledger.load_records(
            self._paper.account_id
        )
        if not records_current:
            raise V332PaperRuntimeError("V332_PAPER_LEDGER_HEAD_INVALID")

        try:
            received_attention = attention_mailbox.receive(
                decision_cycle_id
            )
            received_intent = intent_mailbox.receive(decision_cycle_id)
        except (OSError, RuntimeError, ValueError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_AGENT_OUTPUT_NOT_RECEIVABLE"
            ) from exc
        intent = received_intent.intent
        before_revision = intent.expected_account_version
        if (
            before_revision < 1
            or before_revision > len(records_current)
            or records_current[before_revision - 1].record_sha256
            != intent.ledger_head_record_sha256
        ):
            raise V332PaperRuntimeError("V332_PAPER_LEDGER_HEAD_INVALID")
        matching_intent_facts = tuple(
            record
            for record in records_current[before_revision:]
            if record.event_type in {"INTENT_RECORDED", "COMMAND_ACCEPTED"}
            and record.payload.get("execution_intent") == intent.to_dict()
        )
        if len(matching_intent_facts) > 1:
            raise V332PaperRuntimeError(
                "V332_PAPER_EXECUTION_INTENT_CONFLICT"
            )
        owner_facts_committed = bool(matching_intent_facts)
        if not owner_facts_committed and len(records_current) != before_revision:
            raise V332PaperRuntimeError(
                "V332_PAPER_EXECUTION_LEDGER_HEAD_STALE"
            )

        if owner_facts_committed:
            # Recovery is historical verification, not prospective admission.
            # The account's current last_fact_at is expected to be later than
            # the decision request after an already-committed transaction.
            attention_events = self._paper._attention_repository.replay(
                self._paper.logical_agent_id
            )
            matching_attention_events = tuple(
                event
                for event in attention_events
                if event.event_type == "ATTENTION_REQUEST_SUBMITTED"
                and event.payload.get("request")
                == received_attention.request.to_dict()
                and event.occurred_at == received_attention.received_at
            )
            if len(matching_attention_events) != 1:
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_RECOVERY_ATTENTION_DRIFT"
                )
            before_records = records_current[:before_revision]
            suffix = records_current[before_revision:]
            self._validate_committed_ledger_suffix(
                before_records=before_records,
                suffix=suffix,
                intent=intent,
                received_at=received_intent.received_at,
            )
            account_after = replay_paper_account(records_current)
            records_after = records_current
            attention_event = matching_attention_events[0]
            if attention_event.revision != len(attention_events):
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_RECOVERY_ATTENTION_DRIFT"
                )
        else:
            self._paper._require_action_window(
                decision_cycle_id,
                received_at=received_attention.received_at,
            )
            self._paper._require_action_window(
                decision_cycle_id,
                received_at=received_intent.received_at,
            )
            # All rejection-capable policy/risk checks happen before either
            # owner is mutated. Mailbox receipts are transport facts, not
            # permissions.
            self._paper._validate_decision_attention(
                decision_cycle_id, received_attention.request
            )
            self._paper._validate_received_intent(
                intent,
                received_at=received_intent.received_at,
            )
            persisted_attention = self._paper._persist_decision_attention(
                decision_cycle_id,
                received_attention.request,
                received_at=received_attention.received_at,
            )
            if intent.decision_cycle_id != decision_cycle_id:
                raise V332PaperRuntimeError("V332_PAPER_INTENT_RECEIPT_INVALID")
            account_after = self._paper._submit_received_intent(
                intent,
                received_at=received_intent.received_at,
            )
            attention_events = self._paper._attention_repository.replay(
                self._paper.logical_agent_id
            )
            matching_attention_events = tuple(
                event
                for event in attention_events
                if event.event_type == "ATTENTION_REQUEST_SUBMITTED"
                and event.payload.get("request") == persisted_attention.to_dict()
                and event.occurred_at == received_attention.received_at
            )
            records_after = self._paper._ledger.load_records(
                self._paper.account_id
            )
            if (
                len(matching_attention_events) != 1
                or len(records_after) != account_after.version
                or account_after.version <= before_revision
            ):
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_FACT_OWNER_MISMATCH"
                )
            attention_event = matching_attention_events[0]

        transport = (
            runtime.runtime_root
            / "cycles"
            / decision_cycle_id
            / "transport"
        )
        task_path = Path(str(dispatch.get("task_path")))
        result_path = Path(str(dispatch.get("result_path")))
        receipt_path = transport / "paper-action-execution-receipt.json"
        if owner_facts_committed:
            completed_at = max(
                (
                    str(admission["result_completed_at"]),
                    received_attention.received_at,
                    received_intent.received_at,
                ),
                key=lambda value: _moment(
                    value,
                    code="V332_PAPER_ACTION_RECOVERY_TIME_INVALID",
                ),
            )
        else:
            completed_at = self._paper._require_action_window(
                decision_cycle_id
            )
        try:
            receipt = {
                "schema_id": (
                    "agent-trade-emotion.paper-action-execution-receipt"
                ),
                "schema_version": "1.0.0",
                "run_id": runtime.run_manifest.run_id,
                "cycle_id": decision_cycle_id,
                "worker_id": "paper-action-v1",
                "worker_contract_identity": admission[
                    "worker_contract_identity"
                ],
                "dispatch_id": dispatch_id,
                "spawn_execution_ref": execution_ref,
                "task_sha256": admission["task_sha256"],
                "result_sha256": admission["result_sha256"],
                "execution_capability_sha256": admission[
                    "execution_capability_sha256"
                ],
                "attention_document_sha256": hashlib.sha256(
                    attention_mailbox.decision_path(
                        decision_cycle_id
                    ).read_bytes()
                ).hexdigest(),
                "intent_document_sha256": hashlib.sha256(
                    intent_mailbox.intent_path(decision_cycle_id).read_bytes()
                ).hexdigest(),
                "attention_receipt_sha256": received_attention.receipt_sha256,
                "intent_receipt_sha256": received_intent.receipt_sha256,
                "logical_agent_id": self._paper.logical_agent_id,
                "attention_owner_revision": attention_event.revision,
                "attention_owner_event_sha256": attention_event.event_sha256,
                "account_id": self._paper.account_id,
                "ledger_before_revision": before_revision,
                "ledger_before_head_record_sha256": records_after[
                    before_revision - 1
                ].record_sha256,
                "ledger_after_revision": account_after.version,
                "ledger_after_head_record_sha256": records_after[
                    -1
                ].record_sha256,
                "completed_at": completed_at,
            }
            # The digest-bearing task/result facts were validated above; read
            # them again only to ensure the paths did not disappear before the
            # create-once receipt is published.
            if (
                hashlib.sha256(task_path.read_bytes()).hexdigest()
                != receipt["task_sha256"]
                or hashlib.sha256(result_path.read_bytes()).hexdigest()
                != receipt["result_sha256"]
            ):
                raise V332PaperRuntimeError(
                    "V332_PAPER_ACTION_INPUT_DRIFT"
                )
            write_once_json(receipt_path, receipt)
        except (CanonicalContractError, OSError, KeyError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_EXECUTION_RECEIPT_FAILED"
            ) from exc

        try:
            completed = runtime.controller_state.complete_direct_paper_action(
                decision_cycle_id, dispatch_id
            )
        except (OSError, RuntimeError, ValueError) as exc:
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_COMPLETION_FAILED"
            ) from exc
        if (
            completed.get("status") != "COMPLETED"
            or completed.get("spawn_execution_ref") != execution_ref
        ):
            raise V332PaperRuntimeError(
                "V332_PAPER_ACTION_COMPLETION_INVALID"
            )
        return completed


__all__ = [
    "V332AgentPaperActionPort",
    "V332HypePaperRuntime",
    "V332PaperRuntimeError",
]
