"""Read-only V3.3.2 workbench models; facts remain in their owning ledgers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Sequence

from ...domain.contracts.canonical import canonical_decimal
from ...domain.market_cycle.data import AssetDataSliceV1
from ...domain.market_cycle.paper import PaperAccountVersionV1, PaperLedgerRecordV1
from .attention import AttentionProjection


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class DataCoverageViewV1:
    profile_id: str
    instrument_key: str
    venue: str
    cutoff_at: str
    sealed_at: str
    health: str
    core_families: tuple[str, ...]
    optional_families: tuple[str, ...]
    unknowns: tuple[Mapping[str, Any], ...]
    raw_refs: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return _plain({field: getattr(self, field) for field in self.__dataclass_fields__})


@dataclass(frozen=True, slots=True)
class AgentStateViewV1:
    logical_agent_id: str
    symbol: str | None
    generation: int | None
    physical_task_id: str | None
    registry_status: str
    revision: int
    active_request_id: str | None
    attention_mode: str | None
    earliest_review_at: str | None
    latest_useful_at: str | None
    request_status: str | None

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class PaperAccountViewV1:
    account_id: str
    symbol: str
    version: int
    cash_balance: str
    reserved_margin: str
    available_balance: str
    realized_pnl: str
    fees_paid: str
    positions: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return _plain({field: getattr(self, field) for field in self.__dataclass_fields__})


@dataclass(frozen=True, slots=True)
class OrdersAndFillsViewV1:
    account_id: str
    open_orders: tuple[Mapping[str, Any], ...]
    order_history: tuple[Mapping[str, Any], ...]
    fills: tuple[Mapping[str, Any], ...]
    unresolved: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return _plain({field: getattr(self, field) for field in self.__dataclass_fields__})


@dataclass(frozen=True, slots=True)
class FactTimelineViewV1:
    items: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {"items": _plain(self.items)}


@dataclass(frozen=True, slots=True)
class PortfolioAggregateViewV1:
    account_count: int
    total_cash_balance: str
    total_reserved_margin: str
    total_available_balance: str
    total_realized_pnl: str
    total_fees_paid: str
    symbols: tuple[str, ...]
    shared_risk_status: str = "UNKNOWN_NOT_MODELED"

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class WorkbenchSnapshotV1:
    data_coverage: tuple[DataCoverageViewV1, ...]
    agent_states: tuple[AgentStateViewV1, ...]
    paper_accounts: tuple[PaperAccountViewV1, ...]
    orders_and_fills: tuple[OrdersAndFillsViewV1, ...]
    timeline: FactTimelineViewV1
    portfolio: PortfolioAggregateViewV1

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_id": "agent-trade-emotion.v332-workbench-snapshot",
            "schema_version": "1.0.0",
            "data_coverage": [item.to_dict() for item in self.data_coverage],
            "agent_states": [item.to_dict() for item in self.agent_states],
            "paper_accounts": [item.to_dict() for item in self.paper_accounts],
            "orders_and_fills": [item.to_dict() for item in self.orders_and_fills],
            "timeline": self.timeline.to_dict(),
            "portfolio": self.portfolio.to_dict(),
        }


def project_data_coverage(data_slice: AssetDataSliceV1) -> DataCoverageViewV1:
    document = data_slice.to_dict()
    health = "DEGRADED" if document["typed_unknowns"] else "OBSERVED"
    return DataCoverageViewV1(
        profile_id=data_slice.asset_profile_id,
        instrument_key=data_slice.instrument_identity.instrument_key,
        venue=data_slice.instrument_identity.venue,
        cutoff_at=data_slice.cutoff_at,
        sealed_at=data_slice.sealed_at,
        health=health,
        core_families=tuple(document["core_observations"]),
        optional_families=tuple(document["optional_observations"]),
        unknowns=tuple(document["typed_unknowns"]),
        raw_refs=tuple(document["raw_refs"]),
    )


def project_agent_state(projection: AttentionProjection) -> AgentStateViewV1:
    registry = projection.registry
    active = (
        None
        if projection.active_request_id is None
        else projection.requests[projection.active_request_id]
    )
    return AgentStateViewV1(
        logical_agent_id=projection.logical_agent_id,
        symbol=None if registry is None else registry.symbol,
        generation=None if registry is None else registry.generation,
        physical_task_id=None if registry is None else registry.physical_task_id,
        registry_status="UNREGISTERED" if registry is None else registry.status,
        revision=projection.revision,
        active_request_id=projection.active_request_id,
        attention_mode=None if active is None else active.mode,
        earliest_review_at=None if active is None else active.earliest,
        latest_useful_at=None if active is None else active.latest,
        request_status=(
            None
            if projection.active_request_id is None
            else projection.request_statuses[projection.active_request_id]
        ),
    )


def project_paper_account(account: PaperAccountVersionV1) -> PaperAccountViewV1:
    return PaperAccountViewV1(
        account_id=account.account_id,
        symbol=account.permitted_symbol,
        version=account.version,
        cash_balance=account.cash_balance,
        reserved_margin=account.reserved_margin,
        available_balance=account.available_balance,
        realized_pnl=account.realized_pnl,
        fees_paid=account.fees_paid,
        positions=tuple(position.to_dict() for position in account.positions),
    )


def project_orders_and_fills(
    account: PaperAccountVersionV1,
    records: Sequence[PaperLedgerRecordV1],
) -> OrdersAndFillsViewV1:
    open_orders = tuple(
        order.to_dict()
        for order in account.orders
        if order.state in {"OPEN", "PARTIALLY_FILLED"}
    )
    order_history = tuple(
        order.to_dict()
        for order in account.orders
        if order.state not in {"OPEN", "PARTIALLY_FILLED"}
    )
    fills = tuple(
        _plain(record.payload["fill"])
        for record in records
        if record.event_type == "FILL_RECORDED"
    )
    unresolved = tuple(
        order.to_dict() for order in account.orders if order.state == "UNRESOLVED"
    )
    return OrdersAndFillsViewV1(
        account_id=account.account_id,
        open_orders=open_orders,
        order_history=order_history,
        fills=fills,
        unresolved=unresolved,
    )


def project_fact_timeline(
    attention_events: Sequence[Any],
    paper_records: Sequence[PaperLedgerRecordV1],
    cycle_artifacts: Sequence[Mapping[str, Any]] = (),
) -> FactTimelineViewV1:
    items = [
        {
            "owner": "attention",
            "stream_id": event.logical_agent_id,
            "revision": event.revision,
            "event_id": event.event_id,
            "event_type": event.event_type,
            "occurred_at": event.occurred_at,
        }
        for event in attention_events
    ]
    items.extend(
        {
            "owner": "paper",
            "stream_id": record.account_id,
            "revision": record.revision,
            "event_id": record.event_id,
            "event_type": record.event_type,
            "occurred_at": record.occurred_at,
        }
        for record in paper_records
    )
    items.extend(
        {
            "owner": "market_cycle",
            "stream_id": str(item["cycle_id"]),
            "revision": int(item["revision"]),
            "event_id": str(item["artifact_ref"]["sha256"]),
            "event_type": str(item["artifact_ref"]["artifact_type"]),
            "occurred_at": str(item["sealed_at"]),
            "artifact_ref": _plain(item["artifact_ref"]),
        }
        for item in cycle_artifacts
    )
    return FactTimelineViewV1(
        items=tuple(
            sorted(
                items,
                key=lambda item: (
                    item["occurred_at"],
                    item["owner"],
                    item["stream_id"],
                    item["revision"],
                ),
            )
        )
    )


def project_portfolio(
    accounts: Sequence[PaperAccountVersionV1],
) -> PortfolioAggregateViewV1:
    def total(field: str) -> str:
        return canonical_decimal(
            sum((Decimal(getattr(account, field)) for account in accounts), Decimal("0"))
        )

    return PortfolioAggregateViewV1(
        account_count=len(accounts),
        total_cash_balance=total("cash_balance"),
        total_reserved_margin=total("reserved_margin"),
        total_available_balance=canonical_decimal(
            sum((Decimal(account.available_balance) for account in accounts), Decimal("0"))
        ),
        total_realized_pnl=total("realized_pnl"),
        total_fees_paid=total("fees_paid"),
        symbols=tuple(sorted(account.permitted_symbol for account in accounts)),
    )
