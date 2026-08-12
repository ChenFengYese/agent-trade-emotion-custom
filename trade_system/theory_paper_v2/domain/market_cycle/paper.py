"""Immutable contracts for the V3.3.2 isolated paper-trading ledger.

These objects record Agent-authored commands and deterministic paper facts.  They
do not select trades, infer market intent, or authorize an external order.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from types import MappingProxyType
from typing import Any, Mapping

from ..contracts.canonical import canonical_decimal, canonical_digest


class PaperContractError(ValueError):
    """A paper-trading value violates the frozen V3.3.2 contract."""


PAPER_COMMAND_TYPES = frozenset(
    {
        "MARKET",
        "LIMIT",
        "STOP_LOSS",
        "TAKE_PROFIT",
        "REDUCE",
        "LIMIT_REDUCE",
        "CANCEL",
    }
)
PAPER_ORDER_STATES = frozenset(
    {
        "OPEN",
        "PARTIALLY_FILLED",
        "FILLED",
        "CANCELLED",
        "REJECTED",
        "EXPIRED",
        "UNRESOLVED",
    }
)
PAPER_TERMINAL_ORDER_STATES = frozenset(
    {"FILLED", "CANCELLED", "REJECTED", "EXPIRED", "UNRESOLVED"}
)
PAPER_EVENT_TYPES = frozenset(
    {
        "ACCOUNT_OPENED",
        "COMMAND_ACCEPTED",
        "ORDER_OPENED",
        "ORDER_UPDATED",
        "ORDER_CANCELLED",
        "ORDER_REJECTED",
        "ORDER_EXPIRED",
        "ORDER_UNRESOLVED",
        "FILL_RECORDED",
        "MARKET_OBSERVED",
        "CARRY_ACCRUED",
    }
)
PAPER_ACCOUNT_MODES = frozenset({"LINEAR_PERP", "CASH_SPOT"})
PAPER_SIDES = frozenset({"BUY", "SELL"})
PAPER_TIME_IN_FORCE = frozenset({"GTC", "IOC"})
PAPER_COST_STATUSES = frozenset({"MODELED", "OBSERVED", "UNKNOWN", "NOT_APPLICABLE"})
PAPER_UNSOURCED_COST_STATUSES = frozenset({"UNKNOWN", "NOT_APPLICABLE"})
PAPER_CARRY_COVERAGE_STATUSES = frozenset({"COMPLETE", "PARTIAL", "UNKNOWN", "NOT_APPLICABLE"})
PAPER_QUANTITY_BASES = frozenset({"BASE_UNITS", "CONTRACTS"})

_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_SYMBOL_RE = re.compile(r"[A-Z0-9][A-Z0-9._-]{0,63}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _identifier(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _IDENTIFIER_RE.fullmatch(value) is None:
        raise PaperContractError(f"{field} must be a safe identifier")
    return value


def _symbol(value: object) -> str:
    if not isinstance(value, str) or _SYMBOL_RE.fullmatch(value) is None:
        raise PaperContractError("symbol must be a canonical uppercase instrument key")
    return value


def _timestamp(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise PaperContractError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PaperContractError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperContractError(f"{field} must include an explicit UTC offset")
    return value


def _decimal_text(
    value: object,
    *,
    field: str,
    positive: bool = False,
    nonnegative: bool = False,
) -> str:
    if not isinstance(value, str):
        raise PaperContractError(f"{field} must be a canonical decimal string")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise PaperContractError(f"{field} must be a canonical decimal string") from exc
    if not parsed.is_finite() or canonical_decimal(parsed) != value:
        raise PaperContractError(f"{field} must be a canonical decimal string")
    if positive and parsed <= 0:
        raise PaperContractError(f"{field} must be greater than zero")
    if nonnegative and parsed < 0:
        raise PaperContractError(f"{field} must be nonnegative")
    return value


def _optional_decimal(
    value: object,
    *,
    field: str,
    positive: bool = False,
) -> str | None:
    if value is None:
        return None
    return _decimal_text(value, field=field, positive=positive)


def _sha256(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise PaperContractError(f"{field} must be a lowercase SHA-256 digest")
    return value


def _freeze_json(value: Any, *, field: str) -> Any:
    if value is None or isinstance(value, (str, bool)) or type(value) is int:
        return value
    if isinstance(value, float) or isinstance(value, Decimal):
        raise PaperContractError(f"{field} must use decimal strings, not numeric decimals")
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) or not key for key in value):
            raise PaperContractError(f"{field} has an invalid object key")
        return MappingProxyType(
            {
                key: _freeze_json(value[key], field=f"{field}.{key}")
                for key in sorted(value)
            }
        )
    if isinstance(value, (list, tuple)):
        return tuple(
            _freeze_json(item, field=f"{field}[{index}]")
            for index, item in enumerate(value)
        )
    raise PaperContractError(f"{field} contains unsupported type {type(value).__name__}")


def _thaw_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class PaperCommandV1:
    command_id: str
    account_id: str
    logical_agent_id: str
    agent_generation: int
    decision_cycle_id: str
    decision_sha256: str
    expected_account_version: int
    symbol: str
    command_type: str
    side: str | None
    quantity: str | None
    limit_price: str | None
    trigger_price: str | None
    target_order_id: str | None
    reduce_only: bool
    time_in_force: str
    submitted_at: str
    expires_at: str | None
    cost_model_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "command_id", _identifier(self.command_id, field="command_id"))
        object.__setattr__(self, "account_id", _identifier(self.account_id, field="account_id"))
        object.__setattr__(
            self,
            "logical_agent_id",
            _identifier(self.logical_agent_id, field="logical_agent_id"),
        )
        if type(self.agent_generation) is not int or self.agent_generation < 1:
            raise PaperContractError("agent_generation must be an integer >= 1")
        object.__setattr__(
            self,
            "decision_cycle_id",
            _identifier(self.decision_cycle_id, field="decision_cycle_id"),
        )
        object.__setattr__(
            self,
            "decision_sha256",
            _sha256(self.decision_sha256, field="decision_sha256"),
        )
        if type(self.expected_account_version) is not int or self.expected_account_version < 0:
            raise PaperContractError("expected_account_version must be an integer >= 0")
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        if self.command_type not in PAPER_COMMAND_TYPES:
            raise PaperContractError("command_type is unsupported")
        if self.side is not None and self.side not in PAPER_SIDES:
            raise PaperContractError("side must be BUY or SELL")
        object.__setattr__(
            self,
            "quantity",
            _optional_decimal(self.quantity, field="quantity", positive=True),
        )
        object.__setattr__(
            self,
            "limit_price",
            _optional_decimal(self.limit_price, field="limit_price", positive=True),
        )
        object.__setattr__(
            self,
            "trigger_price",
            _optional_decimal(self.trigger_price, field="trigger_price", positive=True),
        )
        if self.target_order_id is not None:
            object.__setattr__(
                self,
                "target_order_id",
                _identifier(self.target_order_id, field="target_order_id"),
            )
        if type(self.reduce_only) is not bool:
            raise PaperContractError("reduce_only must be boolean")
        if self.time_in_force not in PAPER_TIME_IN_FORCE:
            raise PaperContractError("time_in_force must be GTC or IOC")
        object.__setattr__(
            self, "submitted_at", _timestamp(self.submitted_at, field="submitted_at")
        )
        if self.expires_at is not None:
            object.__setattr__(
                self, "expires_at", _timestamp(self.expires_at, field="expires_at")
            )
            if datetime.fromisoformat(self.expires_at.replace("Z", "+00:00")) <= datetime.fromisoformat(
                self.submitted_at.replace("Z", "+00:00")
            ):
                raise PaperContractError("expires_at must be after submitted_at")
        object.__setattr__(
            self, "cost_model_id", _identifier(self.cost_model_id, field="cost_model_id")
        )
        self._validate_shape()

    def _validate_shape(self) -> None:
        if self.command_type == "CANCEL":
            if (
                self.target_order_id is None
                or self.side is not None
                or self.quantity is not None
                or self.limit_price is not None
                or self.trigger_price is not None
                or self.reduce_only
            ):
                raise PaperContractError("CANCEL requires only target_order_id")
            return
        if self.target_order_id is not None or self.side is None or self.quantity is None:
            raise PaperContractError("non-CANCEL commands require side and quantity")
        if self.command_type in {"LIMIT", "LIMIT_REDUCE"}:
            if self.limit_price is None or self.trigger_price is not None:
                raise PaperContractError("limit command requires only limit_price")
        elif self.command_type in {"STOP_LOSS", "TAKE_PROFIT"}:
            if self.trigger_price is None or self.limit_price is not None:
                raise PaperContractError("protective command requires only trigger_price")
        elif self.limit_price is not None or self.trigger_price is not None:
            raise PaperContractError("market/reduce command must not carry a price")
        must_reduce = self.command_type in {
            "STOP_LOSS",
            "TAKE_PROFIT",
            "REDUCE",
            "LIMIT_REDUCE",
        }
        if self.reduce_only != must_reduce:
            raise PaperContractError("reduce_only does not match command_type")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_id": "agent-trade-emotion.paper-command",
            # 1.1.0 makes the cycle binding mandatory.  Legacy 1.0.0 commands
            # are deliberately not upgraded because a digest alone cannot
            # identify which cycle authorized the action.
            "schema_version": "1.1.0",
            "command_id": self.command_id,
            "account_id": self.account_id,
            "logical_agent_id": self.logical_agent_id,
            "agent_generation": self.agent_generation,
            "decision_cycle_id": self.decision_cycle_id,
            "decision_sha256": self.decision_sha256,
            "expected_account_version": self.expected_account_version,
            "symbol": self.symbol,
            "command_type": self.command_type,
            "side": self.side,
            "quantity": self.quantity,
            "limit_price": self.limit_price,
            "trigger_price": self.trigger_price,
            "target_order_id": self.target_order_id,
            "reduce_only": self.reduce_only,
            "time_in_force": self.time_in_force,
            "submitted_at": self.submitted_at,
            "expires_at": self.expires_at,
            "cost_model_id": self.cost_model_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PaperCommandV1":
        """Restore only the exact cycle-bound command schema.

        There is intentionally no compatibility inference for 1.0.0 payloads:
        choosing a cycle by scanning for the same decision digest would weaken
        the authority boundary.  Callers must create a new 1.1.0 command with
        an explicit ``decision_cycle_id``.
        """

        expected = {
            "schema_id",
            "schema_version",
            "command_id",
            "account_id",
            "logical_agent_id",
            "agent_generation",
            "decision_cycle_id",
            "decision_sha256",
            "expected_account_version",
            "symbol",
            "command_type",
            "side",
            "quantity",
            "limit_price",
            "trigger_price",
            "target_order_id",
            "reduce_only",
            "time_in_force",
            "submitted_at",
            "expires_at",
            "cost_model_id",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise PaperContractError("paper command fields mismatch")
        if (
            value["schema_id"] != "agent-trade-emotion.paper-command"
            or value["schema_version"] != "1.1.0"
        ):
            raise PaperContractError("paper command schema mismatch")
        return cls(
            **{
                key: value[key]
                for key in expected
                if key not in {"schema_id", "schema_version"}
            }
        )


@dataclass(frozen=True, slots=True)
class PaperCostModelV1:
    model_id: str
    maker_fee_bps: str
    taker_fee_bps: str
    market_impact_bps: str
    funding_status: str = "UNKNOWN"
    borrow_status: str = "UNKNOWN"
    effective_from: str | None = None
    effective_to: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "model_id", _identifier(self.model_id, field="model_id"))
        for field_name in ("maker_fee_bps", "taker_fee_bps", "market_impact_bps"):
            object.__setattr__(
                self,
                field_name,
                _decimal_text(getattr(self, field_name), field=field_name, nonnegative=True),
            )
        if Decimal(self.market_impact_bps) >= Decimal("10000"):
            raise PaperContractError("market_impact_bps must be less than 10000")
        if (
            self.funding_status not in PAPER_UNSOURCED_COST_STATUSES
            or self.borrow_status not in PAPER_UNSOURCED_COST_STATUSES
        ):
            raise PaperContractError(
                "funding/borrow without an amount source must remain UNKNOWN or NOT_APPLICABLE"
            )
        if self.effective_from is not None:
            object.__setattr__(
                self,
                "effective_from",
                _timestamp(self.effective_from, field="cost_model.effective_from"),
            )
        if self.effective_to is not None:
            object.__setattr__(
                self,
                "effective_to",
                _timestamp(self.effective_to, field="cost_model.effective_to"),
            )
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and datetime.fromisoformat(self.effective_to.replace("Z", "+00:00"))
            <= datetime.fromisoformat(self.effective_from.replace("Z", "+00:00"))
        ):
            raise PaperContractError("cost model effective window must be forward")

    @property
    def model_digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "maker_fee_bps": self.maker_fee_bps,
            "taker_fee_bps": self.taker_fee_bps,
            "market_impact_bps": self.market_impact_bps,
            "funding_status": self.funding_status,
            "borrow_status": self.borrow_status,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
        }


@dataclass(frozen=True, slots=True)
class PaperMarketSliceV1:
    symbol: str
    observed_at: str
    available_at: str
    source_sha256: str
    granularity: str
    path_status: str
    bid: str | None = None
    ask: str | None = None
    last: str | None = None
    low: str | None = None
    high: str | None = None
    available_quantity: str | None = None
    mark: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        object.__setattr__(self, "observed_at", _timestamp(self.observed_at, field="observed_at"))
        object.__setattr__(self, "available_at", _timestamp(self.available_at, field="available_at"))
        if datetime.fromisoformat(self.available_at.replace("Z", "+00:00")) < datetime.fromisoformat(
            self.observed_at.replace("Z", "+00:00")
        ):
            raise PaperContractError("available_at must not precede observed_at")
        object.__setattr__(self, "source_sha256", _sha256(self.source_sha256, field="source_sha256"))
        if self.granularity not in {"QUOTE", "TRADE", "BAR", "MARK"}:
            raise PaperContractError("granularity is unsupported")
        if self.path_status not in {"ORDERED", "UNORDERED"}:
            raise PaperContractError("path_status is unsupported")
        for field_name in ("bid", "ask", "last", "low", "high", "available_quantity", "mark"):
            object.__setattr__(
                self,
                field_name,
                _optional_decimal(getattr(self, field_name), field=field_name, positive=True),
            )
        if self.bid is not None and self.ask is not None and Decimal(self.bid) > Decimal(self.ask):
            raise PaperContractError("bid must not exceed ask")
        if self.low is not None and self.high is not None and Decimal(self.low) > Decimal(self.high):
            raise PaperContractError("low must not exceed high")
        if self.granularity == "QUOTE" and (self.bid is None or self.ask is None):
            raise PaperContractError("QUOTE slice requires bid and ask")
        if self.granularity == "BAR" and (self.low is None or self.high is None):
            raise PaperContractError("BAR slice requires low and high")
        if self.granularity == "MARK" and self.mark is None:
            raise PaperContractError("MARK slice requires mark")

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class OrderTruthV1:
    order_id: str
    command_id: str
    account_id: str
    logical_agent_id: str
    symbol: str
    command_type: str
    side: str
    original_quantity: str
    filled_quantity: str
    remaining_quantity: str
    limit_price: str | None
    trigger_price: str | None
    reduce_only: bool
    time_in_force: str
    expires_at: str | None
    cost_model_id: str
    state: str
    created_at: str
    updated_at: str
    resolution_reason: str | None = None
    cost_model_digest: str = "0" * 64

    def __post_init__(self) -> None:
        for field_name in ("order_id", "command_id", "account_id", "logical_agent_id"):
            object.__setattr__(self, field_name, _identifier(getattr(self, field_name), field=field_name))
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        if self.command_type not in PAPER_COMMAND_TYPES - {"CANCEL"}:
            raise PaperContractError("order command_type is unsupported")
        if self.side not in PAPER_SIDES:
            raise PaperContractError("order side must be BUY or SELL")
        original = Decimal(_decimal_text(self.original_quantity, field="original_quantity", positive=True))
        filled = Decimal(_decimal_text(self.filled_quantity, field="filled_quantity", nonnegative=True))
        remaining = Decimal(_decimal_text(self.remaining_quantity, field="remaining_quantity", nonnegative=True))
        if filled + remaining != original:
            raise PaperContractError("filled_quantity + remaining_quantity must equal original_quantity")
        object.__setattr__(self, "limit_price", _optional_decimal(self.limit_price, field="limit_price", positive=True))
        object.__setattr__(self, "trigger_price", _optional_decimal(self.trigger_price, field="trigger_price", positive=True))
        if type(self.reduce_only) is not bool:
            raise PaperContractError("order reduce_only must be boolean")
        if self.time_in_force not in PAPER_TIME_IN_FORCE:
            raise PaperContractError("order time_in_force must be GTC or IOC")
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", _timestamp(self.expires_at, field="expires_at"))
        object.__setattr__(self, "cost_model_id", _identifier(self.cost_model_id, field="cost_model_id"))
        object.__setattr__(
            self,
            "cost_model_digest",
            _sha256(self.cost_model_digest, field="order.cost_model_digest"),
        )
        if self.state not in PAPER_ORDER_STATES:
            raise PaperContractError("order state is unsupported")
        object.__setattr__(self, "created_at", _timestamp(self.created_at, field="created_at"))
        object.__setattr__(self, "updated_at", _timestamp(self.updated_at, field="updated_at"))
        if self.resolution_reason is not None and (
            not isinstance(self.resolution_reason, str) or not self.resolution_reason.strip()
        ):
            raise PaperContractError("resolution_reason must be non-empty when present")

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "command_id": self.command_id,
            "account_id": self.account_id,
            "logical_agent_id": self.logical_agent_id,
            "symbol": self.symbol,
            "command_type": self.command_type,
            "side": self.side,
            "original_quantity": self.original_quantity,
            "filled_quantity": self.filled_quantity,
            "remaining_quantity": self.remaining_quantity,
            "limit_price": self.limit_price,
            "trigger_price": self.trigger_price,
            "reduce_only": self.reduce_only,
            "time_in_force": self.time_in_force,
            "expires_at": self.expires_at,
            "cost_model_id": self.cost_model_id,
            "state": self.state,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "resolution_reason": self.resolution_reason,
            "cost_model_digest": self.cost_model_digest,
        }


@dataclass(frozen=True, slots=True)
class FillEventV1:
    fill_id: str
    order_id: str
    command_id: str
    account_id: str
    symbol: str
    side: str
    quantity: str
    price: str
    fee: str
    spread_cost: str
    impact_cost: str
    funding_cost: str | None
    funding_cost_status: str
    borrow_cost: str | None
    borrow_cost_status: str
    realized_pnl: str
    observed_at: str
    source_sha256: str
    cost_model_id: str
    instrument_spec_id: str
    quantity_basis: str
    contract_multiplier: str
    notional: str
    execution_status: str = "PAPER_MODELED_LEGACY"
    cost_model_digest: str = "0" * 64
    execution_mid_price: str | None = None
    touch_price: str | None = None
    fee_status: str = "MODELED_LEGACY"
    spread_cost_status: str = "MODELED_LEGACY"
    impact_cost_status: str = "MODELED_LEGACY"
    arrival_mid_price: str | None = None
    timing_cost: str | None = None
    timing_cost_status: str = "UNKNOWN"

    def __post_init__(self) -> None:
        for field_name in ("fill_id", "order_id", "command_id", "account_id", "cost_model_id"):
            object.__setattr__(self, field_name, _identifier(getattr(self, field_name), field=field_name))
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        if self.side not in PAPER_SIDES:
            raise PaperContractError("fill side must be BUY or SELL")
        object.__setattr__(self, "quantity", _decimal_text(self.quantity, field="quantity", positive=True))
        object.__setattr__(self, "price", _decimal_text(self.price, field="price", positive=True))
        for field_name in ("fee", "spread_cost", "impact_cost"):
            object.__setattr__(
                self,
                field_name,
                _decimal_text(getattr(self, field_name), field=field_name, nonnegative=True),
            )
        for field_name in ("funding_cost", "borrow_cost"):
            status = getattr(self, f"{field_name}_status")
            if status not in PAPER_UNSOURCED_COST_STATUSES:
                raise PaperContractError(
                    f"{field_name} without source must remain UNKNOWN or NOT_APPLICABLE"
                )
            if getattr(self, field_name) is not None:
                raise PaperContractError(
                    f"unknown or N/A {field_name} must be null, not an assumed zero"
                )
        object.__setattr__(self, "realized_pnl", _decimal_text(self.realized_pnl, field="realized_pnl"))
        object.__setattr__(self, "observed_at", _timestamp(self.observed_at, field="observed_at"))
        object.__setattr__(self, "source_sha256", _sha256(self.source_sha256, field="source_sha256"))
        object.__setattr__(
            self,
            "instrument_spec_id",
            _identifier(self.instrument_spec_id, field="instrument_spec_id"),
        )
        if self.quantity_basis not in PAPER_QUANTITY_BASES:
            raise PaperContractError("fill quantity_basis is unsupported")
        object.__setattr__(
            self,
            "contract_multiplier",
            _decimal_text(
                self.contract_multiplier,
                field="fill.contract_multiplier",
                positive=True,
            ),
        )
        object.__setattr__(
            self,
            "notional",
            _decimal_text(self.notional, field="fill.notional", positive=True),
        )
        if Decimal(self.notional) != (
            Decimal(self.price) * Decimal(self.quantity) * Decimal(self.contract_multiplier)
        ):
            raise PaperContractError("fill notional must bind price, quantity, and multiplier")
        if self.execution_status not in {
            "PAPER_MODELED_ARITHMETIC",
            "PAPER_MODELED_LEGACY",
        }:
            raise PaperContractError("paper fill execution_status is unsupported")
        object.__setattr__(
            self,
            "cost_model_digest",
            _sha256(self.cost_model_digest, field="fill.cost_model_digest"),
        )
        object.__setattr__(
            self,
            "execution_mid_price",
            _optional_decimal(
                self.execution_mid_price,
                field="fill.execution_mid_price",
                positive=True,
            ),
        )
        object.__setattr__(
            self,
            "touch_price",
            _optional_decimal(self.touch_price, field="fill.touch_price", positive=True),
        )
        if self.execution_status == "PAPER_MODELED_ARITHMETIC" and self.touch_price is None:
            raise PaperContractError("modeled paper fill requires touch_price")
        expected_status = "MODELED" if self.execution_status == "PAPER_MODELED_ARITHMETIC" else "MODELED_LEGACY"
        for field_name in ("fee_status", "spread_cost_status", "impact_cost_status"):
            if getattr(self, field_name) != expected_status:
                raise PaperContractError(f"{field_name} does not match execution status")
        object.__setattr__(
            self,
            "arrival_mid_price",
            _optional_decimal(
                self.arrival_mid_price,
                field="fill.arrival_mid_price",
                positive=True,
            ),
        )
        object.__setattr__(
            self,
            "timing_cost",
            _optional_decimal(self.timing_cost, field="fill.timing_cost"),
        )
        if self.timing_cost_status not in {"MODELED", "UNKNOWN"}:
            raise PaperContractError("timing_cost_status is unsupported")
        if self.timing_cost_status == "UNKNOWN" and (
            self.arrival_mid_price is not None or self.timing_cost is not None
        ):
            raise PaperContractError("unknown timing cost cannot carry an amount")
        if self.timing_cost_status == "MODELED" and (
            self.arrival_mid_price is None or self.timing_cost is None
        ):
            raise PaperContractError("modeled timing cost requires arrival price and amount")

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class PaperPositionV1:
    symbol: str
    quantity: str
    average_entry_price: str
    margin_allocated: str
    realized_pnl: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        quantity = _decimal_text(self.quantity, field="position.quantity")
        average = _decimal_text(
            self.average_entry_price,
            field="position.average_entry_price",
            nonnegative=True,
        )
        if Decimal(quantity) == 0 and Decimal(average) != 0:
            raise PaperContractError("flat position average_entry_price must be zero")
        object.__setattr__(self, "quantity", quantity)
        object.__setattr__(self, "average_entry_price", average)
        object.__setattr__(
            self,
            "margin_allocated",
            _decimal_text(
                self.margin_allocated,
                field="position.margin_allocated",
                nonnegative=True,
            ),
        )
        if Decimal(quantity) == 0 and Decimal(self.margin_allocated) != 0:
            raise PaperContractError("flat position margin_allocated must be zero")
        object.__setattr__(self, "realized_pnl", _decimal_text(self.realized_pnl, field="position.realized_pnl"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
            "average_entry_price": self.average_entry_price,
            "margin_allocated": self.margin_allocated,
            "realized_pnl": self.realized_pnl,
        }


@dataclass(frozen=True, slots=True)
class InstrumentSpecV1:
    """Frozen product economics used by every paper calculation.

    ``quantity_basis`` says whether order quantity is already expressed in base
    units or in venue contracts.  ``contract_multiplier`` converts either unit
    into the base exposure used for notional, PnL, fees, and margin.  A venue
    product whose multiplier is not known must therefore not open an account.
    Liquidation-risk inputs are a separately identified modeled parameter set;
    they never inherit the raw-bound status of the product economics.
    """

    instrument_spec_id: str
    symbol: str
    account_mode: str
    quote_currency: str
    contract_multiplier: str
    quantity_basis: str
    maintenance_margin_rate: str | None = None
    maintenance_margin_deduction: str | None = None
    liquidation_fee_reserve: str | None = None
    risk_parameter_status: str = "UNKNOWN"
    risk_parameter_set_id: str | None = None
    parameter_status: str = "MODELED_UNVERIFIED"
    parameter_source_sha256: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "instrument_spec_id",
            _identifier(self.instrument_spec_id, field="instrument_spec_id"),
        )
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        if self.account_mode not in PAPER_ACCOUNT_MODES:
            raise PaperContractError("instrument account_mode is unsupported")
        object.__setattr__(self, "quote_currency", _symbol(self.quote_currency))
        object.__setattr__(
            self,
            "contract_multiplier",
            _decimal_text(
                self.contract_multiplier,
                field="contract_multiplier",
                positive=True,
            ),
        )
        if self.quantity_basis not in PAPER_QUANTITY_BASES:
            raise PaperContractError("quantity_basis is unsupported")
        if self.quantity_basis == "BASE_UNITS" and Decimal(self.contract_multiplier) != 1:
            raise PaperContractError(
                "BASE_UNITS quantity_basis requires contract_multiplier equal to one"
            )
        for field_name in (
            "maintenance_margin_rate",
            "maintenance_margin_deduction",
            "liquidation_fee_reserve",
        ):
            object.__setattr__(
                self,
                field_name,
                _optional_decimal(getattr(self, field_name), field=field_name, positive=False),
            )
            if getattr(self, field_name) is not None and Decimal(getattr(self, field_name)) < 0:
                raise PaperContractError(f"{field_name} must be nonnegative")
        risk_values = (
            self.maintenance_margin_rate,
            self.maintenance_margin_deduction,
            self.liquidation_fee_reserve,
        )
        if (
            self.maintenance_margin_rate is not None
            and Decimal(self.maintenance_margin_rate) > 1
        ):
            raise PaperContractError("maintenance_margin_rate must not exceed one")
        if self.risk_parameter_status not in {"UNKNOWN", "MODELED_EXPLICIT_PARAMETERS"}:
            raise PaperContractError("risk_parameter_status is unsupported")
        if self.risk_parameter_status == "UNKNOWN" and any(item is not None for item in risk_values):
            raise PaperContractError("unknown risk parameters cannot carry amounts")
        if self.risk_parameter_status == "UNKNOWN" and self.risk_parameter_set_id is not None:
            raise PaperContractError("unknown risk parameters cannot claim a parameter set")
        if self.risk_parameter_status == "MODELED_EXPLICIT_PARAMETERS" and any(
            item is None for item in risk_values
        ):
            raise PaperContractError("modeled risk parameters require all amounts")
        if self.risk_parameter_status == "MODELED_EXPLICIT_PARAMETERS":
            object.__setattr__(
                self,
                "risk_parameter_set_id",
                _identifier(
                    self.risk_parameter_set_id,
                    field="risk_parameter_set_id",
                ),
            )
        if self.parameter_status not in {"OBSERVED_RAW_BOUND", "MODELED_UNVERIFIED"}:
            raise PaperContractError("instrument parameter_status is unsupported")
        if self.parameter_status == "OBSERVED_RAW_BOUND":
            object.__setattr__(
                self,
                "parameter_source_sha256",
                _sha256(
                    self.parameter_source_sha256,
                    field="instrument.parameter_source_sha256",
                ),
            )
        elif self.parameter_source_sha256 is not None:
            raise PaperContractError("unverified instrument parameters cannot claim a raw source")

    def to_dict(self) -> dict[str, Any]:
        return {
            "instrument_spec_id": self.instrument_spec_id,
            "symbol": self.symbol,
            "account_mode": self.account_mode,
            "quote_currency": self.quote_currency,
            "contract_multiplier": self.contract_multiplier,
            "quantity_basis": self.quantity_basis,
            "maintenance_margin_rate": self.maintenance_margin_rate,
            "maintenance_margin_deduction": self.maintenance_margin_deduction,
            "liquidation_fee_reserve": self.liquidation_fee_reserve,
            "risk_parameter_status": self.risk_parameter_status,
            "risk_parameter_set_id": self.risk_parameter_set_id,
            "parameter_status": self.parameter_status,
            "parameter_source_sha256": self.parameter_source_sha256,
        }


@dataclass(frozen=True, slots=True)
class CarryAccrualV1:
    accrual_id: str
    account_id: str
    symbol: str
    kind: str
    status: str
    amount: str | None
    rate: str | None
    reference_price: str | None
    position_quantity: str
    effective_at: str
    available_at: str
    rate_source_sha256: str | None
    price_source_sha256: str | None
    reason: str
    coverage_status: str
    coverage_start_at: str
    coverage_end_at: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "accrual_id", _identifier(self.accrual_id, field="accrual_id"))
        object.__setattr__(self, "account_id", _identifier(self.account_id, field="account_id"))
        object.__setattr__(self, "symbol", _symbol(self.symbol))
        if self.kind not in {"FUNDING", "BORROW"}:
            raise PaperContractError("carry kind is unsupported")
        if self.status not in PAPER_COST_STATUSES:
            raise PaperContractError("carry status is unsupported")
        object.__setattr__(self, "effective_at", _timestamp(self.effective_at, field="carry.effective_at"))
        object.__setattr__(self, "available_at", _timestamp(self.available_at, field="carry.available_at"))
        if datetime.fromisoformat(self.available_at.replace("Z", "+00:00")) < datetime.fromisoformat(
            self.effective_at.replace("Z", "+00:00")
        ):
            raise PaperContractError("carry available_at must not precede effective_at")
        object.__setattr__(self, "amount", _optional_decimal(self.amount, field="carry.amount"))
        object.__setattr__(self, "rate", _optional_decimal(self.rate, field="carry.rate"))
        object.__setattr__(
            self,
            "reference_price",
            _optional_decimal(self.reference_price, field="carry.reference_price", positive=True),
        )
        object.__setattr__(
            self,
            "position_quantity",
            _decimal_text(self.position_quantity, field="carry.position_quantity"),
        )
        for field_name in ("rate_source_sha256", "price_source_sha256"):
            value = getattr(self, field_name)
            if value is None:
                continue
            object.__setattr__(
                self,
                field_name,
                _sha256(value, field=f"carry.{field_name}"),
            )
        if self.status in {"UNKNOWN", "NOT_APPLICABLE"}:
            if any(
                item is not None
                for item in (
                    self.amount,
                    self.rate,
                    self.reference_price,
                    self.rate_source_sha256,
                    self.price_source_sha256,
                )
            ):
                raise PaperContractError("unknown or N/A carry cannot carry sourced amounts")
        elif any(
            item is None
            for item in (
                self.amount,
                self.rate,
                self.reference_price,
                self.rate_source_sha256,
                self.price_source_sha256,
            )
        ):
            raise PaperContractError("modeled or observed carry requires amount and source")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise PaperContractError("carry reason must be non-empty")
        if self.coverage_status not in PAPER_CARRY_COVERAGE_STATUSES:
            raise PaperContractError("carry coverage_status is unsupported")
        if (self.status == "NOT_APPLICABLE") != (
            self.coverage_status == "NOT_APPLICABLE"
        ):
            raise PaperContractError(
                "carry status and coverage_status must agree on NOT_APPLICABLE"
            )
        object.__setattr__(
            self,
            "coverage_start_at",
            _timestamp(self.coverage_start_at, field="carry.coverage_start_at"),
        )
        object.__setattr__(
            self,
            "coverage_end_at",
            _timestamp(self.coverage_end_at, field="carry.coverage_end_at"),
        )
        if datetime.fromisoformat(self.coverage_end_at.replace("Z", "+00:00")) < datetime.fromisoformat(
            self.coverage_start_at.replace("Z", "+00:00")
        ):
            raise PaperContractError("carry coverage window must be forward")
        effective_at = datetime.fromisoformat(self.effective_at.replace("Z", "+00:00"))
        coverage_start_at = datetime.fromisoformat(
            self.coverage_start_at.replace("Z", "+00:00")
        )
        coverage_end_at = datetime.fromisoformat(
            self.coverage_end_at.replace("Z", "+00:00")
        )
        if not coverage_start_at <= effective_at <= coverage_end_at:
            raise PaperContractError(
                "carry coverage window must contain effective_at"
            )
        if self.coverage_status == "COMPLETE" and self.status not in {"MODELED", "OBSERVED"}:
            raise PaperContractError("complete carry coverage requires a sourced amount")

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class PaperAccountVersionV1:
    account_id: str
    version: int
    account_mode: str
    owner_logical_agent_id: str
    base_currency: str
    permitted_symbol: str
    max_leverage: str
    instrument_spec: InstrumentSpecV1
    owner_agent_generation: int
    initial_balance: str
    cash_balance: str
    reserved_margin: str
    realized_pnl: str
    fees_paid: str
    funding_paid: str
    borrow_paid: str
    carry_coverage_status: str
    funding_coverage_status: str
    borrow_coverage_status: str
    funding_coverage_start_at: str | None
    funding_coverage_end_at: str | None
    borrow_coverage_start_at: str | None
    borrow_coverage_end_at: str | None
    positions: tuple[PaperPositionV1, ...]
    orders: tuple[OrderTruthV1, ...]
    applied_command_ids: tuple[str, ...]
    last_event_id: str
    last_fact_at: str
    last_market_observed_at: str | None
    last_market_available_at: str | None
    last_market_source_sha256: str | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "account_id", _identifier(self.account_id, field="account_id"))
        if type(self.version) is not int or self.version < 0:
            raise PaperContractError("account version must be an integer >= 0")
        if self.account_mode not in PAPER_ACCOUNT_MODES:
            raise PaperContractError("account_mode is unsupported")
        object.__setattr__(
            self,
            "owner_logical_agent_id",
            _identifier(self.owner_logical_agent_id, field="owner_logical_agent_id"),
        )
        object.__setattr__(self, "base_currency", _symbol(self.base_currency))
        object.__setattr__(self, "permitted_symbol", _symbol(self.permitted_symbol))
        object.__setattr__(self, "max_leverage", _decimal_text(self.max_leverage, field="max_leverage", positive=True))
        if not isinstance(self.instrument_spec, InstrumentSpecV1):
            raise PaperContractError("instrument_spec must be InstrumentSpecV1")
        if self.instrument_spec.symbol != self.permitted_symbol:
            raise PaperContractError("instrument_spec symbol must match permitted_symbol")
        if self.instrument_spec.account_mode != self.account_mode:
            raise PaperContractError("instrument_spec account_mode must match account_mode")
        if self.instrument_spec.quote_currency != self.base_currency:
            raise PaperContractError("instrument_spec quote_currency must match base_currency")
        if (
            self.account_mode == "LINEAR_PERP"
            and self.instrument_spec.parameter_status != "OBSERVED_RAW_BOUND"
        ):
            raise PaperContractError(
                "LINEAR_PERP instrument_spec must be bound to admitted raw metadata"
            )
        if type(self.owner_agent_generation) is not int or self.owner_agent_generation < 1:
            raise PaperContractError("owner_agent_generation must be an integer >= 1")
        object.__setattr__(self, "initial_balance", _decimal_text(self.initial_balance, field="initial_balance", positive=True))
        object.__setattr__(self, "cash_balance", _decimal_text(self.cash_balance, field="cash_balance"))
        object.__setattr__(self, "reserved_margin", _decimal_text(self.reserved_margin, field="reserved_margin", nonnegative=True))
        object.__setattr__(self, "realized_pnl", _decimal_text(self.realized_pnl, field="realized_pnl"))
        object.__setattr__(self, "fees_paid", _decimal_text(self.fees_paid, field="fees_paid", nonnegative=True))
        object.__setattr__(self, "funding_paid", _decimal_text(self.funding_paid, field="funding_paid"))
        object.__setattr__(self, "borrow_paid", _decimal_text(self.borrow_paid, field="borrow_paid"))
        if self.carry_coverage_status not in PAPER_CARRY_COVERAGE_STATUSES:
            raise PaperContractError("carry_coverage_status is unsupported")
        if self.funding_coverage_status not in PAPER_CARRY_COVERAGE_STATUSES:
            raise PaperContractError("funding_coverage_status is unsupported")
        if self.borrow_coverage_status not in PAPER_CARRY_COVERAGE_STATUSES:
            raise PaperContractError("borrow_coverage_status is unsupported")
        for prefix in ("funding", "borrow"):
            status = getattr(self, f"{prefix}_coverage_status")
            start = getattr(self, f"{prefix}_coverage_start_at")
            end = getattr(self, f"{prefix}_coverage_end_at")
            if (start is None) != (end is None):
                raise PaperContractError(
                    f"{prefix} coverage timestamps must share presence"
                )
            if status == "NOT_APPLICABLE" and start is not None:
                raise PaperContractError(
                    f"N/A {prefix} coverage cannot carry a time window"
                )
            if status in {"COMPLETE", "PARTIAL"} and start is None:
                raise PaperContractError(
                    f"{prefix} {status.lower()} coverage requires a time window"
                )
            if start is not None:
                normalized_start = _timestamp(
                    start, field=f"{prefix}_coverage_start_at"
                )
                normalized_end = _timestamp(
                    end, field=f"{prefix}_coverage_end_at"
                )
                if datetime.fromisoformat(
                    normalized_end.replace("Z", "+00:00")
                ) < datetime.fromisoformat(
                    normalized_start.replace("Z", "+00:00")
                ):
                    raise PaperContractError(
                        f"{prefix} coverage window must be forward"
                    )
                object.__setattr__(
                    self, f"{prefix}_coverage_start_at", normalized_start
                )
                object.__setattr__(
                    self, f"{prefix}_coverage_end_at", normalized_end
                )
        expected_carry = (
            "NOT_APPLICABLE"
            if self.funding_coverage_status == self.borrow_coverage_status == "NOT_APPLICABLE"
            else "COMPLETE"
            if self.funding_coverage_status in {"COMPLETE", "NOT_APPLICABLE"}
            and self.borrow_coverage_status in {"COMPLETE", "NOT_APPLICABLE"}
            else "PARTIAL"
            if "PARTIAL" in {self.funding_coverage_status, self.borrow_coverage_status}
            else "UNKNOWN"
        )
        if self.carry_coverage_status != expected_carry:
            raise PaperContractError("carry_coverage_status must summarize component coverage")
        if len({position.symbol for position in self.positions}) != len(self.positions):
            raise PaperContractError("positions must have unique symbols")
        if sum((Decimal(position.margin_allocated) for position in self.positions), Decimal("0")) != Decimal(self.reserved_margin):
            raise PaperContractError("reserved_margin must equal position margin")
        if len({order.order_id for order in self.orders}) != len(self.orders):
            raise PaperContractError("orders must have unique order ids")
        commands = tuple(
            _identifier(value, field="applied_command_ids") for value in self.applied_command_ids
        )
        if len(commands) != len(set(commands)):
            raise PaperContractError("applied_command_ids must be unique")
        object.__setattr__(self, "applied_command_ids", commands)
        object.__setattr__(self, "last_event_id", _identifier(self.last_event_id, field="last_event_id"))
        object.__setattr__(self, "last_fact_at", _timestamp(self.last_fact_at, field="last_fact_at"))
        if (self.last_market_observed_at is None) != (self.last_market_available_at is None):
            raise PaperContractError("market cursor timestamps must be both present or both absent")
        if (self.last_market_observed_at is None) != (self.last_market_source_sha256 is None):
            raise PaperContractError("market cursor digest and timestamps must share presence")
        if self.last_market_observed_at is not None:
            object.__setattr__(
                self,
                "last_market_observed_at",
                _timestamp(self.last_market_observed_at, field="last_market_observed_at"),
            )
            object.__setattr__(
                self,
                "last_market_available_at",
                _timestamp(self.last_market_available_at, field="last_market_available_at"),
            )
            object.__setattr__(
                self,
                "last_market_source_sha256",
                _sha256(self.last_market_source_sha256, field="last_market_source_sha256"),
            )
            if datetime.fromisoformat(
                self.last_market_available_at.replace("Z", "+00:00")
            ) < datetime.fromisoformat(
                self.last_market_observed_at.replace("Z", "+00:00")
            ):
                raise PaperContractError(
                    "last_market_available_at must not precede last_market_observed_at"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_id": "agent-trade-emotion.paper-account-version",
            "schema_version": "1.0.0",
            "account_id": self.account_id,
            "version": self.version,
            "account_mode": self.account_mode,
            "owner_logical_agent_id": self.owner_logical_agent_id,
            "base_currency": self.base_currency,
            "permitted_symbol": self.permitted_symbol,
            "max_leverage": self.max_leverage,
            "instrument_spec": self.instrument_spec.to_dict(),
            "owner_agent_generation": self.owner_agent_generation,
            "initial_balance": self.initial_balance,
            "cash_balance": self.cash_balance,
            "reserved_margin": self.reserved_margin,
            "available_balance": self.available_balance,
            "collateral_deficit": self.collateral_deficit,
            "realized_pnl": self.realized_pnl,
            "fees_paid": self.fees_paid,
            "funding_paid": self.funding_paid,
            "borrow_paid": self.borrow_paid,
            "carry_coverage_status": self.carry_coverage_status,
            "funding_coverage_status": self.funding_coverage_status,
            "borrow_coverage_status": self.borrow_coverage_status,
            "funding_coverage_start_at": self.funding_coverage_start_at,
            "funding_coverage_end_at": self.funding_coverage_end_at,
            "borrow_coverage_start_at": self.borrow_coverage_start_at,
            "borrow_coverage_end_at": self.borrow_coverage_end_at,
            "positions": [position.to_dict() for position in self.positions],
            "orders": [order.to_dict() for order in self.orders],
            "applied_command_ids": list(self.applied_command_ids),
            "last_event_id": self.last_event_id,
            "last_fact_at": self.last_fact_at,
            "last_market_observed_at": self.last_market_observed_at,
            "last_market_available_at": self.last_market_available_at,
            "last_market_source_sha256": self.last_market_source_sha256,
        }

    @property
    def available_balance(self) -> str:
        return canonical_decimal(Decimal(self.cash_balance) - Decimal(self.reserved_margin))

    @property
    def collateral_deficit(self) -> str:
        return canonical_decimal(
            max(Decimal("0"), Decimal(self.reserved_margin) - Decimal(self.cash_balance))
        )


@dataclass(frozen=True, slots=True)
class PaperLedgerRecordV1:
    account_id: str
    revision: int
    previous_record_sha256: str | None
    event_id: str
    event_type: str
    occurred_at: str
    payload: Mapping[str, Any]
    record_sha256: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "account_id", _identifier(self.account_id, field="account_id"))
        if type(self.revision) is not int or self.revision < 1:
            raise PaperContractError("revision must be an integer >= 1")
        if self.previous_record_sha256 is not None:
            object.__setattr__(
                self,
                "previous_record_sha256",
                _sha256(self.previous_record_sha256, field="previous_record_sha256"),
            )
        if (self.revision == 1) != (self.previous_record_sha256 is None):
            raise PaperContractError("only revision one may omit previous_record_sha256")
        object.__setattr__(self, "event_id", _identifier(self.event_id, field="event_id"))
        if self.event_type not in PAPER_EVENT_TYPES:
            raise PaperContractError("event_type is unsupported")
        object.__setattr__(self, "occurred_at", _timestamp(self.occurred_at, field="occurred_at"))
        object.__setattr__(self, "payload", _freeze_json(self.payload, field="payload"))
        if self.event_type == "COMMAND_ACCEPTED":
            if set(self.payload) != {"command"} or not isinstance(
                self.payload.get("command"), Mapping
            ):
                raise PaperContractError("paper command event payload mismatch")
            command = PaperCommandV1.from_dict(self.payload["command"])
            if command.account_id != self.account_id:
                raise PaperContractError("paper command event account mismatch")
            if command.submitted_at != self.occurred_at:
                raise PaperContractError("paper command event time mismatch")
        object.__setattr__(self, "record_sha256", _sha256(self.record_sha256, field="record_sha256"))
        if canonical_digest(self._digest_payload()) != self.record_sha256:
            raise PaperContractError("record_sha256 does not bind the record")

    @classmethod
    def create(
        cls,
        *,
        account_id: str,
        revision: int,
        previous_record_sha256: str | None,
        event_id: str,
        event_type: str,
        occurred_at: str,
        payload: Mapping[str, Any],
    ) -> "PaperLedgerRecordV1":
        digest_payload = {
            "schema_id": "agent-trade-emotion.paper-ledger-record",
            "schema_version": "1.0.0",
            "account_id": account_id,
            "revision": revision,
            "previous_record_sha256": previous_record_sha256,
            "event_id": event_id,
            "event_type": event_type,
            "occurred_at": occurred_at,
            "payload": _thaw_json(_freeze_json(payload, field="payload")),
        }
        return cls(record_sha256=canonical_digest(digest_payload), **{
            "account_id": account_id,
            "revision": revision,
            "previous_record_sha256": previous_record_sha256,
            "event_id": event_id,
            "event_type": event_type,
            "occurred_at": occurred_at,
            "payload": payload,
        })

    def _digest_payload(self) -> dict[str, Any]:
        return {
            "schema_id": "agent-trade-emotion.paper-ledger-record",
            "schema_version": "1.0.0",
            "account_id": self.account_id,
            "revision": self.revision,
            "previous_record_sha256": self.previous_record_sha256,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "occurred_at": self.occurred_at,
            "payload": _thaw_json(self.payload),
        }

    def to_dict(self) -> dict[str, Any]:
        value = self._digest_payload()
        value["record_sha256"] = self.record_sha256
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PaperLedgerRecordV1":
        expected = {
            "schema_id",
            "schema_version",
            "account_id",
            "revision",
            "previous_record_sha256",
            "event_id",
            "event_type",
            "occurred_at",
            "payload",
            "record_sha256",
        }
        if set(value) != expected:
            raise PaperContractError("paper ledger record fields mismatch")
        if value["schema_id"] != "agent-trade-emotion.paper-ledger-record" or value["schema_version"] != "1.0.0":
            raise PaperContractError("paper ledger record schema mismatch")
        return cls(
            account_id=value["account_id"],
            revision=value["revision"],
            previous_record_sha256=value["previous_record_sha256"],
            event_id=value["event_id"],
            event_type=value["event_type"],
            occurred_at=value["occurred_at"],
            payload=value["payload"],
            record_sha256=value["record_sha256"],
        )
