from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import unittest

from trade_system.theory_paper_v2.domain.v32_outcome_tick import (
    V32PublicTransportUnavailableError,
    build_v32_outcome_tick_attempt,
)
from trade_system.theory_paper_v2.infrastructure.fresh_market.binance_usdm import (
    HttpCapture,
)
from trade_system.theory_paper_v2.infrastructure.v32_okx_public_outcome_adapter import (
    OKX_V32_MARK_PRICE_URL,
    V32OkxPublicMarkCaptureAdapter,
    V32OkxPublicOutcomeAdapterError,
)


@dataclass
class _Transport:
    response: HttpCapture | None = None
    error: Exception | None = None
    calls: int = 0

    def get(self, url: str, timeout: float) -> HttpCapture:
        self.calls += 1
        if url != OKX_V32_MARK_PRICE_URL or timeout != 15.0:
            raise AssertionError("unexpected public request")
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def _attempt() -> dict[str, object]:
    return build_v32_outcome_tick_attempt(
        run_id="v32-target-test",
        tick_index=1,
        planned_tick_at="2026-08-07T10:15:00Z",
        reserved_at="2026-08-07T10:15:01Z",
    )


def _response(*, status: int = 200, final_url: str = OKX_V32_MARK_PRICE_URL) -> HttpCapture:
    return HttpCapture(
        status=status,
        headers={"content-type": "application/json"},
        body=b'{"code":"0","data":[{"instType":"SWAP","instId":"BTC-USDT-SWAP","markPx":"65000","ts":"1786097701000"}]}',
        received_at=datetime(2026, 8, 7, 10, 15, 2, tzinfo=UTC),
        final_url=final_url,
    )


class V32OkxPublicOutcomeAdapterTests(unittest.TestCase):
    def test_one_exact_public_get_returns_unparsed_raw_bytes(self) -> None:
        transport = _Transport(response=_response())
        adapter = V32OkxPublicMarkCaptureAdapter(transport=transport)
        result = adapter.capture_public_mark(
            attempt=_attempt(), requested_at="2026-08-07T10:15:01Z"
        )
        self.assertEqual(transport.calls, 1)
        self.assertEqual(result["transport_status"], "RESPONSE_CAPTURED")
        self.assertIsInstance(result["raw_payload"], bytes)
        self.assertNotIn("value", result)
        self.assertNotIn("fill", result)

    def test_non_200_is_terminal_provider_unavailable_without_retry(self) -> None:
        transport = _Transport(response=_response(status=503))
        result = V32OkxPublicMarkCaptureAdapter(
            transport=transport
        ).capture_public_mark(
            attempt=_attempt(), requested_at="2026-08-07T10:15:01Z"
        )
        self.assertEqual(transport.calls, 1)
        self.assertEqual(result["transport_status"], "NO_RESPONSE")
        self.assertEqual(result["failure_code"], "PUBLIC_PROVIDER_UNAVAILABLE")

    def test_transport_exception_is_not_retried_or_fallback_routed(self) -> None:
        transport = _Transport(error=TimeoutError("bounded public timeout"))
        adapter = V32OkxPublicMarkCaptureAdapter(transport=transport)
        with self.assertRaisesRegex(
            V32PublicTransportUnavailableError, "PUBLIC_TRANSPORT_UNAVAILABLE"
        ):
            adapter.capture_public_mark(
                attempt=_attempt(), requested_at="2026-08-07T10:15:01Z"
            )
        self.assertEqual(transport.calls, 1)

    def test_wrong_attempt_time_redirect_and_tamper_fail_closed(self) -> None:
        adapter = V32OkxPublicMarkCaptureAdapter(
            transport=_Transport(response=_response())
        )
        with self.assertRaisesRegex(
            V32OkxPublicOutcomeAdapterError, "ATTEMPT_TIME_MISMATCH"
        ):
            adapter.capture_public_mark(
                attempt=_attempt(), requested_at="2026-08-07T10:15:02Z"
            )
        redirected = V32OkxPublicMarkCaptureAdapter(
            transport=_Transport(
                response=_response(
                    final_url="https://www.okx.com/api/v5/public/time"
                )
            )
        )
        with self.assertRaisesRegex(
            V32OkxPublicOutcomeAdapterError, "RESPONSE_IDENTITY_INVALID"
        ):
            redirected.capture_public_mark(
                attempt=_attempt(), requested_at="2026-08-07T10:15:01Z"
            )
        tampered = _attempt()
        tampered["source_request_id"] = "different"
        with self.assertRaisesRegex(
            V32OkxPublicOutcomeAdapterError, "ATTEMPT_INVALID"
        ):
            adapter.capture_public_mark(
                attempt=tampered, requested_at="2026-08-07T10:15:01Z"
            )


if __name__ == "__main__":
    unittest.main()
