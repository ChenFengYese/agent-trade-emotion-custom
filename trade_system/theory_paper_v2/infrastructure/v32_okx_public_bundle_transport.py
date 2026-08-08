"""Concrete public-only OKX aggregate transport for the V3.2 collector.

The collector invokes this adapter once.  Inside that single transaction the
adapter issues the twelve frozen public requests exactly once each, beginning
with provider time so closed-candle pagination is point-in-time reproducible.
Required-component failure aborts the transaction; optional-component failure
is represented as typed UNKNOWN.  No credential, account or order endpoint is
reachable from this module.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import socket
from typing import Any, Callable, Mapping, Protocol
import urllib.error
import urllib.parse
import urllib.request

from ..domain.contracts.canonical import canonical_bytes
from .v32_public_source_collector import (
    OKX_INSTRUMENT_ID,
    OKX_PUBLIC_BASE_URL,
    RAW_BUNDLE_SCHEMA_ID,
    RAW_BUNDLE_SCHEMA_VERSION,
)


class V32OkxPublicBundleTransportError(OSError):
    """A required public request or the aggregate envelope failed."""


class _Response(Protocol):
    status: int

    def read(self, amount: int = -1) -> bytes: ...
    def geturl(self) -> str: ...
    def __enter__(self) -> "_Response": ...
    def __exit__(self, *args: object) -> None: ...


class _Opener(Protocol):
    def open(self, request: urllib.request.Request, timeout: float) -> _Response: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


Clock = Callable[[], str]

_MAX_COMPONENT_BYTES = 2 * 1024 * 1024
_REQUIRED = frozenset(
    {
        "SERVER_TIME",
        "INSTRUMENT",
        "TICKER",
        "MARK_PRICE",
        "CLOSED_CANDLES_15M",
        "CLOSED_CANDLES_1H",
        "CLOSED_CANDLES_4H",
        "CLOSED_CANDLES_1D",
    }
)
_OPTIONAL = frozenset(
    {
        "OPEN_INTEREST",
        "FUNDING_RATE",
        "ORDER_BOOK",
        "RECENT_TRADES",
    }
)
_ORDER = (
    "SERVER_TIME",
    "INSTRUMENT",
    "TICKER",
    "MARK_PRICE",
    "CLOSED_CANDLES_15M",
    "CLOSED_CANDLES_1H",
    "CLOSED_CANDLES_4H",
    "CLOSED_CANDLES_1D",
    "OPEN_INTEREST",
    "FUNDING_RATE",
    "ORDER_BOOK",
    "RECENT_TRADES",
)
_PATHS = {
    "SERVER_TIME": "/api/v5/public/time",
    "INSTRUMENT": "/api/v5/public/instruments",
    "TICKER": "/api/v5/market/ticker",
    "MARK_PRICE": "/api/v5/public/mark-price",
    "CLOSED_CANDLES_15M": "/api/v5/market/history-candles",
    "CLOSED_CANDLES_1H": "/api/v5/market/history-candles",
    "CLOSED_CANDLES_4H": "/api/v5/market/history-candles",
    "CLOSED_CANDLES_1D": "/api/v5/market/history-candles",
    "OPEN_INTEREST": "/api/v5/public/open-interest",
    "FUNDING_RATE": "/api/v5/public/funding-rate",
    "ORDER_BOOK": "/api/v5/market/books",
    "RECENT_TRADES": "/api/v5/market/trades",
}

if (
    len(_ORDER) != 12
    or len(set(_ORDER)) != 12
    or set(_ORDER) != set(_PATHS)
    or _REQUIRED & _OPTIONAL
    or _REQUIRED | _OPTIONAL != set(_ORDER)
):
    raise RuntimeError("V32_OKX_TRANSPORT_STATIC_POLICY_INVALID")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _time(value: Any) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise V32OkxPublicBundleTransportError("V32_OKX_TRANSPORT_CLOCK_INVALID")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise V32OkxPublicBundleTransportError(
            "V32_OKX_TRANSPORT_CLOCK_INVALID"
        ) from exc
    if parsed.tzinfo is None:
        raise V32OkxPublicBundleTransportError("V32_OKX_TRANSPORT_CLOCK_INVALID")
    canonical = parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if canonical != value:
        raise V32OkxPublicBundleTransportError("V32_OKX_TRANSPORT_CLOCK_INVALID")
    return value


def _okx_server_time(body: str) -> int:
    try:
        document = json.loads(body)
        if (
            not isinstance(document, Mapping)
            or document.get("code") != "0"
            or not isinstance(document.get("data"), list)
            or len(document["data"]) != 1
            or not isinstance(document["data"][0], Mapping)
        ):
            raise ValueError("shape")
        value = document["data"][0].get("ts")
        if not isinstance(value, str) or not value.isdigit():
            raise ValueError("timestamp")
        milliseconds = int(value)
        if milliseconds <= 0:
            raise ValueError("timestamp")
        return milliseconds
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise V32OkxPublicBundleTransportError(
            "V32_OKX_TRANSPORT_SERVER_TIME_INVALID"
        ) from exc


def _queries(instrument_id: str, server_ms: int) -> dict[str, dict[str, str]]:
    buckets = {
        "15M": (server_ms // 900_000) * 900_000,
        "1H": (server_ms // 3_600_000) * 3_600_000,
        "4H": (server_ms // 14_400_000) * 14_400_000,
        "1D": (server_ms // 86_400_000) * 86_400_000,
    }
    return {
        "SERVER_TIME": {},
        "INSTRUMENT": {"instId": instrument_id, "instType": "SWAP"},
        "TICKER": {"instId": instrument_id},
        "MARK_PRICE": {"instId": instrument_id, "instType": "SWAP"},
        "CLOSED_CANDLES_15M": {
            "after": str(buckets["15M"]),
            "bar": "15m",
            "instId": instrument_id,
            "limit": "96",
        },
        "CLOSED_CANDLES_1H": {
            "after": str(buckets["1H"]),
            "bar": "1H",
            "instId": instrument_id,
            "limit": "168",
        },
        "CLOSED_CANDLES_4H": {
            "after": str(buckets["4H"]),
            "bar": "4H",
            "instId": instrument_id,
            "limit": "90",
        },
        "CLOSED_CANDLES_1D": {
            "after": str(buckets["1D"]),
            "bar": "1Dutc",
            "instId": instrument_id,
            "limit": "60",
        },
        "OPEN_INTEREST": {"instId": instrument_id, "instType": "SWAP"},
        "FUNDING_RATE": {"instId": instrument_id},
        "ORDER_BOOK": {"instId": instrument_id, "sz": "50"},
        "RECENT_TRADES": {"instId": instrument_id, "limit": "100"},
    }


class V32OkxPublicBundleTransport:
    """One-shot HTTPS transport with an injected opener for focused tests."""

    def __init__(
        self,
        *,
        clock: Clock = _utc_now,
        opener: _Opener | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        if not isinstance(timeout_seconds, (int, float)) or isinstance(
            timeout_seconds, bool
        ) or not 0 < float(timeout_seconds) <= 30:
            raise V32OkxPublicBundleTransportError(
                "V32_OKX_TRANSPORT_TIMEOUT_INVALID"
            )
        self._clock = clock
        self._opener = opener or urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect(), urllib.request.HTTPSHandler()
        )
        self._timeout = float(timeout_seconds)
        self._consumed = False

    def _request(self, component_id: str, query: Mapping[str, str]) -> dict[str, Any]:
        started = _time(self._clock())
        encoded = urllib.parse.urlencode(sorted(query.items()))
        url = OKX_PUBLIC_BASE_URL + _PATHS[component_id]
        if encoded:
            url += "?" + encoded
        parsed = urllib.parse.urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "www.okx.com"
            or parsed.port not in {None, 443}
            or not parsed.path.startswith("/api/v5/")
        ):
            raise V32OkxPublicBundleTransportError(
                "V32_OKX_TRANSPORT_ENDPOINT_INVALID"
            )
        request = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Accept": "application/json",
                "User-Agent": "agent-trade-emotion-v32-public-research/1.0",
            },
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                final_url = response.geturl()
                if not isinstance(final_url, str) or final_url != url:
                    raise V32OkxPublicBundleTransportError(
                        f"V32_OKX_TRANSPORT_{component_id}_REDIRECT_FORBIDDEN"
                    )
                status = int(response.status)
                raw = response.read(_MAX_COMPONENT_BYTES + 1)
            received = _time(self._clock())
            if status != 200 or not raw or len(raw) > _MAX_COMPONENT_BYTES:
                raise V32OkxPublicBundleTransportError(
                    f"V32_OKX_TRANSPORT_{component_id}_RESPONSE_INVALID"
                )
            body = raw.decode("utf-8", errors="strict")
            # Parse only the public OKX envelope here.  Component semantics are
            # owned by the raw-first collector after durable persistence.
            envelope = json.loads(body)
            if (
                not isinstance(envelope, Mapping)
                or envelope.get("code") != "0"
                or not isinstance(envelope.get("data"), list)
            ):
                raise V32OkxPublicBundleTransportError(
                    f"V32_OKX_TRANSPORT_{component_id}_ENVELOPE_INVALID"
                )
            return {
                "component_id": component_id,
                "method": "GET",
                "path": _PATHS[component_id],
                "query": dict(sorted(query.items())),
                "status": "OBSERVED",
                "http_status": 200,
                "body_utf8": body,
                "error_code": None,
                "request_started_at": started,
                "response_received_at": received,
                "attempt_number": 1,
                "retry_allowed": False,
            }
        except (
            UnicodeError,
            json.JSONDecodeError,
            socket.timeout,
            TimeoutError,
            urllib.error.HTTPError,
            urllib.error.URLError,
            ConnectionError,
            OSError,
        ) as exc:
            received = _time(self._clock())
            if component_id in _REQUIRED:
                if isinstance(exc, V32OkxPublicBundleTransportError):
                    raise
                raise V32OkxPublicBundleTransportError(
                    f"V32_OKX_TRANSPORT_{component_id}_FAILED"
                ) from exc
            return {
                "component_id": component_id,
                "method": "GET",
                "path": _PATHS[component_id],
                "query": dict(sorted(query.items())),
                "status": "UNKNOWN",
                "http_status": None,
                "body_utf8": None,
                "error_code": f"PUBLIC_{component_id}_UNAVAILABLE",
                "request_started_at": started,
                "response_received_at": received,
                "attempt_number": 1,
                "retry_allowed": False,
            }

    def fetch_once(self, *, instrument_id: str) -> bytes:
        if instrument_id != OKX_INSTRUMENT_ID:
            raise V32OkxPublicBundleTransportError(
                "V32_OKX_TRANSPORT_INSTRUMENT_INVALID"
            )
        if self._consumed:
            raise V32OkxPublicBundleTransportError(
                "V32_OKX_TRANSPORT_ATTEMPT_ALREADY_CONSUMED"
            )
        # Set before the first physical request.  Required failure therefore
        # cannot be retried through the same aggregate transport instance.
        self._consumed = True
        server = self._request("SERVER_TIME", {})
        server_ms = _okx_server_time(server["body_utf8"])
        queries = _queries(instrument_id, server_ms)
        components = [server]
        components.extend(
            self._request(component_id, queries[component_id])
            for component_id in _ORDER[1:]
        )
        if [row["component_id"] for row in components] != list(_ORDER):
            raise V32OkxPublicBundleTransportError(
                "V32_OKX_TRANSPORT_COMPONENT_ORDER_INVALID"
            )
        return canonical_bytes(
            {
                "schema_id": RAW_BUNDLE_SCHEMA_ID,
                "schema_version": RAW_BUNDLE_SCHEMA_VERSION,
                "base_url": OKX_PUBLIC_BASE_URL,
                "venue": "OKX",
                "instrument_id": instrument_id,
                "source_scope": "PUBLIC_NON_ACCOUNT_ONLY",
                "components": components,
            }
        )


__all__ = [
    "V32OkxPublicBundleTransport",
    "V32OkxPublicBundleTransportError",
]
