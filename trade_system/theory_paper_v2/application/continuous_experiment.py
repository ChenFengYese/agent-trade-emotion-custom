"""Minimal stateful offline market-research experiment.

This is intentionally one vertical slice rather than another Agent platform.
It reuses the existing public data collector, action vocabulary, risk value,
offline portfolio ledger, content store, and append-only event store.  Only the
qualitative choice inside the deterministic feasible set is delegated to one
tool-free Strategy Agent.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, localcontext
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from ..domain.action_discrimination.engine import geometry_document, market_measurements
from ..domain.action_discrimination.model import ACTION_BY_ID, ActionId
from ..domain.common import EXTERNAL_EXECUTION_AUTHORITY, SYSTEM_MODE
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
from ..domain.position import EpisodeRiskBudget, LotRole
from ..domain.reentry import (
    EligibilityVerdict,
    ReentryContract,
    ReentryEvaluation,
    ReentryStatus,
    open_reentry_contract,
    reduce_reentry,
)
from ..domain.strategic import ExposureStatus, StrategicStatus
from ..infrastructure.content_store import ContentAddressedStore
from ..infrastructure.event_store import (
    AggregatePrecondition,
    AggregateUpdate,
    E0CommitPlan,
    EventDraft,
    FileUnitOfWork,
)
from ..infrastructure.fresh_market.binance_usdm import (
    BinanceUsdmCollectionError,
    BinanceUsdmFreshCollector,
)
from ..infrastructure.fresh_market.okx_public import (
    OkxPublicCollectionError,
    OkxPublicFreshCollector,
)
from ..infrastructure.fresh_market.model import NormalizedHourlyBar, QualityStatus
from ..infrastructure.fresh_market.quality import (
    BINANCE_PROVIDER_ID,
    OKX_PROVIDER_ID,
    prepare_fresh_market_dataset,
)
from ..infrastructure.generative_topology import CodexExecGenerativeTransport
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
from .generative_topology_run import ModelAttemptStatus, ModelCallRequest


ARM_IDS = ("STATIC_V1", "DETERMINISTIC_CONTINUOUS", "SINGLE_STRATEGY_AGENT")
PATH_IDS = ("PRIMARY", "ALTERNATIVE", "NULL")
HOUR_MS = 3_600_000
ZERO = Decimal("0")
ONE = Decimal("1")


class ContinuousExperimentError(ValueError):
    """A frozen continuous-experiment contract or phase boundary failed."""


@dataclass(frozen=True, slots=True)
class FeatureRequest:
    feature_id: str
    timeframe: str
    parameters: tuple[tuple[str, str], ...]
    input_ref: str

    def __post_init__(self) -> None:
        if (
            not self.feature_id
            or not self.timeframe
            or not self.input_ref
            or tuple(sorted(self.parameters)) != self.parameters
        ):
            raise ContinuousExperimentError("FEATURE_REQUEST_INVALID")


@dataclass(frozen=True, slots=True)
class FeatureObservation:
    observation_id: str
    feature_id: str
    status: str
    available_at: str
    value: Mapping[str, str] | None
    unit: str | None
    formula_version: str
    source_bar_ids: tuple[str, ...]
    input_digest: str
    limitation: str

    def document(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class FrozenContinuousRun:
    run_id: str
    run_root: Path
    manifest_path: Path
    manifest_digest: str
    first_decision_at: str
    last_decision_at: str
    decision_count: int


def _decimal(value: Any, code: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise ContinuousExperimentError(code)
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ContinuousExperimentError(code) from exc
    if not result.is_finite():
        raise ContinuousExperimentError(code)
    return result


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ContinuousExperimentError("CLOCK_TIME_INVALID")
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ContinuousExperimentError("CLOCK_TIME_INVALID")
    try:
        result = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ContinuousExperimentError("CLOCK_TIME_INVALID") from exc
    if result.utcoffset() != timedelta(0):
        raise ContinuousExperimentError("CLOCK_TIME_INVALID")
    return result


def _json_value(raw: bytes) -> Any:
    def reject_float(_: str) -> None:
        raise ContinuousExperimentError("BINARY_FLOAT_FORBIDDEN")

    def reject_constant(_: str) -> None:
        raise ContinuousExperimentError("NONFINITE_NUMBER_FORBIDDEN")

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ContinuousExperimentError("JSON_DUPLICATE_KEY")
            result[key] = value
        return result

    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique,
            parse_float=reject_float,
            parse_constant=reject_constant,
        )
    except ContinuousExperimentError:
        raise
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ContinuousExperimentError("JSON_INVALID") from exc


def _write_once_bytes(path: Path, payload: bytes) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not target.is_file() or target.read_bytes() != payload:
            raise ContinuousExperimentError(f"WRITE_ONCE_CONFLICT:{target}")
        return "EXISTING_IDENTICAL"
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return "CREATED"


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _bar_document(bar: NormalizedHourlyBar) -> dict[str, Any]:
    return bar.to_dict()


def _instrument_rules(
    exchange_raw: bytes, *, provider_id: str
) -> dict[str, str]:
    root = _json_value(exchange_raw)
    if not isinstance(root, dict):
        raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
    if provider_id == OKX_PROVIDER_ID:
        if (
            root.get("code") != "0"
            or root.get("msg") != ""
            or not isinstance(root.get("data"), list)
        ):
            raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
        matches = [
            row
            for row in root["data"]
            if isinstance(row, dict)
            and row.get("instId") == "BTC-USDT-SWAP"
        ]
        if len(matches) != 1:
            raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
        tick = _decimal(
            matches[0].get("tickSz"), "INSTRUMENT_TICK_INVALID"
        )
        lot_step = _decimal(
            matches[0].get("lotSz"), "INSTRUMENT_STEP_INVALID"
        )
        contract_value = _decimal(
            matches[0].get("ctVal"), "INSTRUMENT_CONTRACT_INVALID"
        )
        if tick <= ZERO or lot_step <= ZERO or contract_value <= ZERO:
            raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
        return {
            "price_tick": canonical_decimal(tick),
            # OfflineLot stores BTC base quantity; OKX lotSz is contracts.
            "quantity_step": canonical_decimal(lot_step * contract_value),
            "contract_multiplier": "1",
            "source_quantity_unit": "CONTRACTS",
            "source_lot_step_contracts": canonical_decimal(lot_step),
            "source_contract_value_btc": canonical_decimal(contract_value),
        }
    if provider_id != BINANCE_PROVIDER_ID or not isinstance(
        root.get("symbols"), list
    ):
        raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
    matches = [
        row
        for row in root["symbols"]
        if isinstance(row, dict) and row.get("symbol") == "BTCUSDT"
    ]
    if len(matches) != 1 or not isinstance(matches[0].get("filters"), list):
        raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
    filters = {
        row.get("filterType"): row
        for row in matches[0]["filters"]
        if isinstance(row, dict)
    }
    price = filters.get("PRICE_FILTER")
    lot = filters.get("LOT_SIZE")
    if not isinstance(price, dict) or not isinstance(lot, dict):
        raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
    tick = _decimal(price.get("tickSize"), "INSTRUMENT_TICK_INVALID")
    step = _decimal(lot.get("stepSize"), "INSTRUMENT_STEP_INVALID")
    if tick <= ZERO or step <= ZERO:
        raise ContinuousExperimentError("INSTRUMENT_RULES_INVALID")
    return {
        "price_tick": canonical_decimal(tick),
        "quantity_step": canonical_decimal(step),
        "contract_multiplier": "1",
    }


def _funding_events(
    raw: bytes,
    *,
    first_ms: int,
    last_ms: int,
    provider_id: str,
    bars: Sequence[NormalizedHourlyBar],
) -> list[dict[str, Any]]:
    root = _json_value(raw)
    if provider_id == BINANCE_PROVIDER_ID:
        if not isinstance(root, list):
            raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
        rows = root
    elif provider_id == OKX_PROVIDER_ID:
        if (
            not isinstance(root, dict)
            or root.get("code") != "0"
            or root.get("msg") != ""
            or not isinstance(root.get("data"), list)
        ):
            raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
        rows = root["data"]
    else:
        raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
    events: list[dict[str, Any]] = []
    seen: set[int] = set()
    for row in rows:
        expected_instrument = (
            row.get("symbol") == "BTCUSDT"
            if isinstance(row, dict) and provider_id == BINANCE_PROVIDER_ID
            else isinstance(row, dict)
            and row.get("instId") == "BTC-USDT-SWAP"
        )
        if not isinstance(row, dict) or not expected_instrument:
            raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
        raw_funding_time = row.get("fundingTime")
        if provider_id == OKX_PROVIDER_ID:
            if not isinstance(raw_funding_time, str):
                raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
            try:
                funding_time = int(raw_funding_time)
            except ValueError as exc:
                raise ContinuousExperimentError(
                    "FUNDING_HISTORY_INVALID"
                ) from exc
        else:
            funding_time = raw_funding_time
            if not isinstance(funding_time, int) or isinstance(
                funding_time, bool
            ):
                raise ContinuousExperimentError("FUNDING_HISTORY_INVALID")
        if funding_time in seen:
            raise ContinuousExperimentError("FUNDING_HISTORY_DUPLICATE")
        seen.add(funding_time)
        if funding_time < first_ms or funding_time > last_ms:
            continue
        if provider_id == BINANCE_PROVIDER_ID:
            rate = _decimal(row.get("fundingRate"), "FUNDING_RATE_INVALID")
            mark = _decimal(row.get("markPrice"), "FUNDING_MARK_INVALID")
            rate_basis = "PROVIDER_FUNDING_RATE"
            mark_basis = "PROVIDER_SETTLEMENT_MARK_PRICE"
        else:
            rate = _decimal(row.get("realizedRate"), "FUNDING_RATE_INVALID")
            preceding = [
                bar for bar in bars if bar.close_time_ms < funding_time
            ]
            if not preceding:
                raise ContinuousExperimentError("FUNDING_MARK_PROXY_MISSING")
            mark = _decimal(
                preceding[-1].close, "FUNDING_MARK_INVALID"
            )
            rate_basis = "PROVIDER_REALIZED_RATE"
            mark_basis = (
                "TRADE_CANDLE_CLOSE_IMMEDIATELY_BEFORE_SETTLEMENT_PROXY"
            )
        if mark <= ZERO:
            raise ContinuousExperimentError("FUNDING_MARK_INVALID")
        payload = {
            "event_id": f"BTCUSDT-funding-{funding_time}",
            "funding_time_ms": funding_time,
            "funding_time": _timestamp(datetime.fromtimestamp(funding_time / 1000, UTC)),
            "available_at": _timestamp(
                datetime.fromtimestamp((funding_time + 1) / 1000, UTC)
            ),
            "funding_rate": canonical_decimal(rate),
            "mark_price": canonical_decimal(mark),
            "funding_rate_basis": rate_basis,
            "mark_price_basis": mark_basis,
            "availability_basis": "DERIVED_PROVIDER_SETTLEMENT_PROTOCOL",
            "decision_contemporaneous_status": "UNKNOWN",
        }
        payload["event_digest"] = canonical_digest(payload)
        events.append(payload)
    events.sort(key=lambda item: item["funding_time_ms"])
    return events


def _funding_request_document(capture: Any) -> dict[str, Any]:
    return capture.to_dict()


def _selected_indices(
    bars: Sequence[NormalizedHourlyBar], config: Mapping[str, Any]
) -> tuple[int, ...]:
    dataset = config["dataset"]
    boundary = _parse_timestamp(dataset["prior_freeze_last_close_exclusive"])
    boundary_ms = int(boundary.timestamp() * 1000)
    warmup = int(dataset["minimum_visible_history_bars"])
    count = int(dataset["decision_count"])
    horizons = tuple(int(value) for value in dataset["outcome_horizons_hours"])
    maximum_horizon = max(horizons)
    eligible = [
        index
        for index, bar in enumerate(bars)
        if index + 1 >= warmup
        and bar.close_time_ms > boundary_ms
        and index + maximum_horizon < len(bars)
    ]
    if len(eligible) < count:
        raise ContinuousExperimentError(
            "INSUFFICIENT_POST_PRIOR_FREEZE_CONTIGUOUS_WINDOW"
        )
    selected = tuple(eligible[:count])
    if any(right != left + 1 for left, right in zip(selected, selected[1:])):
        raise ContinuousExperimentError("PIT_WINDOW_NOT_CONTIGUOUS")
    if any(
        bars[right].open_time_ms - bars[left].open_time_ms != HOUR_MS
        for left, right in zip(selected, selected[1:])
    ):
        raise ContinuousExperimentError("PIT_WINDOW_NOT_CONTIGUOUS")
    return selected


def freeze_continuous_experiment(
    *,
    config_path: Path,
    runtime_root: Path,
    collector: BinanceUsdmFreshCollector | OkxPublicFreshCollector | None = None,
) -> FrozenContinuousRun:
    """Freeze public data and a post-prior-freeze decision window.

    The full outcome-bearing dataset is written here but is never passed to the
    Strategy Agent.  Decision contexts are materialized later from a strict
    ``available_at <= decision_at`` prefix.
    """

    config = load_json_strict(Path(config_path))
    if (
        config.get("schema_id") != "theory_paper_v2_continuous_p0_contract"
        or config.get("system_mode") != SYSTEM_MODE
        or config.get("external_execution_authority")
        != EXTERNAL_EXECUTION_AUTHORITY
        or config.get("executable") is not False
    ):
        raise ContinuousExperimentError("CONTINUOUS_CONTRACT_INVALID")
    if tuple(item.get("arm_id") for item in config.get("arms", [])) != ARM_IDS:
        raise ContinuousExperimentError("CONTINUOUS_ARMS_INVALID")
    configured_provider = config["dataset"].get("provider")
    expected_provider_ids = {
        "BINANCE_USDM_PUBLIC": BINANCE_PROVIDER_ID,
        "OKX_OFFICIAL_PUBLIC": OKX_PROVIDER_ID,
    }
    expected_provider_id = expected_provider_ids.get(configured_provider)
    if expected_provider_id is None:
        raise ContinuousExperimentError("PUBLIC_DATA_PROVIDER_INVALID")
    if collector is not None:
        source = collector
    elif configured_provider == "BINANCE_USDM_PUBLIC":
        source = BinanceUsdmFreshCollector()
    else:
        source = OkxPublicFreshCollector()
    config_digest = canonical_digest(config)
    try:
        responses = source.collect(
            requested_closed_bar_count=int(
                config["dataset"]["requested_closed_bar_count"]
            )
        )
    except (BinanceUsdmCollectionError, OkxPublicCollectionError) as exc:
        raise ContinuousExperimentError(str(exc)) from exc
    prepared = prepare_fresh_market_dataset(
        responses, experiment_contract_digest=config_digest
    )
    if (
        prepared.provider_id != expected_provider_id
        or prepared.experiment_contract_digest != config_digest
        or prepared.quality.overall_status is not QualityStatus.PASS
        or prepared.replay_admissibility.status is not QualityStatus.PASS
    ):
        raise ContinuousExperimentError("PUBLIC_DATA_QUALITY_HARD_FAIL")
    bars = prepared.bars
    indices = _selected_indices(bars, config)
    maximum_horizon = max(int(value) for value in config["dataset"]["outcome_horizons_hours"])
    first_decision = bars[indices[0]].available_at
    # All arms are flat before genesis. Funding before the first decision has
    # exactly zero portfolio effect and may lack an in-bundle preceding mark.
    first_funding_ms = int(first_decision.timestamp() * 1000)
    last_raw_ms = bars[indices[-1] + maximum_horizon].close_time_ms
    try:
        funding_capture, funding_raw = source.collect_funding_history(
            start_time_ms=first_funding_ms,
            end_time_ms=last_raw_ms,
        )
    except (BinanceUsdmCollectionError, OkxPublicCollectionError) as exc:
        raise ContinuousExperimentError(str(exc)) from exc
    funding = _funding_events(
        funding_raw,
        first_ms=first_funding_ms,
        last_ms=last_raw_ms,
        provider_id=prepared.provider_id,
        bars=bars,
    )
    exchange_raw = responses.raw_body_by_request_id[responses.exchange_info.request_id]
    rules = _instrument_rules(
        exchange_raw, provider_id=prepared.provider_id
    )
    funding_cost_quality = (
        "OBSERVED_RATE_AND_PROVIDER_MARK_PRICE"
        if prepared.provider_id == BINANCE_PROVIDER_ID
        else (
            "OBSERVED_REALIZED_RATE_WITH_TRADE_CANDLE_CLOSE_MARK_PROXY_"
            "NOT_COST_COMPLETE"
        )
    )
    configured_funding_quality = config["financial_contract"].get(
        "funding_cost_quality"
    )
    if (
        configured_funding_quality is not None
        and configured_funding_quality != funding_cost_quality
    ):
        raise ContinuousExperimentError("FUNDING_COST_QUALITY_MISMATCH")
    last_decision = bars[indices[-1]].available_at
    run_id = (
        "continuous-p0-btcusdt-"
        f"{first_decision.strftime('%Y%m%dT%H%M%SZ')}-"
        f"{last_decision.strftime('%Y%m%dT%H%M%SZ')}"
    )
    run_root = Path(runtime_root).expanduser().resolve() / run_id
    raw_map = responses.raw_body_by_request_id
    for capture in (responses.server_time, responses.exchange_info, responses.klines):
        _write_once_bytes(
            run_root / "raw" / f"{capture.request_id}.json",
            raw_map[capture.request_id],
        )
        write_once_json(
            run_root / "frozen" / "requests" / f"{capture.request_id}.json",
            capture.to_dict(),
        )
    _write_once_bytes(
        run_root / "raw" / f"{funding_capture.request_id}.json", funding_raw
    )
    write_once_json(
        run_root / "frozen" / "requests" / f"{funding_capture.request_id}.json",
        _funding_request_document(funding_capture),
    )
    write_once_json(run_root / "frozen" / "config.json", config)
    dataset_document = {
        "schema_id": "continuous_p0_market_dataset",
        "schema_version": "1.1.0",
        "provider": prepared.provider_id,
        "symbol": prepared.symbol,
        "interval": prepared.interval,
        "server_time_ms": prepared.server_time_ms,
        "bars": [_bar_document(bar) for bar in bars],
        "derived_4h_bars": [item.to_dict() for item in prepared.derived_4h_bars],
        "derived_1d_bars": [item.to_dict() for item in prepared.derived_1d_bars],
        "funding_events": funding,
        "funding_cost_quality": funding_cost_quality,
        "instrument_rules": rules,
        "quality_receipt": prepared.quality.to_dict(),
        "replay_admissibility_receipt": prepared.replay_admissibility.to_dict(),
        "selected_decision_indices": list(indices),
        "outcome_horizons_hours": list(config["dataset"]["outcome_horizons_hours"]),
        "outcome_visibility_during_decision_phase": "SEALED_NOT_IN_AGENT_PACKET",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }
    dataset_document = self_digest(dataset_document, "dataset_digest")
    write_once_json(
        run_root / "frozen" / "market_dataset.json", dataset_document
    )
    manifest = {
        "schema_id": "continuous_p0_manifest",
        "schema_version": "1.0.0",
        "run_id": run_id,
        "experiment_id": config["experiment_id"],
        "evidence_class": config["evidence_class"],
        "config_digest": config_digest,
        "dataset_digest": dataset_document["dataset_digest"],
        "dataset_quality_digest": prepared.quality.receipt_digest,
        "funding_cost_quality": funding_cost_quality,
        "historical_replay_admissibility_digest": (
            prepared.replay_admissibility.receipt_digest
        ),
        "request_record_digests": [
            responses.server_time.record_digest,
            responses.exchange_info.record_digest,
            responses.klines.record_digest,
            funding_capture.record_digest,
        ],
        "raw_body_sha256": [
            responses.server_time.raw_body_sha256,
            responses.exchange_info.raw_body_sha256,
            responses.klines.raw_body_sha256,
            funding_capture.raw_body_sha256,
        ],
        "selected_decision_indices": list(indices),
        "selected_decision_bar_ids": [bars[index].bar_id for index in indices],
        "first_decision_at": _timestamp(first_decision),
        "last_decision_at": _timestamp(last_decision),
        "maximum_outcome_available_at": _timestamp(
            bars[indices[-1] + maximum_horizon].available_at
        ),
        "decision_count": len(indices),
        "agent_outcome_access": False,
        "decision_phase_status": "NOT_STARTED",
        "evaluation_phase_status": "BLOCKED_UNTIL_TERMINAL_RECEIPT",
        "contemporaneous_agent_input_status": "UNKNOWN",
        "usage_scope": "HISTORICAL_COUNTERFACTUAL_REPLAY",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }
    manifest = self_digest(manifest, "manifest_digest")
    manifest_path = run_root / "frozen" / "manifest.json"
    write_once_json(manifest_path, manifest)
    return FrozenContinuousRun(
        run_id=run_id,
        run_root=run_root,
        manifest_path=manifest_path,
        manifest_digest=manifest["manifest_digest"],
        first_decision_at=manifest["first_decision_at"],
        last_decision_at=manifest["last_decision_at"],
        decision_count=len(indices),
    )


def _visible_derived(
    rows: Sequence[Mapping[str, Any]], decision_at: str
) -> list[Mapping[str, Any]]:
    return [row for row in rows if str(row.get("available_at", "")) <= decision_at]


def _feature_observations(
    visible_bars: Sequence[Mapping[str, Any]],
    *,
    decision_at: str,
    requests: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    if not visible_bars:
        raise ContinuousExperimentError("FEATURE_VISIBLE_BARS_EMPTY")
    if any(str(row.get("available_at", "")) > decision_at for row in visible_bars):
        raise ContinuousExperimentError("PIT_FUTURE_AVAILABLE")
    output: list[dict[str, Any]] = []
    for raw_request in requests:
        parameters = tuple(
            sorted(
                (str(key), str(value))
                for key, value in raw_request.get("parameters", {}).items()
            )
        )
        request = FeatureRequest(
            feature_id=str(raw_request.get("feature_id", "")),
            timeframe=str(raw_request.get("timeframe", "")),
            parameters=parameters,
            input_ref=canonical_digest([row["bar_id"] for row in visible_bars]),
        )
        if request.timeframe != "1h":
            observation = FeatureObservation(
                observation_id=(
                    f"F-UNKNOWN-{request.feature_id}-{request.timeframe}"
                ),
                feature_id=request.feature_id,
                status="UNKNOWN",
                available_at=decision_at,
                value=None,
                unit=None,
                formula_version="UNSUPPORTED_TIMEFRAME_V1",
                source_bar_ids=(),
                input_digest=canonical_digest(asdict(request)),
                limitation="REQUESTED_TIMEFRAME_NOT_IMPLEMENTED_IN_MINIMAL_P0_SLICE",
            )
        elif request.feature_id == "BOLLINGER_20_2":
            period = int(dict(parameters).get("period", "20"))
            multiplier = _decimal(
                dict(parameters).get("standard_deviations", "2"),
                "FEATURE_PARAMETER_INVALID",
            )
            window = visible_bars[-period:]
            if len(window) < period:
                observation = FeatureObservation(
                    observation_id="F-BB20",
                    feature_id=request.feature_id,
                    status="UNKNOWN",
                    available_at=decision_at,
                    value=None,
                    unit="USDT_AND_RATIO",
                    formula_version="POPULATION_STDDEV_V1",
                    source_bar_ids=tuple(row["bar_id"] for row in window),
                    input_digest=canonical_digest(window),
                    limitation=str(raw_request["limitation"]),
                )
            else:
                closes = [_decimal(row["close"], "BAR_CLOSE_INVALID") for row in window]
                mean = sum(closes, ZERO) / Decimal(period)
                with localcontext() as context:
                    context.prec = 34
                    variance = sum(((value - mean) ** 2 for value in closes), ZERO) / Decimal(period)
                    deviation = variance.sqrt()
                upper = mean + multiplier * deviation
                lower = mean - multiplier * deviation
                width = upper - lower
                percent_b = None if width == ZERO else (closes[-1] - lower) / width
                bandwidth = None if mean == ZERO else width / mean
                value = {
                    "middle": canonical_decimal(mean),
                    "upper": canonical_decimal(upper),
                    "lower": canonical_decimal(lower),
                    "bandwidth": (
                        None if bandwidth is None else canonical_decimal(bandwidth)
                    ),
                    "percent_b": (
                        None if percent_b is None else canonical_decimal(percent_b)
                    ),
                }
                observation = FeatureObservation(
                    observation_id="F-BB20",
                    feature_id=request.feature_id,
                    status="OBSERVED",
                    available_at=str(window[-1]["available_at"]),
                    value=value,
                    unit="USDT_AND_RATIO",
                    formula_version="POPULATION_STDDEV_V1",
                    source_bar_ids=tuple(row["bar_id"] for row in window),
                    input_digest=canonical_digest(window),
                    limitation=str(raw_request["limitation"]),
                )
        elif request.feature_id == "RECENT_VWAP_24":
            window_count = int(dict(parameters).get("window_bars", "24"))
            window = visible_bars[-window_count:]
            base = sum(
                (_decimal(row["volume"], "BAR_VOLUME_INVALID") for row in window),
                ZERO,
            )
            quote = sum(
                (
                    _decimal(
                        row.get("quote_asset_volume"), "BAR_QUOTE_VOLUME_INVALID"
                    )
                    for row in window
                ),
                ZERO,
            )
            value = None if len(window) < window_count or base <= ZERO else {
                "vwap": canonical_decimal(quote / base),
                "window_base_volume": canonical_decimal(base),
                "window_quote_volume": canonical_decimal(quote),
            }
            observation = FeatureObservation(
                observation_id="F-VWAP24",
                feature_id=request.feature_id,
                status="UNKNOWN" if value is None else "OBSERVED",
                available_at=str(window[-1]["available_at"]),
                value=value,
                unit="USDT",
                formula_version="KLINE_QUOTE_OVER_BASE_V1",
                source_bar_ids=tuple(row["bar_id"] for row in window),
                input_digest=canonical_digest(window),
                limitation=str(raw_request["limitation"]),
            )
        elif request.feature_id == "EMA20_LEVEL":
            period = int(dict(parameters).get("period", "20"))
            closes = [
                _decimal(row["close"], "BAR_CLOSE_INVALID")
                for row in visible_bars
            ]
            if len(closes) < period:
                value = None
                source = visible_bars
            else:
                alpha = Decimal("2") / Decimal(period + 1)
                ema = sum(closes[:period], ZERO) / Decimal(period)
                for close in closes[period:]:
                    ema = close * alpha + ema * (ONE - alpha)
                value = {"ema20": canonical_decimal(ema)}
                source = visible_bars
            observation = FeatureObservation(
                observation_id="F-EMA20",
                feature_id=request.feature_id,
                status="UNKNOWN" if value is None else "OBSERVED",
                available_at=str(visible_bars[-1]["available_at"]),
                value=value,
                unit="USDT",
                formula_version="EMA_SEEDED_WITH_SMA_V1",
                source_bar_ids=tuple(row["bar_id"] for row in source),
                input_digest=canonical_digest(source),
                limitation=str(raw_request["limitation"]),
            )
        else:
            observation = FeatureObservation(
                observation_id=f"F-UNKNOWN-{request.feature_id}",
                feature_id=request.feature_id,
                status="UNKNOWN",
                available_at=decision_at,
                value=None,
                unit=None,
                formula_version="UNSUPPORTED_V1",
                source_bar_ids=(),
                input_digest=canonical_digest(asdict(request)),
                limitation="FEATURE_NOT_IMPLEMENTED_IN_MINIMAL_P0_SLICE",
            )
        document = observation.document()
        document["request_timeframe"] = request.timeframe
        document["request_source"] = str(
            raw_request.get("request_source", "FROZEN_BASE")
        )
        document["request_purpose"] = raw_request.get("purpose")
        document["observation_digest"] = canonical_digest(document)
        output.append(document)
    return output


def _feature_requests_for_state(
    config: Mapping[str, Any], state: Mapping[str, Any]
) -> list[dict[str, Any]]:
    requests = [
        dict(row) | {"request_source": "FROZEN_BASE"}
        for row in config["feature_requests"]
    ]
    by_feature = {
        (str(row["feature_id"]), str(row["timeframe"])): index
        for index, row in enumerate(requests)
    }
    for raw in state.get("requested_features", []):
        feature_id = str(raw.get("feature_id", ""))
        timeframe = str(raw.get("timeframe", ""))
        purpose = str(raw.get("purpose", ""))
        if not feature_id or not timeframe or not purpose:
            raise ContinuousExperimentError("PRIOR_FEATURE_REQUEST_INVALID")
        request_key = (feature_id, timeframe)
        if request_key in by_feature:
            index = by_feature[request_key]
            requests[index] = dict(requests[index]) | {
                "request_source": "FROZEN_BASE_AND_PRIOR_AGENT_REQUEST",
                "purpose": purpose,
            }
            continue
        by_feature[request_key] = len(requests)
        requests.append(
            {
                "feature_id": feature_id,
                "timeframe": timeframe,
                "parameters": {},
                "purpose": purpose,
                "limitation": (
                    "Agent-requested observation; unsupported features remain "
                    "typed UNKNOWN in the minimal slice"
                ),
                "request_source": "PRIOR_AGENT_REQUEST",
            }
        )
    return requests


def _measurement_map(rows: Sequence[Mapping[str, Any]]) -> dict[str, Decimal | None]:
    result: dict[str, Decimal | None] = {}
    for row in rows:
        value = row.get("value")
        result[str(row.get("evidence_id"))] = (
            None if value is None else _decimal(value, "MEASUREMENT_INVALID")
        )
    return result


def _feature_map(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, str] | None]:
    return {str(row["observation_id"]): row.get("value") for row in rows}


def _fill_document(fill: FillRecord) -> dict[str, Any]:
    return {
        "fill_id": fill.fill_id,
        "lot_id": fill.lot_id,
        "instrument_id": fill.instrument_id,
        "side": fill.side,
        "quantity": canonical_decimal(fill.quantity),
        "fill_price": canonical_decimal(fill.fill_price),
        "notional": canonical_decimal(fill.notional),
        "fee": canonical_decimal(fill.fee),
        "realized_pnl_before_fee": canonical_decimal(fill.realized_pnl_before_fee),
        "occurred_at": _timestamp(fill.occurred_at),
        "reason": fill.reason,
        "attribution": fill.attribution.value,
    }


def _lot_document(lot: OfflineLot) -> dict[str, Any]:
    return {
        "lot_id": lot.lot_id,
        "instrument_id": lot.instrument_id,
        "side": lot.side.value,
        "role": lot.role.value,
        "attribution": lot.attribution.value,
        "quantity": canonical_decimal(lot.quantity),
        "remaining_quantity": canonical_decimal(lot.remaining_quantity),
        "entry_price": canonical_decimal(lot.entry_price),
        "stop_price": (
            None if lot.stop_price is None else canonical_decimal(lot.stop_price)
        ),
        "target_price": (
            None if lot.target_price is None else canonical_decimal(lot.target_price)
        ),
        "opened_at": _timestamp(lot.opened_at),
        "episode_id": lot.episode_id,
        "stage_id": lot.stage_id,
        "geometry_id": lot.geometry_id,
        "contract_multiplier": canonical_decimal(lot.contract_multiplier),
    }


def _portfolio_document(state: PortfolioState) -> dict[str, Any]:
    return {
        "portfolio_id": state.portfolio_id,
        "revision": state.revision,
        "initial_equity": canonical_decimal(state.initial_equity),
        "realized_pnl_before_cost": canonical_decimal(
            state.realized_pnl_before_cost
        ),
        "total_fees": canonical_decimal(state.total_fees),
        "lots": [_lot_document(lot) for lot in state.lots],
        "fills": [_fill_document(fill) for fill in state.fills],
    }


def _portfolio_from_document(value: Mapping[str, Any]) -> PortfolioState:
    lots = tuple(
        OfflineLot(
            lot_id=str(row["lot_id"]),
            instrument_id=str(row["instrument_id"]),
            side=LotSide(str(row["side"])),
            role=LotRole(str(row["role"])),
            attribution=Attribution(str(row["attribution"])),
            quantity=_decimal(row["quantity"], "PORTFOLIO_LOT_INVALID"),
            remaining_quantity=_decimal(
                row["remaining_quantity"], "PORTFOLIO_LOT_INVALID"
            ),
            entry_price=_decimal(row["entry_price"], "PORTFOLIO_LOT_INVALID"),
            stop_price=(
                None
                if row.get("stop_price") is None
                else _decimal(row["stop_price"], "PORTFOLIO_LOT_INVALID")
            ),
            target_price=(
                None
                if row.get("target_price") is None
                else _decimal(row["target_price"], "PORTFOLIO_LOT_INVALID")
            ),
            opened_at=_parse_timestamp(row["opened_at"]),
            episode_id=row.get("episode_id"),
            stage_id=row.get("stage_id"),
            geometry_id=row.get("geometry_id"),
            contract_multiplier=_decimal(
                row["contract_multiplier"], "PORTFOLIO_LOT_INVALID"
            ),
        )
        for row in value["lots"]
    )
    fills = tuple(
        FillRecord(
            fill_id=str(row["fill_id"]),
            lot_id=str(row["lot_id"]),
            instrument_id=str(row["instrument_id"]),
            side=str(row["side"]),
            quantity=_decimal(row["quantity"], "PORTFOLIO_FILL_INVALID"),
            fill_price=_decimal(row["fill_price"], "PORTFOLIO_FILL_INVALID"),
            notional=_decimal(row["notional"], "PORTFOLIO_FILL_INVALID"),
            fee=_decimal(row["fee"], "PORTFOLIO_FILL_INVALID"),
            realized_pnl_before_fee=_decimal(
                row["realized_pnl_before_fee"], "PORTFOLIO_FILL_INVALID"
            ),
            occurred_at=_parse_timestamp(row["occurred_at"]),
            reason=str(row["reason"]),
            attribution=Attribution(str(row["attribution"])),
        )
        for row in value["fills"]
    )
    return PortfolioState(
        portfolio_id=str(value["portfolio_id"]),
        revision=int(value["revision"]),
        initial_equity=_decimal(value["initial_equity"], "PORTFOLIO_STATE_INVALID"),
        realized_pnl_before_cost=_decimal(
            value["realized_pnl_before_cost"], "PORTFOLIO_STATE_INVALID"
        ),
        total_fees=_decimal(value["total_fees"], "PORTFOLIO_STATE_INVALID"),
        lots=lots,
        fills=fills,
    )


def _reentry_document(contract: ReentryContract | None) -> dict[str, Any] | None:
    if contract is None:
        return None
    return {
        "contract_id": contract.contract_id,
        "strategic_episode_id": contract.strategic_episode_id,
        "revision": contract.revision,
        "status": contract.status.value,
        "opened_at": _timestamp(contract.opened_at),
        "earliest_review_at": _timestamp(contract.earliest_review_at),
        "latest_review_at": _timestamp(contract.latest_review_at),
        "expires_at": _timestamp(contract.expires_at),
        "maximum_deferrals": contract.maximum_deferrals,
        "deferral_count": contract.deferral_count,
        "minimum_core_quantity": canonical_decimal(contract.minimum_core_quantity),
        "last_reviewed_at": (
            None
            if contract.last_reviewed_at is None
            else _timestamp(contract.last_reviewed_at)
        ),
    }


def _reentry_from_document(value: Mapping[str, Any] | None) -> ReentryContract | None:
    if value is None:
        return None
    return ReentryContract(
        contract_id=str(value["contract_id"]),
        strategic_episode_id=str(value["strategic_episode_id"]),
        revision=int(value["revision"]),
        status=ReentryStatus(str(value["status"])),
        opened_at=_parse_timestamp(value["opened_at"]),
        earliest_review_at=_parse_timestamp(value["earliest_review_at"]),
        latest_review_at=_parse_timestamp(value["latest_review_at"]),
        expires_at=_parse_timestamp(value["expires_at"]),
        maximum_deferrals=(
            None
            if value.get("maximum_deferrals") is None
            else int(value["maximum_deferrals"])
        ),
        deferral_count=int(value["deferral_count"]),
        minimum_core_quantity=_decimal(
            value["minimum_core_quantity"], "REENTRY_STATE_INVALID"
        ),
        last_reviewed_at=(
            None
            if value.get("last_reviewed_at") is None
            else _parse_timestamp(value["last_reviewed_at"])
        ),
    )


def _empty_portfolio(arm_id: str, equity: Decimal) -> PortfolioState:
    return PortfolioState(
        portfolio_id=f"portfolio:{arm_id}",
        revision=0,
        initial_equity=equity,
        realized_pnl_before_cost=ZERO,
        total_fees=ZERO,
        lots=(),
        fills=(),
    )


def _initial_paths(arm_id: str) -> list[dict[str, Any]]:
    return [
        {
            "path_id": "PRIMARY",
            "hypothesis_id": f"continuous:{arm_id}:path:PRIMARY:1",
            "lineage_operation": "UPDATE",
            "replaces_hypothesis_id": None,
            "thesis": "Frozen policy continuation path",
            "horizon_hours": 24,
            "status": "UNKNOWN",
            "evidence_refs": [],
            "falsifier": "Policy-specific adverse condition",
        },
        {
            "path_id": "ALTERNATIVE",
            "hypothesis_id": f"continuous:{arm_id}:path:ALTERNATIVE:1",
            "lineage_operation": "UPDATE",
            "replaces_hypothesis_id": None,
            "thesis": "Range or pullback path",
            "horizon_hours": 24,
            "status": "UNKNOWN",
            "evidence_refs": [],
            "falsifier": "Persistent directional expansion",
        },
        {
            "path_id": "NULL",
            "hypothesis_id": f"continuous:{arm_id}:path:NULL:1",
            "lineage_operation": "UPDATE",
            "replaces_hypothesis_id": None,
            "thesis": "No durable edge over waiting",
            "horizon_hours": 24,
            "status": "UNKNOWN",
            "evidence_refs": [],
            "falsifier": "Repeatable cost-adjusted path capture",
        },
    ]


def _initial_arm_state(arm_id: str, config: Mapping[str, Any]) -> dict[str, Any]:
    financial = config["financial_contract"]
    equity = _decimal(financial["initial_equity_usdt"], "EQUITY_INVALID")
    value = {
        "schema_id": "continuous_strategy_state",
        "schema_version": "1.1.0",
        "arm_id": arm_id,
        "revision": 0,
        "previous_state_digest": None,
        "accepted_at": None,
        "strategic_episode": {
            "episode_id": f"continuous:{arm_id}:episode:1",
            "episode_sequence": 1,
            "strategic_status": StrategicStatus.ACTIVE.value,
            "exposure_status": ExposureStatus.FLAT.value,
            "hypothesis_set_id": f"continuous:{arm_id}:hypotheses:0",
            "review_rule": "NEXT_CLOSED_1H_OR_EARLIER_HARD_RISK_EVENT",
        },
        "paths": _initial_paths(arm_id),
        "portfolio": _portfolio_document(_empty_portfolio(arm_id, equity)),
        "risk_budget": None,
        "reentry_contract": None,
        "cumulative_slippage_cost": "0",
        "cumulative_funding": "0",
        "funding_status": str(
            financial.get(
                "funding_cost_quality", "OBSERVED_PUBLIC_HISTORY"
            )
        ),
        "last_action": None,
        "last_action_reason": None,
        "exit_reason": None,
        "next_review_at": None,
        "action_counts": {},
        "flat_cycle_count": 0,
        "reentry_delays_hours": [],
        "requested_features": [],
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }
    return self_digest(value, "state_digest")


def _open_lots(portfolio: PortfolioState) -> tuple[OfflineLot, ...]:
    return tuple(lot for lot in portfolio.lots if lot.remaining_quantity > ZERO)


def _snap_price(value: Decimal, tick: Decimal, *, buy: bool) -> Decimal:
    rounding = ROUND_CEILING if buy else ROUND_FLOOR
    return (value / tick).to_integral_value(rounding=rounding) * tick


def _snap_quantity(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _market_fill(
    mark: Decimal,
    *,
    buy: bool,
    slippage_bps: Decimal,
    tick: Decimal,
) -> Decimal:
    fraction = slippage_bps / Decimal("10000")
    raw = mark * (ONE + fraction if buy else ONE - fraction)
    return _snap_price(raw, tick, buy=buy)


def _close_quantity(
    portfolio: PortfolioState,
    *,
    lot: OfflineLot,
    quantity: Decimal,
    reference_mark: Decimal,
    occurred_at: datetime,
    reason: str,
    fill_id: str,
    financial: Mapping[str, Any],
    rules: Mapping[str, Any],
    limit_fill: bool = False,
) -> tuple[PortfolioState, Decimal]:
    tick = _decimal(rules["price_tick"], "INSTRUMENT_TICK_INVALID")
    slippage_bps = _decimal(
        financial["adverse_slippage_bps_per_market_fill"], "COST_POLICY_INVALID"
    )
    fee_rate = _decimal(financial["fee_rate_per_fill"], "COST_POLICY_INVALID")
    fill = (
        _snap_price(reference_mark, tick, buy=False)
        if limit_fill
        else _market_fill(
            reference_mark, buy=False, slippage_bps=slippage_bps, tick=tick
        )
    )
    fee = quantity * fill * lot.contract_multiplier * fee_rate
    updated = close_lot(
        portfolio,
        lot_id=lot.lot_id,
        quantity=quantity,
        fill_price=fill,
        fee=fee,
        occurred_at=occurred_at,
        reason=reason,
        fill_id=fill_id,
    )
    slippage = (
        ZERO
        if limit_fill
        else quantity * (reference_mark - fill) * lot.contract_multiplier
    )
    return updated, slippage


def _replay_protection(
    state: Mapping[str, Any],
    *,
    arm_id: str,
    bar: Mapping[str, Any],
    financial: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    portfolio = _portfolio_from_document(state["portfolio"])
    slippage_total = _decimal(
        state["cumulative_slippage_cost"], "COST_STATE_INVALID"
    )
    low = _decimal(bar["low"], "BAR_LOW_INVALID")
    high = _decimal(bar["high"], "BAR_HIGH_INVALID")
    open_price = _decimal(bar["open"], "BAR_OPEN_INVALID")
    occurred_at = _parse_timestamp(bar["available_at"])
    transitions: list[dict[str, Any]] = []
    for original in sorted(_open_lots(portfolio), key=lambda lot: lot.lot_id):
        current = next(
            lot
            for lot in portfolio.lots
            if lot.lot_id == original.lot_id and lot.remaining_quantity > ZERO
        )
        stop_hit = current.stop_price is not None and low <= current.stop_price
        target_hit = current.target_price is not None and high >= current.target_price
        if not stop_hit and not target_hit:
            continue
        if stop_hit:
            reference = min(open_price, current.stop_price or open_price)
            reason = "STOP_MARKET"
        else:
            reference = current.target_price or high
            reason = "STATIC_TARGET_FULL_EXIT"
        portfolio, slippage = _close_quantity(
            portfolio,
            lot=current,
            quantity=current.remaining_quantity,
            reference_mark=reference,
            occurred_at=occurred_at,
            reason=reason,
            fill_id=f"{arm_id}:{bar['bar_id']}:{current.lot_id}:{reason}",
            financial=financial,
            rules=rules,
            limit_fill=reason == "STATIC_TARGET_FULL_EXIT",
        )
        slippage_total += slippage
        transitions.append(
            {
                "lot_id": current.lot_id,
                "reason": reason,
                "stop_and_target_same_bar": bool(stop_hit and target_hit),
                "matching_policy": "STOP_FIRST",
            }
        )
    updated = dict(state)
    updated["portfolio"] = _portfolio_document(portfolio)
    updated["cumulative_slippage_cost"] = canonical_decimal(slippage_total)
    if transitions and not _open_lots(portfolio) and arm_id != "STATIC_V1":
        existing = _reentry_from_document(updated.get("reentry_contract"))
        if existing is None or existing.status in {
            ReentryStatus.EXECUTED,
            ReentryStatus.EXPIRED,
            ReentryStatus.CANCELLED_CLOSED,
            ReentryStatus.CANCELLED_INVALIDATED,
        }:
            updated["reentry_contract"] = _reentry_document(
                _open_reentry(
                    state=updated,
                    decision_at=occurred_at,
                    minimum_core_quantity=_core_quantity(
                        mark=_decimal(bar["close"], "BAR_CLOSE_INVALID"),
                        financial=financial,
                        rules=rules,
                    ),
                    suffix=f"protection-{bar['bar_id']}",
                )
            )
            updated["exit_reason"] = transitions[-1]["reason"]
    return updated, transitions


def _apply_funding(
    state: Mapping[str, Any],
    *,
    events: Sequence[Mapping[str, Any]],
    after: datetime | None,
    through: datetime,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    portfolio = _portfolio_from_document(state["portfolio"])
    cumulative = _decimal(state["cumulative_funding"], "FUNDING_STATE_INVALID")
    applied: list[dict[str, Any]] = []
    for event in events:
        event_at = _parse_timestamp(event["funding_time"])
        if (after is not None and event_at <= after) or event_at > through:
            continue
        rate = _decimal(event["funding_rate"], "FUNDING_RATE_INVALID")
        mark = _decimal(event["mark_price"], "FUNDING_MARK_INVALID")
        notional = sum(
            (
                lot.remaining_quantity * mark * lot.contract_multiplier
                for lot in _open_lots(portfolio)
            ),
            ZERO,
        )
        payment = notional * rate
        cumulative += payment
        applied.append(
            {
                "event_id": event["event_id"],
                "notional": canonical_decimal(notional),
                "rate": canonical_decimal(rate),
                "mark_price": canonical_decimal(mark),
                "funding_rate_basis": event.get("funding_rate_basis"),
                "mark_price_basis": event.get("mark_price_basis"),
                "payment_positive_is_cost": canonical_decimal(payment),
            }
        )
    updated = dict(state)
    updated["cumulative_funding"] = canonical_decimal(cumulative)
    return updated, applied


def _open_reentry(
    *,
    state: Mapping[str, Any],
    decision_at: datetime,
    minimum_core_quantity: Decimal,
    suffix: str,
) -> ReentryContract:
    result = open_reentry_contract(
        contract_id=f"{state['arm_id']}:reentry:{suffix}",
        strategic_episode_id=str(state["strategic_episode"]["episode_id"]),
        opened_at=decision_at,
        earliest_review_at=decision_at + timedelta(hours=1),
        latest_review_at=decision_at + timedelta(hours=4),
        expires_at=decision_at + timedelta(hours=8),
        maximum_deferrals=3,
        minimum_core_quantity=minimum_core_quantity,
        strategic_status=StrategicStatus.ACTIVE,
        authoritative_core_quantity=ZERO,
        atomic_create_effect_present=True,
    )
    if result.value is None:
        raise ContinuousExperimentError(
            result.error.code if result.error else "REENTRY_OPEN_FAILED"
        )
    return result.value


def _core_quantity(
    *,
    mark: Decimal,
    financial: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> Decimal:
    tick = _decimal(rules["price_tick"], "INSTRUMENT_TICK_INVALID")
    step = _decimal(rules["quantity_step"], "INSTRUMENT_STEP_INVALID")
    fill = _market_fill(
        mark,
        buy=True,
        slippage_bps=_decimal(
            financial["adverse_slippage_bps_per_market_fill"],
            "COST_POLICY_INVALID",
        ),
        tick=tick,
    )
    quantity = _snap_quantity(
        _decimal(financial["initial_equity_usdt"], "EQUITY_INVALID")
        * _decimal(
            financial["core_notional_fraction"], "POSITION_POLICY_INVALID"
        )
        / fill,
        step,
    )
    if quantity <= ZERO:
        raise ContinuousExperimentError("REENTRY_CORE_QUANTITY_INVALID")
    return quantity


def _advance_reentry_wait(
    contract: ReentryContract, *, decision_at: datetime
) -> ReentryContract:
    current = contract
    if current.status is ReentryStatus.OPEN and decision_at >= current.earliest_review_at:
        due = reduce_reentry(
            current,
            ReentryEvaluation(
                event_id=f"{current.contract_id}:due:{current.revision + 1}",
                expected_revision=current.revision,
                decision_cutoff=decision_at,
                requested_status=(
                    ReentryStatus.EXPIRED
                    if decision_at >= current.expires_at
                    else ReentryStatus.DUE
                ),
                strategic_status=StrategicStatus.ACTIVE,
                eligibility=EligibilityVerdict.UNKNOWN,
            ),
        )
        if due.value is None:
            raise ContinuousExperimentError(
                due.error.code if due.error else "REENTRY_REVIEW_FAILED"
            )
        current = due.value
    if current.status is ReentryStatus.DUE:
        if (
            current.maximum_deferrals is not None
            and current.deferral_count < current.maximum_deferrals
            and decision_at + timedelta(hours=1) <= current.latest_review_at
        ):
            requested = ReentryStatus.OPEN
            next_review = decision_at + timedelta(hours=1)
            frozen = True
        else:
            requested = ReentryStatus.EXPIRED
            next_review = None
            frozen = False
        reviewed = reduce_reentry(
            current,
            ReentryEvaluation(
                event_id=f"{current.contract_id}:wait:{current.revision + 1}",
                expected_revision=current.revision,
                decision_cutoff=decision_at,
                requested_status=requested,
                strategic_status=StrategicStatus.ACTIVE,
                eligibility=EligibilityVerdict.UNKNOWN,
                deferral_frozen=frozen,
                next_review_at=next_review,
            ),
        )
        if reviewed.value is None:
            raise ContinuousExperimentError(
                reviewed.error.code if reviewed.error else "REENTRY_REVIEW_FAILED"
            )
        current = reviewed.value
    return current


def _execute_reentry(
    contract: ReentryContract,
    *,
    decision_at: datetime,
    reconciled_quantity: Decimal,
) -> ReentryContract:
    current = contract
    if current.status is ReentryStatus.OPEN:
        due = reduce_reentry(
            current,
            ReentryEvaluation(
                event_id=f"{current.contract_id}:due:{current.revision + 1}",
                expected_revision=current.revision,
                decision_cutoff=decision_at,
                requested_status=ReentryStatus.DUE,
                strategic_status=StrategicStatus.ACTIVE,
            ),
        )
        if due.value is None:
            raise ContinuousExperimentError(
                due.error.code if due.error else "REENTRY_DUE_FAILED"
            )
        current = due.value
    if current.status is ReentryStatus.DUE:
        eligible = reduce_reentry(
            current,
            ReentryEvaluation(
                event_id=f"{current.contract_id}:eligible:{current.revision + 1}",
                expected_revision=current.revision,
                decision_cutoff=decision_at,
                requested_status=ReentryStatus.ELIGIBLE,
                strategic_status=StrategicStatus.ACTIVE,
                eligibility=EligibilityVerdict.PASS,
            ),
        )
        if eligible.value is None:
            raise ContinuousExperimentError(
                eligible.error.code if eligible.error else "REENTRY_ELIGIBLE_FAILED"
            )
        current = eligible.value
    executed = reduce_reentry(
        current,
        ReentryEvaluation(
            event_id=f"{current.contract_id}:executed:{current.revision + 1}",
            expected_revision=current.revision,
            decision_cutoff=decision_at,
            requested_status=ReentryStatus.EXECUTED,
            strategic_status=StrategicStatus.ACTIVE,
            eligibility=EligibilityVerdict.PASS,
            new_thi_present=True,
            risk_permission_pass=True,
            governance_pass=True,
            core_fill_reconciled=True,
            reconciled_core_quantity=reconciled_quantity,
        ),
    )
    if executed.value is None:
        raise ContinuousExperimentError(
            executed.error.code if executed.error else "REENTRY_EXECUTION_FAILED"
        )
    return executed.value


def _risk_document(
    state: Mapping[str, Any],
    *,
    mark: Decimal,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    portfolio = _portfolio_from_document(state["portfolio"])
    financial = config["financial_contract"]
    equity = _decimal(financial["initial_equity_usdt"], "EQUITY_INVALID")
    account_cap = equity * Decimal("0.02")
    episode_cap = equity * _decimal(
        financial["maximum_episode_risk_fraction"], "RISK_POLICY_INVALID"
    )
    core_cap = equity * _decimal(
        financial["core_risk_cap_fraction"], "RISK_POLICY_INVALID"
    )
    tactical_cap = equity * _decimal(
        financial["tactical_risk_cap_fraction"], "RISK_POLICY_INVALID"
    )
    fee_rate = _decimal(financial["fee_rate_per_fill"], "COST_POLICY_INVALID")
    slippage_rate = _decimal(
        financial["adverse_slippage_bps_per_market_fill"], "COST_POLICY_INVALID"
    ) / Decimal("10000")
    open_risk = ZERO
    gross = ZERO
    core_risk = ZERO
    tactical_risk = ZERO
    for lot in _open_lots(portfolio):
        if lot.stop_price is None:
            raise ContinuousExperimentError("RISK_OR_PROTECTION_STATE_UNKNOWN")
        price_loss = max(lot.entry_price - lot.stop_price, ZERO)
        exit_cost = lot.stop_price * (fee_rate + slippage_rate)
        risk = lot.remaining_quantity * (price_loss + exit_cost) * lot.contract_multiplier
        open_risk += risk
        gross += lot.remaining_quantity * mark * lot.contract_multiplier
        if lot.role is LotRole.CORE:
            core_risk += risk
        else:
            tactical_risk += risk
    realized_loss = sum(
        (max(-fill.realized_pnl_before_fee, ZERO) for fill in portfolio.fills), ZERO
    )
    slippage = _decimal(state["cumulative_slippage_cost"], "COST_STATE_INVALID")
    funding = _decimal(state["cumulative_funding"], "FUNDING_STATE_INVALID")
    realized_cost = portfolio.total_fees + slippage + max(funding, ZERO)
    tail_reserve = gross * _decimal(
        financial["tail_gap_fraction"], "RISK_POLICY_INVALID"
    )
    try:
        budget = EpisodeRiskBudget(
            budget_id=f"{state['arm_id']}:risk:{state['revision']}",
            episode_id=str(state["strategic_episode"]["episode_id"]),
            revision=int(state["revision"]),
            account_cap=account_cap,
            episode_cap=episode_cap,
            core_cap=core_cap,
            tactical_cap=tactical_cap,
            hedge_cap=ZERO,
            realized_loss=realized_loss,
            realized_cost=realized_cost,
            open_risk=open_risk,
            pending_risk=ZERO,
            reserved_stage_risk=ZERO,
            tail_reserve=tail_reserve,
            stage_reservations=(),
            previous_budget_id=(
                None
                if state.get("risk_budget") is None
                else str(state["risk_budget"]["budget_id"])
            ),
        )
    except (TypeError, ValueError) as exc:
        raise ContinuousExperimentError(str(exc)) from exc
    if core_risk > core_cap or tactical_risk > tactical_cap:
        raise ContinuousExperimentError("RISK_ROLE_CAP_BREACH")
    return {
        "budget_id": budget.budget_id,
        "episode_id": budget.episode_id,
        "revision": budget.revision,
        "account_cap": canonical_decimal(budget.account_cap),
        "episode_cap": canonical_decimal(budget.episode_cap),
        "core_cap": canonical_decimal(budget.core_cap),
        "tactical_cap": canonical_decimal(budget.tactical_cap),
        "realized_loss": canonical_decimal(budget.realized_loss),
        "realized_cost": canonical_decimal(budget.realized_cost),
        "open_risk": canonical_decimal(budget.open_risk),
        "tail_reserve": canonical_decimal(budget.tail_reserve),
        "committed_risk": canonical_decimal(budget.committed_risk),
        "remaining_capacity": canonical_decimal(budget.remaining_capacity),
        "core_open_risk": canonical_decimal(core_risk),
        "tactical_open_risk": canonical_decimal(tactical_risk),
        "marked_gross": canonical_decimal(gross),
        "previous_budget_id": budget.previous_budget_id,
    }


def _geometry_values(geometry: Mapping[str, Any]) -> tuple[Decimal, Decimal, Decimal]:
    if geometry.get("status") != "VALID":
        raise ContinuousExperimentError("NEW_RISK_GEOMETRY_UNKNOWN")
    return (
        _decimal(geometry["stop_new"], "GEOMETRY_STOP_INVALID"),
        _decimal(geometry["normal_target"], "GEOMETRY_TARGET_INVALID"),
        _decimal(geometry["trend_target"], "GEOMETRY_TARGET_INVALID"),
    )


def _open_action_lot(
    portfolio: PortfolioState,
    *,
    state: Mapping[str, Any],
    action: ActionId,
    decision_at: datetime,
    mark: Decimal,
    stop: Decimal,
    cycle_index: int,
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
    static_target: bool,
) -> tuple[PortfolioState, Decimal, OfflineLot]:
    financial = config["financial_contract"]
    tick = _decimal(rules["price_tick"], "INSTRUMENT_TICK_INVALID")
    step = _decimal(rules["quantity_step"], "INSTRUMENT_STEP_INVALID")
    slippage_bps = _decimal(
        financial["adverse_slippage_bps_per_market_fill"], "COST_POLICY_INVALID"
    )
    fee_rate = _decimal(financial["fee_rate_per_fill"], "COST_POLICY_INVALID")
    equity = _decimal(financial["initial_equity_usdt"], "EQUITY_INVALID")
    fraction = _decimal(
        financial[
            "core_notional_fraction"
            if action in {ActionId.OPEN_CORE, ActionId.REENTER_CORE}
            else "tactical_notional_fraction"
        ],
        "POSITION_POLICY_INVALID",
    )
    fill = _market_fill(mark, buy=True, slippage_bps=slippage_bps, tick=tick)
    quantity = (
        _core_quantity(mark=mark, financial=financial, rules=rules)
        if action in {ActionId.OPEN_CORE, ActionId.REENTER_CORE}
        else _snap_quantity(equity * fraction / fill, step)
    )
    snapped_stop = _snap_price(stop, tick, buy=False)
    if quantity <= ZERO or not ZERO < snapped_stop < fill:
        raise ContinuousExperimentError("NEW_RISK_GEOMETRY_UNKNOWN")
    risk_distance = mark - stop
    target = (
        _snap_price(mark + Decimal("2") * risk_distance, tick, buy=False)
        if static_target
        else None
    )
    role = (
        LotRole.CORE
        if action in {ActionId.OPEN_CORE, ActionId.REENTER_CORE}
        else LotRole.TACTICAL
    )
    lot = OfflineLot(
        lot_id=f"{state['arm_id']}:lot:{cycle_index}:{action.value}",
        instrument_id="BTCUSDT",
        side=LotSide.LONG,
        role=role,
        attribution=Attribution.STRATEGY,
        quantity=quantity,
        remaining_quantity=quantity,
        entry_price=fill,
        stop_price=snapped_stop,
        target_price=target,
        opened_at=decision_at,
        episode_id=str(state["strategic_episode"]["episode_id"]),
        stage_id=f"{state['arm_id']}:stage:{cycle_index}:{action.value}",
        geometry_id=f"{state['arm_id']}:geometry:{cycle_index}",
    )
    updated = open_lot(
        portfolio,
        lot=lot,
        fee_rate=fee_rate,
        fill_id=f"{state['arm_id']}:fill:{cycle_index}:{action.value}",
        charge_entry_fee=True,
    )
    slippage = quantity * (fill - mark)
    return updated, slippage, lot


def _apply_action(
    state: Mapping[str, Any],
    *,
    action: ActionId,
    decision_at: datetime,
    mark: Decimal,
    geometry: Mapping[str, Any],
    feature_rows: Sequence[Mapping[str, Any]],
    cycle_index: int,
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
    simulation_suffix: str = "accepted",
) -> tuple[dict[str, Any], dict[str, Any]]:
    prior_episode_id = str(state["strategic_episode"]["episode_id"])
    new_episode_started = False
    if action is ActionId.OPEN_CORE and state["strategic_episode"][
        "strategic_status"
    ] in {StrategicStatus.INVALIDATED.value, StrategicStatus.CLOSED.value}:
        new_episode_started = True
        state = dict(state)
        strategic = dict(state["strategic_episode"])
        sequence = int(strategic.get("episode_sequence", 1)) + 1
        strategic.update(
            {
                "episode_id": f"continuous:{state['arm_id']}:episode:{sequence}",
                "episode_sequence": sequence,
                "strategic_status": StrategicStatus.ACTIVE.value,
                "exposure_status": ExposureStatus.FLAT.value,
                "hypothesis_set_id": (
                    f"continuous:{state['arm_id']}:hypotheses:{sequence}:0"
                ),
            }
        )
        state["strategic_episode"] = strategic
        state["reentry_contract"] = None
    financial = config["financial_contract"]
    portfolio = _portfolio_from_document(state["portfolio"])
    starting = _open_lots(portfolio)
    slippage_delta = ZERO
    opened_lot: OfflineLot | None = None
    stop, _, _ = _geometry_values(geometry)
    if action in {
        ActionId.OPEN_CORE,
        ActionId.ADD_CONFIRMATION,
        ActionId.ADD_TREND,
        ActionId.REENTER_CORE,
    }:
        portfolio, slippage_delta, opened_lot = _open_action_lot(
            portfolio,
            state=state,
            action=action,
            decision_at=decision_at,
            mark=mark,
            stop=stop,
            cycle_index=cycle_index,
            config=config,
            rules=rules,
            static_target=(state["arm_id"] == "STATIC_V1"),
        )
    elif action is ActionId.REDUCE_TACTICAL:
        tactical = [lot for lot in _open_lots(portfolio) if lot.role is LotRole.TACTICAL]
        if not tactical:
            raise ContinuousExperimentError("REQUIRED_POSITION_ROLE_MISSING")
        selected = sorted(tactical, key=lambda lot: lot.opened_at)[-1]
        portfolio, slippage_delta = _close_quantity(
            portfolio,
            lot=selected,
            quantity=selected.remaining_quantity,
            reference_mark=mark,
            occurred_at=decision_at,
            reason=action.value,
            fill_id=f"{state['arm_id']}:fill:{cycle_index}:{action.value}:{simulation_suffix}",
            financial=financial,
            rules=rules,
        )
    elif action is ActionId.PARTIAL_TAKE_PROFIT:
        step = _decimal(rules["quantity_step"], "INSTRUMENT_STEP_INVALID")
        for original in sorted(_open_lots(portfolio), key=lambda lot: lot.lot_id):
            current = next(
                lot
                for lot in portfolio.lots
                if lot.lot_id == original.lot_id and lot.remaining_quantity > ZERO
            )
            quantity = _snap_quantity(current.remaining_quantity / Decimal("2"), step)
            if quantity <= ZERO or quantity >= current.remaining_quantity:
                raise ContinuousExperimentError("PARTIAL_CLOSE_NOT_FEASIBLE")
            portfolio, slip = _close_quantity(
                portfolio,
                lot=current,
                quantity=quantity,
                reference_mark=mark,
                occurred_at=decision_at,
                reason=action.value,
                fill_id=(
                    f"{state['arm_id']}:fill:{cycle_index}:{action.value}:"
                    f"{current.lot_id}:{simulation_suffix}"
                ),
                financial=financial,
                rules=rules,
            )
            slippage_delta += slip
    elif action in {ActionId.EXIT_WITH_REENTRY, ActionId.INVALIDATE_AND_EXIT}:
        for original in sorted(_open_lots(portfolio), key=lambda lot: lot.lot_id):
            current = next(
                lot
                for lot in portfolio.lots
                if lot.lot_id == original.lot_id and lot.remaining_quantity > ZERO
            )
            portfolio, slip = _close_quantity(
                portfolio,
                lot=current,
                quantity=current.remaining_quantity,
                reference_mark=mark,
                occurred_at=decision_at,
                reason=action.value,
                fill_id=(
                    f"{state['arm_id']}:fill:{cycle_index}:{action.value}:"
                    f"{current.lot_id}:{simulation_suffix}"
                ),
                financial=financial,
                rules=rules,
            )
            slippage_delta += slip
    elif action is ActionId.HOLD_CORE_TRAIL:
        features = _feature_map(feature_rows)
        bb = features.get("F-BB20") or {}
        middle = (
            None
            if not isinstance(bb, Mapping) or bb.get("middle") is None
            else _decimal(bb["middle"], "FEATURE_VALUE_INVALID")
        )
        revised: list[OfflineLot] = []
        for lot in portfolio.lots:
            if lot.remaining_quantity <= ZERO or lot.stop_price is None:
                revised.append(lot)
                continue
            candidate = max(lot.stop_price, stop, middle or lot.stop_price)
            if candidate >= mark:
                candidate = lot.stop_price
            revised.append(replace(lot, stop_price=candidate))
        portfolio = replace(
            portfolio, revision=portfolio.revision + 1, lots=tuple(revised)
        )
    elif action not in {ActionId.HOLD_CORE, ActionId.WAIT_WITH_REVIEW}:
        raise ContinuousExperimentError("ACTION_UNSUPPORTED")
    updated = dict(state)
    updated["portfolio"] = _portfolio_document(portfolio)
    updated["cumulative_slippage_cost"] = canonical_decimal(
        _decimal(state["cumulative_slippage_cost"], "COST_STATE_INVALID")
        + slippage_delta
    )
    reentry = _reentry_from_document(state.get("reentry_contract"))
    if action is ActionId.EXIT_WITH_REENTRY:
        updated["reentry_contract"] = _reentry_document(
            _open_reentry(
                state=updated,
                decision_at=decision_at,
                minimum_core_quantity=_core_quantity(
                    mark=mark,
                    financial=financial,
                    rules=rules,
                ),
                suffix=f"cycle-{cycle_index}-{simulation_suffix}",
            )
        )
    elif action is ActionId.INVALIDATE_AND_EXIT:
        if reentry is not None and reentry.status not in {
            ReentryStatus.EXECUTED,
            ReentryStatus.EXPIRED,
            ReentryStatus.CANCELLED_CLOSED,
            ReentryStatus.CANCELLED_INVALIDATED,
        }:
            cancelled = reduce_reentry(
                reentry,
                ReentryEvaluation(
                    event_id=f"{reentry.contract_id}:cancel-invalidated",
                    expected_revision=reentry.revision,
                    decision_cutoff=decision_at,
                    requested_status=ReentryStatus.CANCELLED_INVALIDATED,
                    strategic_status=StrategicStatus.INVALIDATED,
                ),
            )
            if cancelled.value is None:
                raise ContinuousExperimentError("REENTRY_CANCEL_FAILED")
            updated["reentry_contract"] = _reentry_document(cancelled.value)
    elif action is ActionId.REENTER_CORE:
        if reentry is None or opened_lot is None:
            raise ContinuousExperimentError("REENTRY_PRIOR_STATE_MISMATCH")
        updated["reentry_contract"] = _reentry_document(
            _execute_reentry(
                reentry,
                decision_at=decision_at,
                reconciled_quantity=opened_lot.remaining_quantity,
            )
        )
    elif action is ActionId.WAIT_WITH_REVIEW and reentry is not None and reentry.status not in {
        ReentryStatus.EXECUTED,
        ReentryStatus.EXPIRED,
        ReentryStatus.CANCELLED_CLOSED,
        ReentryStatus.CANCELLED_INVALIDATED,
    }:
        updated["reentry_contract"] = _reentry_document(
            _advance_reentry_wait(reentry, decision_at=decision_at)
        )
    post = _open_lots(portfolio)
    transition = {
        "action_id": action.value,
        "starting_lot_ids": [lot.lot_id for lot in starting],
        "post_lot_ids": [lot.lot_id for lot in post],
        "opened_lot_id": None if opened_lot is None else opened_lot.lot_id,
        "immediate_slippage_cost": canonical_decimal(slippage_delta),
        "counterfactual_only": True,
        "reentry_contract_after": updated.get("reentry_contract"),
        "new_strategic_episode_started": new_episode_started,
        "prior_episode_id": prior_episode_id,
        "post_episode_id": updated["strategic_episode"]["episode_id"],
    }
    return updated, transition


def _registered_actions(state: Mapping[str, Any]) -> tuple[ActionId, ...]:
    portfolio = _portfolio_from_document(state["portfolio"])
    lots = _open_lots(portfolio)
    reentry = _reentry_from_document(state.get("reentry_contract"))
    pending_reentry = reentry is not None and reentry.status in {
        ReentryStatus.OPEN,
        ReentryStatus.DUE,
        ReentryStatus.ELIGIBLE,
    }
    if not lots:
        return (
            (ActionId.WAIT_WITH_REVIEW, ActionId.REENTER_CORE)
            if pending_reentry
            else (ActionId.WAIT_WITH_REVIEW, ActionId.OPEN_CORE)
        )
    tactical_count = sum(lot.role is LotRole.TACTICAL for lot in lots)
    common = [
        ActionId.HOLD_CORE,
        ActionId.HOLD_CORE_TRAIL,
        ActionId.PARTIAL_TAKE_PROFIT,
        ActionId.EXIT_WITH_REENTRY,
        ActionId.INVALIDATE_AND_EXIT,
    ]
    if tactical_count == 0:
        common.insert(2, ActionId.ADD_CONFIRMATION)
    elif tactical_count == 1:
        common.insert(2, ActionId.ADD_TREND)
        common.insert(3, ActionId.REDUCE_TACTICAL)
    else:
        common.insert(2, ActionId.REDUCE_TACTICAL)
    return tuple(common)


def _candidate_set(
    state: Mapping[str, Any],
    *,
    decision_at: datetime,
    mark: Decimal,
    geometry: Mapping[str, Any],
    feature_rows: Sequence[Mapping[str, Any]],
    cycle_index: int,
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> list[dict[str, Any]]:
    financial = config["financial_contract"]
    maximum_gross = _decimal(
        financial["initial_equity_usdt"], "EQUITY_INVALID"
    ) * _decimal(financial["maximum_gross_fraction"], "RISK_POLICY_INVALID")
    rows: list[dict[str, Any]] = []
    for action in _registered_actions(state):
        reasons: list[str] = []
        try:
            projected, transition = _apply_action(
                state,
                action=action,
                decision_at=decision_at,
                mark=mark,
                geometry=geometry,
                feature_rows=feature_rows,
                cycle_index=cycle_index,
                config=config,
                rules=rules,
                simulation_suffix=f"candidate-{action.value}",
            )
            risk = _risk_document(projected, mark=mark, config=config)
            if _decimal(risk["marked_gross"], "RISK_STATE_INVALID") > maximum_gross:
                reasons.append("MARKED_GROSS_CAP_EXCEEDED")
        except ContinuousExperimentError as exc:
            projected = None
            transition = None
            risk = None
            reasons.append(str(exc))
        reentry = _reentry_from_document(state.get("reentry_contract"))
        if action is ActionId.REENTER_CORE and (
            reentry is None
            or decision_at < reentry.earliest_review_at
            or decision_at >= reentry.expires_at
        ):
            reasons.append("REENTRY_CURRENT_ELIGIBILITY_FAILED")
        rows.append(
            {
                "action_id": action.value,
                "description": ACTION_BY_ID[action].description,
                "hard_feasible": not reasons,
                "rejection_reason_codes": sorted(set(reasons)),
                "projected_risk": risk,
                "transition": transition,
                "introduces_new_risk": ACTION_BY_ID[action].introduces_new_risk,
            }
        )
    feasible = [row for row in rows if row["hard_feasible"]]
    if not feasible:
        raise ContinuousExperimentError("EMPTY_HARD_FEASIBLE_SET")
    return rows


def _feasible_ids(rows: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    return tuple(str(row["action_id"]) for row in rows if row["hard_feasible"])


def _deterministic_action(
    state: Mapping[str, Any],
    *,
    measurements: Sequence[Mapping[str, Any]],
    feature_rows: Sequence[Mapping[str, Any]],
    feasible: Sequence[str],
) -> tuple[str, str]:
    values = _measurement_map(measurements)
    features = _feature_map(feature_rows)
    bb = features.get("F-BB20") or {}
    vwap = features.get("F-VWAP24") or {}
    ema_level = features.get("F-EMA20") or {}
    mark = values.get("E-MARK")
    ema20_slope = values.get("E-EMA20")
    return24 = values.get("E-R24")
    return6 = values.get("E-R6")
    lower = _decimal(bb["lower"], "FEATURE_VALUE_INVALID") if bb.get("lower") else None
    upper = _decimal(bb["upper"], "FEATURE_VALUE_INVALID") if bb.get("upper") else None
    percent_b = (
        _decimal(bb["percent_b"], "FEATURE_VALUE_INVALID")
        if bb.get("percent_b") is not None
        else None
    )
    recent_vwap = (
        _decimal(vwap["vwap"], "FEATURE_VALUE_INVALID")
        if vwap.get("vwap") is not None
        else None
    )
    ema20 = (
        _decimal(ema_level["ema20"], "FEATURE_VALUE_INVALID")
        if ema_level.get("ema20") is not None
        else None
    )
    portfolio = _portfolio_from_document(state["portfolio"])
    lots = _open_lots(portfolio)
    has_tactical = any(lot.role is LotRole.TACTICAL for lot in lots)
    reentry = _reentry_from_document(state.get("reentry_contract"))
    pending = reentry is not None and reentry.status in {
        ReentryStatus.OPEN,
        ReentryStatus.DUE,
        ReentryStatus.ELIGIBLE,
    }

    def choose(action: ActionId, reason: str) -> tuple[str, str] | None:
        return (action.value, reason) if action.value in feasible else None

    rules: list[tuple[bool, ActionId, str]] = [
        (
            bool(lots and mark is not None and lower is not None and mark < lower and return24 is not None and return24 < ZERO),
            ActionId.INVALIDATE_AND_EXIT,
            "frozen invalidation rule: close below lower band with negative 24h return",
        ),
        (
            bool(lots and has_tactical and mark is not None and ema20 is not None and mark < ema20),
            ActionId.REDUCE_TACTICAL,
            "frozen tactical reduction rule: close below central band level",
        ),
        (
            bool(lots and not has_tactical and mark is not None and ema20 is not None and mark < ema20),
            ActionId.EXIT_WITH_REENTRY,
            "frozen core exit rule: close below central band level",
        ),
        (
            bool(not lots and pending and mark is not None and ema20 is not None and mark >= ema20 and ema20_slope is not None and ema20_slope >= ZERO),
            ActionId.REENTER_CORE,
            "frozen reentry rule: value recaptured with nonnegative EMA slope",
        ),
        (
            bool(not lots and not pending and mark is not None and ema20 is not None and mark >= ema20 and return24 is not None and return24 > ZERO),
            ActionId.OPEN_CORE,
            "frozen genesis/open rule: above central value with positive 24h return",
        ),
        (
            bool(lots and not has_tactical and mark is not None and upper is not None and mark > upper and ema20_slope is not None and ema20_slope > ZERO),
            ActionId.ADD_CONFIRMATION,
            "frozen confirmation add rule: upper-band expansion with positive EMA slope",
        ),
        (
            bool(lots and has_tactical and mark is not None and upper is not None and mark > upper and return6 is not None and return6 > ZERO),
            ActionId.ADD_TREND,
            "frozen trend add rule: continued upper-band expansion with positive 6h return",
        ),
        (
            bool(lots and percent_b is not None and percent_b > ONE and mark is not None and recent_vwap is not None and mark > recent_vwap),
            ActionId.HOLD_CORE_TRAIL,
            "frozen trailing rule: expansion above recent transacted value",
        ),
    ]
    for condition, action, reason in rules:
        selected = choose(action, reason) if condition else None
        if selected is not None:
            return selected
    fallback = ActionId.HOLD_CORE if lots else ActionId.WAIT_WITH_REVIEW
    selected = choose(
        fallback,
        "frozen fallback: preserve current exposure or wait for the next closed bar",
    )
    if selected is None:
        return feasible[0], "first hard-feasible action after frozen fallback was unavailable"
    return selected


def _static_action(
    state: Mapping[str, Any], *, cycle_index: int, feasible: Sequence[str]
) -> tuple[str, str]:
    portfolio = _portfolio_from_document(state["portfolio"])
    if cycle_index == 0 and ActionId.OPEN_CORE.value in feasible:
        return (
            ActionId.OPEN_CORE.value,
            "frozen V1-style genesis core with fixed stop and full 2R target",
        )
    if _open_lots(portfolio) and ActionId.HOLD_CORE.value in feasible:
        return ActionId.HOLD_CORE.value, "static hold until fixed stop or full target"
    if ActionId.WAIT_WITH_REVIEW.value in feasible:
        return ActionId.WAIT_WITH_REVIEW.value, "static policy remains flat after exit"
    return feasible[0], "static registered fallback"


def _agent_schema() -> dict[str, Any]:
    actions = [action.value for action in ActionId]
    evidence_ref = {"type": "string", "minLength": 1}
    path_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "path_id",
            "hypothesis_id",
            "lineage_operation",
            "replaces_hypothesis_id",
            "thesis",
            "horizon_hours",
            "status",
            "evidence_refs",
            "falsifier",
        ],
        "properties": {
            "path_id": {"type": "string", "enum": list(PATH_IDS)},
            "hypothesis_id": {"type": "string", "minLength": 8},
            "lineage_operation": {
                "type": "string",
                "enum": ["UPDATE", "REPLACE"],
            },
            "replaces_hypothesis_id": {
                "anyOf": [
                    {"type": "string", "minLength": 8},
                    {"type": "null"},
                ]
            },
            "thesis": {"type": "string", "minLength": 8},
            "horizon_hours": {"type": "integer", "minimum": 1},
            "status": {
                "type": "string",
                "enum": ["SUPPORTED", "VIABLE", "WEAKENED", "UNKNOWN", "REJECTED"],
            },
            "evidence_refs": {
                "type": "array",
                "items": evidence_ref,
                "uniqueItems": True,
            },
            "falsifier": {"type": "string", "minLength": 5},
        },
    }
    nullable_string = {
        "anyOf": [{"type": "string", "minLength": 5}, {"type": "null"}]
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "prior_state_digest",
            "selected_action",
            "ranked_actions",
            "path_updates",
            "decision_reason",
            "risk_cost_reason",
            "wait_reason",
            "exit_reason",
            "next_review_trigger",
            "requested_features",
        ],
        "properties": {
            "prior_state_digest": {
                "type": "string",
                "pattern": "[0-9a-f]{64}",
            },
            "selected_action": {"type": "string", "enum": actions},
            "ranked_actions": {
                "type": "array",
                "items": {"type": "string", "enum": actions},
                "minItems": 1,
                "uniqueItems": True,
            },
            "path_updates": {
                "type": "array",
                "items": path_schema,
                "minItems": 3,
            },
            "decision_reason": {"type": "string", "minLength": 12},
            "risk_cost_reason": {"type": "string", "minLength": 8},
            "wait_reason": nullable_string,
            "exit_reason": nullable_string,
            "next_review_trigger": {"type": "string", "minLength": 8},
            "requested_features": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["feature_id", "purpose", "timeframe"],
                    "properties": {
                        "feature_id": {"type": "string", "minLength": 1},
                        "purpose": {"type": "string", "minLength": 5},
                        "timeframe": {"type": "string", "minLength": 1},
                    },
                },
                "uniqueItems": True,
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


def _agent_packet(
    *,
    context: Mapping[str, Any],
    state: Mapping[str, Any],
    feasible_ids: Sequence[str],
) -> dict[str, Any]:
    return {
        "task": (
            "Act as the single stateful Strategy Agent. Update, do not reset, the prior "
            "three-path state using only this PIT packet; rank the exact feasible action "
            "set and select its first member. Return JSON only."
        ),
        "hard_rules": [
            "Do not call tools, network, files, memory, or use later prices.",
            "Treat missing observations as UNKNOWN, never zero.",
            "Do not invent probabilities, expected value, Kelly sizing, orders, or authority.",
            "Preserve PRIMARY, ALTERNATIVE, and NULL path identities across cycles.",
            "For each path, UPDATE keeps its hypothesis_id and sets replaces_hypothesis_id null; REPLACE uses a new hypothesis_id and names the exact prior hypothesis_id it replaces.",
            "Every evidence_refs value must be in allowed_evidence_ids.",
            "WAIT requires a concrete relative-utility, risk-veto, or data-gap reason; flat opportunity cost is not zero.",
            "Select only from feasible_action_ids and rank every feasible action exactly once.",
            "Every ranked_actions, evidence_refs, and requested_features array must contain no duplicates.",
        ],
        "prior_accepted_state": state,
        "current_pit_context": context,
        "feasible_action_ids": list(feasible_ids),
        "output_schema": _agent_schema(),
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }


def _validate_agent_output(
    output: Mapping[str, Any],
    *,
    prior_state_digest: str,
    prior_paths: Sequence[Mapping[str, Any]],
    prior_strategic_status: str,
    feasible_ids: Sequence[str],
    allowed_evidence_ids: set[str],
) -> None:
    validate_schema_value(output, _agent_schema())
    if output.get("prior_state_digest") != prior_state_digest:
        raise ContinuousExperimentError("PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH")
    ranked = output.get("ranked_actions")
    if (
        not isinstance(ranked, list)
        or tuple(ranked) == ()
        or set(ranked) != set(feasible_ids)
        or len(ranked) != len(feasible_ids)
        or output.get("selected_action") != ranked[0]
    ):
        raise ContinuousExperimentError("AGENT_FEASIBLE_RANKING_INVALID")
    paths = output.get("path_updates")
    if not isinstance(paths, list) or len(paths) != 3 or tuple(
        row.get("path_id") for row in paths if isinstance(row, dict)
    ) != PATH_IDS:
        raise ContinuousExperimentError("AGENT_PATH_CONTINUITY_INVALID")
    prior_by_slot = {str(path["path_id"]): path for path in prior_paths}
    if set(prior_by_slot) != set(PATH_IDS):
        raise ContinuousExperimentError("PRIOR_PATH_LINEAGE_INVALID")
    hypothesis_ids: set[str] = set()
    for path in paths:
        path_id = str(path["path_id"])
        prior_id = str(prior_by_slot[path_id]["hypothesis_id"])
        hypothesis_id = str(path["hypothesis_id"])
        operation = str(path["lineage_operation"])
        replaced = path.get("replaces_hypothesis_id")
        if operation == "UPDATE" and (
            hypothesis_id != prior_id or replaced is not None
        ):
            raise ContinuousExperimentError("AGENT_PATH_UPDATE_LINEAGE_INVALID")
        if operation == "REPLACE" and (
            hypothesis_id == prior_id or replaced != prior_id
        ):
            raise ContinuousExperimentError("AGENT_PATH_REPLACEMENT_LINEAGE_INVALID")
        if hypothesis_id in hypothesis_ids:
            raise ContinuousExperimentError("AGENT_HYPOTHESIS_ID_DUPLICATE")
        hypothesis_ids.add(hypothesis_id)
        if any(ref not in allowed_evidence_ids for ref in path["evidence_refs"]):
            raise ContinuousExperimentError("AGENT_EVIDENCE_REF_INVALID")
    if (
        output.get("selected_action") == ActionId.OPEN_CORE.value
        and prior_strategic_status
        in {StrategicStatus.INVALIDATED.value, StrategicStatus.CLOSED.value}
        and not any(path["lineage_operation"] == "REPLACE" for path in paths)
    ):
        raise ContinuousExperimentError("NEW_EPISODE_HYPOTHESIS_REPLACEMENT_MISSING")
    if (
        output.get("selected_action") == ActionId.WAIT_WITH_REVIEW.value
        and output.get("wait_reason") is None
    ):
        raise ContinuousExperimentError("AGENT_WAIT_REASON_MISSING")
    if output.get("selected_action") in {
        ActionId.EXIT_WITH_REENTRY.value,
        ActionId.INVALIDATE_AND_EXIT.value,
    } and output.get("exit_reason") is None:
        raise ContinuousExperimentError("AGENT_EXIT_REASON_MISSING")


def _invoke_strategy_agent(
    *,
    packet: Mapping[str, Any],
    config: Mapping[str, Any],
    cycle_index: int,
    transport: CodexExecGenerativeTransport,
) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
    agent = config["strategy_agent"]
    provider_input = canonical_bytes(packet)
    schema_bytes = canonical_bytes(_provider_agent_schema())
    attempt = transport.invoke(
        ModelCallRequest(
            paired_session_id=f"continuous-p0-cycle-{cycle_index:03d}",
            topology_id="SINGLE_STATEFUL_STRATEGY_AGENT",
            turn_ordinal=cycle_index,
            phase_id="CONTINUOUS_DECISION",
            role_id="STRATEGY_AGENT",
            expected_output_kind="CONTINUOUS_STRATEGY_DECISION",
            provider_input_bytes=provider_input,
            provider_input_digest=_sha256_bytes(provider_input),
            semantic_output_schema_bytes=schema_bytes,
            model=str(agent["model"]),
            reasoning_effort=str(agent["reasoning_effort"]),
            token_limit=int(agent["token_limit"]),
            timeout_seconds=int(agent["timeout_seconds"]),
        )
    )
    if attempt.status is not ModelAttemptStatus.COMPLETE or attempt.raw_output_bytes is None:
        raise ContinuousExperimentError(
            attempt.error_code or "AGENT_TRANSPORT_OR_SCHEMA_FAILURE"
        )
    if attempt.tool_call_names:
        raise ContinuousExperimentError("AGENT_TOOL_CALL_FORBIDDEN")
    parsed = loads_json_strict(attempt.raw_output_bytes)
    receipt = {
        "requested_model": attempt.requested_model,
        "served_model_attestation": attempt.served_model_attestation,
        "model_rerouted": attempt.model_rerouted,
        "usage": None if attempt.usage is None else asdict(attempt.usage),
        "tool_call_names": list(attempt.tool_call_names),
        "retry_count": attempt.retry_count,
        "latency_ms": attempt.latency_ms,
        "provider_input_digest": _sha256_bytes(provider_input),
        "raw_event_sha256": _sha256_bytes(attempt.raw_event_bytes),
        "raw_output_sha256": _sha256_bytes(attempt.raw_output_bytes),
        "transport_attestation_status": "PRACTICAL_NOT_SERVED_MODEL_ATTESTED",
    }
    receipt["receipt_digest"] = canonical_digest(receipt)
    return parsed, receipt, attempt.raw_event_bytes, attempt.raw_stderr_bytes


def _context_for_cycle(
    *,
    dataset: Mapping[str, Any],
    config: Mapping[str, Any],
    decision_index: int,
    cycle_index: int,
    state: Mapping[str, Any],
    pre_action_state: Mapping[str, Any],
    candidate_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    bars = dataset["bars"]
    decision_bar = bars[decision_index]
    decision_at = str(decision_bar["available_at"])
    visible = [row for row in bars[: decision_index + 1] if row["available_at"] <= decision_at]
    if len(visible) != decision_index + 1:
        raise ContinuousExperimentError("PIT_AVAILABLE_AT_VIOLATION")
    derived_4h = _visible_derived(dataset["derived_4h_bars"], decision_at)
    derived_1d = _visible_derived(dataset["derived_1d_bars"], decision_at)
    measurements = market_measurements(
        visible, derived_4h, derived_1d, decision_at=decision_at
    )
    features = _feature_observations(
        visible,
        decision_at=decision_at,
        requests=_feature_requests_for_state(config, state),
    )
    known_funding = [
        row for row in dataset["funding_events"] if row["available_at"] <= decision_at
    ]
    context = {
        "schema_id": "continuous_strategy_pit_context",
        "schema_version": "1.0.0",
        "cycle_index": cycle_index,
        "decision_index": decision_index,
        "decision_at": decision_at,
        "decision_bar_id": decision_bar["bar_id"],
        "visible_bar_count": len(visible),
        "visible_through_bar_id": visible[-1]["bar_id"],
        "recent_closed_bars": visible[-24:],
        "market_measurements": list(measurements),
        "feature_observations": features,
        "latest_known_funding": known_funding[-1] if known_funding else None,
        "unknown_observations": [
            "OPEN_INTEREST_NOT_COLLECTED_IN_THIS_MINIMAL_WINDOW",
            "ORDER_BOOK_RESILIENCE_NOT_COLLECTED_IN_THIS_MINIMAL_WINDOW",
            "LIQUIDATION_FLOW_NOT_COLLECTED_IN_THIS_MINIMAL_WINDOW",
            "PARTICIPANT_IDENTITY_UNIDENTIFIABLE_FROM_PUBLIC_AGGREGATES",
        ],
        "candidate_rows": list(candidate_rows),
        "prior_accepted_state_digest": state["state_digest"],
        "current_pre_action_state": dict(pre_action_state),
        "point_in_time_rule": "ALL_OBSERVATION_AVAILABLE_AT_LE_DECISION_AT",
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }
    context["context_digest"] = canonical_digest(context)
    return context


def _state_after_action(
    prior: Mapping[str, Any],
    pre_action: Mapping[str, Any],
    *,
    action: ActionId,
    action_reason: str,
    agent_output: Mapping[str, Any] | None,
    decision_at: datetime,
    mark: Decimal,
    geometry: Mapping[str, Any],
    feature_rows: Sequence[Mapping[str, Any]],
    cycle_index: int,
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    updated, transition = _apply_action(
        pre_action,
        action=action,
        decision_at=decision_at,
        mark=mark,
        geometry=geometry,
        feature_rows=feature_rows,
        cycle_index=cycle_index,
        config=config,
        rules=rules,
    )
    next_revision = int(prior["revision"]) + 1
    updated["revision"] = next_revision
    updated["previous_state_digest"] = prior["state_digest"]
    updated["accepted_at"] = _timestamp(decision_at)
    updated["last_action"] = action.value
    updated["last_action_reason"] = action_reason
    updated["next_review_at"] = _timestamp(decision_at + timedelta(hours=1))
    counts = dict(prior.get("action_counts", {}))
    counts[action.value] = int(counts.get(action.value, 0)) + 1
    updated["action_counts"] = counts
    portfolio = _portfolio_from_document(updated["portfolio"])
    exposure = ExposureStatus.EXPOSED if _open_lots(portfolio) else ExposureStatus.FLAT
    strategic = dict(updated["strategic_episode"])
    strategic["exposure_status"] = exposure.value
    episode_sequence = int(strategic.get("episode_sequence", 1))
    strategic["hypothesis_set_id"] = (
        f"continuous:{prior['arm_id']}:hypotheses:{episode_sequence}:{next_revision}"
    )
    if action is ActionId.INVALIDATE_AND_EXIT:
        strategic["strategic_status"] = StrategicStatus.INVALIDATED.value
        updated["exit_reason"] = (
            agent_output.get("exit_reason") if agent_output else action_reason
        )
    elif action is ActionId.EXIT_WITH_REENTRY:
        updated["exit_reason"] = (
            agent_output.get("exit_reason") if agent_output else action_reason
        )
    updated["strategic_episode"] = strategic
    if agent_output is not None:
        updated["paths"] = list(agent_output["path_updates"])
        updated["last_action_reason"] = str(agent_output["decision_reason"])
        updated["requested_features"] = list(agent_output["requested_features"])
    elif prior["arm_id"] != "SINGLE_STRATEGY_AGENT":
        if transition["new_strategic_episode_started"]:
            updated["paths"] = [
                dict(path)
                | {
                    "hypothesis_id": (
                        f"continuous:{prior['arm_id']}:path:{path['path_id']}:"
                        f"{episode_sequence}"
                    ),
                    "lineage_operation": "REPLACE",
                    "replaces_hypothesis_id": path["hypothesis_id"],
                }
                for path in prior["paths"]
            ]
        else:
            updated["paths"] = list(prior["paths"])
    if not _open_lots(portfolio):
        updated["flat_cycle_count"] = int(prior.get("flat_cycle_count", 0)) + 1
    else:
        updated["flat_cycle_count"] = int(prior.get("flat_cycle_count", 0))
    reentry = _reentry_from_document(updated.get("reentry_contract"))
    delays = list(prior.get("reentry_delays_hours", []))
    if action is ActionId.REENTER_CORE and reentry is not None:
        delays.append(
            int((decision_at - reentry.opened_at).total_seconds() // 3600)
        )
    updated["reentry_delays_hours"] = delays
    updated["risk_budget"] = _risk_document(updated, mark=mark, config=config)
    updated.pop("state_digest", None)
    updated = self_digest(updated, "state_digest")
    return updated, transition


def _decision_record(
    *,
    run_id: str,
    arm_id: str,
    cycle_index: int,
    decision_index: int,
    context: Mapping[str, Any],
    prior: Mapping[str, Any],
    pre_action: Mapping[str, Any],
    candidate_rows: Sequence[Mapping[str, Any]],
    action: str,
    action_reason: str,
    transition: Mapping[str, Any],
    post_state: Mapping[str, Any],
    protection_events: Sequence[Mapping[str, Any]],
    funding_events: Sequence[Mapping[str, Any]],
    agent_output: Mapping[str, Any] | None,
    agent_receipt: Mapping[str, Any] | None,
) -> dict[str, Any]:
    value = {
        "schema_id": "continuous_cycle_arm_decision",
        "schema_version": "1.0.0",
        "run_id": run_id,
        "arm_id": arm_id,
        "cycle_index": cycle_index,
        "decision_index": decision_index,
        "decision_at": context["decision_at"],
        "context_digest": context["context_digest"],
        "prior_accepted_state_digest": prior["state_digest"],
        "pre_action_state": dict(pre_action),
        "candidate_rows": list(candidate_rows),
        "feasible_action_ids": list(_feasible_ids(candidate_rows)),
        "selected_action": action,
        "action_reason": action_reason,
        "action_transition": dict(transition),
        "post_accepted_state": dict(post_state),
        "protection_events_before_action": list(protection_events),
        "funding_events_before_action": list(funding_events),
        "agent_output": None if agent_output is None else dict(agent_output),
        "agent_receipt": None if agent_receipt is None else dict(agent_receipt),
        "system_mode": SYSTEM_MODE,
        "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
        "executable": False,
    }
    return self_digest(value, "decision_digest")


def _commit_cycle(
    *,
    runtime_root: Path,
    run_id: str,
    cycle_index: int,
    decision_at: str,
    records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    unit = FileUnitOfWork(Path(runtime_root), run_id)
    recovered = unit.recover()
    content = ContentAddressedStore(Path(runtime_root).resolve() / run_id)
    events: list[EventDraft] = []
    preconditions: list[AggregatePrecondition] = []
    updates: list[AggregateUpdate] = []
    accepted: list[str] = []
    action_refs: list[str] = []
    for record in records:
        arm_id = str(record["arm_id"])
        post = record["post_accepted_state"]
        payload = canonical_bytes(record)
        digest = content.put(
            "continuous-decisions", f"cycle-{cycle_index:03d}-{arm_id}", payload
        )
        # ``decision_digest`` is a self digest; the content digest covers the
        # complete document.  Both are retained and must not be conflated.
        accepted.append(digest)
        aggregate_id = f"continuous-state:{arm_id}"
        accepted_head = recovered["aggregate_heads"].get(aggregate_id)
        expected_revision = int(record["post_accepted_state"]["revision"]) - 1
        expected_digest = (
            None if accepted_head is None else accepted_head["state_digest"]
        )
        if expected_digest != record["prior_accepted_state_digest"] and expected_revision > 0:
            raise ContinuousExperimentError("PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH")
        if expected_revision == 0 and accepted_head is not None:
            raise ContinuousExperimentError("PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH")
        event_id = f"{run_id}:cycle:{cycle_index:03d}:{arm_id}"
        events.append(
            EventDraft(
                event_id=event_id,
                event_type="CONTINUOUS_COUNTERFACTUAL_ACTION_ACCEPTED",
                payload_schema_id="continuous_cycle_arm_decision",
                payload_ref=(
                    f"content://continuous-decisions/cycle-{cycle_index:03d}-{arm_id}/{digest}"
                ),
                payload_digest=digest,
                aggregate_id=aggregate_id,
            )
        )
        preconditions.append(
            AggregatePrecondition(
                aggregate_id=aggregate_id,
                aggregate_type="CONTINUOUS_STRATEGY_STATE",
                expected_revision=expected_revision,
                expected_state_digest=(
                    None if expected_revision == 0 else record["prior_accepted_state_digest"]
                ),
            )
        )
        updates.append(
            AggregateUpdate(
                aggregate_id=aggregate_id,
                aggregate_type="CONTINUOUS_STRATEGY_STATE",
                next_revision=int(post["revision"]),
                state_ref=(
                    f"content://continuous-decisions/cycle-{cycle_index:03d}-{arm_id}/{digest}"
                ),
                state_digest=str(post["state_digest"]),
                cause_event_id=event_id,
            )
        )
        action_refs.append(f"{arm_id}:{record['selected_action']}")
    now = _timestamp(datetime.now(UTC))
    plan = E0CommitPlan(
        commit_id=f"continuous-cycle-{cycle_index:03d}",
        offline_run_id=run_id,
        decision_session_id=f"continuous-decision-{cycle_index:03d}",
        committed_at=now,
        idempotent_command_id=f"continuous-command-{cycle_index:03d}",
        idempotency_key=canonical_digest(
            {"run_id": run_id, "cycle_index": cycle_index, "records": accepted}
        ),
        expected_previous_event_sequence=recovered["event_sequence"],
        expected_previous_event_digest=recovered["event_digest"],
        aggregate_preconditions=tuple(preconditions),
        accepted_artifact_digests=tuple(accepted),
        receding_horizon_plan_ref=f"continuous-current-step-only:{cycle_index:03d}",
        authorized_first_step_action_ref="|".join(action_refs),
        conditional_future_action_refs=(),
        atomic_effect_refs=tuple(action_refs),
        events=tuple(events),
        aggregate_updates=tuple(updates),
        counterfactual_policy_ref="continuous-p0-three-arm-frozen-contract",
        portfolio_replay_result_ref=f"continuous-cycle:{cycle_index:03d}",
    )
    receipt = unit.commit(plan)
    return asdict(receipt)


def _load_run_documents(
    runtime_root: Path, run_id: str
) -> tuple[Path, dict[str, Any], dict[str, Any], dict[str, Any]]:
    run_root = Path(runtime_root).expanduser().resolve() / run_id
    manifest = load_json_strict(run_root / "frozen" / "manifest.json")
    verify_self_digest(manifest, "manifest_digest")
    config = load_json_strict(run_root / "frozen" / "config.json")
    dataset = load_json_strict(run_root / "frozen" / "market_dataset.json")
    verify_self_digest(dataset, "dataset_digest")
    if (
        manifest["run_id"] != run_id
        or canonical_digest(config) != manifest["config_digest"]
        or dataset["dataset_digest"] != manifest["dataset_digest"]
    ):
        raise ContinuousExperimentError("FROZEN_RUN_DIGEST_MISMATCH")
    return run_root, manifest, config, dataset


def run_continuous_decisions(
    *,
    runtime_root: Path,
    run_id: str,
    transport: CodexExecGenerativeTransport | None = None,
) -> dict[str, Any]:
    """Run all three arms in order without opening outcome evaluation."""

    run_root, manifest, config, dataset = _load_run_documents(runtime_root, run_id)
    terminal_path = run_root / "decisions" / "terminal_receipt.json"
    if terminal_path.exists():
        terminal = load_json_strict(terminal_path)
        verify_self_digest(terminal, "terminal_receipt_digest")
        return terminal
    indices = tuple(int(value) for value in manifest["selected_decision_indices"])
    states = {arm_id: _initial_arm_state(arm_id, config) for arm_id in ARM_IDS}
    genesis = self_digest(
        {
            "schema_id": "continuous_decision_genesis",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "manifest_digest": manifest["manifest_digest"],
            "arm_initial_states": states,
            "outcome_access": False,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "genesis_digest",
    )
    write_once_json(run_root / "decisions" / "genesis.json", genesis)
    codex_transport = transport or CodexExecGenerativeTransport()
    previous_decision_at: datetime | None = None
    output_digests: list[str] = []
    commit_receipts: list[str] = []
    bars = dataset["bars"]
    rules = dataset["instrument_rules"]
    for cycle_index, decision_index in enumerate(indices):
        cycle_path = run_root / "decisions" / f"cycle-{cycle_index:03d}.json"
        if cycle_path.exists():
            raise ContinuousExperimentError("PARTIAL_DECISION_RUN_REQUIRES_NEW_RUN_ID")
        bar = bars[decision_index]
        decision_at = _parse_timestamp(bar["available_at"])
        if previous_decision_at is not None and decision_at - previous_decision_at != timedelta(hours=1):
            raise ContinuousExperimentError("PIT_WINDOW_NOT_CONTIGUOUS")
        visible = bars[: decision_index + 1]
        derived_4h = _visible_derived(dataset["derived_4h_bars"], _timestamp(decision_at))
        derived_1d = _visible_derived(dataset["derived_1d_bars"], _timestamp(decision_at))
        measurements = market_measurements(
            visible,
            derived_4h,
            derived_1d,
            decision_at=_timestamp(decision_at),
        )
        geometry = geometry_document(measurements)
        mark = _measurement_map(measurements)["E-MARK"]
        if mark is None:
            raise ContinuousExperimentError("MARK_UNKNOWN")
        records: list[dict[str, Any]] = []
        for arm_id in ARM_IDS:
            prior = states[arm_id]
            verify_self_digest(prior, "state_digest")
            feature_rows = _feature_observations(
                visible,
                decision_at=_timestamp(decision_at),
                requests=_feature_requests_for_state(config, prior),
            )
            pre_action, protection_events = _replay_protection(
                prior,
                arm_id=arm_id,
                bar=bar,
                financial=config["financial_contract"],
                rules=rules,
            )
            pre_action, funding_events = _apply_funding(
                pre_action,
                events=dataset["funding_events"],
                after=previous_decision_at,
                through=decision_at,
            )
            pre_action["risk_budget"] = _risk_document(
                pre_action, mark=mark, config=config
            )
            candidate_rows = _candidate_set(
                pre_action,
                decision_at=decision_at,
                mark=mark,
                geometry=geometry,
                feature_rows=feature_rows,
                cycle_index=cycle_index,
                config=config,
                rules=rules,
            )
            feasible = _feasible_ids(candidate_rows)
            context = _context_for_cycle(
                dataset=dataset,
                config=config,
                decision_index=decision_index,
                cycle_index=cycle_index,
                state=prior,
                pre_action_state=pre_action,
                candidate_rows=candidate_rows,
            )
            if arm_id == "STATIC_V1":
                action_id, reason = _static_action(
                    pre_action, cycle_index=cycle_index, feasible=feasible
                )
                agent_output = None
                agent_receipt = None
            elif arm_id == "DETERMINISTIC_CONTINUOUS":
                action_id, reason = _deterministic_action(
                    pre_action,
                    measurements=measurements,
                    feature_rows=feature_rows,
                    feasible=feasible,
                )
                agent_output = None
                agent_receipt = None
            else:
                packet = _agent_packet(
                    context=context, state=prior, feasible_ids=feasible
                )
                write_once_json(
                    run_root
                    / "decisions"
                    / "agent_packets"
                    / f"cycle-{cycle_index:03d}.json",
                    packet,
                )
                agent_output, agent_receipt, raw_events, raw_stderr = (
                    _invoke_strategy_agent(
                        packet=packet,
                        config=config,
                        cycle_index=cycle_index,
                        transport=codex_transport,
                    )
                )
                allowed = {
                    str(row["evidence_id"]) for row in context["market_measurements"]
                } | {
                    str(row["observation_id"])
                    for row in context["feature_observations"]
                }
                _validate_agent_output(
                    agent_output,
                    prior_state_digest=str(prior["state_digest"]),
                    prior_paths=prior["paths"],
                    prior_strategic_status=str(
                        prior["strategic_episode"]["strategic_status"]
                    ),
                    feasible_ids=feasible,
                    allowed_evidence_ids=allowed,
                )
                _write_once_bytes(
                    run_root
                    / "decisions"
                    / "agent_transport"
                    / f"cycle-{cycle_index:03d}.jsonl",
                    raw_events,
                )
                _write_once_bytes(
                    run_root
                    / "decisions"
                    / "agent_transport"
                    / f"cycle-{cycle_index:03d}.stderr",
                    raw_stderr,
                )
                write_once_json(
                    run_root
                    / "decisions"
                    / "agent_outputs"
                    / f"cycle-{cycle_index:03d}.json",
                    agent_output,
                )
                action_id = str(agent_output["selected_action"])
                reason = str(agent_output["decision_reason"])
            post_state, transition = _state_after_action(
                prior,
                pre_action,
                action=ActionId(action_id),
                action_reason=reason,
                agent_output=agent_output,
                decision_at=decision_at,
                mark=mark,
                geometry=geometry,
                feature_rows=feature_rows,
                cycle_index=cycle_index,
                config=config,
                rules=rules,
            )
            record = _decision_record(
                run_id=run_id,
                arm_id=arm_id,
                cycle_index=cycle_index,
                decision_index=decision_index,
                context=context,
                prior=prior,
                pre_action=pre_action,
                candidate_rows=candidate_rows,
                action=action_id,
                action_reason=reason,
                transition=transition,
                post_state=post_state,
                protection_events=protection_events,
                funding_events=funding_events,
                agent_output=agent_output,
                agent_receipt=agent_receipt,
            )
            write_once_json(
                run_root
                / "decisions"
                / "arms"
                / arm_id
                / f"cycle-{cycle_index:03d}.json",
                record,
            )
            records.append(record)
            states[arm_id] = post_state
            output_digests.append(record["decision_digest"])
        cycle = self_digest(
            {
                "schema_id": "continuous_cycle",
                "run_id": run_id,
                "cycle_index": cycle_index,
                "decision_index": decision_index,
                "decision_at": _timestamp(decision_at),
                "arm_decision_digests": [row["decision_digest"] for row in records],
                "agent_outcome_access": False,
                "system_mode": SYSTEM_MODE,
                "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
                "executable": False,
            },
            "cycle_digest",
        )
        write_once_json(cycle_path, cycle)
        receipt = _commit_cycle(
            runtime_root=runtime_root,
            run_id=run_id,
            cycle_index=cycle_index,
            decision_at=_timestamp(decision_at),
            records=records,
        )
        write_once_json(
            run_root / "decisions" / "commit_receipts" / f"cycle-{cycle_index:03d}.json",
            receipt,
        )
        commit_receipts.append(str(receipt["receipt_digest"]))
        previous_decision_at = decision_at
    recovered = FileUnitOfWork(Path(runtime_root), run_id).recover()
    terminal = self_digest(
        {
            "schema_id": "continuous_decision_terminal_receipt",
            "schema_version": "1.0.0",
            "run_id": run_id,
            "manifest_digest": manifest["manifest_digest"],
            "genesis_digest": genesis["genesis_digest"],
            "completed_cycle_count": len(indices),
            "completed_arm_decision_count": len(output_digests),
            "strategy_agent_output_count": len(indices),
            "decision_output_set_digest": canonical_digest(output_digests),
            "commit_receipt_set_digest": canonical_digest(commit_receipts),
            "event_sequence": recovered["event_sequence"],
            "event_chain_head_digest": recovered["event_digest"],
            "aggregate_state_heads": {
                arm_id: recovered["aggregate_heads"][f"continuous-state:{arm_id}"][
                    "state_digest"
                ]
                for arm_id in ARM_IDS
            },
            "terminal": True,
            "outcome_access_authorized_after_this_receipt": True,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "terminal_receipt_digest",
    )
    write_once_json(terminal_path, terminal)
    return terminal


def _snapshot_document(
    state: Mapping[str, Any], *, mark: Decimal, marked_at: datetime
) -> dict[str, Any]:
    portfolio = _portfolio_from_document(state["portfolio"])
    snapshot = mark_portfolio(
        portfolio, marks={"BTCUSDT": mark}, marked_at=marked_at
    )
    funding = _decimal(state["cumulative_funding"], "FUNDING_STATE_INVALID")
    slippage = _decimal(
        state["cumulative_slippage_cost"], "COST_STATE_INVALID"
    )
    net = snapshot.net_pnl - funding
    return {
        "marked_at": _timestamp(marked_at),
        "mark": canonical_decimal(mark),
        "realized_pnl_at_fill_prices_before_fees_and_funding": canonical_decimal(
            snapshot.realized_pnl_before_cost
        ),
        "unrealized_pnl_at_fill_prices": canonical_decimal(snapshot.unrealized_pnl),
        "fees": canonical_decimal(snapshot.total_fees),
        "slippage_cost_separately_attributed": canonical_decimal(slippage),
        "funding_positive_is_cost": canonical_decimal(funding),
        "net_pnl": canonical_decimal(net),
        "equity": canonical_decimal(snapshot.equity - funding),
        "gross_notional": canonical_decimal(snapshot.gross_notional),
        "open_risk_to_stop": (
            None
            if snapshot.open_risk_to_stop is None
            else canonical_decimal(snapshot.open_risk_to_stop)
        ),
        "unprotected_lot_ids": list(snapshot.unprotected_lot_ids),
    }


def _simulate_frozen_post_action(
    state: Mapping[str, Any],
    *,
    arm_id: str,
    dataset: Mapping[str, Any],
    decision_index: int,
    horizon_hours: int,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    bars = dataset["bars"]
    if decision_index + horizon_hours >= len(bars):
        raise ContinuousExperimentError("OUTCOME_HORIZON_INCOMPLETE")
    current = dict(state)
    previous_at = _parse_timestamp(bars[decision_index]["available_at"])
    protection_events: list[dict[str, Any]] = []
    funding_events: list[dict[str, Any]] = []
    for index in range(decision_index + 1, decision_index + horizon_hours + 1):
        bar = bars[index]
        current, protection = _replay_protection(
            current,
            arm_id=arm_id,
            bar=bar,
            financial=config["financial_contract"],
            rules=dataset["instrument_rules"],
        )
        current_at = _parse_timestamp(bar["available_at"])
        current, funding = _apply_funding(
            current,
            events=dataset["funding_events"],
            after=previous_at,
            through=current_at,
        )
        protection_events.extend(protection)
        funding_events.extend(funding)
        previous_at = current_at
    terminal_bar = bars[decision_index + horizon_hours]
    mark = _decimal(terminal_bar["close"], "BAR_CLOSE_INVALID")
    snapshot = _snapshot_document(current, mark=mark, marked_at=previous_at)
    return {
        "horizon_hours": horizon_hours,
        "terminal_bar_id": terminal_bar["bar_id"],
        "terminal_available_at": terminal_bar["available_at"],
        "terminal_state": current,
        "terminal_snapshot": snapshot,
        "protection_events": protection_events,
        "funding_events": funding_events,
    }


def _market_inputs_at(
    dataset: Mapping[str, Any],
    config: Mapping[str, Any],
    decision_index: int,
) -> tuple[
    datetime,
    Decimal,
    tuple[dict[str, Any], ...],
    list[dict[str, Any]],
    dict[str, Any],
]:
    bar = dataset["bars"][decision_index]
    decision_at = _parse_timestamp(bar["available_at"])
    decision_text = _timestamp(decision_at)
    visible = dataset["bars"][: decision_index + 1]
    measurements = market_measurements(
        visible,
        _visible_derived(dataset["derived_4h_bars"], decision_text),
        _visible_derived(dataset["derived_1d_bars"], decision_text),
        decision_at=decision_text,
    )
    features = _feature_observations(
        visible, decision_at=decision_text, requests=config["feature_requests"]
    )
    geometry = geometry_document(measurements)
    mark = _measurement_map(measurements).get("E-MARK")
    if mark is None:
        raise ContinuousExperimentError("MARK_UNKNOWN")
    return decision_at, mark, measurements, features, geometry


def _decision_outcome_row(
    *,
    record: Mapping[str, Any],
    dataset: Mapping[str, Any],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    decision_index = int(record["decision_index"])
    cycle_index = int(record["cycle_index"])
    arm_id = str(record["arm_id"])
    decision_at, mark, _, features, geometry = _market_inputs_at(
        dataset, config, decision_index
    )
    selected_state = record["post_accepted_state"]
    baseline_snapshot = _snapshot_document(
        selected_state, mark=mark, marked_at=decision_at
    )
    baseline_net = _decimal(baseline_snapshot["net_pnl"], "SNAPSHOT_INVALID")
    horizon_rows: list[dict[str, Any]] = []
    for horizon in config["dataset"]["outcome_horizons_hours"]:
        simulation = _simulate_frozen_post_action(
            selected_state,
            arm_id=arm_id,
            dataset=dataset,
            decision_index=decision_index,
            horizon_hours=int(horizon),
            config=config,
        )
        terminal_net = _decimal(
            simulation["terminal_snapshot"]["net_pnl"], "SNAPSHOT_INVALID"
        )
        horizon_rows.append(
            {
                "horizon_hours": int(horizon),
                "terminal_bar_id": simulation["terminal_bar_id"],
                "selected_action_forward_net_change": canonical_decimal(
                    terminal_net - baseline_net
                ),
                "selected_action_terminal_equity": simulation["terminal_snapshot"][
                    "equity"
                ],
                "protection_event_count": len(simulation["protection_events"]),
                "funding_event_count": len(simulation["funding_events"]),
            }
        )
    feasible_ids = tuple(str(value) for value in record["feasible_action_ids"])
    alternative_24h: list[dict[str, Any]] = []
    for action_id in feasible_ids:
        projected, _ = _apply_action(
            record["pre_action_state"],
            action=ActionId(action_id),
            decision_at=decision_at,
            mark=mark,
            geometry=geometry,
            feature_rows=features,
            cycle_index=cycle_index,
            config=config,
            rules=dataset["instrument_rules"],
            simulation_suffix=f"hindsight-{action_id}",
        )
        projected_snapshot = _snapshot_document(
            projected, mark=mark, marked_at=decision_at
        )
        projected_net = _decimal(
            projected_snapshot["net_pnl"], "SNAPSHOT_INVALID"
        )
        simulation = _simulate_frozen_post_action(
            projected,
            arm_id=arm_id,
            dataset=dataset,
            decision_index=decision_index,
            horizon_hours=24,
            config=config,
        )
        terminal_net = _decimal(
            simulation["terminal_snapshot"]["net_pnl"], "SNAPSHOT_INVALID"
        )
        alternative_24h.append(
            {
                "action_id": action_id,
                "forward_net_change": canonical_decimal(
                    terminal_net - projected_net
                ),
            }
        )
    best = max(
        alternative_24h,
        key=lambda row: (
            _decimal(row["forward_net_change"], "OUTCOME_VALUE_INVALID"),
            str(row["action_id"]),
        ),
    )
    selected_24 = next(
        row
        for row in alternative_24h
        if row["action_id"] == record["selected_action"]
    )
    opportunity_loss = _decimal(
        best["forward_net_change"], "OUTCOME_VALUE_INVALID"
    ) - _decimal(selected_24["forward_net_change"], "OUTCOME_VALUE_INVALID")
    value = {
        "arm_id": arm_id,
        "cycle_index": cycle_index,
        "decision_at": record["decision_at"],
        "selected_action": record["selected_action"],
        "horizons": horizon_rows,
        "then_feasible_24h_counterfactuals": alternative_24h,
        "hindsight_best_then_feasible_action_24h": best["action_id"],
        "selected_action_opportunity_loss_24h": canonical_decimal(
            opportunity_loss
        ),
        "opportunity_loss_not_actual_loss": True,
    }
    value["decision_outcome_digest"] = canonical_digest(value)
    return value


def _drawdown(
    equities: Sequence[Decimal], *, initial_equity: Decimal
) -> Decimal:
    peak = initial_equity
    maximum = ZERO
    for equity in equities:
        peak = max(peak, equity)
        if peak > ZERO:
            maximum = max(maximum, (peak - equity) / peak)
    return maximum


def _longest_true_run(values: Iterable[bool]) -> int:
    longest = current = 0
    for value in values:
        current = current + 1 if value else 0
        longest = max(longest, current)
    return longest


def _benchmark_core_hold(
    *,
    dataset: Mapping[str, Any],
    config: Mapping[str, Any],
    first_index: int,
    last_index: int,
) -> dict[str, Any]:
    financial = config["financial_contract"]
    rules = dataset["instrument_rules"]
    first = dataset["bars"][first_index]
    last = dataset["bars"][last_index]
    entry_mark = _decimal(first["close"], "BAR_CLOSE_INVALID")
    terminal_mark = _decimal(last["close"], "BAR_CLOSE_INVALID")
    tick = _decimal(rules["price_tick"], "INSTRUMENT_TICK_INVALID")
    step = _decimal(rules["quantity_step"], "INSTRUMENT_STEP_INVALID")
    equity = _decimal(financial["initial_equity_usdt"], "EQUITY_INVALID")
    fee_rate = _decimal(financial["fee_rate_per_fill"], "COST_POLICY_INVALID")
    slip_bps = _decimal(
        financial["adverse_slippage_bps_per_market_fill"], "COST_POLICY_INVALID"
    )
    fill = _market_fill(entry_mark, buy=True, slippage_bps=slip_bps, tick=tick)
    quantity = _snap_quantity(
        equity
        * _decimal(financial["core_notional_fraction"], "POSITION_POLICY_INVALID")
        / fill,
        step,
    )
    entry_fee = quantity * fill * fee_rate
    funding = ZERO
    first_at = _parse_timestamp(first["available_at"])
    last_at = _parse_timestamp(last["available_at"])
    for event in dataset["funding_events"]:
        event_at = _parse_timestamp(event["funding_time"])
        if first_at < event_at <= last_at:
            funding += (
                quantity
                * _decimal(event["mark_price"], "FUNDING_MARK_INVALID")
                * _decimal(event["funding_rate"], "FUNDING_RATE_INVALID")
            )
    gross = quantity * (terminal_mark - fill)
    net = gross - entry_fee - funding
    return {
        "entry_bar_id": first["bar_id"],
        "terminal_bar_id": last["bar_id"],
        "entry_reference_mark": canonical_decimal(entry_mark),
        "entry_fill": canonical_decimal(fill),
        "terminal_mark": canonical_decimal(terminal_mark),
        "quantity": canonical_decimal(quantity),
        "gross_pnl_at_fill_price": canonical_decimal(gross),
        "entry_fee": canonical_decimal(entry_fee),
        "funding_positive_is_cost": canonical_decimal(funding),
        "net_pnl": canonical_decimal(net),
        "net_return_on_initial_equity": canonical_decimal(net / equity),
        "policy": "CORE_NOTIONAL_BUY_AND_HOLD_WITH_SAME_ENTRY_COST_AND_OBSERVED_FUNDING",
    }


def _arm_sequential_metrics(
    *,
    arm_id: str,
    records: Sequence[Mapping[str, Any]],
    dataset: Mapping[str, Any],
    benchmark: Mapping[str, Any],
) -> dict[str, Any]:
    snapshots: list[dict[str, Any]] = []
    for record in records:
        index = int(record["decision_index"])
        bar = dataset["bars"][index]
        snapshots.append(
            _snapshot_document(
                record["post_accepted_state"],
                mark=_decimal(bar["close"], "BAR_CLOSE_INVALID"),
                marked_at=_parse_timestamp(bar["available_at"]),
            )
        )
    equities = [_decimal(row["equity"], "SNAPSHOT_INVALID") for row in snapshots]
    changes = [right - left for left, right in zip(equities, equities[1:])]
    final_state = records[-1]["post_accepted_state"]
    final = snapshots[-1]
    action_counts = dict(final_state["action_counts"])
    add_count = sum(
        int(action_counts.get(action.value, 0))
        for action in (ActionId.ADD_CONFIRMATION, ActionId.ADD_TREND)
    )
    add_opportunities = sum(
        any(
            row["action_id"] in {
                ActionId.ADD_CONFIRMATION.value,
                ActionId.ADD_TREND.value,
            }
            and row["hard_feasible"]
            for row in record["candidate_rows"]
        )
        for record in records
    )
    flat_flags = [
        not _open_lots(_portfolio_from_document(record["post_accepted_state"]["portfolio"]))
        for record in records
    ]
    net = _decimal(final["net_pnl"], "SNAPSHOT_INVALID")
    benchmark_net = _decimal(benchmark["net_pnl"], "SNAPSHOT_INVALID")
    initial_equity = _portfolio_from_document(
        records[0]["pre_action_state"]["portfolio"]
    ).initial_equity
    return {
        "arm_id": arm_id,
        "terminal_snapshot": final,
        "realized_pnl_before_fees_and_funding": final[
            "realized_pnl_at_fill_prices_before_fees_and_funding"
        ],
        "unrealized_pnl": final["unrealized_pnl_at_fill_prices"],
        "fees": final["fees"],
        "slippage": final["slippage_cost_separately_attributed"],
        "funding_positive_is_cost": final["funding_positive_is_cost"],
        "net_pnl": final["net_pnl"],
        "maximum_drawdown_fraction": canonical_decimal(
            _drawdown(equities, initial_equity=initial_equity)
        ),
        "minimum_one_hour_equity_change": canonical_decimal(
            min(changes) if changes else ZERO
        ),
        "flat_cycle_count": sum(flat_flags),
        "longest_flat_duration_hours": _longest_true_run(flat_flags),
        "reentry_delays_hours": list(final_state["reentry_delays_hours"]),
        "add_utilization": {
            "selected_add_count": add_count,
            "hard_feasible_add_opportunity_count": add_opportunities,
            "ratio": (
                None
                if add_opportunities == 0
                else canonical_decimal(
                    Decimal(add_count) / Decimal(add_opportunities)
                )
            ),
        },
        "action_counts": action_counts,
        "benchmark_core_hold_net_pnl": benchmark["net_pnl"],
        "opportunity_difference_vs_core_hold": canonical_decimal(
            net - benchmark_net
        ),
        "state_revision": final_state["revision"],
        "state_digest": final_state["state_digest"],
    }


def _aggregate_decision_metrics(
    rows: Sequence[Mapping[str, Any]], *, arm_id: str
) -> dict[str, Any]:
    by_horizon: list[dict[str, Any]] = []
    horizons = (1, 4, 8, 24)
    for horizon in horizons:
        values = [
            _decimal(
                next(
                    item
                    for item in row["horizons"]
                    if int(item["horizon_hours"]) == horizon
                )["selected_action_forward_net_change"],
                "OUTCOME_VALUE_INVALID",
            )
            for row in rows
        ]
        by_horizon.append(
            {
                "horizon_hours": horizon,
                "sum_selected_action_forward_net_change": canonical_decimal(
                    sum(values, ZERO)
                ),
                "mean_selected_action_forward_net_change": canonical_decimal(
                    sum(values, ZERO) / Decimal(len(values))
                ),
                "minimum_selected_action_forward_net_change": canonical_decimal(
                    min(values)
                ),
                "positive_count": sum(value > ZERO for value in values),
            }
        )
    selected_24 = [
        _decimal(
            next(
                item
                for item in row["horizons"]
                if int(item["horizon_hours"]) == 24
            )["selected_action_forward_net_change"],
            "OUTCOME_VALUE_INVALID",
        )
        for row in rows
    ]
    best_24 = [
        max(
            _decimal(item["forward_net_change"], "OUTCOME_VALUE_INVALID")
            for item in row["then_feasible_24h_counterfactuals"]
        )
        for row in rows
    ]
    opportunity_losses = [
        _decimal(row["selected_action_opportunity_loss_24h"], "OUTCOME_VALUE_INVALID")
        for row in rows
    ]
    best_total = sum(best_24, ZERO)
    return {
        "arm_id": arm_id,
        "by_horizon": by_horizon,
        "total_selected_action_opportunity_loss_24h": canonical_decimal(
            sum(opportunity_losses, ZERO)
        ),
        "mean_selected_action_opportunity_loss_24h": canonical_decimal(
            sum(opportunity_losses, ZERO) / Decimal(len(opportunity_losses))
        ),
        "hindsight_best_action_match_count_24h": sum(
            row["selected_action"]
            == row["hindsight_best_then_feasible_action_24h"]
            for row in rows
        ),
        "path_capture_ratio_vs_best_then_feasible_24h": (
            None
            if best_total <= ZERO
            else canonical_decimal(sum(selected_24, ZERO) / best_total)
        ),
        "overlapping_horizon_warning": True,
    }


def _descriptive_net_leadership(
    sequential_metrics: Sequence[Mapping[str, Any]],
) -> tuple[str, list[str]]:
    if not sequential_metrics:
        raise ContinuousExperimentError("SEQUENTIAL_METRICS_EMPTY")
    by_arm = {
        str(row["arm_id"]): row for row in sequential_metrics
    }
    best_net = max(
        _decimal(row["net_pnl"], "RESULT_VALUE_INVALID")
        for row in sequential_metrics
    )
    leaders = [
        arm_id
        for arm_id in ARM_IDS
        if arm_id in by_arm
        and _decimal(
            by_arm[arm_id]["net_pnl"], "RESULT_VALUE_INVALID"
        )
        == best_net
    ]
    if not leaders:
        raise ContinuousExperimentError("SEQUENTIAL_METRICS_INVALID")
    return (leaders[0] if len(leaders) == 1 else "TIE"), leaders


def _verify_decision_terminal(
    *,
    runtime_root: Path,
    run_id: str,
    manifest: Mapping[str, Any],
    terminal: Mapping[str, Any],
) -> None:
    verify_self_digest(terminal, "terminal_receipt_digest")
    expected_cycles = int(manifest["decision_count"])
    if (
        terminal.get("run_id") != run_id
        or terminal.get("manifest_digest") != manifest["manifest_digest"]
        or terminal.get("terminal") is not True
        or int(terminal.get("completed_cycle_count", -1)) != expected_cycles
        or int(terminal.get("completed_arm_decision_count", -1))
        != expected_cycles * len(ARM_IDS)
        or int(terminal.get("strategy_agent_output_count", -1)) != expected_cycles
        or terminal.get("outcome_access_authorized_after_this_receipt") is not True
    ):
        raise ContinuousExperimentError("OUTCOME_ACCESS_BEFORE_TERMINAL_RECEIPT")
    genesis = load_json_strict(
        Path(runtime_root) / run_id / "decisions" / "genesis.json"
    )
    verify_self_digest(genesis, "genesis_digest")
    if (
        genesis.get("run_id") != run_id
        or genesis.get("manifest_digest") != manifest["manifest_digest"]
        or terminal.get("genesis_digest") != genesis["genesis_digest"]
        or genesis.get("outcome_access") is not False
    ):
        raise ContinuousExperimentError("DECISION_GENESIS_MISMATCH")
    recovered = FileUnitOfWork(Path(runtime_root), run_id).recover()
    if (
        recovered["event_sequence"] != terminal["event_sequence"]
        or recovered["event_digest"] != terminal["event_chain_head_digest"]
    ):
        raise ContinuousExperimentError("EVENT_CHAIN_HEAD_MISMATCH")
    for arm_id in ARM_IDS:
        head = recovered["aggregate_heads"].get(f"continuous-state:{arm_id}")
        if (
            head is None
            or head["state_digest"]
            != terminal["aggregate_state_heads"][arm_id]
        ):
            raise ContinuousExperimentError("AGGREGATE_STATE_HEAD_MISMATCH")


def _report_markdown(result: Mapping[str, Any]) -> bytes:
    lines = [
        "# Theory Agent V2 最小连续 P0 原始结果",
        "",
        f"- 运行：`{result['run_id']}`",
        f"- 状态：`{result['terminal_verdict']}`",
        f"- 连续决策：{result['completed_cycle_count']} 个 1h 时点",
        "- 证据边界：历史反事实回放；不是同时采集、预测有效、盈利或生产证明。",
        "",
        "| 策略 | 净盈亏 USDT | 最大回撤 | 相对 CORE 持有机会差 | 24h 动作机会损失 |",
        "|---|---:|---:|---:|---:|",
    ]
    decision_by_arm = {
        row["arm_id"]: row for row in result["decision_metric_summary"]
    }
    for row in result["sequential_metrics"]:
        decision = decision_by_arm[row["arm_id"]]
        lines.append(
            "| {arm} | {net} | {dd} | {opp} | {loss} |".format(
                arm=row["arm_id"],
                net=row["net_pnl"],
                dd=row["maximum_drawdown_fraction"],
                opp=row["opportunity_difference_vs_core_hold"],
                loss=decision["total_selected_action_opportunity_loss_24h"],
            )
        )
    funding_note = (
        "费用、滑点和 funding rate 已分开记录；OKX funding 结算价格使用结算前"
        "已收盘交易 K 线 close 代理，因此不构成 cost-complete 结果。"
        if not result.get("claims", {}).get("cost_complete", False)
        else "费用、滑点和公开 funding 已分开记录；净值只扣一次滑点（滑点已进入成交价）。"
    )
    leadership_line = (
        "描述性净结果并列策略："
        + "、".join(
            f"`{arm_id}`"
            for arm_id in result["descriptive_net_leaders"]
        )
        + "。"
        if result["descriptive_net_leader"] == "TIE"
        else f"描述性净结果领先策略：`{result['descriptive_net_leader']}`。"
    )
    lines.extend(
        [
            "",
            "## 结果边界",
            "",
            funding_note,
            "多 horizon 动作结果彼此重叠，只作描述；hindsight best 仅用于机会损失诊断。",
            "",
            "## 结论",
            "",
            leadership_line,
            "单窗口结果只支持保留、裁剪或重做下一次事前冻结研究，不支持交易授权。",
            "",
        ]
    )
    return "\n".join(lines).encode("utf-8")


def _materialize_artifact(
    *,
    run_root: Path,
    artifact_root: Path,
    manifest: Mapping[str, Any],
    config: Mapping[str, Any],
    dataset: Mapping[str, Any],
    terminal: Mapping[str, Any],
    decisions: Mapping[str, Sequence[Mapping[str, Any]]],
    decision_outcomes: Mapping[str, Sequence[Mapping[str, Any]]],
    result: Mapping[str, Any],
) -> Path:
    target = Path(artifact_root).expanduser().resolve() / str(manifest["run_id"])
    genesis = load_json_strict(run_root / "decisions" / "genesis.json")
    verify_self_digest(genesis, "genesis_digest")
    indices = tuple(int(value) for value in manifest["selected_decision_indices"])
    warmup = int(config["dataset"]["minimum_visible_history_bars"])
    maximum_horizon = max(int(value) for value in config["dataset"]["outcome_horizons_hours"])
    start = max(0, indices[0] - warmup + 1)
    end = indices[-1] + maximum_horizon + 1
    evidence = self_digest(
        {
            "schema_id": "continuous_p0_shareable_market_evidence",
            "run_id": manifest["run_id"],
            "source_dataset_digest": dataset["dataset_digest"],
            "bars": dataset["bars"][start:end],
            "funding_events": [
                row
                for row in dataset["funding_events"]
                if dataset["bars"][start]["open_time_ms"]
                <= row["funding_time_ms"]
                <= dataset["bars"][end - 1]["close_time_ms"]
            ],
            "instrument_rules": dataset["instrument_rules"],
            "selected_decision_indices_in_source_dataset": list(indices),
            "source_slice_start_index": start,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "evidence_digest",
    )
    raw_decisions = self_digest(
        {
            "schema_id": "continuous_p0_raw_decisions",
            "run_id": manifest["run_id"],
            "arms": {arm_id: list(decisions[arm_id]) for arm_id in ARM_IDS},
            "agent_outputs_are_preoutcome": True,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "raw_decisions_digest",
    )
    raw_outcomes = self_digest(
        {
            "schema_id": "continuous_p0_raw_decision_outcomes",
            "run_id": manifest["run_id"],
            "arms": {
                arm_id: list(decision_outcomes[arm_id]) for arm_id in ARM_IDS
            },
            "opened_after_terminal_receipt_digest": terminal[
                "terminal_receipt_digest"
            ],
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "raw_outcomes_digest",
    )
    documents = {
        "config.json": config,
        "manifest.json": manifest,
        "market_evidence.json": evidence,
        "decision_genesis.json": genesis,
        "decision_terminal_receipt.json": terminal,
        "raw_decisions.json": raw_decisions,
        "raw_decision_outcomes.json": raw_outcomes,
        "result.json": result,
    }
    for name, document in documents.items():
        write_once_json(target / name, document)
    _write_once_bytes(target / "REPORT.md", _report_markdown(result))
    file_digests = {
        name: _sha256_bytes((target / name).read_bytes())
        for name in (*documents, "REPORT.md")
    }
    artifact_manifest = self_digest(
        {
            "schema_id": "continuous_p0_artifact_manifest",
            "run_id": manifest["run_id"],
            "files": file_digests,
            "runtime_source_root": str(run_root),
            "claims": result["claims"],
        },
        "artifact_manifest_digest",
    )
    write_once_json(target / "artifact_manifest.json", artifact_manifest)
    return target


def evaluate_continuous_experiment(
    *,
    runtime_root: Path,
    run_id: str,
    artifact_root: Path,
) -> dict[str, Any]:
    """Open outcomes only after the complete decision terminal receipt."""

    run_root, manifest, config, dataset = _load_run_documents(runtime_root, run_id)
    terminal = load_json_strict(run_root / "decisions" / "terminal_receipt.json")
    _verify_decision_terminal(
        runtime_root=runtime_root,
        run_id=run_id,
        manifest=manifest,
        terminal=terminal,
    )
    result_path = run_root / "evaluation" / "result.json"
    if result_path.exists():
        result = load_json_strict(result_path)
        verify_self_digest(result, "result_digest")
        return result
    count = int(manifest["decision_count"])
    decisions: dict[str, list[dict[str, Any]]] = {arm_id: [] for arm_id in ARM_IDS}
    decision_outcomes: dict[str, list[dict[str, Any]]] = {
        arm_id: [] for arm_id in ARM_IDS
    }
    for arm_id in ARM_IDS:
        expected_prior: str | None = None
        for cycle_index in range(count):
            record = load_json_strict(
                run_root
                / "decisions"
                / "arms"
                / arm_id
                / f"cycle-{cycle_index:03d}.json"
            )
            verify_self_digest(record, "decision_digest")
            prior_digest = str(record["prior_accepted_state_digest"])
            if expected_prior is not None and prior_digest != expected_prior:
                raise ContinuousExperimentError(
                    "PRIOR_ACCEPTED_STATE_DIGEST_MISMATCH"
                )
            expected_prior = str(record["post_accepted_state"]["state_digest"])
            decisions[arm_id].append(record)
            outcome = _decision_outcome_row(
                record=record, dataset=dataset, config=config
            )
            write_once_json(
                run_root
                / "evaluation"
                / "decisions"
                / arm_id
                / f"cycle-{cycle_index:03d}.json",
                outcome,
            )
            decision_outcomes[arm_id].append(outcome)
    indices = tuple(int(value) for value in manifest["selected_decision_indices"])
    benchmark = _benchmark_core_hold(
        dataset=dataset,
        config=config,
        first_index=indices[0],
        last_index=indices[-1],
    )
    sequential = [
        _arm_sequential_metrics(
            arm_id=arm_id,
            records=decisions[arm_id],
            dataset=dataset,
            benchmark=benchmark,
        )
        for arm_id in ARM_IDS
    ]
    decision_summary = [
        _aggregate_decision_metrics(decision_outcomes[arm_id], arm_id=arm_id)
        for arm_id in ARM_IDS
    ]
    leader, leaders = _descriptive_net_leadership(sequential)
    funding_cost_quality = str(dataset.get("funding_cost_quality", "UNKNOWN"))
    cost_complete = funding_cost_quality == "OBSERVED_RATE_AND_PROVIDER_MARK_PRICE"
    limitations = [
        "HISTORICAL_COUNTERFACTUAL_REPLAY_NOT_CONTEMPORANEOUS_AGENT_OPERATION",
        "ONE_16_HOUR_DECISION_WINDOW",
        "OVERLAPPING_FORWARD_HORIZONS_ARE_DESCRIPTIVE",
        "PUBLIC_KLINE_AND_FUNDING_ONLY_OI_BOOK_LIQUIDATIONS_UNKNOWN",
        "LONG_ONLY_REGISTERED_ACTION_SPACE",
    ]
    if not cost_complete:
        limitations.append(
            "FUNDING_SETTLEMENT_MARK_USES_PRECEDING_TRADE_CANDLE_CLOSE_PROXY_"
            "NOT_COST_COMPLETE"
        )
    result = self_digest(
        {
            "schema_id": "continuous_p0_result",
            "schema_version": "1.2.0",
            "run_id": run_id,
            "manifest_digest": manifest["manifest_digest"],
            "decision_terminal_receipt_digest": terminal[
                "terminal_receipt_digest"
            ],
            "completed_cycle_count": count,
            "completed_arm_decision_count": count * len(ARM_IDS),
            "sequential_metrics": sequential,
            "decision_metric_summary": decision_summary,
            "benchmark_core_hold": benchmark,
            "funding_cost_quality": funding_cost_quality,
            "descriptive_net_leader": leader,
            "descriptive_net_leaders": leaders,
            "terminal_verdict": "RAW_RESULT_COMPLETE_DESCRIPTIVE_ONLY",
            "acceptance": {
                "genesis_to_terminal_continuous": True,
                "prior_accepted_state_consumed_each_cycle": True,
                "lot_role_risk_budget_and_reentry_persisted": True,
                "available_at_lte_decision_at": True,
                "actions_trace_to_path_evidence_risk_cost_and_feasible_set": True,
                "fees_slippage_and_funding_separated": True,
                "multi_horizon_drawdown_tail_flat_reentry_add_and_opportunity_recorded": True,
                "agent_transport_not_outcome_source": True,
            },
            "claims": {
                "predictive_validity_proven": False,
                "profitability_proven": False,
                "production_ready": False,
                "paper_or_live_authorized": False,
                "contemporaneous_collection_proven": False,
                "served_model_attested": False,
                "single_short_window_generalization_proven": False,
                "cost_complete": cost_complete,
            },
            "limitations": limitations,
            "system_mode": SYSTEM_MODE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        "result_digest",
    )
    write_once_json(result_path, result)
    artifact_path = _materialize_artifact(
        run_root=run_root,
        artifact_root=artifact_root,
        manifest=manifest,
        config=config,
        dataset=dataset,
        terminal=terminal,
        decisions=decisions,
        decision_outcomes=decision_outcomes,
        result=result,
    )
    completion = self_digest(
        {
            "schema_id": "continuous_p0_evaluation_completion",
            "run_id": run_id,
            "result_digest": result["result_digest"],
            "artifact_path": str(artifact_path),
            "completed_at": _timestamp(datetime.now(UTC)),
        },
        "completion_digest",
    )
    write_once_json(run_root / "evaluation" / "completion.json", completion)
    return result


__all__ = [
    "ContinuousExperimentError",
    "FeatureObservation",
    "FeatureRequest",
    "FrozenContinuousRun",
    "freeze_continuous_experiment",
    "evaluate_continuous_experiment",
    "run_continuous_decisions",
]
