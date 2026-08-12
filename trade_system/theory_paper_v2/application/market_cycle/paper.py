"""Application use cases for Agent-owned commands and isolated paper facts."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping, Protocol, Sequence

from ...domain.contracts.canonical import canonical_decimal, canonical_digest
from ...domain.market_cycle.paper import (
    FillEventV1,
    InstrumentSpecV1,
    OrderTruthV1,
    PAPER_TERMINAL_ORDER_STATES,
    PaperAccountVersionV1,
    PaperCommandV1,
    PaperCostModelV1,
    PaperLedgerRecordV1,
    PaperMarketSliceV1,
    PaperPositionV1,
)


class PaperTradingError(RuntimeError):
    """A paper command or market observation cannot be applied safely."""


class PaperLedgerPort(Protocol):
    def load_records(self, account_id: str) -> tuple[PaperLedgerRecordV1, ...]: ...

    def append_many(
        self,
        *,
        account_id: str,
        expected_revision: int,
        events: Sequence[Mapping[str, Any]],
    ) -> tuple[PaperLedgerRecordV1, ...]: ...


class PaperDecisionAuthorityPort(Protocol):
    """Read-only proof that a command came from the current sealed Agent decision."""

    def current_generation(self, logical_agent_id: str) -> int | None: ...

    def verifies_decision(self, command: PaperCommandV1) -> bool: ...


class PaperMarketEvidencePort(Protocol):
    """Read-only proof that a paper slice is bound to admitted market evidence."""

    def verifies_market_slice(self, market: PaperMarketSliceV1) -> bool: ...


def _d(value: Decimal) -> str:
    return canonical_decimal(value)


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _event_id(prefix: str, value: Mapping[str, Any]) -> str:
    return f"{prefix}-{canonical_digest(value)[:32]}"


def _position_by_symbol(
    positions: tuple[PaperPositionV1, ...], symbol: str
) -> PaperPositionV1:
    return next(
        (position for position in positions if position.symbol == symbol),
        PaperPositionV1(
            symbol=symbol,
            quantity="0",
            average_entry_price="0",
            margin_allocated="0",
            realized_pnl="0",
        ),
    )


def replay_paper_account(
    records: Sequence[PaperLedgerRecordV1],
) -> PaperAccountVersionV1:
    if not records or records[0].event_type != "ACCOUNT_OPENED":
        raise PaperTradingError("PAPER_ACCOUNT_NOT_FOUND")
    opened = records[0].payload
    account_id = records[0].account_id
    account_mode = opened.get("account_mode")
    owner = opened.get("owner_logical_agent_id")
    base_currency = opened.get("base_currency")
    permitted_symbol = opened.get("permitted_symbol")
    max_leverage = opened.get("max_leverage")
    instrument_payload = opened.get("instrument_spec")
    if not isinstance(instrument_payload, Mapping):
        raise PaperTradingError("PAPER_INSTRUMENT_SPEC_MISSING")
    instrument_spec = InstrumentSpecV1(**dict(instrument_payload))
    owner_agent_generation = opened.get("owner_agent_generation")
    if type(owner_agent_generation) is not int or owner_agent_generation < 1:
        raise PaperTradingError("PAPER_OWNER_AGENT_GENERATION_INVALID")
    if (
        instrument_spec.symbol != permitted_symbol
        or instrument_spec.account_mode != account_mode
        or instrument_spec.quote_currency != base_currency
    ):
        raise PaperTradingError("PAPER_INSTRUMENT_SPEC_ACCOUNT_MISMATCH")
    initial_balance = opened.get("initial_balance")
    cash_balance = initial_balance
    realized_pnl = "0"
    fees_paid = "0"
    reserved_margin = "0"
    positions: dict[str, PaperPositionV1] = {}
    orders: dict[str, OrderTruthV1] = {}
    applied_commands: list[str] = []
    last_fact_at = records[0].occurred_at
    last_market_observed_at: str | None = None
    last_market_available_at: str | None = None
    last_market_source_sha256: str | None = None

    for record in records[1:]:
        if record.account_id != account_id:
            raise PaperTradingError("PAPER_RECORD_ACCOUNT_MISMATCH")
        if _dt(record.occurred_at) < _dt(last_fact_at):
            raise PaperTradingError("PAPER_EVENT_TIME_REGRESSION")
        last_fact_at = record.occurred_at
        payload = record.payload
        if record.event_type == "COMMAND_ACCEPTED":
            command = payload.get("command")
            if not isinstance(command, Mapping) or not isinstance(command.get("command_id"), str):
                raise PaperTradingError("PAPER_COMMAND_EVENT_INVALID")
            if command.get("account_id") != account_id:
                raise PaperTradingError("PAPER_COMMAND_ACCOUNT_MISMATCH")
            if command.get("logical_agent_id") != owner:
                raise PaperTradingError("PAPER_COMMAND_AGENT_MISMATCH")
            if command.get("symbol") != permitted_symbol:
                raise PaperTradingError("PAPER_COMMAND_SYMBOL_MISMATCH")
            if command.get("submitted_at") != record.occurred_at:
                raise PaperTradingError("PAPER_COMMAND_TIME_MISMATCH")
            generation = command.get("agent_generation")
            if type(generation) is not int or generation < owner_agent_generation:
                raise PaperTradingError("PAPER_AGENT_GENERATION_REGRESSION")
            owner_agent_generation = generation
            if command["command_id"] not in applied_commands:
                applied_commands.append(command["command_id"])
        if record.event_type == "MARKET_OBSERVED":
            observed_at = payload.get("observed_at")
            available_at = payload.get("available_at")
            source_sha256 = payload.get("source_sha256")
            if not all(isinstance(value, str) for value in (observed_at, available_at, source_sha256)):
                raise PaperTradingError("PAPER_MARKET_CURSOR_INVALID")
            if payload.get("symbol") != permitted_symbol:
                raise PaperTradingError("PAPER_MARKET_SYMBOL_MISMATCH")
            if record.occurred_at != available_at or _dt(available_at) < _dt(observed_at):
                raise PaperTradingError("PAPER_MARKET_CURSOR_INVALID")
            if last_market_observed_at is not None and (
                _dt(observed_at) <= _dt(last_market_observed_at)
                or _dt(available_at) <= _dt(last_market_available_at)
            ):
                raise PaperTradingError("PAPER_MARKET_SLICE_NOT_FORWARD")
            last_market_observed_at = observed_at
            last_market_available_at = available_at
            last_market_source_sha256 = source_sha256
        if record.event_type in {
            "ORDER_OPENED",
            "ORDER_UPDATED",
            "ORDER_CANCELLED",
            "ORDER_REJECTED",
            "ORDER_EXPIRED",
            "ORDER_UNRESOLVED",
            "FILL_RECORDED",
        }:
            order_payload = payload.get("order")
            if not isinstance(order_payload, Mapping):
                raise PaperTradingError("PAPER_ORDER_EVENT_INVALID")
            order = OrderTruthV1(**dict(order_payload))
            if order.account_id != account_id:
                raise PaperTradingError("PAPER_ORDER_ACCOUNT_MISMATCH")
            if order.logical_agent_id != owner:
                raise PaperTradingError("PAPER_ORDER_AGENT_MISMATCH")
            if order.symbol != permitted_symbol:
                raise PaperTradingError("PAPER_ORDER_SYMBOL_MISMATCH")
            if order.command_id not in applied_commands:
                raise PaperTradingError("PAPER_ORDER_COMMAND_NOT_ACCEPTED")
            prior_order = orders.get(order.order_id)
            if prior_order is not None and (
                prior_order.command_id != order.command_id
                or prior_order.account_id != order.account_id
                or prior_order.logical_agent_id != order.logical_agent_id
                or prior_order.symbol != order.symbol
            ):
                raise PaperTradingError("PAPER_ORDER_IDENTITY_CHANGED")
            orders[order.order_id] = order
        if record.event_type == "FILL_RECORDED":
            fill_payload = payload.get("fill")
            if not isinstance(fill_payload, Mapping):
                raise PaperTradingError("PAPER_FILL_EVENT_INVALID")
            fill = FillEventV1(**dict(fill_payload))
            if fill.account_id != account_id:
                raise PaperTradingError("PAPER_FILL_ACCOUNT_MISMATCH")
            if fill.symbol != permitted_symbol or fill.order_id not in orders:
                raise PaperTradingError("PAPER_FILL_ORDER_MISMATCH")
            if fill.command_id != orders[fill.order_id].command_id:
                raise PaperTradingError("PAPER_FILL_COMMAND_MISMATCH")
            if (
                fill.instrument_spec_id != instrument_spec.instrument_spec_id
                or fill.quantity_basis != instrument_spec.quantity_basis
                or fill.contract_multiplier != instrument_spec.contract_multiplier
            ):
                raise PaperTradingError("PAPER_FILL_INSTRUMENT_SPEC_MISMATCH")
            if (
                last_market_source_sha256 is None
                or fill.source_sha256 != last_market_source_sha256
                or fill.observed_at != last_market_observed_at
                or record.occurred_at != last_market_available_at
            ):
                raise PaperTradingError("PAPER_FILL_MARKET_CURSOR_MISMATCH")
            position_payload = payload.get("position")
            if not isinstance(position_payload, Mapping):
                raise PaperTradingError("PAPER_FILL_POSITION_INVALID")
            position = PaperPositionV1(**dict(position_payload))
            if position.symbol != permitted_symbol:
                raise PaperTradingError("PAPER_POSITION_SYMBOL_MISMATCH")
            positions[position.symbol] = position
            cash_balance = payload.get("cash_balance")
            realized_pnl = payload.get("account_realized_pnl")
            fees_paid = payload.get("fees_paid")
            reserved_margin = payload.get("reserved_margin")

    return PaperAccountVersionV1(
        account_id=account_id,
        version=records[-1].revision,
        account_mode=account_mode,
        owner_logical_agent_id=owner,
        base_currency=base_currency,
        permitted_symbol=permitted_symbol,
        max_leverage=max_leverage,
        instrument_spec=instrument_spec,
        owner_agent_generation=owner_agent_generation,
        initial_balance=initial_balance,
        cash_balance=cash_balance,
        reserved_margin=reserved_margin,
        realized_pnl=realized_pnl,
        fees_paid=fees_paid,
        positions=tuple(sorted(positions.values(), key=lambda item: item.symbol)),
        orders=tuple(sorted(orders.values(), key=lambda item: item.order_id)),
        applied_command_ids=tuple(applied_commands),
        last_event_id=records[-1].event_id,
        last_fact_at=last_fact_at,
        last_market_observed_at=last_market_observed_at,
        last_market_available_at=last_market_available_at,
        last_market_source_sha256=last_market_source_sha256,
    )


class PaperTradingService:
    """Apply explicit Agent commands; never choose a market action itself."""

    def __init__(
        self,
        ledger: PaperLedgerPort,
        *,
        cost_models: Sequence[PaperCostModelV1],
        decision_authority: PaperDecisionAuthorityPort | None = None,
        market_evidence: PaperMarketEvidencePort | None = None,
    ) -> None:
        self._ledger = ledger
        self._decision_authority = decision_authority
        self._market_evidence = market_evidence
        self._cost_models = {model.model_id: model for model in cost_models}
        if not self._cost_models:
            raise PaperTradingError("PAPER_COST_MODEL_REQUIRED")
        if len(self._cost_models) != len(tuple(cost_models)):
            raise PaperTradingError("PAPER_COST_MODEL_ID_DUPLICATE")

    def open_account(
        self,
        *,
        account_id: str,
        account_mode: str,
        owner_logical_agent_id: str,
        base_currency: str,
        permitted_symbol: str,
        max_leverage: str,
        initial_balance: str,
        opened_at: str,
        owner_agent_generation: int = 1,
        instrument_spec: InstrumentSpecV1 | None = None,
    ) -> PaperAccountVersionV1:
        existing = self._ledger.load_records(account_id)
        if instrument_spec is None:
            instrument_spec = InstrumentSpecV1(
                instrument_spec_id=f"{permitted_symbol.lower()}-base-unit-v1",
                symbol=permitted_symbol,
                account_mode=account_mode,
                quote_currency=base_currency,
                contract_multiplier="1",
                quantity_basis="BASE_UNITS",
            )
        payload = {
            "account_mode": account_mode,
            "owner_logical_agent_id": owner_logical_agent_id,
            "base_currency": base_currency,
            "permitted_symbol": permitted_symbol,
            "max_leverage": max_leverage,
            "instrument_spec": instrument_spec.to_dict(),
            "owner_agent_generation": owner_agent_generation,
            "initial_balance": initial_balance,
        }
        # Validate the complete initial projection before any append.  This keeps
        # an invalid account request from leaving a durable partial fact.
        PaperAccountVersionV1(
            account_id=account_id,
            version=1,
            account_mode=account_mode,
            owner_logical_agent_id=owner_logical_agent_id,
            base_currency=base_currency,
            permitted_symbol=permitted_symbol,
            max_leverage=max_leverage,
            instrument_spec=instrument_spec,
            owner_agent_generation=owner_agent_generation,
            initial_balance=initial_balance,
            cash_balance=initial_balance,
            reserved_margin="0",
            realized_pnl="0",
            fees_paid="0",
            positions=(),
            orders=(),
            applied_command_ids=(),
            last_event_id="account-opened-validation",
            last_fact_at=opened_at,
            last_market_observed_at=None,
            last_market_available_at=None,
            last_market_source_sha256=None,
        )
        if existing:
            if existing[0].payload != payload:
                raise PaperTradingError("PAPER_ACCOUNT_ID_CONFLICT")
            return replay_paper_account(existing)
        self._ledger.append_many(
            account_id=account_id,
            expected_revision=0,
            events=(
                {
                    "event_id": _event_id("account-opened", {"account_id": account_id, **payload}),
                    "event_type": "ACCOUNT_OPENED",
                    "occurred_at": opened_at,
                    "payload": payload,
                },
            ),
        )
        return self.load_account(account_id)

    def load_account(self, account_id: str) -> PaperAccountVersionV1:
        return replay_paper_account(self._ledger.load_records(account_id))

    def submit(self, command: PaperCommandV1) -> PaperAccountVersionV1:
        records = self._ledger.load_records(command.account_id)
        state = replay_paper_account(records)
        prior = next(
            (
                record.payload.get("command")
                for record in records
                if record.event_type == "COMMAND_ACCEPTED"
                and isinstance(record.payload.get("command"), Mapping)
                and record.payload["command"].get("command_id") == command.command_id
            ),
            None,
        )
        if prior is not None:
            if dict(prior) != command.to_dict():
                raise PaperTradingError("PAPER_COMMAND_ID_CONFLICT")
            return state
        if state.version != command.expected_account_version:
            raise PaperTradingError("PAPER_ACCOUNT_VERSION_CONFLICT")
        if command.logical_agent_id != state.owner_logical_agent_id:
            raise PaperTradingError("PAPER_AGENT_ACCOUNT_OWNERSHIP_MISMATCH")
        if self._decision_authority is None:
            raise PaperTradingError("PAPER_DECISION_AUTHORITY_UNCONFIGURED")
        current_generation = self._decision_authority.current_generation(
            command.logical_agent_id
        )
        if current_generation is None or command.agent_generation != current_generation:
            raise PaperTradingError("PAPER_AGENT_GENERATION_NOT_CURRENT")
        if not self._decision_authority.verifies_decision(command):
            raise PaperTradingError("PAPER_DECISION_REFERENCE_UNVERIFIED")
        if _dt(command.submitted_at) < _dt(state.last_fact_at):
            raise PaperTradingError("PAPER_COMMAND_TIME_REGRESSION")
        if command.symbol != state.permitted_symbol:
            raise PaperTradingError("PAPER_ACCOUNT_SYMBOL_MISMATCH")
        if command.cost_model_id not in self._cost_models:
            raise PaperTradingError("PAPER_COST_MODEL_UNKNOWN")

        accepted = {
            "event_id": _event_id("command-accepted", command.to_dict()),
            "event_type": "COMMAND_ACCEPTED",
            "occurred_at": command.submitted_at,
            "payload": {"command": command.to_dict()},
        }
        if command.command_type == "CANCEL":
            order = next(
                (order for order in state.orders if order.order_id == command.target_order_id),
                None,
            )
            if order is None or order.state in PAPER_TERMINAL_ORDER_STATES:
                raise PaperTradingError("PAPER_CANCEL_TARGET_NOT_OPEN")
            cancelled = replace(
                order,
                state="CANCELLED",
                updated_at=command.submitted_at,
                resolution_reason="AGENT_CANCEL",
            )
            order_event = {
                "event_id": _event_id("order-cancelled", {"command": command.to_dict(), "order": cancelled.to_dict()}),
                "event_type": "ORDER_CANCELLED",
                "occurred_at": command.submitted_at,
                "payload": {"order": cancelled.to_dict()},
            }
        else:
            rejection_reason = self._pretrade_rejection(state, command)
            order = OrderTruthV1(
                order_id=command.command_id,
                command_id=command.command_id,
                account_id=command.account_id,
                logical_agent_id=command.logical_agent_id,
                symbol=command.symbol,
                command_type=command.command_type,
                side=command.side,
                original_quantity=command.quantity,
                filled_quantity="0",
                remaining_quantity=command.quantity,
                limit_price=command.limit_price,
                trigger_price=command.trigger_price,
                reduce_only=command.reduce_only,
                time_in_force=command.time_in_force,
                expires_at=command.expires_at,
                cost_model_id=command.cost_model_id,
                state="REJECTED" if rejection_reason else "OPEN",
                created_at=command.submitted_at,
                updated_at=command.submitted_at,
                resolution_reason=rejection_reason,
            )
            event_type = "ORDER_REJECTED" if rejection_reason else "ORDER_OPENED"
            order_event = {
                "event_id": _event_id(event_type.lower().replace("_", "-"), {"order": order.to_dict()}),
                "event_type": event_type,
                "occurred_at": command.submitted_at,
                "payload": {"order": order.to_dict()},
            }
        self._ledger.append_many(
            account_id=command.account_id,
            expected_revision=state.version,
            events=(accepted, order_event),
        )
        return self.load_account(command.account_id)

    @staticmethod
    def _pretrade_rejection(
        state: PaperAccountVersionV1, command: PaperCommandV1
    ) -> str | None:
        if not command.reduce_only:
            return None
        position = _position_by_symbol(state.positions, command.symbol)
        held = Decimal(position.quantity)
        requested = Decimal(command.quantity)
        if held == 0:
            return "REDUCE_ONLY_WITHOUT_POSITION"
        if (held > 0 and command.side != "SELL") or (held < 0 and command.side != "BUY"):
            return "REDUCE_ONLY_WRONG_SIDE"
        if requested > abs(held):
            return "REDUCE_ONLY_QUANTITY_EXCEEDS_POSITION"
        return None

    def observe(
        self,
        *,
        account_id: str,
        expected_account_version: int,
        market: PaperMarketSliceV1,
    ) -> PaperAccountVersionV1:
        state = self.load_account(account_id)
        if state.version != expected_account_version:
            raise PaperTradingError("PAPER_ACCOUNT_VERSION_CONFLICT")
        if self._market_evidence is None:
            raise PaperTradingError("PAPER_MARKET_EVIDENCE_UNCONFIGURED")
        if not self._market_evidence.verifies_market_slice(market):
            raise PaperTradingError("PAPER_MARKET_EVIDENCE_UNVERIFIED")
        if market.symbol != state.permitted_symbol:
            raise PaperTradingError("PAPER_MARKET_SYMBOL_MISMATCH")
        if _dt(market.available_at) < _dt(state.last_fact_at):
            raise PaperTradingError("PAPER_MARKET_TIME_REGRESSION")
        if state.last_market_observed_at is not None and (
            _dt(market.observed_at) <= _dt(state.last_market_observed_at)
            or _dt(market.available_at) <= _dt(state.last_market_available_at)
        ):
            raise PaperTradingError("PAPER_MARKET_SLICE_NOT_FORWARD")
        open_orders = [
            order
            for order in state.orders
            if order.state in {"OPEN", "PARTIALLY_FILLED"}
        ]
        cursor_payload = {
            "symbol": market.symbol,
            "observed_at": market.observed_at,
            "available_at": market.available_at,
            "source_sha256": market.source_sha256,
        }
        events: list[Mapping[str, Any]] = [
            {
                "event_id": _event_id("market-observed", cursor_payload),
                "event_type": "MARKET_OBSERVED",
                "occurred_at": market.available_at,
                "payload": cursor_payload,
            }
        ]
        unresolved_ids = self._unordered_protective_conflicts(open_orders, market)
        working = state
        visible_by_side: dict[str, Decimal | None] = {
            "BUY": (
                Decimal(market.available_quantity)
                if market.available_quantity is not None
                else None
            ),
            "SELL": (
                Decimal(market.available_quantity)
                if market.available_quantity is not None
                else None
            ),
        }
        for order in sorted(open_orders, key=lambda item: (item.created_at, item.order_id)):
            order = next(item for item in working.orders if item.order_id == order.order_id)
            if order.expires_at is not None and _dt(market.available_at) >= _dt(order.expires_at):
                expired = replace(
                    order,
                    state="EXPIRED",
                    updated_at=market.available_at,
                    resolution_reason="ORDER_EXPIRY_REACHED",
                )
                events.append(self._order_fact("ORDER_EXPIRED", expired, market))
                working = self._with_order(working, expired)
                continue
            if order.order_id in unresolved_ids:
                unresolved = replace(
                    order,
                    state="UNRESOLVED",
                    updated_at=market.available_at,
                    resolution_reason="SAME_BAR_PROTECTIVE_PATH_UNKNOWN",
                )
                events.append(self._order_fact("ORDER_UNRESOLVED", unresolved, market))
                working = self._with_order(working, unresolved)
                continue
            runtime_reduce_reason = self._runtime_reduce_reason(working, order)
            if runtime_reduce_reason is not None:
                unresolved = replace(
                    order,
                    state="UNRESOLVED",
                    updated_at=market.available_at,
                    resolution_reason=runtime_reduce_reason,
                )
                events.append(self._order_fact("ORDER_UNRESOLVED", unresolved, market))
                working = self._with_order(working, unresolved)
                continue
            disposition = self._disposition(
                order,
                market,
                visible_quantity=visible_by_side[order.side],
            )
            if disposition is None:
                if (
                    order.time_in_force == "IOC"
                    and _dt(market.observed_at) > _dt(order.created_at)
                ):
                    expired = replace(
                        order,
                        state="EXPIRED",
                        updated_at=market.available_at,
                        resolution_reason="IOC_NOT_FILLED",
                    )
                    events.append(self._order_fact("ORDER_EXPIRED", expired, market))
                    working = self._with_order(working, expired)
                continue
            if isinstance(disposition, str):
                unresolved = replace(
                    order,
                    state="UNRESOLVED",
                    updated_at=market.available_at,
                    resolution_reason=disposition,
                )
                events.append(self._order_fact("ORDER_UNRESOLVED", unresolved, market))
                working = self._with_order(working, unresolved)
                continue
            price, liquidity, maker = disposition
            working, event = self._apply_fill(
                state=working,
                order=next(item for item in working.orders if item.order_id == order.order_id),
                market=market,
                base_price=price,
                available_quantity=liquidity,
                maker=maker,
            )
            events.append(event)
            if event["event_type"] == "FILL_RECORDED":
                filled_now = Decimal(event["payload"]["fill"]["quantity"])
                if visible_by_side[order.side] is not None:
                    visible_by_side[order.side] -= filled_now
                updated = next(
                    item for item in working.orders if item.order_id == order.order_id
                )
                if Decimal(updated.remaining_quantity) > 0:
                    terminal: OrderTruthV1 | None = None
                    event_type: str | None = None
                    if updated.time_in_force == "IOC":
                        terminal = replace(
                            updated,
                            state="EXPIRED",
                            updated_at=market.available_at,
                            resolution_reason="IOC_REMAINDER_CANCELLED",
                        )
                        event_type = "ORDER_EXPIRED"
                    elif updated.command_type in {"MARKET", "REDUCE"}:
                        terminal = replace(
                            updated,
                            state="UNRESOLVED",
                            updated_at=market.available_at,
                            resolution_reason=(
                                "REDUCE_ONLY_REMAINDER_EXCEEDS_POSITION"
                                if updated.reduce_only
                                and self._runtime_reduce_reason(working, updated) is not None
                                else "UNFILLED_REMAINDER_AFTER_FIRST_ELIGIBLE_SLICE"
                            ),
                        )
                        event_type = "ORDER_UNRESOLVED"
                    elif (
                        updated.reduce_only
                        and self._runtime_reduce_reason(working, updated) is not None
                    ):
                        terminal = replace(
                            updated,
                            state="UNRESOLVED",
                            updated_at=market.available_at,
                            resolution_reason="REDUCE_ONLY_REMAINDER_EXCEEDS_POSITION",
                        )
                        event_type = "ORDER_UNRESOLVED"
                    if terminal is not None and event_type is not None:
                        events.append(self._order_fact(event_type, terminal, market))
                        working = self._with_order(working, terminal)
        self._ledger.append_many(
            account_id=account_id,
            expected_revision=state.version,
            events=tuple(events),
        )
        return self.load_account(account_id)

    @staticmethod
    def _runtime_reduce_reason(
        state: PaperAccountVersionV1, order: OrderTruthV1
    ) -> str | None:
        if not order.reduce_only:
            return None
        held = Decimal(_position_by_symbol(state.positions, order.symbol).quantity)
        if held == 0:
            return "REDUCE_ONLY_NO_REMAINING_POSITION"
        if (held > 0 and order.side != "SELL") or (held < 0 and order.side != "BUY"):
            return "REDUCE_ONLY_POSITION_DIRECTION_CHANGED"
        return None

    @staticmethod
    def _with_order(
        state: PaperAccountVersionV1, order: OrderTruthV1
    ) -> PaperAccountVersionV1:
        orders = {item.order_id: item for item in state.orders}
        orders[order.order_id] = order
        return replace(state, orders=tuple(sorted(orders.values(), key=lambda item: item.order_id)))

    @staticmethod
    def _order_fact(
        event_type: str, order: OrderTruthV1, market: PaperMarketSliceV1
    ) -> Mapping[str, Any]:
        payload = {"order": order.to_dict(), "source_sha256": market.source_sha256}
        return {
            "event_id": _event_id(event_type.lower().replace("_", "-"), payload),
            "event_type": event_type,
            "occurred_at": market.available_at,
            "payload": payload,
        }

    @staticmethod
    def _unordered_protective_conflicts(
        orders: Sequence[OrderTruthV1], market: PaperMarketSliceV1
    ) -> set[str]:
        if market.granularity != "BAR" or market.path_status != "UNORDERED":
            return set()
        protective = [
            order
            for order in orders
            if order.command_type in {"STOP_LOSS", "TAKE_PROFIT"}
            and order.trigger_price is not None
        ]
        result: set[str] = set()
        for side in ("BUY", "SELL"):
            same_side = [order for order in protective if order.side == side]
            stop_touched = [
                order
                for order in same_side
                if order.command_type == "STOP_LOSS"
                and (
                    (side == "SELL" and Decimal(market.low) <= Decimal(order.trigger_price))
                    or (side == "BUY" and Decimal(market.high) >= Decimal(order.trigger_price))
                )
            ]
            target_touched = [
                order
                for order in same_side
                if order.command_type == "TAKE_PROFIT"
                and (
                    (side == "SELL" and Decimal(market.high) >= Decimal(order.trigger_price))
                    or (side == "BUY" and Decimal(market.low) <= Decimal(order.trigger_price))
                )
            ]
            if stop_touched and target_touched:
                result.update(order.order_id for order in stop_touched + target_touched)
        return result

    @staticmethod
    def _disposition(
        order: OrderTruthV1,
        market: PaperMarketSliceV1,
        *,
        visible_quantity: Decimal | None,
    ) -> tuple[Decimal, Decimal, bool] | str | None:
        if _dt(market.observed_at) <= _dt(order.created_at):
            return None
        remaining = Decimal(order.remaining_quantity)
        liquidity = visible_quantity
        if order.command_type in {"MARKET", "REDUCE"}:
            quote = market.ask if order.side == "BUY" else market.bid
            if quote is None or liquidity is None:
                return "NO_EXECUTABLE_QUOTE_OR_SIZE"
            if liquidity <= 0:
                return "VISIBLE_LIQUIDITY_EXHAUSTED"
            return Decimal(quote), min(remaining, liquidity), False
        if order.command_type in {"LIMIT", "LIMIT_REDUCE"}:
            limit = Decimal(order.limit_price)
            quote = market.ask if order.side == "BUY" else market.bid
            crossed = quote is not None and (
                (order.side == "BUY" and Decimal(quote) <= limit)
                or (order.side == "SELL" and Decimal(quote) >= limit)
            )
            if crossed:
                if liquidity is None:
                    return "LIMIT_CROSSED_WITHOUT_OBSERVABLE_SIZE"
                if liquidity <= 0:
                    return None
                execution = min(Decimal(quote), limit) if order.side == "BUY" else max(Decimal(quote), limit)
                # A crossed quote proves executable liquidity, not passive
                # queue priority.  Without venue fill evidence, charge taker
                # costs conservatively.
                return execution, min(remaining, liquidity), False
            if market.granularity == "BAR" and (
                (order.side == "BUY" and Decimal(market.low) <= limit)
                or (order.side == "SELL" and Decimal(market.high) >= limit)
            ):
                return "COARSE_BAR_LIMIT_PATH_UNKNOWN"
            return None
        trigger = Decimal(order.trigger_price)
        quote = market.bid if order.side == "SELL" else market.ask
        observed = Decimal(quote) if quote is not None else (Decimal(market.last) if market.last is not None else None)
        if order.command_type == "STOP_LOSS":
            triggered = observed is not None and (
                (order.side == "SELL" and observed <= trigger)
                or (order.side == "BUY" and observed >= trigger)
            )
        else:
            triggered = observed is not None and (
                (order.side == "SELL" and observed >= trigger)
                or (order.side == "BUY" and observed <= trigger)
            )
        if triggered:
            if quote is None or liquidity is None:
                return "PROTECTIVE_TRIGGER_WITHOUT_EXECUTABLE_QUOTE_OR_SIZE"
            if liquidity <= 0:
                return "VISIBLE_LIQUIDITY_EXHAUSTED"
            return Decimal(quote), min(remaining, liquidity), False
        if market.granularity == "BAR":
            touched = (
                order.command_type == "STOP_LOSS"
                and ((order.side == "SELL" and Decimal(market.low) <= trigger) or (order.side == "BUY" and Decimal(market.high) >= trigger))
            ) or (
                order.command_type == "TAKE_PROFIT"
                and ((order.side == "SELL" and Decimal(market.high) >= trigger) or (order.side == "BUY" and Decimal(market.low) <= trigger))
            )
            if touched:
                return "COARSE_BAR_PROTECTIVE_PATH_UNKNOWN"
        return None

    def _apply_fill(
        self,
        *,
        state: PaperAccountVersionV1,
        order: OrderTruthV1,
        market: PaperMarketSliceV1,
        base_price: Decimal,
        available_quantity: Decimal,
        maker: bool,
    ) -> tuple[PaperAccountVersionV1, Mapping[str, Any]]:
        if available_quantity <= 0:
            raise PaperTradingError("PAPER_OBSERVED_LIQUIDITY_NONPOSITIVE")
        model = self._cost_models[order.cost_model_id]
        quantity = min(Decimal(order.remaining_quantity), available_quantity)
        if order.reduce_only:
            held = Decimal(_position_by_symbol(state.positions, order.symbol).quantity)
            if held == 0 or (held > 0 and order.side != "SELL") or (
                held < 0 and order.side != "BUY"
            ):
                unresolved = replace(
                    order,
                    state="UNRESOLVED",
                    updated_at=market.available_at,
                    resolution_reason="REDUCE_ONLY_NO_REMAINING_POSITION",
                )
                return self._with_order(state, unresolved), self._order_fact(
                    "ORDER_UNRESOLVED", unresolved, market
                )
            quantity = min(quantity, abs(held))
        impact_rate = Decimal(model.market_impact_bps) / Decimal("10000")
        impact_per_unit = Decimal("0") if maker else base_price * impact_rate
        execution_price = base_price + impact_per_unit if order.side == "BUY" else base_price - impact_per_unit
        fee_rate = Decimal(model.maker_fee_bps if maker else model.taker_fee_bps) / Decimal("10000")
        multiplier = Decimal(state.instrument_spec.contract_multiplier)
        notional = execution_price * quantity * multiplier
        fee = notional * fee_rate
        spread_cost = Decimal("0")
        if market.bid is not None and market.ask is not None and not maker:
            spread_cost = (
                (Decimal(market.ask) - Decimal(market.bid))
                * quantity
                * multiplier
                / Decimal("2")
            )
        impact_cost = impact_per_unit * quantity * multiplier
        prior_position = _position_by_symbol(state.positions, order.symbol)
        position, fill_realized = self._position_after(
            prior=prior_position,
            side=order.side,
            quantity=quantity,
            price=execution_price,
            reduce_only=order.reduce_only,
            account_mode=state.account_mode,
            max_leverage=Decimal(state.max_leverage),
            contract_multiplier=multiplier,
        )
        account_realized = Decimal(state.realized_pnl) + fill_realized
        fees_paid = Decimal(state.fees_paid) + fee
        if state.account_mode == "LINEAR_PERP":
            cash = Decimal(state.cash_balance) + fill_realized - fee
        elif order.side == "BUY":
            cash = Decimal(state.cash_balance) - notional - fee
            if cash < 0:
                unresolved = replace(
                    order,
                    state="UNRESOLVED",
                    updated_at=market.available_at,
                    resolution_reason="CASH_SPOT_BALANCE_INSUFFICIENT_AT_FILL",
                )
                return self._with_order(state, unresolved), self._order_fact("ORDER_UNRESOLVED", unresolved, market)
        else:
            cash = Decimal(state.cash_balance) + notional - fee
        reserved_margin = sum(
            (
                Decimal(item.margin_allocated)
                for item in state.positions
                if item.symbol != position.symbol
            ),
            Decimal("0"),
        ) + Decimal(position.margin_allocated)
        if cash - reserved_margin < 0 and not order.reduce_only:
            unresolved = replace(
                order,
                state="UNRESOLVED",
                updated_at=market.available_at,
                resolution_reason="AVAILABLE_COLLATERAL_INSUFFICIENT_AT_FILL",
            )
            return self._with_order(state, unresolved), self._order_fact("ORDER_UNRESOLVED", unresolved, market)
        filled = Decimal(order.filled_quantity) + quantity
        remaining = Decimal(order.original_quantity) - filled
        updated_order = replace(
            order,
            filled_quantity=_d(filled),
            remaining_quantity=_d(remaining),
            state="FILLED" if remaining == 0 else "PARTIALLY_FILLED",
            updated_at=market.available_at,
            resolution_reason=None,
        )
        fill_payload = {
            "order_id": order.order_id,
            "source_sha256": market.source_sha256,
            "observed_at": market.observed_at,
            "available_at": market.available_at,
            "instrument_spec_id": state.instrument_spec.instrument_spec_id,
            "quantity": _d(quantity),
            "price": _d(execution_price),
        }
        fill = FillEventV1(
            fill_id=_event_id("fill", fill_payload),
            order_id=order.order_id,
            command_id=order.command_id,
            account_id=order.account_id,
            symbol=order.symbol,
            side=order.side,
            quantity=_d(quantity),
            price=_d(execution_price),
            fee=_d(fee),
            spread_cost=_d(spread_cost),
            impact_cost=_d(impact_cost),
            funding_cost="0",
            funding_cost_status=model.funding_status,
            borrow_cost="0",
            borrow_cost_status=model.borrow_status,
            realized_pnl=_d(fill_realized),
            observed_at=market.observed_at,
            source_sha256=market.source_sha256,
            cost_model_id=model.model_id,
            instrument_spec_id=state.instrument_spec.instrument_spec_id,
            quantity_basis=state.instrument_spec.quantity_basis,
            contract_multiplier=state.instrument_spec.contract_multiplier,
            notional=_d(notional),
        )
        positions = {item.symbol: item for item in state.positions}
        positions[position.symbol] = position
        orders = {item.order_id: item for item in state.orders}
        orders[updated_order.order_id] = updated_order
        next_state = replace(
            state,
            cash_balance=_d(cash),
            realized_pnl=_d(account_realized),
            fees_paid=_d(fees_paid),
            reserved_margin=_d(reserved_margin),
            positions=tuple(sorted(positions.values(), key=lambda item: item.symbol)),
            orders=tuple(sorted(orders.values(), key=lambda item: item.order_id)),
        )
        payload = {
            "fill": fill.to_dict(),
            "order": updated_order.to_dict(),
            "position": position.to_dict(),
            "cash_balance": next_state.cash_balance,
            "account_realized_pnl": next_state.realized_pnl,
            "fees_paid": next_state.fees_paid,
            "reserved_margin": next_state.reserved_margin,
        }
        return next_state, {
            "event_id": fill.fill_id,
            "event_type": "FILL_RECORDED",
            "occurred_at": market.available_at,
            "payload": payload,
        }

    @staticmethod
    def _position_after(
        *,
        prior: PaperPositionV1,
        side: str,
        quantity: Decimal,
        price: Decimal,
        reduce_only: bool,
        account_mode: str,
        max_leverage: Decimal,
        contract_multiplier: Decimal,
    ) -> tuple[PaperPositionV1, Decimal]:
        old_quantity = Decimal(prior.quantity)
        old_average = Decimal(prior.average_entry_price)
        delta = quantity if side == "BUY" else -quantity
        new_quantity = old_quantity + delta
        if reduce_only and (
            old_quantity == 0
            or old_quantity * delta >= 0
            or abs(new_quantity) > abs(old_quantity)
            or old_quantity * new_quantity < 0
        ):
            raise PaperTradingError("PAPER_REDUCE_ONLY_FILL_WOULD_INCREASE_RISK")
        if account_mode == "CASH_SPOT" and new_quantity < 0:
            raise PaperTradingError("PAPER_CASH_SPOT_SHORT_FORBIDDEN")
        realized = Decimal("0")
        if old_quantity == 0 or old_quantity * delta > 0:
            total = abs(old_quantity) + abs(delta)
            average = (
                (abs(old_quantity) * old_average + abs(delta) * price) / total
                if total
                else Decimal("0")
            )
        else:
            closed = min(abs(old_quantity), abs(delta))
            realized = (
                (price - old_average) * closed * contract_multiplier
                if old_quantity > 0
                else (old_average - price) * closed * contract_multiplier
            )
            if new_quantity == 0:
                average = Decimal("0")
            elif old_quantity * new_quantity > 0:
                average = old_average
            else:
                average = price
        return (
            PaperPositionV1(
                symbol=prior.symbol,
                quantity=_d(new_quantity),
                average_entry_price=_d(average),
                margin_allocated=(
                    _d(
                        abs(new_quantity)
                        * average
                        * contract_multiplier
                        / max_leverage
                    )
                    if account_mode == "LINEAR_PERP"
                    else "0"
                ),
                realized_pnl=_d(Decimal(prior.realized_pnl) + realized),
            ),
            realized,
        )
