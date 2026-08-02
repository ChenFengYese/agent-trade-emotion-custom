"""Seen-V1 diagnostic replay with sequential closed-bar matching.

This module is deliberately a narrow research runner.  It reads the immutable
V1 public-data record, runs the frozen current deterministic policy and one
portfolio-level Strategy Agent, and writes only local counterfactual artifacts.
It has no account, credential, order-routing, automation, paper-exchange, or
live-trading capability.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

from trade_system.theory_paper.common import parse_utc, sha256_file, verify_ledger
from trade_system.theory_paper.experiment import _verify_latest_transaction_state

from ..domain.action_discrimination.engine import geometry_document, market_measurements
from ..domain.action_discrimination.model import ActionId
from ..domain.contracts.canonical import (
    canonical_bytes,
    canonical_decimal,
    canonical_digest,
    load_json_strict,
    loads_json_strict,
    self_digest,
    verify_self_digest,
    write_once_json,
)
from ..domain.contracts.validation import validate_schema_value
from ..domain.position import LotRole
from ..infrastructure.generative_topology import CodexExecGenerativeTransport
from ..infrastructure.legacy_v1.adapter import legacy_tree_digest
from ..infrastructure.offline_portfolio import (
    Attribution,
    FillRecord,
    LotSide,
    OfflineLot,
    PortfolioState,
    close_lot,
    mark_portfolio,
    open_lot,
)
from .continuous_experiment import (
    _feature_observations,
    _portfolio_document,
    _portfolio_from_document,
)
from .generative_topology_run import (
    ModelAttemptStatus,
    ModelCallRequest,
)


SYSTEM_MODE = "SEEN_V1_DIAGNOSTIC_OFFLINE_COUNTERFACTUAL"
EXECUTION_AUTHORITY = "NONE_DIAGNOSTIC"
EVIDENCE_CLASS = "SEEN_V1_DIAGNOSTIC_REPLAY"
SYMBOLS = (
    "SNDKUSDT",
    "MUUSDT",
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "HYPEUSDT",
)
PATH_IDS = ("PRIMARY", "ALTERNATIVE", "NULL")
NEW_RISK_ACTIONS = {
    ActionId.OPEN_CORE.value,
    ActionId.REENTER_CORE.value,
    ActionId.ADD_CONFIRMATION.value,
    ActionId.ADD_TREND.value,
}
RISK_REDUCING_ACTIONS = {
    ActionId.REDUCE_TACTICAL.value,
    ActionId.PARTIAL_TAKE_PROFIT.value,
    ActionId.EXIT_WITH_REENTRY.value,
    ActionId.INVALIDATE_AND_EXIT.value,
}
TERMINAL_REENTRY_STATES = {"EXECUTED", "EXPIRED", "CANCELLED_INVALIDATED"}
ZERO = Decimal("0")
ONE = Decimal("1")


class SeenV1DiagnosticError(ValueError):
    """Fail-closed diagnostic error."""


def _d(value: Any, code: str) -> Decimal:
    if isinstance(value, bool):
        raise SeenV1DiagnosticError(code)
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as exc:  # Decimal exposes several input exceptions.
        raise SeenV1DiagnosticError(code) from exc
    if not result.is_finite():
        raise SeenV1DiagnosticError(code)
    return result


def _ts(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else parse_utc(str(value))
    if parsed.tzinfo is None:
        raise SeenV1DiagnosticError("CLOCK_TIME_INVALID")
    return parsed.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _iso_ms(value: int) -> str:
    return _iso(datetime.fromtimestamp(value / 1000, tz=UTC))


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _load_json_float(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SeenV1DiagnosticError(f"SOURCE_JSON_ROOT_INVALID:{path}")
    return value


def _canonical_source_value(value: Any) -> Any:
    """Convert provider/V1 binary floats to auditable decimal strings."""

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return canonical_decimal(Decimal(str(value)))
    if isinstance(value, Decimal):
        return canonical_decimal(value)
    if isinstance(value, Mapping):
        return {str(key): _canonical_source_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical_source_value(item) for item in value]
    raise SeenV1DiagnosticError(
        f"SOURCE_VALUE_TYPE_UNSUPPORTED:{type(value).__name__}"
    )


def _normalize_kline(symbol: str, timeframe: str, row: Sequence[Any]) -> dict[str, Any]:
    if len(row) < 11:
        raise SeenV1DiagnosticError("SOURCE_KLINE_ROW_INVALID")
    open_time = int(row[0])
    close_time = int(row[6])
    if close_time <= open_time:
        raise SeenV1DiagnosticError("SOURCE_KLINE_TIME_INVALID")
    values = tuple(_d(row[index], "SOURCE_KLINE_VALUE_INVALID") for index in range(1, 6))
    if any(value <= ZERO for value in values[:4]) or values[4] < ZERO:
        raise SeenV1DiagnosticError("SOURCE_KLINE_VALUE_INVALID")
    return {
        "bar_id": f"{symbol}:{timeframe}:{open_time}",
        "symbol": symbol,
        "timeframe": timeframe,
        "open_time_ms": open_time,
        "close_time_ms": close_time,
        "open_time": _iso_ms(open_time),
        "available_at": _iso_ms(close_time),
        "open": canonical_decimal(values[0]),
        "high": canonical_decimal(values[1]),
        "low": canonical_decimal(values[2]),
        "close": canonical_decimal(values[3]),
        "volume": canonical_decimal(values[4]),
        "quote_asset_volume": canonical_decimal(
            _d(row[7], "SOURCE_KLINE_QUOTE_VOLUME_INVALID")
        ),
        "trade_count": int(row[8]),
        "taker_buy_base_volume": canonical_decimal(
            _d(row[9], "SOURCE_KLINE_TAKER_VOLUME_INVALID")
        ),
        "taker_buy_quote_volume": canonical_decimal(
            _d(row[10], "SOURCE_KLINE_TAKER_VOLUME_INVALID")
        ),
    }


def _source_symbol_context(
    source: Mapping[str, Any], *, market_observed_at: str
) -> dict[str, Any]:
    symbol = str(source.get("symbol", ""))
    if symbol not in SYMBOLS:
        raise SeenV1DiagnosticError("SOURCE_SYMBOL_SET_INVALID")
    observed = str(source.get("observed_at") or market_observed_at)
    if _ts(observed) > _ts(market_observed_at):
        raise SeenV1DiagnosticError("PIT_AVAILABLE_AT_VIOLATION")
    raw = source.get("raw")
    measures = source.get("measures")
    if not isinstance(raw, Mapping) or not isinstance(measures, Mapping):
        raise SeenV1DiagnosticError("SOURCE_MARKET_SYMBOL_INVALID")
    raw_klines = raw.get("klines")
    if not isinstance(raw_klines, Mapping):
        raise SeenV1DiagnosticError("SOURCE_KLINES_MISSING")
    cutoff = _ts(market_observed_at)
    timeframes: dict[str, list[dict[str, Any]]] = {}
    for timeframe in ("15m", "1h", "4h", "1d", "1w"):
        rows = raw_klines.get(timeframe)
        if not isinstance(rows, list):
            raise SeenV1DiagnosticError("SOURCE_KLINES_MISSING")
        normalized = [
            _normalize_kline(symbol, timeframe, row)
            for row in rows
            if _ts(_iso_ms(int(row[6]))) <= cutoff
        ]
        if not normalized:
            raise SeenV1DiagnosticError("SOURCE_CLOSED_BARS_EMPTY")
        if any(
            int(normalized[index]["close_time_ms"])
            <= int(normalized[index - 1]["close_time_ms"])
            for index in range(1, len(normalized))
        ):
            raise SeenV1DiagnosticError("SOURCE_KLINE_ORDER_INVALID")
        timeframes[timeframe] = normalized
    stored = (
        measures.get("timeframes", {}).get("1h", {}).get("last_closed_bar")
        if isinstance(measures.get("timeframes"), Mapping)
        else None
    )
    if not isinstance(stored, Mapping):
        raise SeenV1DiagnosticError("SOURCE_STORED_LAST_CLOSED_MISSING")
    last = timeframes["1h"][-1]
    stored_values = {
        "open": _d(stored.get("open"), "SOURCE_STORED_BAR_INVALID"),
        "high": _d(stored.get("high"), "SOURCE_STORED_BAR_INVALID"),
        "low": _d(stored.get("low"), "SOURCE_STORED_BAR_INVALID"),
        "close": _d(stored.get("close"), "SOURCE_STORED_BAR_INVALID"),
        "volume": _d(stored.get("volume"), "SOURCE_STORED_BAR_INVALID"),
    }
    if int(float(stored.get("close_time"))) != int(last["close_time_ms"]) or any(
        stored_values[key] != _d(last[key], "SOURCE_STORED_BAR_INVALID")
        for key in stored_values
    ):
        raise SeenV1DiagnosticError("SOURCE_STORED_LAST_CLOSED_MISMATCH")
    price = _d(measures.get("price"), "SOURCE_MARK_INVALID")
    if price <= ZERO:
        raise SeenV1DiagnosticError("SOURCE_MARK_INVALID")
    return {
        "symbol": symbol,
        "observed_at": observed,
        "mark": canonical_decimal(price),
        "timeframes": timeframes,
        "data_quality": _canonical_source_value(source.get("data_quality")),
        "liquidations_status": (
            "UNKNOWN" if raw.get("liquidations") is None else "OBSERVED"
        ),
    }


def normalize_source_cycle(
    market: Mapping[str, Any],
    *,
    cycle_index: int,
    decision_at: str,
    news: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize one source cycle without opening its recorded decision."""

    market_observed_at = str(market.get("observed_at", ""))
    if not market_observed_at or _ts(market_observed_at) > _ts(decision_at):
        raise SeenV1DiagnosticError("PIT_AVAILABLE_AT_VIOLATION")
    rows = market.get("symbols")
    if not isinstance(rows, list):
        raise SeenV1DiagnosticError("SOURCE_MARKET_SYMBOLS_INVALID")
    contexts = [
        _source_symbol_context(row, market_observed_at=market_observed_at)
        for row in rows
        if isinstance(row, Mapping)
    ]
    if tuple(sorted(row["symbol"] for row in contexts)) != tuple(sorted(SYMBOLS)):
        raise SeenV1DiagnosticError("SOURCE_SYMBOL_SET_INVALID")
    headlines: dict[str, list[dict[str, Any]]] = {symbol: [] for symbol in SYMBOLS}
    news_observed_at: str | None = None
    if news is not None:
        news_observed_at = str(news.get("observed_at", ""))
        if not news_observed_at or _ts(news_observed_at) > _ts(decision_at):
            raise SeenV1DiagnosticError("PIT_AVAILABLE_AT_VIOLATION")
        queries = news.get("queries")
        if not isinstance(queries, Mapping):
            raise SeenV1DiagnosticError("SOURCE_NEWS_INVALID")
        for symbol in SYMBOLS:
            query = queries.get(symbol, {})
            items = query.get("items", []) if isinstance(query, Mapping) else []
            if not isinstance(items, list):
                raise SeenV1DiagnosticError("SOURCE_NEWS_INVALID")
            for item in items:
                if not isinstance(item, Mapping):
                    continue
                published = str(item.get("published_at") or "")
                try:
                    published_at = _ts(published)
                except Exception:
                    continue
                if published_at > _ts(decision_at):
                    continue
                evidence = {
                    "news_id": "NEWS-"
                    + canonical_digest(
                        {
                            "published_at": _iso(published_at),
                            "source": str(item.get("source") or "UNKNOWN"),
                            "title": str(item.get("title") or ""),
                        }
                    )[:20],
                    "published_at": _iso(published_at),
                    "source": str(item.get("source") or "UNKNOWN"),
                    "title": str(item.get("title") or ""),
                    "boundary": "HEADLINE_METADATA_NOT_CAUSAL_FACT",
                }
                headlines[symbol].append(evidence)
            headlines[symbol] = sorted(
                headlines[symbol], key=lambda value: value["published_at"]
            )[-3:]
    value = {
        "schema_id": "seen_v1_pit_cycle",
        "schema_version": "1.0.0",
        "cycle_index": cycle_index,
        "decision_at": decision_at,
        "market_observed_at": market_observed_at,
        "news_observed_at": news_observed_at,
        "symbols": {row["symbol"]: row for row in contexts},
        "headline_metadata": headlines,
        "point_in_time_rule": "OBSERVATION_AVAILABLE_AT_LTE_DECISION_AT",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    return self_digest(value, "context_digest")


def verify_closed_bar_immutability(contexts: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Reject revisions to bars already closed at their first observation."""

    seen: dict[tuple[str, str, int], str] = {}
    counts = {timeframe: 0 for timeframe in ("15m", "1h", "4h", "1d", "1w")}
    for context in contexts:
        verify_self_digest(context, "context_digest")
        for symbol, symbol_context in context["symbols"].items():
            for timeframe, bars in symbol_context["timeframes"].items():
                for bar in bars:
                    key = (str(symbol), str(timeframe), int(bar["open_time_ms"]))
                    digest = canonical_digest(bar)
                    if key in seen and seen[key] != digest:
                        raise SeenV1DiagnosticError("SHARED_CLOSED_MARKET_BAR_REVISION")
                    if key not in seen:
                        counts[str(timeframe)] += 1
                        seen[key] = digest
    return counts


def _portfolio_state(value: Mapping[str, Any]) -> PortfolioState:
    try:
        return _portfolio_from_document(value)
    except Exception as exc:
        raise SeenV1DiagnosticError("PORTFOLIO_STATE_INVALID") from exc


def _open_lots(
    portfolio: PortfolioState, symbol: str | None = None
) -> tuple[OfflineLot, ...]:
    return tuple(
        lot
        for lot in portfolio.lots
        if lot.remaining_quantity > ZERO
        and (symbol is None or lot.instrument_id == symbol)
    )


def initial_candidate_state(
    *,
    arm_id: str,
    source_config: Mapping[str, Any],
    activated_at: str,
) -> dict[str, Any]:
    initial = source_config.get("initial_portfolio")
    if not isinstance(initial, Mapping):
        raise SeenV1DiagnosticError("SOURCE_INITIAL_PORTFOLIO_INVALID")
    equity = _d(initial.get("initial_cash_usdt"), "SOURCE_INITIAL_EQUITY_INVALID")
    lots: list[OfflineLot] = []
    for index, row in enumerate(initial.get("positions", []), start=1):
        if not isinstance(row, Mapping):
            raise SeenV1DiagnosticError("SOURCE_INITIAL_POSITION_INVALID")
        symbol = str(row.get("symbol"))
        if symbol not in SYMBOLS or str(row.get("side")) != LotSide.LONG.value:
            raise SeenV1DiagnosticError("SOURCE_INITIAL_POSITION_INVALID")
        entry = _d(row.get("entry_price"), "SOURCE_INITIAL_POSITION_INVALID")
        notional = _d(row.get("notional_usdt"), "SOURCE_INITIAL_POSITION_INVALID")
        lots.append(
            OfflineLot(
                lot_id=f"{arm_id}:exogenous:{index:02d}",
                instrument_id=symbol,
                side=LotSide.LONG,
                role=LotRole.CORE,
                attribution=Attribution.EXOGENOUS,
                quantity=notional / entry,
                remaining_quantity=notional / entry,
                entry_price=entry,
                stop_price=None,
                target_price=None,
                opened_at=_ts(activated_at),
                episode_id=None,
                stage_id=None,
                geometry_id=None,
            )
        )
    portfolio = PortfolioState(
        portfolio_id=f"seen-v1:{arm_id}",
        revision=0,
        initial_equity=equity,
        realized_pnl_before_cost=ZERO,
        total_fees=ZERO,
        lots=tuple(lots),
        fills=(),
    )
    symbol_states = {
        symbol: {
            "paths": (
                []
                if arm_id == "CURRENT_SINGLE_STRATEGY_AGENT"
                else [
                    {
                        "path_id": path_id,
                        "thesis": (
                            "continuation path"
                            if path_id == "PRIMARY"
                            else "range or reversal path"
                            if path_id == "ALTERNATIVE"
                            else "no durable edge over waiting"
                        ),
                        "horizon_hours": 24,
                        "status": "UNKNOWN",
                        "evidence_refs": [],
                        "falsifier": "next closed evidence invalidates this path",
                    }
                    for path_id in PATH_IDS
                ]
            ),
            "reentry_contract": None,
            "exit_reason": None,
            "action_counts": {},
            "wait_reasons": [],
        }
        for symbol in SYMBOLS
    }
    source_orders = []
    for index, row in enumerate(initial.get("orders", []), start=1):
        source_orders.append(
            {
                "source_order_id": f"V1-ORDER-{index:03d}",
                "symbol": str(row.get("symbol")),
                "side": str(row.get("side")),
                "limit_price": str(row.get("limit_price")),
                "notional_usdt": str(row.get("notional_usdt")),
                "status": "REVIEW_REQUIRED",
            }
        )
    value = {
        "schema_id": "seen_v1_candidate_state",
        "schema_version": "1.0.0",
        "arm_id": arm_id,
        "revision": 0,
        "previous_state_digest": None,
        "accepted_at": None,
        "activated_at": activated_at,
        "portfolio": _portfolio_document(portfolio),
        "symbol_states": symbol_states,
        "source_orders": source_orders,
        "processed_close_time_ms": {symbol: 0 for symbol in SYMBOLS},
        "protection_activated_at_by_lot": {},
        "lot_excursions": {
            lot.lot_id: {"mfe_usdt": "0", "mae_usdt": "0"} for lot in lots
        },
        "cumulative_slippage_cost_usdt": "0",
        "funding_status": "UNKNOWN_NOT_RECONSTRUCTED_FROM_V1_SETTLEMENTS",
        "funding_usdt": None,
        "peak_equity_usdt": canonical_decimal(equity),
        "equity_curve": [],
        "reentry_delays_hours": [],
        "action_fidelity_failures": [],
        "state_continuity_failures": [],
        "barrier_transition_count": 0,
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    return self_digest(value, "state_digest")


def _symbol_rows(
    context: Mapping[str, Any], symbol: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    symbol_context = context["symbols"][symbol]
    return (
        list(symbol_context["timeframes"]["1h"]),
        list(symbol_context["timeframes"]["4h"]),
        list(symbol_context["timeframes"]["1d"]),
    )


def decision_observations(
    context: Mapping[str, Any],
    *,
    symbol: str,
    continuous_config: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    one_hour, four_hour, one_day = _symbol_rows(context, symbol)
    decision_at = str(context["decision_at"])
    measurements = list(
        market_measurements(
            one_hour,
            four_hour,
            one_day,
            decision_at=decision_at,
        )
    )
    features = _feature_observations(
        one_hour,
        decision_at=decision_at,
        requests=continuous_config["feature_requests"],
    )
    geometry = geometry_document(measurements)
    if geometry.get("status") != "VALID":
        raise SeenV1DiagnosticError("NEW_RISK_GEOMETRY_UNKNOWN")
    return measurements, features, geometry


def _measurement_values(rows: Sequence[Mapping[str, Any]]) -> dict[str, Decimal | None]:
    return {
        str(row["evidence_id"]): (
            None if row.get("value") is None else _d(row["value"], "MEASUREMENT_INVALID")
        )
        for row in rows
    }


def _feature_values(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any] | None]:
    return {str(row["observation_id"]): row.get("value") for row in rows}


def _mark_map(context: Mapping[str, Any]) -> dict[str, Decimal]:
    return {
        symbol: _d(context["symbols"][symbol]["mark"], "SOURCE_MARK_INVALID")
        for symbol in SYMBOLS
    }


def _fill_price(mark: Decimal, *, buy: bool, bps: Decimal = Decimal("2")) -> Decimal:
    fraction = bps / Decimal("10000")
    return mark * (ONE + fraction if buy else ONE - fraction)


def _risk_limits(source_config: Mapping[str, Any]) -> dict[str, Decimal]:
    policy = source_config.get("risk_policy")
    if not isinstance(policy, Mapping):
        raise SeenV1DiagnosticError("SOURCE_RISK_POLICY_INVALID")
    return {
        "max_trade": _d(policy["standard_thesis_risk_fraction"], "SOURCE_RISK_POLICY_INVALID"),
        "max_symbol_risk": _d(policy["per_instrument_open_pending_risk_fraction"], "SOURCE_RISK_POLICY_INVALID"),
        "max_portfolio_risk": _d(policy["portfolio_open_pending_risk_fraction"], "SOURCE_RISK_POLICY_INVALID"),
        "max_gross": _d(policy["gross_notional_equity_multiple"], "SOURCE_RISK_POLICY_INVALID"),
        "daily_loss": _d(policy["daily_realized_loss_fraction"], "SOURCE_RISK_POLICY_INVALID"),
        "max_drawdown": _d(policy["drawdown_no_new_risk_fraction"], "SOURCE_RISK_POLICY_INVALID"),
        "taker_fee": _d(policy["default_taker_fee_rate"], "SOURCE_RISK_POLICY_INVALID"),
        "entry_slippage_bps": _d(policy["default_market_slippage_bps"], "SOURCE_RISK_POLICY_INVALID"),
        "stop_slippage_bps": _d(policy["default_stop_slippage_bps"], "SOURCE_RISK_POLICY_INVALID"),
        "max_symbol_notional": Decimal("0.35"),
    }


def _risk_snapshot(
    state: Mapping[str, Any],
    *,
    marks: Mapping[str, Decimal],
    source_config: Mapping[str, Any],
) -> dict[str, Any]:
    portfolio = _portfolio_state(state["portfolio"])
    limits = _risk_limits(source_config)
    snapshot = mark_portfolio(portfolio, marks=dict(marks), marked_at=_ts(state["accepted_at"] or datetime.now(UTC)))
    open_risk = ZERO
    symbol_risk = {symbol: ZERO for symbol in SYMBOLS}
    symbol_notional = {symbol: ZERO for symbol in SYMBOLS}
    unprotected: list[str] = []
    for lot in _open_lots(portfolio):
        mark = marks[lot.instrument_id]
        symbol_notional[lot.instrument_id] += lot.remaining_quantity * mark
        if lot.stop_price is None:
            unprotected.append(lot.lot_id)
            continue
        stop_fill = _fill_price(
            lot.stop_price, buy=False, bps=limits["stop_slippage_bps"]
        )
        risk = lot.remaining_quantity * (
            max(mark - stop_fill, ZERO) + stop_fill * limits["taker_fee"]
        )
        open_risk += risk
        symbol_risk[lot.instrument_id] += risk
    equity = snapshot.equity
    peak = _d(state.get("peak_equity_usdt", equity), "RISK_STATE_INVALID")
    drawdown = ZERO if peak <= ZERO else max((peak - equity) / peak, ZERO)
    return {
        "equity_usdt": canonical_decimal(equity),
        "gross_notional_usdt": canonical_decimal(snapshot.gross_notional),
        "open_risk_usdt": canonical_decimal(open_risk),
        "symbol_risk_usdt": {
            symbol: canonical_decimal(value) for symbol, value in symbol_risk.items()
        },
        "symbol_notional_usdt": {
            symbol: canonical_decimal(value) for symbol, value in symbol_notional.items()
        },
        "drawdown_fraction": canonical_decimal(drawdown),
        "unprotected_lot_ids": sorted(unprotected),
        "limits": {key: canonical_decimal(value) for key, value in limits.items()},
    }


def _new_risk_projection(
    state: Mapping[str, Any],
    *,
    symbol: str,
    action_id: str,
    mark: Decimal,
    stop: Decimal,
    marks: Mapping[str, Decimal],
    source_config: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    limits = _risk_limits(source_config)
    risk = _risk_snapshot(state, marks=marks, source_config=source_config)
    equity = _d(risk["equity_usdt"], "RISK_STATE_INVALID")
    notional = (
        Decimal("625")
        if action_id in {ActionId.OPEN_CORE.value, ActionId.REENTER_CORE.value}
        else Decimal("312.5")
    )
    entry_fill = _fill_price(mark, buy=True, bps=limits["entry_slippage_bps"])
    stop_fill = _fill_price(stop, buy=False, bps=limits["stop_slippage_bps"])
    quantity = notional / entry_fill
    trade_risk = quantity * (
        max(entry_fill - stop_fill, ZERO)
        + entry_fill * limits["taker_fee"]
        + stop_fill * limits["taker_fee"]
    )
    reasons: list[str] = []
    if not ZERO < stop < mark:
        reasons.append("NEW_RISK_GEOMETRY_UNKNOWN")
    if risk["unprotected_lot_ids"]:
        reasons.append("RISK_OR_PROTECTION_STATE_UNKNOWN")
    if equity <= ZERO:
        reasons.append("NONPOSITIVE_EQUITY")
    else:
        if trade_risk > equity * limits["max_trade"]:
            reasons.append("MAX_TRADE_RISK")
        if _d(risk["open_risk_usdt"], "RISK_STATE_INVALID") + trade_risk > equity * limits["max_portfolio_risk"]:
            reasons.append("MAX_PORTFOLIO_OPEN_RISK")
        if _d(risk["symbol_risk_usdt"][symbol], "RISK_STATE_INVALID") + trade_risk > equity * limits["max_symbol_risk"]:
            reasons.append("MAX_SYMBOL_OPEN_RISK")
        if _d(risk["gross_notional_usdt"], "RISK_STATE_INVALID") + notional > equity * limits["max_gross"]:
            reasons.append("MAX_GROSS_LEVERAGE")
        if _d(risk["symbol_notional_usdt"][symbol], "RISK_STATE_INVALID") + notional > equity * limits["max_symbol_notional"]:
            reasons.append("MAX_SYMBOL_NOTIONAL")
        if _d(risk["drawdown_fraction"], "RISK_STATE_INVALID") >= limits["max_drawdown"]:
            reasons.append("DRAWDOWN_NO_NEW_RISK")
    projection = {
        "notional_usdt": canonical_decimal(notional),
        "quantity": canonical_decimal(quantity),
        "entry_fill": canonical_decimal(entry_fill),
        "stop": canonical_decimal(stop),
        "stop_fill": canonical_decimal(stop_fill),
        "incremental_stop_risk_usdt": canonical_decimal(trade_risk),
        "portfolio_open_risk_after_usdt": canonical_decimal(
            _d(risk["open_risk_usdt"], "RISK_STATE_INVALID") + trade_risk
        ),
        "portfolio_gross_after_usdt": canonical_decimal(
            _d(risk["gross_notional_usdt"], "RISK_STATE_INVALID") + notional
        ),
    }
    return projection, sorted(set(reasons))


def _reentry_pending(symbol_state: Mapping[str, Any]) -> bool:
    contract = symbol_state.get("reentry_contract")
    return isinstance(contract, Mapping) and contract.get("status") not in TERMINAL_REENTRY_STATES


def candidate_rows(
    state: Mapping[str, Any],
    *,
    symbol: str,
    context: Mapping[str, Any],
    geometry: Mapping[str, Any],
    source_config: Mapping[str, Any],
) -> list[dict[str, Any]]:
    portfolio = _portfolio_state(state["portfolio"])
    lots = _open_lots(portfolio, symbol)
    tactical = tuple(lot for lot in lots if lot.role is LotRole.TACTICAL)
    symbol_state = state["symbol_states"][symbol]
    pending = _reentry_pending(symbol_state)
    if not lots:
        actions = (
            (ActionId.WAIT_WITH_REVIEW, ActionId.REENTER_CORE)
            if pending
            else (ActionId.WAIT_WITH_REVIEW, ActionId.OPEN_CORE)
        )
    else:
        values = [
            ActionId.HOLD_CORE,
            ActionId.HOLD_CORE_TRAIL,
            ActionId.PARTIAL_TAKE_PROFIT,
            ActionId.EXIT_WITH_REENTRY,
            ActionId.INVALIDATE_AND_EXIT,
        ]
        if not tactical:
            values.insert(2, ActionId.ADD_CONFIRMATION)
        else:
            values.insert(2, ActionId.ADD_TREND)
            values.insert(3, ActionId.REDUCE_TACTICAL)
        actions = tuple(values)
    marks = _mark_map(context)
    mark = marks[symbol]
    stop = _d(geometry["stop_new"], "GEOMETRY_STOP_INVALID")
    rows: list[dict[str, Any]] = []
    for action in actions:
        reasons: list[str] = []
        projection: dict[str, Any] | None = None
        if action.value in NEW_RISK_ACTIONS:
            projection, reasons = _new_risk_projection(
                state,
                symbol=symbol,
                action_id=action.value,
                mark=mark,
                stop=stop,
                marks=marks,
                source_config=source_config,
            )
        if action is ActionId.REENTER_CORE:
            contract = symbol_state.get("reentry_contract")
            if not isinstance(contract, Mapping):
                reasons.append("REENTRY_CONTRACT_MISSING")
            elif _ts(context["decision_at"]) < _ts(contract["earliest_review_at"]):
                reasons.append("REENTRY_NOT_YET_REVIEWABLE")
            elif _ts(context["decision_at"]) >= _ts(contract["expires_at"]):
                reasons.append("REENTRY_EXPIRED")
        rows.append(
            {
                "action_id": action.value,
                "hard_feasible": not reasons,
                "rejection_reason_codes": sorted(set(reasons)),
                "projected_new_risk": projection,
            }
        )
    if not any(row["hard_feasible"] for row in rows):
        raise SeenV1DiagnosticError("EMPTY_HARD_FEASIBLE_SET")
    return rows


def deterministic_action(
    state: Mapping[str, Any],
    *,
    symbol: str,
    measurements: Sequence[Mapping[str, Any]],
    features: Sequence[Mapping[str, Any]],
    rows: Sequence[Mapping[str, Any]],
) -> tuple[str, str]:
    feasible = {str(row["action_id"]) for row in rows if row["hard_feasible"]}
    values = _measurement_values(measurements)
    feature_values = _feature_values(features)
    bb = feature_values.get("F-BB20") or {}
    vwap = feature_values.get("F-VWAP24") or {}
    ema = feature_values.get("F-EMA20") or {}
    mark = values.get("E-MARK")
    lower = None if bb.get("lower") is None else _d(bb["lower"], "FEATURE_VALUE_INVALID")
    upper = None if bb.get("upper") is None else _d(bb["upper"], "FEATURE_VALUE_INVALID")
    percent_b = None if bb.get("percent_b") is None else _d(bb["percent_b"], "FEATURE_VALUE_INVALID")
    recent_vwap = None if vwap.get("vwap") is None else _d(vwap["vwap"], "FEATURE_VALUE_INVALID")
    ema20 = None if ema.get("ema20") is None else _d(ema["ema20"], "FEATURE_VALUE_INVALID")
    portfolio = _portfolio_state(state["portfolio"])
    lots = _open_lots(portfolio, symbol)
    tactical = any(lot.role is LotRole.TACTICAL for lot in lots)
    pending = _reentry_pending(state["symbol_states"][symbol])

    rules = (
        (
            bool(lots and mark is not None and lower is not None and mark < lower and values.get("E-R24") is not None and values["E-R24"] < ZERO),
            ActionId.INVALIDATE_AND_EXIT.value,
            "close below lower band with negative 24h return",
        ),
        (
            bool(lots and tactical and mark is not None and ema20 is not None and mark < ema20),
            ActionId.REDUCE_TACTICAL.value,
            "tactical exposure below EMA20",
        ),
        (
            bool(lots and not tactical and mark is not None and ema20 is not None and mark < ema20),
            ActionId.EXIT_WITH_REENTRY.value,
            "core exposure below EMA20",
        ),
        (
            bool(not lots and pending and mark is not None and ema20 is not None and mark >= ema20 and values.get("E-EMA20") is not None and values["E-EMA20"] >= ZERO),
            ActionId.REENTER_CORE.value,
            "reentry recaptured EMA20 with nonnegative slope",
        ),
        (
            bool(not lots and not pending and mark is not None and ema20 is not None and mark >= ema20 and values.get("E-R24") is not None and values["E-R24"] > ZERO),
            ActionId.OPEN_CORE.value,
            "flat genesis above EMA20 with positive 24h return",
        ),
        (
            bool(lots and not tactical and mark is not None and upper is not None and mark > upper and values.get("E-EMA20") is not None and values["E-EMA20"] > ZERO),
            ActionId.ADD_CONFIRMATION.value,
            "upper-band expansion with positive EMA20 slope",
        ),
        (
            bool(lots and tactical and mark is not None and upper is not None and mark > upper and values.get("E-R6") is not None and values["E-R6"] > ZERO),
            ActionId.ADD_TREND.value,
            "continued upper-band expansion with positive 6h return",
        ),
        (
            bool(lots and percent_b is not None and percent_b > ONE and mark is not None and recent_vwap is not None and mark > recent_vwap),
            ActionId.HOLD_CORE_TRAIL.value,
            "expansion above recent VWAP",
        ),
    )
    for condition, action, reason in rules:
        if condition and action in feasible:
            return action, reason
    fallback = ActionId.HOLD_CORE.value if lots else ActionId.WAIT_WITH_REVIEW.value
    if fallback in feasible:
        return fallback, "relative utility does not exceed preserving exposure or waiting"
    first = next(row["action_id"] for row in rows if row["hard_feasible"])
    return str(first), "frozen fallback unavailable; use first disclosed hard-feasible action"


def _replace_state_portfolio(state: Mapping[str, Any], portfolio: PortfolioState) -> dict[str, Any]:
    updated = dict(state)
    updated["portfolio"] = _portfolio_document(portfolio)
    return updated


def _close_selected_lot(
    state: Mapping[str, Any],
    *,
    lot: OfflineLot,
    quantity: Decimal,
    mark: Decimal,
    occurred_at: datetime,
    reason: str,
    fill_id: str,
    source_config: Mapping[str, Any],
    stop_reference: Decimal | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    portfolio = _portfolio_state(state["portfolio"])
    limits = _risk_limits(source_config)
    if stop_reference is None:
        reference = mark
        fill = _fill_price(reference, buy=False, bps=limits["entry_slippage_bps"])
    else:
        reference = stop_reference
        fill = _fill_price(reference, buy=False, bps=limits["stop_slippage_bps"])
    fee = quantity * fill * limits["taker_fee"]
    try:
        portfolio = close_lot(
            portfolio,
            lot_id=lot.lot_id,
            quantity=quantity,
            fill_price=fill,
            fee=fee,
            occurred_at=occurred_at,
            reason=reason,
            fill_id=fill_id,
        )
    except Exception as exc:
        raise SeenV1DiagnosticError("PORTFOLIO_CLOSE_FAILED") from exc
    updated = _replace_state_portfolio(state, portfolio)
    slippage = quantity * max(reference - fill, ZERO)
    updated["cumulative_slippage_cost_usdt"] = canonical_decimal(
        _d(state["cumulative_slippage_cost_usdt"], "COST_STATE_INVALID") + slippage
    )
    return updated, {
        "lot_id": lot.lot_id,
        "quantity": canonical_decimal(quantity),
        "reference": canonical_decimal(reference),
        "fill_price": canonical_decimal(fill),
        "fee_usdt": canonical_decimal(fee),
        "estimated_slippage_usdt": canonical_decimal(slippage),
        "reason": reason,
    }


def _open_strategy_lot(
    state: Mapping[str, Any],
    *,
    symbol: str,
    action_id: str,
    mark: Decimal,
    stop: Decimal,
    occurred_at: datetime,
    cycle_index: int,
    source_config: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    limits = _risk_limits(source_config)
    notional = (
        Decimal("625")
        if action_id in {ActionId.OPEN_CORE.value, ActionId.REENTER_CORE.value}
        else Decimal("312.5")
    )
    fill = _fill_price(mark, buy=True, bps=limits["entry_slippage_bps"])
    quantity = notional / fill
    role = (
        LotRole.CORE
        if action_id in {ActionId.OPEN_CORE.value, ActionId.REENTER_CORE.value}
        else LotRole.TACTICAL
    )
    lot_id = f"{state['arm_id']}:{symbol}:lot:{cycle_index:04d}:{action_id}"
    lot = OfflineLot(
        lot_id=lot_id,
        instrument_id=symbol,
        side=LotSide.LONG,
        role=role,
        attribution=Attribution.STRATEGY,
        quantity=quantity,
        remaining_quantity=quantity,
        entry_price=fill,
        stop_price=stop,
        target_price=None,
        opened_at=occurred_at,
        episode_id=f"{state['arm_id']}:{symbol}:episode",
        stage_id=f"{state['arm_id']}:{symbol}:stage:{cycle_index:04d}",
        geometry_id=f"{state['arm_id']}:{symbol}:geometry:{cycle_index:04d}",
    )
    portfolio = _portfolio_state(state["portfolio"])
    fee = notional * limits["taker_fee"]
    try:
        portfolio = open_lot(
            portfolio,
            lot=lot,
            fee_rate=limits["taker_fee"],
            fill_id=f"{state['arm_id']}:{symbol}:fill:{cycle_index:04d}:{action_id}",
            charge_entry_fee=True,
        )
    except Exception as exc:
        raise SeenV1DiagnosticError("PORTFOLIO_OPEN_FAILED") from exc
    updated = _replace_state_portfolio(state, portfolio)
    slippage = quantity * max(fill - mark, ZERO)
    updated["cumulative_slippage_cost_usdt"] = canonical_decimal(
        _d(state["cumulative_slippage_cost_usdt"], "COST_STATE_INVALID") + slippage
    )
    protections = dict(state["protection_activated_at_by_lot"])
    protections[lot_id] = _iso(occurred_at)
    updated["protection_activated_at_by_lot"] = protections
    excursions = dict(state["lot_excursions"])
    excursions[lot_id] = {"mfe_usdt": "0", "mae_usdt": "0"}
    updated["lot_excursions"] = excursions
    return updated, {
        "lot_id": lot_id,
        "role": role.value,
        "quantity": canonical_decimal(quantity),
        "mark": canonical_decimal(mark),
        "fill_price": canonical_decimal(fill),
        "stop_price": canonical_decimal(stop),
        "target_price": None,
        "fee_usdt": canonical_decimal(fee),
        "estimated_slippage_usdt": canonical_decimal(slippage),
    }


def _open_reentry_contract(
    *, state: Mapping[str, Any], symbol: str, opened_at: datetime, cycle_index: int
) -> dict[str, Any]:
    return {
        "contract_id": f"{state['arm_id']}:{symbol}:reentry:{cycle_index:04d}",
        "status": "OPEN",
        "opened_at": _iso(opened_at),
        "earliest_review_at": _iso(opened_at + timedelta(hours=1)),
        "latest_review_at": _iso(opened_at + timedelta(hours=4)),
        "expires_at": _iso(opened_at + timedelta(hours=8)),
        "review_count": 0,
        "last_reviewed_at": None,
        "execution_at": None,
        "cancel_reason": None,
    }


def _advance_reentry(
    symbol_state: Mapping[str, Any], *, decision_at: datetime
) -> dict[str, Any]:
    updated = dict(symbol_state)
    contract = symbol_state.get("reentry_contract")
    if not isinstance(contract, Mapping) or contract.get("status") in TERMINAL_REENTRY_STATES:
        return updated
    next_contract = dict(contract)
    if decision_at >= _ts(next_contract["expires_at"]):
        next_contract["status"] = "EXPIRED"
    elif decision_at >= _ts(next_contract["earliest_review_at"]):
        next_contract["status"] = "DUE"
        if next_contract.get("last_reviewed_at") != _iso(decision_at):
            next_contract["review_count"] = int(next_contract.get("review_count", 0)) + 1
            next_contract["last_reviewed_at"] = _iso(decision_at)
    updated["reentry_contract"] = next_contract
    return updated


def apply_action(
    state: Mapping[str, Any],
    *,
    symbol: str,
    selected_action: str,
    context: Mapping[str, Any],
    geometry: Mapping[str, Any],
    features: Sequence[Mapping[str, Any]],
    cycle_index: int,
    source_config: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply one selected symbol action and record any explicit hard veto."""

    action = ActionId(selected_action)
    decision_at = _ts(context["decision_at"])
    marks = _mark_map(context)
    mark = marks[symbol]
    stop = _d(geometry["stop_new"], "GEOMETRY_STOP_INVALID")
    updated = dict(state)
    symbol_states = {key: dict(value) for key, value in state["symbol_states"].items()}
    symbol_state = _advance_reentry(symbol_states[symbol], decision_at=decision_at)
    symbol_states[symbol] = symbol_state
    updated["symbol_states"] = symbol_states
    portfolio = _portfolio_state(updated["portfolio"])
    lots = _open_lots(portfolio, symbol)
    transition: dict[str, Any] = {
        "symbol": symbol,
        "selected_action": action.value,
        "executed_action": action.value,
        "status": "APPLIED",
        "lot_transitions": [],
        "risk_veto_reason_codes": [],
    }
    if action.value in NEW_RISK_ACTIONS:
        _, reasons = _new_risk_projection(
            updated,
            symbol=symbol,
            action_id=action.value,
            mark=mark,
            stop=stop,
            marks=marks,
            source_config=source_config,
        )
        if reasons:
            failures = list(updated["action_fidelity_failures"])
            failure = {
                "cycle_index": cycle_index,
                "symbol": symbol,
                "selected_action": action.value,
                "executed_action": "RISK_VETO_NO_CHANGE",
                "reason_codes": reasons,
            }
            failures.append(failure)
            updated["action_fidelity_failures"] = failures
            transition.update(
                {
                    "executed_action": "RISK_VETO_NO_CHANGE",
                    "status": "HARD_RISK_VETO",
                    "risk_veto_reason_codes": reasons,
                }
            )
            return updated, transition
        updated, opened = _open_strategy_lot(
            updated,
            symbol=symbol,
            action_id=action.value,
            mark=mark,
            stop=stop,
            occurred_at=decision_at,
            cycle_index=cycle_index,
            source_config=source_config,
        )
        transition["lot_transitions"].append({"kind": "OPEN", **opened})
        if action is ActionId.REENTER_CORE:
            symbol_states = {key: dict(value) for key, value in updated["symbol_states"].items()}
            contract = dict(symbol_states[symbol]["reentry_contract"])
            contract["status"] = "EXECUTED"
            contract["execution_at"] = _iso(decision_at)
            symbol_states[symbol]["reentry_contract"] = contract
            updated["symbol_states"] = symbol_states
            delays = list(updated["reentry_delays_hours"])
            delays.append(
                {
                    "symbol": symbol,
                    "contract_id": contract["contract_id"],
                    "delay_hours": canonical_decimal(
                        Decimal(str((decision_at - _ts(contract["opened_at"])).total_seconds()))
                        / Decimal("3600")
                    ),
                }
            )
            updated["reentry_delays_hours"] = delays
    elif action is ActionId.HOLD_CORE_TRAIL:
        feature_map = _feature_values(features)
        bb = feature_map.get("F-BB20") or {}
        middle = None if bb.get("middle") is None else _d(bb["middle"], "FEATURE_VALUE_INVALID")
        revised: list[OfflineLot] = []
        changes: list[dict[str, Any]] = []
        for lot in portfolio.lots:
            if lot.instrument_id != symbol or lot.remaining_quantity <= ZERO:
                revised.append(lot)
                continue
            if lot.stop_price is None:
                raise SeenV1DiagnosticError("RISK_OR_PROTECTION_STATE_UNKNOWN")
            candidate = max(lot.stop_price, stop, middle or lot.stop_price)
            if candidate >= mark:
                candidate = lot.stop_price
            revised.append(replace(lot, stop_price=candidate))
            changes.append(
                {
                    "kind": "TRAIL",
                    "lot_id": lot.lot_id,
                    "prior_stop": canonical_decimal(lot.stop_price),
                    "new_stop": canonical_decimal(candidate),
                }
            )
        updated = _replace_state_portfolio(
            updated, replace(portfolio, revision=portfolio.revision + 1, lots=tuple(revised))
        )
        transition["lot_transitions"] = changes
    elif action in {ActionId.REDUCE_TACTICAL, ActionId.PARTIAL_TAKE_PROFIT}:
        if action is ActionId.REDUCE_TACTICAL:
            selected = sorted(
                (lot for lot in lots if lot.role is LotRole.TACTICAL),
                key=lambda lot: (lot.opened_at, lot.lot_id),
            )[-1:]
            quantities = [(lot, lot.remaining_quantity) for lot in selected]
        else:
            quantities = [
                (lot, lot.remaining_quantity / Decimal("2")) for lot in lots
            ]
        for index, (original, quantity) in enumerate(quantities, start=1):
            current_portfolio = _portfolio_state(updated["portfolio"])
            current = next(
                lot
                for lot in current_portfolio.lots
                if lot.lot_id == original.lot_id and lot.remaining_quantity > ZERO
            )
            updated, closed = _close_selected_lot(
                updated,
                lot=current,
                quantity=quantity,
                mark=mark,
                occurred_at=decision_at,
                reason=action.value,
                fill_id=f"{state['arm_id']}:{symbol}:fill:{cycle_index:04d}:{action.value}:{index}",
                source_config=source_config,
            )
            transition["lot_transitions"].append({"kind": "CLOSE", **closed})
    elif action in {ActionId.EXIT_WITH_REENTRY, ActionId.INVALIDATE_AND_EXIT}:
        for index, original in enumerate(lots, start=1):
            current_portfolio = _portfolio_state(updated["portfolio"])
            current = next(
                lot
                for lot in current_portfolio.lots
                if lot.lot_id == original.lot_id and lot.remaining_quantity > ZERO
            )
            updated, closed = _close_selected_lot(
                updated,
                lot=current,
                quantity=current.remaining_quantity,
                mark=mark,
                occurred_at=decision_at,
                reason=action.value,
                fill_id=f"{state['arm_id']}:{symbol}:fill:{cycle_index:04d}:{action.value}:{index}",
                source_config=source_config,
            )
            transition["lot_transitions"].append({"kind": "CLOSE", **closed})
        symbol_states = {key: dict(value) for key, value in updated["symbol_states"].items()}
        if action is ActionId.EXIT_WITH_REENTRY:
            symbol_states[symbol]["reentry_contract"] = _open_reentry_contract(
                state=updated,
                symbol=symbol,
                opened_at=decision_at,
                cycle_index=cycle_index,
            )
        else:
            existing = symbol_states[symbol].get("reentry_contract")
            if isinstance(existing, Mapping) and existing.get("status") not in TERMINAL_REENTRY_STATES:
                cancelled = dict(existing)
                cancelled["status"] = "CANCELLED_INVALIDATED"
                cancelled["cancel_reason"] = action.value
                symbol_states[symbol]["reentry_contract"] = cancelled
        symbol_states[symbol]["exit_reason"] = action.value
        updated["symbol_states"] = symbol_states
    elif action not in {ActionId.HOLD_CORE, ActionId.WAIT_WITH_REVIEW}:
        raise SeenV1DiagnosticError("ACTION_UNSUPPORTED")
    return updated, transition


def protect_genesis_lots(
    state: Mapping[str, Any],
    *,
    geometries: Mapping[str, Mapping[str, Any]],
    decision_at: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    portfolio = _portfolio_state(state["portfolio"])
    revised: list[OfflineLot] = []
    changes: list[dict[str, Any]] = []
    protections = dict(state["protection_activated_at_by_lot"])
    for lot in portfolio.lots:
        if lot.remaining_quantity <= ZERO or lot.stop_price is not None:
            revised.append(lot)
            continue
        geometry = geometries.get(lot.instrument_id)
        if not isinstance(geometry, Mapping) or geometry.get("status") != "VALID":
            raise SeenV1DiagnosticError("GENESIS_PROTECTION_GEOMETRY_UNKNOWN")
        stop = _d(geometry["stop_new"], "GENESIS_PROTECTION_GEOMETRY_UNKNOWN")
        revised.append(replace(lot, stop_price=stop, target_price=None))
        protections[lot.lot_id] = decision_at
        changes.append(
            {
                "lot_id": lot.lot_id,
                "symbol": lot.instrument_id,
                "stop_price": canonical_decimal(stop),
                "target_price": None,
                "reason": "GENESIS_PROTECTION_REQUIRED",
            }
        )
    updated = _replace_state_portfolio(
        state, replace(portfolio, revision=portfolio.revision + 1, lots=tuple(revised))
    )
    updated["protection_activated_at_by_lot"] = protections
    source_orders = [dict(row) for row in state["source_orders"]]
    for row in source_orders:
        if row["status"] == "REVIEW_REQUIRED":
            row["status"] = "CANCELLED"
            row["canceled_at"] = decision_at
            row["reason"] = "CURRENT_POLICY_HAS_NO_LEGACY_ORDER_INTENT_AUTHORITY"
    updated["source_orders"] = source_orders
    return updated, changes


def process_new_closed_bars(
    state: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    source_config: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Process every newly visible closed 1h bar, never only the latest bar."""

    updated = dict(state)
    processed = {key: int(value) for key, value in state["processed_close_time_ms"].items()}
    activation = _ts(state.get("activated_at") or state.get("accepted_at") or context["decision_at"])
    bars_by_time: dict[int, dict[str, Mapping[str, Any]]] = {}
    for symbol in SYMBOLS:
        for bar in context["symbols"][symbol]["timeframes"]["1h"]:
            close_time = int(bar["close_time_ms"])
            if close_time <= processed[symbol] or _ts(bar["available_at"]) <= activation:
                continue
            bars_by_time.setdefault(close_time, {})[symbol] = bar
    transitions: list[dict[str, Any]] = []
    for close_time in sorted(bars_by_time):
        rows = bars_by_time[close_time]
        for symbol in sorted(rows):
            bar = rows[symbol]
            portfolio = _portfolio_state(updated["portfolio"])
            for original in tuple(_open_lots(portfolio, symbol)):
                portfolio = _portfolio_state(updated["portfolio"])
                lot = next(
                    item
                    for item in portfolio.lots
                    if item.lot_id == original.lot_id and item.remaining_quantity > ZERO
                )
                high = _d(bar["high"], "BAR_VALUE_INVALID")
                low = _d(bar["low"], "BAR_VALUE_INVALID")
                entry = lot.entry_price
                quantity = lot.remaining_quantity
                favorable = quantity * max(high - entry, ZERO)
                adverse = quantity * max(entry - low, ZERO)
                excursions = {key: dict(value) for key, value in updated["lot_excursions"].items()}
                prior = excursions.setdefault(lot.lot_id, {"mfe_usdt": "0", "mae_usdt": "0"})
                prior["mfe_usdt"] = canonical_decimal(max(_d(prior["mfe_usdt"], "EXCURSION_INVALID"), favorable))
                prior["mae_usdt"] = canonical_decimal(max(_d(prior["mae_usdt"], "EXCURSION_INVALID"), adverse))
                updated["lot_excursions"] = excursions
                if lot.stop_price is None:
                    continue
                activated = updated["protection_activated_at_by_lot"].get(lot.lot_id)
                if activated is None or _ts(bar["available_at"]) <= _ts(activated):
                    continue
                if low > lot.stop_price:
                    continue
                reference = min(lot.stop_price, _d(bar["open"], "BAR_VALUE_INVALID"))
                updated, closed = _close_selected_lot(
                    updated,
                    lot=lot,
                    quantity=lot.remaining_quantity,
                    mark=lot.stop_price,
                    stop_reference=reference,
                    occurred_at=_ts(bar["available_at"]),
                    reason="PROTECTIVE_STOP",
                    fill_id=f"{state['arm_id']}:{bar['bar_id']}:{lot.lot_id}:STOP",
                    source_config=source_config,
                )
                transitions.append(
                    {
                        "cycle_index": context["cycle_index"],
                        "bar_id": bar["bar_id"],
                        "symbol": symbol,
                        "kind": "PROTECTIVE_STOP",
                        **closed,
                    }
                )
                post_portfolio = _portfolio_state(updated["portfolio"])
                if not _open_lots(post_portfolio, symbol):
                    symbol_states = {
                        key: dict(value) for key, value in updated["symbol_states"].items()
                    }
                    if not _reentry_pending(symbol_states[symbol]):
                        symbol_states[symbol]["reentry_contract"] = _open_reentry_contract(
                            state=updated,
                            symbol=symbol,
                            opened_at=_ts(bar["available_at"]),
                            cycle_index=int(context["cycle_index"]),
                        )
                        symbol_states[symbol]["exit_reason"] = "PROTECTIVE_STOP"
                    updated["symbol_states"] = symbol_states
            processed[symbol] = max(processed[symbol], close_time)
    updated["processed_close_time_ms"] = processed
    updated["barrier_transition_count"] = int(state["barrier_transition_count"]) + len(transitions)
    return updated, transitions


def _agent_schema() -> dict[str, Any]:
    action_enum = [action.value for action in ActionId]
    path_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "path_id",
            "thesis",
            "horizon_hours",
            "status",
            "evidence_refs",
            "falsifier",
        ],
        "properties": {
            "path_id": {"type": "string", "enum": list(PATH_IDS)},
            "thesis": {"type": "string", "minLength": 1},
            "horizon_hours": {"type": "integer", "minimum": 1, "maximum": 168},
            "status": {
                "type": "string",
                "enum": ["SUPPORTED", "WEAKENED", "FALSIFIED", "UNKNOWN"],
            },
            "evidence_refs": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "uniqueItems": True,
            },
            "falsifier": {"type": "string", "minLength": 1},
        },
    }
    decision_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "symbol",
            "selected_action",
            "ranked_actions",
            "path_updates",
            "decision_reason",
            "risk_cost_reason",
            "wait_reason",
            "exit_reason",
        ],
        "properties": {
            "symbol": {"type": "string", "enum": list(SYMBOLS)},
            "selected_action": {"type": "string", "enum": action_enum},
            "ranked_actions": {
                "type": "array",
                "minItems": 1,
                "maxItems": len(action_enum),
                "uniqueItems": True,
                "items": {"type": "string", "enum": action_enum},
            },
            "path_updates": {
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": path_schema,
            },
            "decision_reason": {"type": "string", "minLength": 1},
            "risk_cost_reason": {"type": "string", "minLength": 1},
            "wait_reason": {
                "anyOf": [
                    {"type": "string", "minLength": 1},
                    {"type": "null"},
                ]
            },
            "exit_reason": {
                "anyOf": [
                    {"type": "string", "minLength": 1},
                    {"type": "null"},
                ]
            },
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "prior_state_digest",
            "execution_order",
            "symbol_decisions",
            "portfolio_reason",
            "requested_features",
        ],
        "properties": {
            "prior_state_digest": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "execution_order": {
                "type": "array",
                "minItems": 6,
                "maxItems": 6,
                "uniqueItems": True,
                "items": {"type": "string", "enum": list(SYMBOLS)},
            },
            "symbol_decisions": {
                "type": "array",
                "minItems": 6,
                "maxItems": 6,
                "items": decision_schema,
            },
            "portfolio_reason": {"type": "string", "minLength": 1},
            "requested_features": {
                "type": "array",
                "maxItems": 6,
                "uniqueItems": True,
                "items": {"type": "string", "minLength": 1},
            },
        },
    }


def _provider_agent_schema() -> dict[str, Any]:
    """Project the local contract onto the provider-supported schema subset."""

    def project(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {
                key: project(item)
                for key, item in value.items()
                if key != "uniqueItems"
            }
        if isinstance(value, list):
            return [project(item) for item in value]
        return value

    return project(_agent_schema())


def strategy_agent_packet(
    state: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    observations: Mapping[str, Mapping[str, Any]],
    rows_by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    risk: Mapping[str, Any],
) -> dict[str, Any]:
    symbol_packets: list[dict[str, Any]] = []
    portfolio = _portfolio_state(state["portfolio"])
    for symbol in SYMBOLS:
        observation = observations[symbol]
        evidence_ids = [
            f"{symbol}:{row['evidence_id']}" for row in observation["measurements"]
        ] + [
            f"{symbol}:{row['observation_id']}" for row in observation["features"]
        ] + [
            f"{symbol}:{row['news_id']}" for row in context["headline_metadata"][symbol]
        ]
        symbol_packets.append(
            {
                "symbol": symbol,
                "mark": context["symbols"][symbol]["mark"],
                "market_measurements": observation["measurements"],
                "feature_observations": observation["features"],
                "geometry": observation["geometry"],
                "headline_metadata": context["headline_metadata"][symbol],
                "open_lots": [
                    {
                        "lot_id": lot.lot_id,
                        "role": lot.role.value,
                        "attribution": lot.attribution.value,
                        "remaining_quantity": canonical_decimal(lot.remaining_quantity),
                        "entry_price": canonical_decimal(lot.entry_price),
                        "stop_price": None if lot.stop_price is None else canonical_decimal(lot.stop_price),
                    }
                    for lot in _open_lots(portfolio, symbol)
                ],
                "prior_paths": state["symbol_states"][symbol]["paths"],
                "reentry_contract": state["symbol_states"][symbol]["reentry_contract"],
                "candidate_rows": list(rows_by_symbol[symbol]),
                "allowed_evidence_refs": evidence_ids,
            }
        )
    return {
        "task": "Update three falsifiable paths for each symbol and rank the exact hard-feasible actions. Compare all six symbols for scarce portfolio risk. Indicators are observations, not mechanical signals. WAIT needs a concrete data gap, risk veto, or relative-utility reason. Never invent observations, permissions, shorts, or missing funding.",
        "evidence_class": EVIDENCE_CLASS,
        "cycle_index": context["cycle_index"],
        "decision_at": context["decision_at"],
        "prior_state_digest": state["state_digest"],
        "portfolio_risk": dict(risk),
        "symbols": symbol_packets,
        "output_contract": {
            "execution_order": "rank every symbol once; hard risk rechecks new risk in this order",
            "symbol_decisions_order": list(SYMBOLS),
            "ranked_actions": "must contain every and only hard-feasible action for that symbol; selected_action is rank 1",
            "path_order": list(PATH_IDS),
            "array_uniqueness": "execution_order, ranked_actions, every evidence_refs array, and requested_features must contain no duplicates",
            "critic": "DISABLED",
        },
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }


def validate_strategy_agent_output(
    output: Mapping[str, Any],
    *,
    state: Mapping[str, Any],
    context: Mapping[str, Any],
    rows_by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    observations: Mapping[str, Mapping[str, Any]],
) -> None:
    validate_schema_value(output, _agent_schema())
    if output.get("prior_state_digest") != state.get("state_digest"):
        raise SeenV1DiagnosticError("PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH")
    if set(output["execution_order"]) != set(SYMBOLS):
        raise SeenV1DiagnosticError("AGENT_EXECUTION_ORDER_INVALID")
    decisions = output.get("symbol_decisions")
    if not isinstance(decisions, list) or [row.get("symbol") for row in decisions] != list(SYMBOLS):
        raise SeenV1DiagnosticError("AGENT_SYMBOL_DECISION_SET_INVALID")
    for decision in decisions:
        symbol = decision["symbol"]
        feasible = {
            str(row["action_id"])
            for row in rows_by_symbol[symbol]
            if row["hard_feasible"]
        }
        if (
            set(decision["ranked_actions"]) != feasible
            or len(decision["ranked_actions"]) != len(feasible)
            or decision["selected_action"] != decision["ranked_actions"][0]
        ):
            raise SeenV1DiagnosticError("AGENT_FEASIBLE_RANKING_INVALID")
        if [row["path_id"] for row in decision["path_updates"]] != list(PATH_IDS):
            raise SeenV1DiagnosticError("AGENT_PATH_CONTINUITY_INVALID")
        allowed = {
            f"{symbol}:{row['evidence_id']}" for row in observations[symbol]["measurements"]
        } | {
            f"{symbol}:{row['observation_id']}" for row in observations[symbol]["features"]
        } | {
            f"{symbol}:{row['news_id']}" for row in context["headline_metadata"][symbol]
        }
        if any(
            ref not in allowed
            for path in decision["path_updates"]
            for ref in path["evidence_refs"]
        ):
            raise SeenV1DiagnosticError("AGENT_EVIDENCE_REF_INVALID")
        if decision["selected_action"] == ActionId.WAIT_WITH_REVIEW.value and decision["wait_reason"] is None:
            raise SeenV1DiagnosticError("AGENT_WAIT_REASON_MISSING")
        if decision["selected_action"] in {
            ActionId.EXIT_WITH_REENTRY.value,
            ActionId.INVALIDATE_AND_EXIT.value,
        } and decision["exit_reason"] is None:
            raise SeenV1DiagnosticError("AGENT_EXIT_REASON_MISSING")


def invoke_strategy_agent(
    *,
    packet: Mapping[str, Any],
    continuous_config: Mapping[str, Any],
    cycle_index: int,
    transport: CodexExecGenerativeTransport,
) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
    agent = continuous_config["strategy_agent"]
    input_bytes = canonical_bytes(packet)
    schema_bytes = canonical_bytes(_provider_agent_schema())
    attempt = transport.invoke(
        ModelCallRequest(
            paired_session_id=f"seen-v1-diagnostic-cycle-{cycle_index:04d}",
            topology_id="SINGLE_STATEFUL_STRATEGY_AGENT",
            turn_ordinal=cycle_index,
            phase_id="SEEN_V1_DIAGNOSTIC_DECISION",
            role_id="STRATEGY_AGENT",
            expected_output_kind="PORTFOLIO_STRATEGY_DECISION",
            provider_input_bytes=input_bytes,
            provider_input_digest=_sha256_bytes(input_bytes),
            semantic_output_schema_bytes=schema_bytes,
            model=str(agent["model"]),
            reasoning_effort=str(agent["reasoning_effort"]),
            token_limit=int(agent["token_limit"]),
            timeout_seconds=int(agent["timeout_seconds"]),
        )
    )
    if attempt.status is not ModelAttemptStatus.COMPLETE or attempt.raw_output_bytes is None:
        raise SeenV1DiagnosticError(attempt.error_code or "AGENT_TRANSPORT_OR_SCHEMA_FAILURE")
    if attempt.tool_call_names or attempt.retry_count:
        raise SeenV1DiagnosticError("AGENT_TOOL_OR_RETRY_FORBIDDEN")
    output = loads_json_strict(attempt.raw_output_bytes)
    receipt = {
        "requested_model": attempt.requested_model,
        "served_model_attestation": attempt.served_model_attestation,
        "model_rerouted": attempt.model_rerouted,
        "usage": None if attempt.usage is None else asdict(attempt.usage),
        "tool_call_names": list(attempt.tool_call_names),
        "retry_count": attempt.retry_count,
        "latency_ms": attempt.latency_ms,
        "provider_input_sha256": _sha256_bytes(input_bytes),
        "raw_event_sha256": _sha256_bytes(attempt.raw_event_bytes),
        "raw_output_sha256": _sha256_bytes(attempt.raw_output_bytes),
        "transport_attestation_status": "PRACTICAL_NOT_SERVED_MODEL_ATTESTED",
    }
    receipt["receipt_digest"] = canonical_digest(receipt)
    return output, receipt, attempt.raw_event_bytes, attempt.raw_stderr_bytes


def _deterministic_execution_order(decisions: Mapping[str, str]) -> list[str]:
    def priority(symbol: str) -> tuple[int, str]:
        action = decisions[symbol]
        return (
            0 if action in RISK_REDUCING_ACTIONS else 2 if action in NEW_RISK_ACTIONS else 1,
            symbol,
        )

    return sorted(SYMBOLS, key=priority)


def finalize_candidate_cycle(
    prior: Mapping[str, Any],
    updated: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    paths_by_symbol: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    decisions: Mapping[str, str],
    decision_reasons: Mapping[str, str],
    wait_reasons: Mapping[str, str | None],
    source_config: Mapping[str, Any],
) -> dict[str, Any]:
    if verify_self_digest(prior, "state_digest") != prior["state_digest"]:
        raise SeenV1DiagnosticError("PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH")
    next_state = dict(updated)
    symbol_states = {key: dict(value) for key, value in updated["symbol_states"].items()}
    for symbol in SYMBOLS:
        symbol_state = _advance_reentry(
            symbol_states[symbol], decision_at=_ts(context["decision_at"])
        )
        counts = dict(symbol_state["action_counts"])
        action = decisions[symbol]
        counts[action] = int(counts.get(action, 0)) + 1
        symbol_state["action_counts"] = counts
        if paths_by_symbol is not None:
            symbol_state["paths"] = list(paths_by_symbol[symbol])
        if action == ActionId.WAIT_WITH_REVIEW.value:
            rows = list(symbol_state["wait_reasons"])
            rows.append(
                {
                    "cycle_index": context["cycle_index"],
                    "reason": wait_reasons[symbol] or decision_reasons[symbol],
                }
            )
            symbol_state["wait_reasons"] = rows
        symbol_states[symbol] = symbol_state
    next_state["symbol_states"] = symbol_states
    next_state["revision"] = int(prior["revision"]) + 1
    next_state["previous_state_digest"] = prior["state_digest"]
    next_state["accepted_at"] = context["decision_at"]
    marks = _mark_map(context)
    snapshot = mark_portfolio(
        _portfolio_state(next_state["portfolio"]),
        marks=marks,
        marked_at=_ts(context["decision_at"]),
    )
    peak = max(_d(next_state["peak_equity_usdt"], "EQUITY_STATE_INVALID"), snapshot.equity)
    next_state["peak_equity_usdt"] = canonical_decimal(peak)
    curve = list(next_state["equity_curve"])
    curve.append(
        {
            "cycle_index": context["cycle_index"],
            "decision_at": context["decision_at"],
            "equity_usdt": canonical_decimal(snapshot.equity),
            "realized_pnl_before_cost_usdt": canonical_decimal(snapshot.realized_pnl_before_cost),
            "unrealized_pnl_usdt": canonical_decimal(snapshot.unrealized_pnl),
            "fees_usdt": canonical_decimal(snapshot.total_fees),
            "gross_notional_usdt": canonical_decimal(snapshot.gross_notional),
        }
    )
    next_state["equity_curve"] = curve
    next_state["risk_budget"] = _risk_snapshot(
        next_state, marks=marks, source_config=source_config
    )
    next_state.pop("state_digest", None)
    return self_digest(next_state, "state_digest")


def run_candidate_cycle(
    state: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    source_config: Mapping[str, Any],
    continuous_config: Mapping[str, Any],
    transport: CodexExecGenerativeTransport | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, bytes]]:
    """Run one deterministic or Strategy-Agent candidate cycle in memory."""

    verify_self_digest(state, "state_digest")
    verify_self_digest(context, "context_digest")
    updated = dict(state)
    updated.setdefault("activated_at", source_config.get("activated_at", context["decision_at"]))
    updated, barriers = process_new_closed_bars(
        updated, context=context, source_config=source_config
    )
    observations: dict[str, dict[str, Any]] = {}
    geometries: dict[str, dict[str, Any]] = {}
    for symbol in SYMBOLS:
        measurements, features, geometry = decision_observations(
            context, symbol=symbol, continuous_config=continuous_config
        )
        observations[symbol] = {
            "measurements": measurements,
            "features": features,
            "geometry": geometry,
        }
        geometries[symbol] = geometry
    genesis_changes: list[dict[str, Any]] = []
    if int(state["revision"]) == 0:
        updated, genesis_changes = protect_genesis_lots(
            updated, geometries=geometries, decision_at=str(context["decision_at"])
        )
    rows_by_symbol = {
        symbol: candidate_rows(
            updated,
            symbol=symbol,
            context=context,
            geometry=geometries[symbol],
            source_config=source_config,
        )
        for symbol in SYMBOLS
    }
    decisions: dict[str, str] = {}
    reasons: dict[str, str] = {}
    wait_reasons: dict[str, str | None] = {symbol: None for symbol in SYMBOLS}
    paths: dict[str, Sequence[Mapping[str, Any]]] | None = None
    agent_output: dict[str, Any] | None = None
    agent_receipt: dict[str, Any] | None = None
    raw: dict[str, bytes] = {}
    risk_before = _risk_snapshot(
        updated, marks=_mark_map(context), source_config=source_config
    )
    if state["arm_id"] == "CURRENT_DETERMINISTIC_CONTINUOUS":
        for symbol in SYMBOLS:
            decisions[symbol], reasons[symbol] = deterministic_action(
                updated,
                symbol=symbol,
                measurements=observations[symbol]["measurements"],
                features=observations[symbol]["features"],
                rows=rows_by_symbol[symbol],
            )
            if decisions[symbol] == ActionId.WAIT_WITH_REVIEW.value:
                wait_reasons[symbol] = reasons[symbol]
        execution_order = _deterministic_execution_order(decisions)
    elif state["arm_id"] == "CURRENT_SINGLE_STRATEGY_AGENT":
        if transport is None:
            raise SeenV1DiagnosticError("AGENT_TRANSPORT_REQUIRED")
        packet = strategy_agent_packet(
            updated,
            context=context,
            observations=observations,
            rows_by_symbol=rows_by_symbol,
            risk=risk_before,
        )
        agent_output, agent_receipt, events, stderr = invoke_strategy_agent(
            packet=packet,
            continuous_config=continuous_config,
            cycle_index=int(context["cycle_index"]),
            transport=transport,
        )
        validate_strategy_agent_output(
            agent_output,
            state=updated,
            context=context,
            rows_by_symbol=rows_by_symbol,
            observations=observations,
        )
        raw = {
            "agent-input.json": canonical_bytes(packet) + b"\n",
            "agent-output.json": canonical_bytes(agent_output) + b"\n",
            "agent-events.ndjson": events,
            "agent-stderr.bin": stderr,
        }
        execution_order = list(agent_output["execution_order"])
        paths = {}
        for row in agent_output["symbol_decisions"]:
            symbol = row["symbol"]
            decisions[symbol] = row["selected_action"]
            reasons[symbol] = row["decision_reason"]
            wait_reasons[symbol] = row["wait_reason"]
            paths[symbol] = row["path_updates"]
    else:
        raise SeenV1DiagnosticError("CANDIDATE_ARM_INVALID")
    transitions: list[dict[str, Any]] = []
    current = updated
    for symbol in execution_order:
        current, transition = apply_action(
            current,
            symbol=symbol,
            selected_action=decisions[symbol],
            context=context,
            geometry=geometries[symbol],
            features=observations[symbol]["features"],
            cycle_index=int(context["cycle_index"]),
            source_config=source_config,
        )
        transitions.append(transition)
    final_state = finalize_candidate_cycle(
        state,
        current,
        context=context,
        paths_by_symbol=paths,
        decisions=decisions,
        decision_reasons=reasons,
        wait_reasons=wait_reasons,
        source_config=source_config,
    )
    record = {
        "schema_id": "seen_v1_candidate_cycle_record",
        "schema_version": "1.0.0",
        "arm_id": state["arm_id"],
        "cycle_index": context["cycle_index"],
        "decision_at": context["decision_at"],
        "context_digest": context["context_digest"],
        "prior_state_digest": state["state_digest"],
        "post_state_digest": final_state["state_digest"],
        "barrier_transitions": barriers,
        "genesis_protection_changes": genesis_changes,
        "candidate_rows_by_symbol": rows_by_symbol,
        "selected_actions": decisions,
        "decision_reasons": reasons,
        "wait_reasons": wait_reasons,
        "execution_order": execution_order,
        "execution_transitions": transitions,
        "risk_before": risk_before,
        "risk_after": final_state["risk_budget"],
        "agent_receipt": agent_receipt,
        "agent_output_digest": (
            None if agent_output is None else canonical_digest(agent_output)
        ),
        "funding_status": final_state["funding_status"],
        "evidence_class": EVIDENCE_CLASS,
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    return final_state, self_digest(record, "record_digest"), raw


def _write_once_bytes(path: Path, payload: bytes) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.is_file() and target.read_bytes() == payload:
            return "EXISTING_IDENTICAL"
        raise SeenV1DiagnosticError(f"WRITE_ONCE_CONFLICT:{target}")
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise SeenV1DiagnosticError(f"WRITE_ONCE_RACE:{target}") from exc
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return "CREATED"


def _write_atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_bytes(value) + b"\n"
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _decision_at_from_analysis_bytes(path: Path) -> str:
    """Extract only the top-level logical cutoff without parsing V1 analysis."""

    raw = path.read_bytes()
    matches = re.findall(rb'"decision_at":"([^"\\]+)"', raw)
    unique = sorted(set(matches))
    if len(unique) != 1:
        raise SeenV1DiagnosticError("SOURCE_ANALYSIS_DECISION_AT_AMBIGUOUS")
    try:
        value = unique[0].decode("ascii")
    except UnicodeDecodeError as exc:
        raise SeenV1DiagnosticError("SOURCE_ANALYSIS_DECISION_AT_INVALID") from exc
    _ts(value)
    return value


def _binding_rows(paths: Sequence[Path], *, root: Path) -> list[dict[str, str]]:
    return [
        {
            "path": path.relative_to(root).as_posix(),
            "physical_sha256": sha256_file(path),
        }
        for path in sorted(paths)
    ]


def _verify_implementation_binding(
    binding: Mapping[str, Any], *, project_root: Path
) -> None:
    rows = binding.get("implementation_bindings")
    if not isinstance(rows, list) or not rows:
        raise SeenV1DiagnosticError("IMPLEMENTATION_BINDING_MISSING")
    for row in rows:
        if not isinstance(row, Mapping):
            raise SeenV1DiagnosticError("IMPLEMENTATION_BINDING_INVALID")
        path = project_root / str(row.get("path", ""))
        expected = str(row.get("physical_sha256", ""))
        if not path.is_file() or sha256_file(path) != expected:
            raise SeenV1DiagnosticError(f"IMPLEMENTATION_BINDING_DRIFT:{path}")
    if binding.get("candidate_policy_run_count_before_freeze") != 0:
        raise SeenV1DiagnosticError("IMPLEMENTATION_NOT_FROZEN_BEFORE_CANDIDATE_RUN")


def prepare_seen_v1_diagnostic(
    *,
    project_root: Path,
    source_root: Path,
    runtime_root: Path,
    parent_contract_path: Path,
    pit_amendment_path: Path,
    execution_amendment_path: Path,
    implementation_binding_path: Path,
    continuous_config_path: Path,
    run_id: str | None = None,
    prepared_at: datetime | None = None,
) -> dict[str, Any]:
    """Freeze candidate-visible V1 market/news contexts with outcomes sealed."""

    project = Path(project_root).resolve(strict=True)
    source = Path(source_root).resolve(strict=True)
    runtime = Path(runtime_root).resolve()
    parent = load_json_strict(parent_contract_path)
    pit = load_json_strict(pit_amendment_path)
    execution = load_json_strict(execution_amendment_path)
    binding = load_json_strict(implementation_binding_path)
    continuous = load_json_strict(continuous_config_path)
    _verify_implementation_binding(binding, project_root=project)
    if parent.get("evidence_class") != EVIDENCE_CLASS or pit.get("evidence_class") != EVIDENCE_CLASS or execution.get("evidence_class") != EVIDENCE_CLASS:
        raise SeenV1DiagnosticError("DIAGNOSTIC_CONTRACT_IDENTITY_INVALID")
    if canonical_digest(parent) != "186caa897597c6a853fa5165dc2700e6a60c1c60549b1e2a8265dd5ad5c52499":
        raise SeenV1DiagnosticError("PARENT_CONTRACT_DRIFT")
    if canonical_digest(pit) != "edd29908d2996b51ce537fd43e5c75659ef7d890ccc23c992ab14e96fb9c3f31":
        raise SeenV1DiagnosticError("PIT_AMENDMENT_DRIFT")
    if canonical_digest(execution) != "6c07410d8f4c5b20382d26389217a670c3c1ef25a6411fc22dac4b8d7f5bdb78":
        raise SeenV1DiagnosticError("EXECUTION_AMENDMENT_DRIFT")
    source_bindings = parent["source_run"]["source_bindings"]
    for name in ("config", "manifest", "ledger", "state"):
        path = source / f"{name}.json" if name != "ledger" else source / "ledger.ndjson"
        expected = source_bindings[f"{name}_sha256"]
        if sha256_file(path) != expected:
            raise SeenV1DiagnosticError(f"SOURCE_BINDING_DRIFT:{name}")
    before = legacy_tree_digest(source)
    try:
        ledger = verify_ledger(source)
        transactions = _verify_latest_transaction_state(source)
    except Exception as exc:
        raise SeenV1DiagnosticError("V1_LEDGER_OR_TRANSACTION_CHAIN_INVALID") from exc
    if ledger.get("valid") is not True or transactions.get("valid") is not True:
        raise SeenV1DiagnosticError("V1_LEDGER_OR_TRANSACTION_CHAIN_INVALID")
    source_config_raw = _load_json_float(source / "config.json")
    source_manifest = _load_json_float(source / "manifest.json")
    if source_manifest.get("run_id") != parent["source_run"]["run_id"]:
        raise SeenV1DiagnosticError("SOURCE_RUN_ID_MISMATCH")
    activated_at = str(source_manifest.get("started_at") or "")
    _ts(activated_at)
    source_config_raw["activated_at"] = activated_at
    source_config = _canonical_source_value(source_config_raw)
    now = (prepared_at or datetime.now(UTC)).astimezone(UTC)
    selected_run_id = run_id or f"seen-v1-diagnostic-{now.strftime('%Y%m%dT%H%M%SZ')}"
    if re.fullmatch(r"[a-z0-9][a-z0-9-]{5,95}", selected_run_id) is None:
        raise SeenV1DiagnosticError("RUN_ID_INVALID")
    run_root = runtime / selected_run_id
    if run_root.exists():
        raise SeenV1DiagnosticError("RUN_ROOT_ALREADY_EXISTS")
    contexts: list[dict[str, Any]] = []
    source_rows: list[dict[str, Any]] = []
    for cycle_index in range(1, 26):
        cycle_name = f"cycle-{cycle_index:04d}"
        cycle_root = source / "cycles" / cycle_name
        market_path = cycle_root / "market.json"
        news_path = cycle_root / "news.json"
        analysis_path = cycle_root / "analysis.json"
        decision_at = _decision_at_from_analysis_bytes(analysis_path)
        context = normalize_source_cycle(
            _load_json_float(market_path),
            cycle_index=cycle_index,
            decision_at=decision_at,
            news=_load_json_float(news_path),
        )
        contexts.append(context)
        source_rows.append(
            {
                "cycle_index": cycle_index,
                "market_path": market_path.relative_to(source).as_posix(),
                "market_sha256": sha256_file(market_path),
                "news_path": news_path.relative_to(source).as_posix(),
                "news_sha256": sha256_file(news_path),
                "analysis_cutoff_path": analysis_path.relative_to(source).as_posix(),
                "analysis_cutoff_sha256": sha256_file(analysis_path),
                "context_digest": context["context_digest"],
            }
        )
    unique_bars = verify_closed_bar_immutability(contexts)
    after = legacy_tree_digest(source)
    if after != before:
        raise SeenV1DiagnosticError("LEGACY_WRITE_ATTEMPT_FORBIDDEN")
    run_root.mkdir(parents=True, exist_ok=False)
    for context in contexts:
        write_once_json(
            run_root / "contexts" / f"cycle-{int(context['cycle_index']):04d}.json",
            context,
        )
    manifest_value = {
        "schema_id": "seen_v1_diagnostic_manifest",
        "schema_version": "1.0.0",
        "run_id": selected_run_id,
        "prepared_at": _iso(now),
        "evidence_class": EVIDENCE_CLASS,
        "source_run_id": source_manifest["run_id"],
        "source_root": str(source),
        "source_tree_digest_before": before,
        "source_tree_digest_after": after,
        "source_chain": {
            "ledger_event_count": ledger.get("event_count"),
            "ledger_tip_digest": ledger.get("tip_digest"),
            "transaction_count": transactions.get("transaction_count"),
            "latest_transaction_id": transactions.get("latest_transaction_id"),
        },
        "contract_bindings": {
            "parent_canonical_digest": canonical_digest(parent),
            "pit_amendment_canonical_digest": canonical_digest(pit),
            "execution_amendment_canonical_digest": canonical_digest(execution),
            "implementation_binding_canonical_digest": canonical_digest(binding),
            "continuous_config_canonical_digest": canonical_digest(continuous),
        },
        "source_config": source_config,
        "contexts": source_rows,
        "unique_closed_bars_by_timeframe": unique_bars,
        "candidate_decision_cycles": 24,
        "terminal_observation_cycle": 25,
        "arms": [
            "CURRENT_DETERMINISTIC_CONTINUOUS",
            "CURRENT_SINGLE_STRATEGY_AGENT",
        ],
        "recorded_v1_decisions_opened": False,
        "recorded_v1_outcomes_opened": False,
        "funding_status": "UNKNOWN_NOT_RECONSTRUCTED_FROM_V1_SETTLEMENTS",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    manifest_value = self_digest(manifest_value, "manifest_digest")
    write_once_json(run_root / "manifest.json", manifest_value)
    checkpoint = {
        "schema_id": "seen_v1_diagnostic_checkpoint",
        "schema_version": "1.0.0",
        "run_id": selected_run_id,
        "manifest_digest": manifest_value["manifest_digest"],
        "status": "PREPARED_OUTCOMES_SEALED",
        "arm_progress": {
            arm: {
                "completed_decision_cycles": 0,
                "terminal_observation_complete": False,
                "event_chain_head_digest": None,
            }
            for arm in manifest_value["arms"]
        },
        "candidate_terminal_receipt": None,
        "recorded_v1_decisions_opened": False,
        "recorded_v1_outcomes_opened": False,
    }
    _write_atomic_json(run_root / "checkpoint.json", checkpoint)
    return manifest_value


def _load_run_object(path: Path, *, digest_field: str | None = None) -> dict[str, Any]:
    value = load_json_strict(path)
    if digest_field is not None:
        verify_self_digest(value, digest_field)
    return value


def _persist_cycle(
    *,
    run_root: Path,
    arm_id: str,
    cycle_index: int,
    state: Mapping[str, Any],
    record: Mapping[str, Any],
    raw: Mapping[str, bytes],
    previous_event_digest: str | None,
) -> str:
    arm_root = run_root / "arms" / arm_id
    cycle_name = f"cycle-{cycle_index:04d}"
    write_once_json(arm_root / "states" / f"{cycle_name}.json", state)
    write_once_json(arm_root / "decisions" / f"{cycle_name}.json", record)
    for name, payload in raw.items():
        _write_once_bytes(arm_root / "raw" / cycle_name / name, payload)
    event = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_event",
            "schema_version": "1.0.0",
            "arm_id": arm_id,
            "cycle_index": cycle_index,
            "previous_event_digest": previous_event_digest,
            "context_digest": record["context_digest"],
            "record_digest": record["record_digest"],
            "prior_state_digest": record["prior_state_digest"],
            "post_state_digest": record["post_state_digest"],
        },
        "event_digest",
    )
    write_once_json(arm_root / "events" / f"{cycle_name}.json", event)
    return str(event["event_digest"])


def _terminal_candidate_state(
    state: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    source_config: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    updated, barriers = process_new_closed_bars(
        state, context=context, source_config=source_config
    )
    updated = dict(updated)
    updated["revision"] = int(state["revision"]) + 1
    updated["previous_state_digest"] = state["state_digest"]
    updated["accepted_at"] = context["decision_at"]
    marks = _mark_map(context)
    snapshot = mark_portfolio(
        _portfolio_state(updated["portfolio"]),
        marks=marks,
        marked_at=_ts(context["decision_at"]),
    )
    peak = max(_d(updated["peak_equity_usdt"], "EQUITY_STATE_INVALID"), snapshot.equity)
    updated["peak_equity_usdt"] = canonical_decimal(peak)
    curve = list(updated["equity_curve"])
    curve.append(
        {
            "cycle_index": context["cycle_index"],
            "decision_at": context["decision_at"],
            "terminal_observation": True,
            "equity_usdt": canonical_decimal(snapshot.equity),
            "realized_pnl_before_cost_usdt": canonical_decimal(snapshot.realized_pnl_before_cost),
            "unrealized_pnl_usdt": canonical_decimal(snapshot.unrealized_pnl),
            "fees_usdt": canonical_decimal(snapshot.total_fees),
            "gross_notional_usdt": canonical_decimal(snapshot.gross_notional),
        }
    )
    updated["equity_curve"] = curve
    updated["risk_budget"] = _risk_snapshot(
        updated, marks=marks, source_config=source_config
    )
    updated.pop("state_digest", None)
    updated = self_digest(updated, "state_digest")
    record = self_digest(
        {
            "schema_id": "seen_v1_candidate_terminal_record",
            "schema_version": "1.0.0",
            "arm_id": state["arm_id"],
            "cycle_index": context["cycle_index"],
            "decision_at": context["decision_at"],
            "context_digest": context["context_digest"],
            "prior_state_digest": state["state_digest"],
            "post_state_digest": updated["state_digest"],
            "barrier_transitions": barriers,
            "terminal_observation": True,
            "funding_status": updated["funding_status"],
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "record_digest",
    )
    return updated, record


def run_seen_v1_candidates(
    *,
    runtime_root: Path,
    run_id: str,
    continuous_config_path: Path,
    transport: CodexExecGenerativeTransport | None = None,
) -> dict[str, Any]:
    """Run both candidate arms while recorded V1 decisions remain sealed."""

    run_root = Path(runtime_root) / run_id
    manifest = _load_run_object(run_root / "manifest.json", digest_field="manifest_digest")
    checkpoint = _load_run_object(run_root / "checkpoint.json")
    if checkpoint.get("manifest_digest") != manifest["manifest_digest"]:
        raise SeenV1DiagnosticError("CHECKPOINT_MANIFEST_MISMATCH")
    if checkpoint.get("status") == "FAILED_CLOSED":
        raise SeenV1DiagnosticError("RUN_PREVIOUSLY_FAILED_CLOSED")
    if checkpoint.get("recorded_v1_decisions_opened") is not False or checkpoint.get("recorded_v1_outcomes_opened") is not False:
        raise SeenV1DiagnosticError("OUTCOME_ACCESS_BEFORE_CANDIDATE_TERMINAL")
    continuous = load_json_strict(continuous_config_path)
    if canonical_digest(continuous) != manifest["contract_bindings"]["continuous_config_canonical_digest"]:
        raise SeenV1DiagnosticError("CONTINUOUS_CONFIG_DRIFT")
    source_config = manifest["source_config"]
    agent_transport = transport or CodexExecGenerativeTransport()
    contexts = {
        index: _load_run_object(
            run_root / "contexts" / f"cycle-{index:04d}.json",
            digest_field="context_digest",
        )
        for index in range(1, 26)
    }
    try:
        for arm_id in manifest["arms"]:
            progress = checkpoint["arm_progress"][arm_id]
            completed = int(progress["completed_decision_cycles"])
            if progress["terminal_observation_complete"] is True:
                continue
            if completed == 0:
                state = initial_candidate_state(
                    arm_id=arm_id,
                    source_config=source_config,
                    activated_at=str(source_config["activated_at"]),
                )
                write_once_json(
                    run_root / "arms" / arm_id / "states" / "genesis.json", state
                )
            else:
                state = _load_run_object(
                    run_root
                    / "arms"
                    / arm_id
                    / "states"
                    / f"cycle-{completed:04d}.json",
                    digest_field="state_digest",
                )
            event_head = progress.get("event_chain_head_digest")
            for cycle_index in range(completed + 1, 25):
                state, record, raw = run_candidate_cycle(
                    state,
                    context=contexts[cycle_index],
                    source_config=source_config,
                    continuous_config=continuous,
                    transport=(
                        agent_transport
                        if arm_id == "CURRENT_SINGLE_STRATEGY_AGENT"
                        else None
                    ),
                )
                event_head = _persist_cycle(
                    run_root=run_root,
                    arm_id=arm_id,
                    cycle_index=cycle_index,
                    state=state,
                    record=record,
                    raw=raw,
                    previous_event_digest=event_head,
                )
                progress["completed_decision_cycles"] = cycle_index
                progress["event_chain_head_digest"] = event_head
                checkpoint["status"] = "CANDIDATE_DECISIONS_IN_PROGRESS_OUTCOMES_SEALED"
                _write_atomic_json(run_root / "checkpoint.json", checkpoint)
            state, terminal_record = _terminal_candidate_state(
                state,
                context=contexts[25],
                source_config=source_config,
            )
            event_head = _persist_cycle(
                run_root=run_root,
                arm_id=arm_id,
                cycle_index=25,
                state=state,
                record=terminal_record,
                raw={},
                previous_event_digest=event_head,
            )
            progress["terminal_observation_complete"] = True
            progress["event_chain_head_digest"] = event_head
            progress["terminal_state_digest"] = state["state_digest"]
            checkpoint["status"] = "CANDIDATE_ARM_TERMINAL_OUTCOMES_SEALED"
            _write_atomic_json(run_root / "checkpoint.json", checkpoint)
    except Exception as exc:
        checkpoint["status"] = "FAILED_CLOSED"
        checkpoint["failure"] = {
            "error_type": type(exc).__name__,
            "error_code": str(exc),
            "recorded_v1_decisions_opened": False,
            "recorded_v1_outcomes_opened": False,
        }
        _write_atomic_json(run_root / "checkpoint.json", checkpoint)
        write_once_json(
            run_root / "failure-receipt.json",
            self_digest(
                {
                    "schema_id": "seen_v1_diagnostic_failure_receipt",
                    "run_id": run_id,
                    **checkpoint["failure"],
                },
                "failure_receipt_digest",
            ),
        )
        raise
    receipt = self_digest(
        {
            "schema_id": "seen_v1_candidate_terminal_receipt",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "manifest_digest": manifest["manifest_digest"],
            "arms": {
                arm: {
                    "completed_decision_cycles": checkpoint["arm_progress"][arm][
                        "completed_decision_cycles"
                    ],
                    "terminal_observation_complete": checkpoint["arm_progress"][arm][
                        "terminal_observation_complete"
                    ],
                    "terminal_state_digest": checkpoint["arm_progress"][arm][
                        "terminal_state_digest"
                    ],
                    "event_chain_head_digest": checkpoint["arm_progress"][arm][
                        "event_chain_head_digest"
                    ],
                }
                for arm in manifest["arms"]
            },
            "strategy_agent_output_count": 24,
            "recorded_v1_decisions_opened": False,
            "recorded_v1_outcomes_opened": False,
            "outcome_access_permitted_after_this_receipt": True,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "terminal_receipt_digest",
    )
    write_once_json(run_root / "candidate-terminal-receipt.json", receipt)
    checkpoint["status"] = "CANDIDATES_TERMINAL_OUTCOME_ACCESS_PERMITTED"
    checkpoint["candidate_terminal_receipt"] = receipt["terminal_receipt_digest"]
    _write_atomic_json(run_root / "checkpoint.json", checkpoint)
    return receipt


def _candidate_terminal_metrics(
    *,
    run_root: Path,
    arm_id: str,
    terminal_context: Mapping[str, Any],
) -> dict[str, Any]:
    state = _load_run_object(
        run_root / "arms" / arm_id / "states" / "cycle-0025.json",
        digest_field="state_digest",
    )
    portfolio = _portfolio_state(state["portfolio"])
    marks = _mark_map(terminal_context)
    snapshot = mark_portfolio(
        portfolio, marks=marks, marked_at=_ts(terminal_context["decision_at"])
    )
    attribution: dict[str, dict[str, Decimal]] = {
        value.value: {
            "realized_pnl_before_fee": ZERO,
            "unrealized_pnl": ZERO,
            "fees": ZERO,
        }
        for value in Attribution
    }
    for fill in portfolio.fills:
        row = attribution[fill.attribution.value]
        row["realized_pnl_before_fee"] += fill.realized_pnl_before_fee
        row["fees"] += fill.fee
    for lot in _open_lots(portfolio):
        row = attribution[lot.attribution.value]
        row["unrealized_pnl"] += lot.remaining_quantity * (
            marks[lot.instrument_id] - lot.entry_price
        )
    equity_values = [
        _d(row["equity_usdt"], "EQUITY_CURVE_INVALID")
        for row in state["equity_curve"]
    ]
    maximum_drawdown = _maximum_drawdown(
        equity_values, initial_equity=portfolio.initial_equity
    )
    minimum_step = ZERO
    prior = portfolio.initial_equity
    for equity in equity_values:
        minimum_step = min(minimum_step, equity - prior)
        prior = equity
    action_counts: dict[str, int] = {}
    wait_count = 0
    reentry_contracts: list[dict[str, Any]] = []
    for symbol_state in state["symbol_states"].values():
        for action, count in symbol_state["action_counts"].items():
            action_counts[action] = action_counts.get(action, 0) + int(count)
        wait_count += len(symbol_state["wait_reasons"])
        if symbol_state.get("reentry_contract") is not None:
            reentry_contracts.append(dict(symbol_state["reentry_contract"]))
    rendered_attribution = {
        name: {
            key: canonical_decimal(value) for key, value in values.items()
        }
        | {
            "net_without_funding": canonical_decimal(
                values["realized_pnl_before_fee"]
                + values["unrealized_pnl"]
                - values["fees"]
            )
        }
        for name, values in attribution.items()
    }
    return {
        "terminal_state_digest": state["state_digest"],
        "realized_pnl_before_cost_usdt": canonical_decimal(
            snapshot.realized_pnl_before_cost
        ),
        "unrealized_pnl_usdt": canonical_decimal(snapshot.unrealized_pnl),
        "fees_usdt": canonical_decimal(snapshot.total_fees),
        "estimated_slippage_usdt": state["cumulative_slippage_cost_usdt"],
        "funding_usdt": None,
        "funding_status": state["funding_status"],
        "net_pnl_without_funding_usdt": canonical_decimal(snapshot.net_pnl),
        "equity_without_funding_usdt": canonical_decimal(snapshot.equity),
        "gross_notional_usdt": canonical_decimal(snapshot.gross_notional),
        "maximum_drawdown_fraction": canonical_decimal(maximum_drawdown),
        "minimum_one_step_equity_change_usdt": canonical_decimal(minimum_step),
        "action_counts": action_counts,
        "wait_decision_count": wait_count,
        "add_utilization_count": action_counts.get(ActionId.ADD_CONFIRMATION.value, 0)
        + action_counts.get(ActionId.ADD_TREND.value, 0),
        "reentry_contracts": reentry_contracts,
        "reentry_delays_hours": state["reentry_delays_hours"],
        "action_fidelity_failures": state["action_fidelity_failures"],
        "barrier_transition_count": state["barrier_transition_count"],
        "attribution": rendered_attribution,
    }


def _maximum_drawdown(
    equities: Sequence[Decimal], *, initial_equity: Decimal
) -> Decimal:
    # Genesis equity is the first admissible peak.  Starting at the first
    # post-decision value silently drops genesis->cycle-1 losses and can even
    # reverse the relative drawdown ranking between arms.
    peak = initial_equity
    maximum = ZERO
    for equity in equities:
        peak = max(peak, equity)
        if peak > ZERO:
            maximum = max(maximum, (peak - equity) / peak)
    return maximum


def _baseline_maximum_drawdown(
    baseline_decisions: Sequence[Mapping[str, Any]],
) -> Decimal:
    values = [
        _d(
            row["portfolio_metrics"]["drawdown_fraction"],
            "BASELINE_DRAWDOWN_INVALID",
        )
        for row in baseline_decisions
    ]
    return max(values, default=ZERO)


def _core_hold_benchmark(
    source_config: Mapping[str, Any], terminal_context: Mapping[str, Any]
) -> dict[str, Any]:
    initial = source_config["initial_portfolio"]
    pnl = ZERO
    notional = ZERO
    by_symbol: dict[str, str] = {}
    marks = _mark_map(terminal_context)
    for row in initial["positions"]:
        symbol = str(row["symbol"])
        entry = _d(row["entry_price"], "SOURCE_INITIAL_POSITION_INVALID")
        quantity = _d(row["notional_usdt"], "SOURCE_INITIAL_POSITION_INVALID") / entry
        value = quantity * (marks[symbol] - entry)
        pnl += value
        notional += _d(row["notional_usdt"], "SOURCE_INITIAL_POSITION_INVALID")
        by_symbol[symbol] = canonical_decimal(value)
    return {
        "policy": "HOLD_EXACT_V1_EXOGENOUS_INITIAL_POSITIONS_TO_TERMINAL_NO_TRADES",
        "initial_notional_usdt": canonical_decimal(notional),
        "pnl_before_cost_usdt": canonical_decimal(pnl),
        "terminal_equity_usdt": canonical_decimal(
            _d(initial["initial_cash_usdt"], "SOURCE_INITIAL_EQUITY_INVALID") + pnl
        ),
        "by_symbol_pnl_usdt": by_symbol,
    }


def _decision_horizons(
    *, run_root: Path, arm_id: str, contexts: Mapping[int, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for cycle_index in range(1, 25):
        record = _load_run_object(
            run_root / "arms" / arm_id / "decisions" / f"cycle-{cycle_index:04d}.json",
            digest_field="record_digest",
        )
        for symbol in SYMBOLS:
            start = _d(contexts[cycle_index]["symbols"][symbol]["mark"], "SOURCE_MARK_INVALID")
            row = {
                "cycle_index": cycle_index,
                "symbol": symbol,
                "selected_action": record["selected_actions"][symbol],
                "forward_returns": {},
            }
            for horizon in (1, 4, 8, 24):
                target_index = cycle_index + horizon
                row["forward_returns"][f"step_{horizon}"] = (
                    None
                    if target_index > 25
                    else canonical_decimal(
                        _d(
                            contexts[target_index]["symbols"][symbol]["mark"],
                            "SOURCE_MARK_INVALID",
                        )
                        / start
                        - ONE
                    )
                )
            output.append(row)
    return output


def _action_horizon_summary(
    horizons: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    flat_or_exit = {
        ActionId.WAIT_WITH_REVIEW.value,
        ActionId.EXIT_WITH_REENTRY.value,
        ActionId.INVALIDATE_AND_EXIT.value,
    }
    summary: dict[str, Any] = {}
    for arm_id, rows in horizons.items():
        action_rows: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            action_rows.setdefault(str(row["selected_action"]), []).append(row)
        by_action: dict[str, Any] = {}
        for action_id, selected in sorted(action_rows.items()):
            rendered: dict[str, Any] = {"decision_symbol_count": len(selected)}
            for step in (1, 4, 8, 24):
                key = f"step_{step}"
                values = [
                    _d(row["forward_returns"][key], "FORWARD_RETURN_INVALID")
                    for row in selected
                    if row["forward_returns"][key] is not None
                ]
                rendered[key] = {
                    "available_count": len(values),
                    "positive_count": sum(value > ZERO for value in values),
                    "mean_underlying_return": (
                        None
                        if not values
                        else canonical_decimal(sum(values, ZERO) / Decimal(len(values)))
                    ),
                    "maximum_underlying_return": (
                        None if not values else canonical_decimal(max(values))
                    ),
                    "minimum_underlying_return": (
                        None if not values else canonical_decimal(min(values))
                    ),
                }
            by_action[action_id] = rendered
        flat_exit_24 = [
            _d(row["forward_returns"]["step_24"], "FORWARD_RETURN_INVALID")
            for row in rows
            if row["selected_action"] in flat_or_exit
            and row["forward_returns"]["step_24"] is not None
        ]
        positive = [value for value in flat_exit_24 if value > ZERO]
        summary[arm_id] = {
            "by_selected_action": by_action,
            "flat_or_exit_step_24_available_count": len(flat_exit_24),
            "flat_or_exit_positive_continuation_count_step_24": len(positive),
            "flat_or_exit_positive_underlying_return_sum_step_24": canonical_decimal(
                sum(positive, ZERO)
            ),
            "interpretation_boundary": (
                "UNDERLYING_FORWARD_RETURN_PROXY_NOT_COUNTERFACTUAL_PNL; "
                "ROWS_AND_HORIZONS_OVERLAP"
            ),
        }
    return summary


def _flat_duration_summary(
    *,
    run_root: Path,
    arms: Sequence[str],
    contexts: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for arm_id in arms:
        states = {
            index: _load_run_object(
                run_root / "arms" / arm_id / "states" / f"cycle-{index:04d}.json",
                digest_field="state_digest",
            )
            for index in range(1, 26)
        }
        by_symbol: dict[str, Any] = {}
        for symbol in SYMBOLS:
            longest = ZERO
            total = ZERO
            current = ZERO
            interval_count = 0
            for index in range(1, 25):
                state = states[index]
                exposed = any(
                    lot["instrument_id"] == symbol
                    and _d(lot["remaining_quantity"], "LOT_QUANTITY_INVALID") > ZERO
                    for lot in state["portfolio"]["lots"]
                )
                delta = _ts(contexts[index + 1]["decision_at"]) - _ts(
                    contexts[index]["decision_at"]
                )
                duration = Decimal(
                    delta.days * 86_400_000_000
                    + delta.seconds * 1_000_000
                    + delta.microseconds
                ) / Decimal("3600000000")
                if exposed:
                    current = ZERO
                else:
                    interval_count += 1
                    total += duration
                    current += duration
                    longest = max(longest, current)
            by_symbol[symbol] = {
                "flat_interval_count": interval_count,
                "total_flat_hours": canonical_decimal(total),
                "longest_flat_hours": canonical_decimal(longest),
            }
        output[arm_id] = by_symbol
    return output


def _problem_verdicts(
    candidate: Mapping[str, Mapping[str, Any]],
    action_horizons: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    deterministic = candidate["CURRENT_DETERMINISTIC_CONTINUOUS"]
    agent = candidate["CURRENT_SINGLE_STRATEGY_AGENT"]
    outputs: list[dict[str, Any]] = []

    def append(problem_id: str, verdict: str, evidence: str) -> None:
        outputs.append(
            {"problem_id": problem_id, "verdict": verdict, "evidence": evidence}
        )

    append(
        "K1_FIXED_FULL_TARGET_EXIT",
        "STRUCTURE_REMOVED_OUTCOME_UNRESOLVED",
        "The fixed full target is absent, but removing a mechanism does not prove continuation capture.",
    )
    missed = sum(
        int(row["flat_or_exit_positive_continuation_count_step_24"])
        for row in action_horizons.values()
    )
    append(
        "K2_CONTINUATION_AND_TRAILING_CAPTURE",
        "UNRESOLVED_ON_SEEN_V1" if missed else "DATA_INSUFFICIENT",
        f"Positive 24-step continuation proxies after WAIT/exit across current arms={missed}; action counts are not capture proof.",
    )
    contracts = sum(len(metrics["reentry_contracts"]) for metrics in candidate.values())
    append(
        "K3_EXIT_REENTRY_OBLIGATION",
        "PARTIALLY_RESOLVED" if contracts else "UNRESOLVED",
        f"Traceable reentry contracts={contracts}, but INVALIDATE_AND_EXIT creates no review obligation.",
    )
    append(
        "K4_STRATEGIC_STATE_RESET",
        "UNRESOLVED_SEMANTIC_LINEAGE",
        "Digest continuity proves byte-state succession, not stable hypothesis identity or explicit replacement.",
    )
    waits = deterministic["wait_decision_count"] + agent["wait_decision_count"]
    append(
        "K5_FLAT_AND_WAIT_OPPORTUNITY_COST",
        "UNRESOLVED_ON_SEEN_V1",
        f"WAIT reasons exist for {waits} decisions, but positive post-WAIT/exit continuation proxies={missed} show nonzero opportunity cost.",
    )
    append(
        "K6_FUNDING_AND_COST_COMPLETENESS",
        "DATA_INSUFFICIENT",
        "V1 lacks reconstructable position-level funding settlements; funding remains UNKNOWN and blocks cost-complete claims.",
    )
    fidelity = sum(len(metrics["action_fidelity_failures"]) for metrics in candidate.values())
    append(
        "K7_ACTION_FIDELITY",
        "PARTIALLY_RESOLVED" if fidelity == 0 else "UNRESOLVED",
        f"Selected-to-executed hard-veto mismatches={fidelity}; intent-to-obligation fidelity remains incomplete.",
    )
    append(
        "K8_PATH_AND_PORTFOLIO_COMPETITION",
        "PARTIALLY_RESOLVED",
        "Feasible actions and six-symbol ordering are traceable, but path lineage and realized path-capture comparison remain incomplete.",
    )
    return outputs


def evaluate_seen_v1_diagnostic(
    *,
    runtime_root: Path,
    run_id: str,
    artifact_root: Path,
) -> dict[str, Any]:
    """Open V1 recorded outcomes only after both candidate arms are terminal."""

    run_root = Path(runtime_root) / run_id
    manifest = _load_run_object(run_root / "manifest.json", digest_field="manifest_digest")
    receipt = _load_run_object(
        run_root / "candidate-terminal-receipt.json",
        digest_field="terminal_receipt_digest",
    )
    checkpoint = _load_run_object(run_root / "checkpoint.json")
    if (
        receipt.get("outcome_access_permitted_after_this_receipt") is not True
        or checkpoint.get("candidate_terminal_receipt") != receipt["terminal_receipt_digest"]
    ):
        raise SeenV1DiagnosticError("OUTCOME_ACCESS_BEFORE_CANDIDATE_TERMINAL")
    source_root = Path(manifest["source_root"])
    if legacy_tree_digest(source_root) != manifest["source_tree_digest_before"]:
        raise SeenV1DiagnosticError("SOURCE_BINDING_DRIFT")
    contexts = {
        index: _load_run_object(
            run_root / "contexts" / f"cycle-{index:04d}.json",
            digest_field="context_digest",
        )
        for index in range(1, 26)
    }
    baseline_state = _load_json_float(source_root / "state.json")
    baseline_metrics = baseline_state["portfolio"]["risk_state"]["metrics"]
    baseline_decisions = [
        _load_json_float(
            source_root / "cycles" / f"cycle-{index:04d}" / "decision.json"
        )
        for index in range(1, 25)
    ]
    baseline = {
        "arm_id": "V1_RECORDED_ACTUAL",
        "source_run_id": manifest["source_run_id"],
        "terminal_equity_usdt": canonical_decimal(
            _d(baseline_metrics["equity_usdt"], "BASELINE_METRIC_INVALID")
        ),
        "net_pnl_without_funding_usdt": canonical_decimal(
            _d(baseline_metrics["total_net_pnl_usdt"], "BASELINE_METRIC_INVALID")
        ),
        "realized_pnl_before_cost_usdt": canonical_decimal(
            _d(baseline_metrics["realized_pnl_usdt"], "BASELINE_METRIC_INVALID")
        ),
        "unrealized_pnl_usdt": canonical_decimal(
            _d(baseline_metrics["unrealized_pnl_usdt"], "BASELINE_METRIC_INVALID")
        ),
        "fees_usdt": canonical_decimal(
            _d(baseline_metrics["fees_paid_usdt"], "BASELINE_METRIC_INVALID")
        ),
        "funding_usdt": None,
        "funding_status": baseline_metrics["funding_accrual_status"],
        "maximum_drawdown_fraction": canonical_decimal(
            _baseline_maximum_drawdown(baseline_decisions)
        ),
        "closed_trade_count": baseline_metrics["closed_trade_count"],
        "win_rate": _canonical_source_value(baseline_metrics["win_rate"]),
        "profit_factor": _canonical_source_value(baseline_metrics["profit_factor"]),
        "total_r_multiple": _canonical_source_value(baseline_metrics["total_r_multiple"]),
        "attribution": _canonical_source_value(baseline_metrics["attribution"]),
        "decision_count": len(baseline_decisions),
        "advertised_duration_hours": 72,
        "observed_duration_hours_approx": "25.60",
    }
    candidate = {
        arm: _candidate_terminal_metrics(
            run_root=run_root, arm_id=arm, terminal_context=contexts[25]
        )
        for arm in manifest["arms"]
    }
    benchmark = _core_hold_benchmark(manifest["source_config"], contexts[25])
    for metrics in candidate.values():
        metrics["opportunity_difference_vs_core_hold_usdt"] = canonical_decimal(
            _d(metrics["net_pnl_without_funding_usdt"], "CANDIDATE_METRIC_INVALID")
            - _d(benchmark["pnl_before_cost_usdt"], "BENCHMARK_INVALID")
        )
    baseline["opportunity_difference_vs_core_hold_usdt"] = canonical_decimal(
        _d(baseline["net_pnl_without_funding_usdt"], "BASELINE_METRIC_INVALID")
        - _d(benchmark["pnl_before_cost_usdt"], "BENCHMARK_INVALID")
    )
    horizons = {
        arm: _decision_horizons(run_root=run_root, arm_id=arm, contexts=contexts)
        for arm in manifest["arms"]
    }
    action_horizons = _action_horizon_summary(horizons)
    flat_durations = _flat_duration_summary(
        run_root=run_root, arms=manifest["arms"], contexts=contexts
    )
    verdicts = _problem_verdicts(candidate, action_horizons)
    net_values = {
        "V1_RECORDED_ACTUAL": _d(
            baseline["net_pnl_without_funding_usdt"], "BASELINE_METRIC_INVALID"
        ),
        **{
            arm: _d(metrics["net_pnl_without_funding_usdt"], "CANDIDATE_METRIC_INVALID")
            for arm, metrics in candidate.items()
        },
    }
    descriptive_leader = max(net_values, key=net_values.get)
    result = {
        "schema_id": "seen_v1_diagnostic_raw_result",
        "schema_version": "1.1.0",
        "run_id": run_id,
        "evaluated_at": _iso(datetime.now(UTC)),
        "evidence_class": EVIDENCE_CLASS,
        "manifest_digest": manifest["manifest_digest"],
        "candidate_terminal_receipt_digest": receipt["terminal_receipt_digest"],
        "baseline": baseline,
        "candidate_arms": candidate,
        "core_hold_benchmark": benchmark,
        "decision_horizons": horizons,
        "action_horizon_summary": action_horizons,
        "flat_duration_summary": flat_durations,
        "known_problem_verdicts": verdicts,
        "new_problem_verdicts": [
            {
                "problem_id": "N1_SKIPPED_INTERMEDIATE_CLOSED_BARS",
                "verdict": "RESOLVED_IN_CANDIDATE_REPLAYER",
                "source_v1_actual_fill_impact": "NO_CHANGE_ON_THIS_SOURCE",
                "evidence": "12 skipped symbol-bars were audited; candidate event chains consume every newly closed 1h bar in strict order.",
            },
            {
                "problem_id": "N2_EXOGENOUS_AND_STRATEGY_ATTRIBUTION_CONFOUNDING",
                "verdict": "RESOLVED_IN_EVALUATION",
                "evidence": "Total, EXOGENOUS, and STRATEGY results are reported separately for every arm.",
            },
        ],
        "descriptive_net_leader_without_funding": descriptive_leader,
        "terminal_verdict": "SEEN_DIAGNOSTIC_COMPLETE_NOT_BLIND_NOT_COST_COMPLETE",
        "claims_forbidden": [
            "BLIND_BACKTEST",
            "OUT_OF_SAMPLE_VALIDATION",
            "PREDICTIVE_VALIDITY_PROVEN",
            "PROFITABILITY_PROVEN",
            "PRODUCTION_READY",
            "LIVE_TRADING_AUTHORIZED",
        ],
        "recorded_v1_decisions_opened_after_candidate_terminal": True,
        "recorded_v1_outcomes_opened_after_candidate_terminal": True,
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXECUTION_AUTHORITY,
        "executable": False,
    }
    result = self_digest(result, "result_digest")
    output_root = Path(artifact_root) / run_id
    output_root.mkdir(parents=True, exist_ok=False)
    write_once_json(output_root / "raw-result.json", result)
    raw_records = {
        arm: [
            _load_run_object(
                run_root / "arms" / arm / "decisions" / f"cycle-{index:04d}.json",
                digest_field="record_digest",
            )
            for index in range(1, 25)
        ]
        for arm in manifest["arms"]
    }
    decisions_artifact = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_candidate_raw_decisions",
            "run_id": run_id,
            "arms": raw_records,
        },
        "artifact_digest",
    )
    write_once_json(output_root / "candidate-raw-decisions.json", decisions_artifact)
    artifact_manifest = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_artifact_manifest",
            "run_id": run_id,
            "files": [
                {
                    "path": "raw-result.json",
                    "physical_sha256": sha256_file(output_root / "raw-result.json"),
                },
                {
                    "path": "candidate-raw-decisions.json",
                    "physical_sha256": sha256_file(
                        output_root / "candidate-raw-decisions.json"
                    ),
                },
            ],
            "result_digest": result["result_digest"],
        },
        "artifact_manifest_digest",
    )
    write_once_json(output_root / "artifact-manifest.json", artifact_manifest)
    completion = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_evaluation_completion",
            "run_id": run_id,
            "result_digest": result["result_digest"],
            "artifact_manifest_digest": artifact_manifest[
                "artifact_manifest_digest"
            ],
            "source_tree_digest_after_evaluation": legacy_tree_digest(source_root),
        },
        "completion_digest",
    )
    write_once_json(run_root / "evaluation-completion.json", completion)
    checkpoint["status"] = "EVALUATED_SEEN_DIAGNOSTIC_COMPLETE"
    checkpoint["recorded_v1_decisions_opened"] = True
    checkpoint["recorded_v1_outcomes_opened"] = True
    checkpoint["result_digest"] = result["result_digest"]
    _write_atomic_json(run_root / "checkpoint.json", checkpoint)
    return result


def audit_seen_v1_diagnostic(
    *,
    runtime_root: Path,
    run_id: str,
    artifact_root: Path,
) -> dict[str, Any]:
    """Write a non-destructive audit successor for an immutable raw result."""

    run_root = Path(runtime_root) / run_id
    output_root = Path(artifact_root) / run_id
    audit_path = output_root / "audit-result.v1.json"
    if audit_path.exists():
        audit = _load_run_object(audit_path, digest_field="audit_digest")
        audit_manifest = _load_run_object(
            output_root / "audit-manifest.v1.json",
            digest_field="audit_manifest_digest",
        )
        if audit_manifest["audit_digest"] != audit["audit_digest"]:
            raise SeenV1DiagnosticError("AUDIT_MANIFEST_MISMATCH")
        return audit

    manifest = _load_run_object(run_root / "manifest.json", digest_field="manifest_digest")
    receipt = _load_run_object(
        run_root / "candidate-terminal-receipt.json",
        digest_field="terminal_receipt_digest",
    )
    completion = _load_run_object(
        run_root / "evaluation-completion.json", digest_field="completion_digest"
    )
    raw = _load_run_object(output_root / "raw-result.json", digest_field="result_digest")
    raw_manifest = _load_run_object(
        output_root / "artifact-manifest.json",
        digest_field="artifact_manifest_digest",
    )
    if (
        raw["manifest_digest"] != manifest["manifest_digest"]
        or raw["candidate_terminal_receipt_digest"]
        != receipt["terminal_receipt_digest"]
        or completion["result_digest"] != raw["result_digest"]
        or raw_manifest["result_digest"] != raw["result_digest"]
    ):
        raise SeenV1DiagnosticError("RAW_RESULT_BINDING_MISMATCH")
    for row in raw_manifest["files"]:
        if sha256_file(output_root / row["path"]) != row["physical_sha256"]:
            raise SeenV1DiagnosticError("RAW_ARTIFACT_PHYSICAL_DIGEST_MISMATCH")
    source_root = Path(manifest["source_root"])
    if legacy_tree_digest(source_root) != manifest["source_tree_digest_before"]:
        raise SeenV1DiagnosticError("SOURCE_BINDING_DRIFT")

    contexts = {
        index: _load_run_object(
            run_root / "contexts" / f"cycle-{index:04d}.json",
            digest_field="context_digest",
        )
        for index in range(1, 26)
    }
    baseline_decisions = [
        _load_json_float(source_root / "cycles" / f"cycle-{index:04d}" / "decision.json")
        for index in range(1, 25)
    ]
    corrected_candidate = {
        arm: _candidate_terminal_metrics(
            run_root=run_root, arm_id=arm, terminal_context=contexts[25]
        )
        for arm in manifest["arms"]
    }
    horizons = {
        arm: _decision_horizons(run_root=run_root, arm_id=arm, contexts=contexts)
        for arm in manifest["arms"]
    }
    action_horizons = _action_horizon_summary(horizons)
    flat_durations = _flat_duration_summary(
        run_root=run_root, arms=manifest["arms"], contexts=contexts
    )

    raw_drawdown = {
        arm: raw["candidate_arms"][arm]["maximum_drawdown_fraction"]
        for arm in manifest["arms"]
    }
    corrected_drawdown = {
        arm: corrected_candidate[arm]["maximum_drawdown_fraction"]
        for arm in manifest["arms"]
    }
    raw_ranking = sorted(raw_drawdown, key=lambda arm: _d(raw_drawdown[arm], "DRAWDOWN_INVALID"))
    corrected_ranking = sorted(
        corrected_drawdown,
        key=lambda arm: _d(corrected_drawdown[arm], "DRAWDOWN_INVALID"),
    )

    request_cycles = 0
    request_items = 0
    usage_totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "reasoning_output_tokens": 0,
        "total_tokens": 0,
    }
    output_over_request_count = 0
    maximum_output_tokens = 0
    latencies: list[int] = []
    for cycle_index in range(1, 25):
        agent_output = _load_json_float(
            run_root
            / "arms"
            / "CURRENT_SINGLE_STRATEGY_AGENT"
            / "raw"
            / f"cycle-{cycle_index:04d}"
            / "agent-output.json"
        )
        requested = agent_output.get("requested_features", [])
        if requested:
            request_cycles += 1
            request_items += len(requested)
        record = _load_run_object(
            run_root
            / "arms"
            / "CURRENT_SINGLE_STRATEGY_AGENT"
            / "decisions"
            / f"cycle-{cycle_index:04d}.json",
            digest_field="record_digest",
        )
        receipt_row = record["agent_receipt"]
        usage = receipt_row.get("usage") or {}
        for key in usage_totals:
            usage_totals[key] += int(usage.get(key, 0))
        output_tokens = int(usage.get("output_tokens", 0))
        maximum_output_tokens = max(maximum_output_tokens, output_tokens)
        output_over_request_count += output_tokens > 4000
        latencies.append(int(receipt_row["latency_ms"]))

    verdicts = _problem_verdicts(corrected_candidate, action_horizons)
    audit = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_audit_result",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "audited_at": _iso(datetime.now(UTC)),
            "raw_result_digest": raw["result_digest"],
            "raw_artifact_manifest_digest": raw_manifest[
                "artifact_manifest_digest"
            ],
            "source_tree_digest_verified": manifest["source_tree_digest_before"],
            "corrections": {
                "maximum_drawdown": {
                    "baseline_fraction": canonical_decimal(
                        _baseline_maximum_drawdown(baseline_decisions)
                    ),
                    "raw_candidate_fraction": raw_drawdown,
                    "corrected_candidate_fraction": corrected_drawdown,
                    "raw_candidate_low_to_high_ranking": raw_ranking,
                    "corrected_candidate_low_to_high_ranking": corrected_ranking,
                    "root_cause": "GENESIS_EQUITY_OMITTED_FROM_CANDIDATE_PEAK",
                },
                "known_problem_verdicts": verdicts,
            },
            "action_horizon_summary": action_horizons,
            "flat_duration_summary": flat_durations,
            "state_semantic_audit": {
                "digest_chain_complete": True,
                "stable_hypothesis_identity_present": False,
                "explicit_hypothesis_replacement_present": False,
                "verdict": "BYTE_CONTINUITY_PROVEN_SEMANTIC_CONTINUITY_UNPROVEN",
            },
            "feature_request_audit": {
                "cycles_with_requests": request_cycles,
                "requested_item_count": request_items,
                "next_cycle_fulfillment_receipt_count": 0,
                "verdict": "REQUESTS_RECORDED_NOT_CONSUMED_AS_STATEFUL_INPUT",
            },
            "strategy_agent_transport_audit": {
                "call_count": 24,
                "requested_output_token_limit": 4000,
                "calls_reporting_output_tokens_above_requested_limit": output_over_request_count,
                "maximum_reported_output_tokens": maximum_output_tokens,
                "usage_totals": usage_totals,
                "mean_latency_ms": sum(latencies) // len(latencies),
                "maximum_latency_ms": max(latencies),
                "served_model_attestation": None,
                "evidence_boundary": "PRACTICAL_NOT_STRICT_TOKEN_OR_SERVED_MODEL_ATTESTED",
            },
            "market_result_conclusion": {
                "current_agent_policy_supported_over_v1": False,
                "current_agent_policy_supported_over_core_hold": False,
                "current_agent_net_advantage_vs_deterministic_usdt": canonical_decimal(
                    _d(
                        raw["candidate_arms"]["CURRENT_SINGLE_STRATEGY_AGENT"][
                            "net_pnl_without_funding_usdt"
                        ],
                        "CANDIDATE_METRIC_INVALID",
                    )
                    - _d(
                        raw["candidate_arms"]["CURRENT_DETERMINISTIC_CONTINUOUS"][
                            "net_pnl_without_funding_usdt"
                        ],
                        "CANDIDATE_METRIC_INVALID",
                    )
                ),
                "funding_cost_complete": False,
            },
            "terminal_verdict": "SEEN_DIAGNOSTIC_AUDITED_CURRENT_POLICY_NOT_SUPPORTED",
            "claims_forbidden": raw["claims_forbidden"],
            "original_raw_result_unchanged": True,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXECUTION_AUTHORITY,
            "executable": False,
        },
        "audit_digest",
    )
    write_once_json(audit_path, audit)
    audit_manifest = self_digest(
        {
            "schema_id": "seen_v1_diagnostic_audit_manifest",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "audit_result_path": audit_path.name,
            "audit_result_physical_sha256": sha256_file(audit_path),
            "audit_digest": audit["audit_digest"],
            "raw_result_physical_sha256": sha256_file(output_root / "raw-result.json"),
            "raw_result_digest": raw["result_digest"],
        },
        "audit_manifest_digest",
    )
    write_once_json(output_root / "audit-manifest.v1.json", audit_manifest)
    return audit


__all__ = [
    "EVIDENCE_CLASS",
    "EXECUTION_AUTHORITY",
    "SYSTEM_MODE",
    "SYMBOLS",
    "SeenV1DiagnosticError",
    "candidate_rows",
    "decision_observations",
    "deterministic_action",
    "initial_candidate_state",
    "normalize_source_cycle",
    "prepare_seen_v1_diagnostic",
    "process_new_closed_bars",
    "run_candidate_cycle",
    "run_seen_v1_candidates",
    "evaluate_seen_v1_diagnostic",
    "audit_seen_v1_diagnostic",
    "strategy_agent_packet",
    "validate_strategy_agent_output",
    "verify_closed_bar_immutability",
]
