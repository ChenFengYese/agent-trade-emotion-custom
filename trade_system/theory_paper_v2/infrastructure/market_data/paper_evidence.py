"""Derive paper observations from already admitted asset data slices.

The adapter reuses ``AssetDataProfileService`` and therefore the existing
``FileRawCaptureStore`` behind it.  It owns no raw data and never accepts a
caller-provided price merely because the caller also supplied a known digest.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from ...application.market_cycle.data_profiles import AssetDataProfileService
from ...domain.contracts.canonical import canonical_decimal
from ...domain.market_cycle.data import AssetDataSliceV1
from ...domain.market_cycle.paper import PaperMarketSliceV1


class PaperMarketEvidenceConfigurationError(ValueError):
    """The paper evidence scope or an admitted slice is inconsistent."""


@dataclass(frozen=True, slots=True)
class PaperAssetEvidenceBinding:
    """Finite symbol/profile/cycle scope admitted for paper observation."""

    symbol: str
    profile_id: str
    cycle_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        cycles = tuple(self.cycle_ids)
        if (
            not isinstance(self.symbol, str)
            or not self.symbol
            or not isinstance(self.profile_id, str)
            or not self.profile_id
            or not cycles
            or len(cycles) != len(set(cycles))
            or any(not isinstance(item, str) or not item for item in cycles)
        ):
            raise PaperMarketEvidenceConfigurationError(
                "PAPER_MARKET_EVIDENCE_BINDING_INVALID"
            )
        object.__setattr__(self, "cycle_ids", cycles)


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _mapping(value: object, *, code: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise PaperMarketEvidenceConfigurationError(code)
    return value


def _price_level(value: object, *, code: str) -> tuple[str, str]:
    row = _mapping(value, code=code)
    price = row.get("price")
    size = row.get("size_contracts")
    if not isinstance(price, str) or not isinstance(size, str):
        raise PaperMarketEvidenceConfigurationError(code)
    return canonical_decimal(Decimal(price)), canonical_decimal(Decimal(size))


class AdmittedAssetSlicePaperMarketEvidence:
    """Implement ``PaperMarketEvidencePort`` by exact slice derivation.

    ``derive_slices`` is the intended producer API.  ``verifies_market_slice``
    independently replays the finite admitted cycle set and accepts only a
    value exactly equal to one of those derived immutable observations.
    """

    def __init__(
        self,
        *,
        profiles: AssetDataProfileService,
        bindings: Sequence[PaperAssetEvidenceBinding],
    ) -> None:
        if not isinstance(profiles, AssetDataProfileService):
            raise PaperMarketEvidenceConfigurationError(
                "PAPER_MARKET_DATA_PROFILE_SERVICE_INVALID"
            )
        supplied = tuple(bindings)
        if (
            not supplied
            or not all(isinstance(item, PaperAssetEvidenceBinding) for item in supplied)
            or len({item.symbol for item in supplied}) != len(supplied)
        ):
            raise PaperMarketEvidenceConfigurationError(
                "PAPER_MARKET_EVIDENCE_BINDINGS_INVALID"
            )
        for item in supplied:
            profile = profiles.require_profile(item.profile_id)
            if profile.instrument_id != item.symbol:
                raise PaperMarketEvidenceConfigurationError(
                    "PAPER_MARKET_EVIDENCE_PROFILE_SYMBOL_MISMATCH"
                )
        self._profiles = profiles
        self._bindings = MappingProxyType({item.symbol: item for item in supplied})

    def derive_slices(self, symbol: str) -> tuple[PaperMarketSliceV1, ...]:
        binding = self._bindings.get(symbol)
        if binding is None:
            return ()
        result: list[PaperMarketSliceV1] = []
        for cycle_id in binding.cycle_ids:
            replay = self._profiles.replay(binding.profile_id, cycle_id=cycle_id)
            if replay.status != "ADMITTED" or replay.data_slice is None:
                continue
            if replay.data_slice.instrument_identity.venue_symbol != symbol:
                raise PaperMarketEvidenceConfigurationError(
                    "PAPER_MARKET_EVIDENCE_SLICE_SYMBOL_MISMATCH"
                )
            result.extend(self._derive_one(replay.data_slice))
        # A set removes duplicate views without creating another durable index.
        unique = set(result)
        return tuple(
            sorted(
                unique,
                key=lambda item: (
                    _moment(item.available_at),
                    _moment(item.observed_at),
                    item.granularity,
                    item.source_sha256,
                ),
            )
        )

    def latest_order_book_slice(self, symbol: str) -> PaperMarketSliceV1 | None:
        quotes = [
            item for item in self.derive_slices(symbol) if item.granularity == "QUOTE"
        ]
        return None if not quotes else quotes[-1]

    def verifies_market_slice(self, market: PaperMarketSliceV1) -> bool:
        if not isinstance(market, PaperMarketSliceV1):
            return False
        return market in self.derive_slices(market.symbol)

    @staticmethod
    def _derive_one(data_slice: AssetDataSliceV1) -> tuple[PaperMarketSliceV1, ...]:
        symbol = data_slice.instrument_identity.venue_symbol
        derived: list[PaperMarketSliceV1] = []
        book = data_slice.optional_observations.get("okx_order_book")
        if book is not None:
            book_value = _mapping(book.get("value"), code="PAPER_ORDER_BOOK_INVALID")
            bids = book_value.get("bids")
            asks = book_value.get("asks")
            if not isinstance(bids, (tuple, list)) or not bids or not isinstance(
                asks, (tuple, list)
            ) or not asks:
                raise PaperMarketEvidenceConfigurationError("PAPER_ORDER_BOOK_INVALID")
            bid_levels = [_price_level(item, code="PAPER_ORDER_BOOK_BID_INVALID") for item in bids]
            ask_levels = [_price_level(item, code="PAPER_ORDER_BOOK_ASK_INVALID") for item in asks]
            best_bid, bid_size = max(bid_levels, key=lambda item: Decimal(item[0]))
            best_ask, ask_size = min(ask_levels, key=lambda item: Decimal(item[0]))
            visible = canonical_decimal(min(Decimal(bid_size), Decimal(ask_size)))
            derived.append(
                PaperMarketSliceV1(
                    symbol=symbol,
                    observed_at=str(book["observed_at"]),
                    available_at=str(book["available_at"]),
                    source_sha256=str(book["raw_sha256"]),
                    granularity="QUOTE",
                    path_status="UNORDERED",
                    bid=best_bid,
                    ask=best_ask,
                    available_quantity=visible,
                )
            )

        trades = data_slice.optional_observations.get("okx_recent_trades")
        if trades is not None:
            rows = trades.get("value")
            if not isinstance(rows, (tuple, list)) or not rows:
                raise PaperMarketEvidenceConfigurationError("PAPER_RECENT_TRADES_INVALID")
            latest = max(
                (_mapping(item, code="PAPER_RECENT_TRADE_INVALID") for item in rows),
                key=lambda item: _moment(str(item.get("provider_as_of"))),
            )
            derived.append(
                PaperMarketSliceV1(
                    symbol=symbol,
                    observed_at=str(latest["provider_as_of"]),
                    available_at=str(trades["available_at"]),
                    source_sha256=str(trades["raw_sha256"]),
                    granularity="TRADE",
                    path_status="UNORDERED",
                    last=str(latest["price"]),
                    available_quantity=str(latest["size_contracts"]),
                )
            )

        candles = data_slice.core_observations["closed_15m_bars"]
        rows = candles.get("value")
        if not isinstance(rows, (tuple, list)) or not rows:
            raise PaperMarketEvidenceConfigurationError("PAPER_CLOSED_BARS_INVALID")
        latest_bar = max(
            (_mapping(item, code="PAPER_CLOSED_BAR_INVALID") for item in rows),
            key=lambda item: _moment(str(item.get("closed_at"))),
        )
        derived.append(
            PaperMarketSliceV1(
                symbol=symbol,
                observed_at=str(latest_bar["closed_at"]),
                available_at=str(candles["available_at"]),
                source_sha256=str(candles["raw_sha256"]),
                granularity="BAR",
                path_status="UNORDERED",
                last=str(latest_bar["close"]),
                low=str(latest_bar["low"]),
                high=str(latest_bar["high"]),
            )
        )
        return tuple(derived)


__all__ = [
    "AdmittedAssetSlicePaperMarketEvidence",
    "PaperAssetEvidenceBinding",
    "PaperMarketEvidenceConfigurationError",
]
