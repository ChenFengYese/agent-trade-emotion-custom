from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    self_digest,
)
from trade_system.theory_paper_v2.domain.v32_cycle_source_admission import (
    build_v32_active_authority_projection,
)
from trade_system.theory_paper_v2.domain.v31_sentiment_native_projection_v2 import (
    build_v31_native_sentiment_source_registry,
    verify_v31_native_sentiment_source_registry,
)
from trade_system.theory_paper_v2.infrastructure.v32_cycle_source_admission_store import (
    LocalV32CycleSourceAdmissionStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_public_source_collector import (
    ANALYSIS_BUNDLE_DIGEST_FIELD,
    ANALYSIS_BUNDLE_SCHEMA_ID,
    AXIS_EVIDENCE_DIGEST_FIELD,
    AXIS_SOURCE_ASSESSMENT_DIGEST_FIELD,
    RAW_BUNDLE_SCHEMA_ID,
    PIT_DATUM_DIGEST_FIELD,
    V32PublicSourceCollectorError,
    V32RawFirstOkxPublicBundleCollector,
    verify_durable_v32_public_source_qualification,
    verify_v32_public_market_analysis_bundle,
)


RUN_ID = "run:v32:public-source-collector-unit"
CONTRACT_DIGEST = "c" * 64
BASE = datetime(2026, 8, 7, 0, 0, tzinfo=UTC)
SERVER_MS = int((BASE + timedelta(seconds=3)).timestamp() * 1000)


def ts(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def okx_body(data: list[object]) -> str:
    return canonical_bytes({"code": "0", "msg": "", "data": data}).decode()


def candle_rows(interval_ms: int) -> list[list[str]]:
    bucket = (SERVER_MS // interval_ms) * interval_ms
    rows: list[list[str]] = []
    for index in range(20):
        opened = bucket - ((20 - index) * interval_ms)
        close = 60_000 + index
        rows.append(
            [
                str(opened),
                str(close - 1),
                str(close + 3),
                str(close - 4),
                str(close),
                str(100 + index),
                str(100 + index),
                str((100 + index) * close),
                "1",
            ]
        )
    return rows


def component(
    component_id: str,
    path: str,
    query: dict[str, str],
    body: str | None,
    *,
    error_code: str | None = None,
) -> dict:
    observed = body is not None
    return {
        "component_id": component_id,
        "method": "GET",
        "path": path,
        "query": query,
        "status": "OBSERVED" if observed else "UNKNOWN",
        "http_status": 200 if observed else None,
        "body_utf8": body,
        "error_code": None if observed else error_code,
        "request_started_at": ts(BASE + timedelta(seconds=2)),
        "response_received_at": ts(BASE + timedelta(seconds=3)),
        "attempt_number": 1,
        "retry_allowed": False,
    }


def raw_bundle(*, unknown_optional: bool = False) -> dict:
    bucket = {
        label: (SERVER_MS // interval) * interval
        for label, interval in {
            "15M": 900_000,
            "1H": 3_600_000,
            "4H": 14_400_000,
            "1D": 86_400_000,
        }.items()
    }
    optional = None if unknown_optional else "OBSERVED"
    components = [
        component(
            "SERVER_TIME",
            "/api/v5/public/time",
            {},
            okx_body([{"ts": str(SERVER_MS)}]),
        ),
        component(
            "INSTRUMENT",
            "/api/v5/public/instruments",
            {"instId": "BTC-USDT-SWAP", "instType": "SWAP"},
            okx_body(
                [
                    {
                        "instId": "BTC-USDT-SWAP",
                        "state": "live",
                        "ctVal": "0.01",
                        "ctValCcy": "BTC",
                        "ctMult": "1",
                        "lotSz": "0.01",
                        "minSz": "0.01",
                        "tickSz": "0.1",
                        "ctType": "linear",
                        "settleCcy": "USDT",
                    }
                ]
            ),
        ),
        component(
            "TICKER",
            "/api/v5/market/ticker",
            {"instId": "BTC-USDT-SWAP"},
            okx_body(
                [
                    {
                        "instId": "BTC-USDT-SWAP",
                        "last": "60000",
                        "bidPx": "59999",
                        "askPx": "60001",
                        "vol24h": "1000",
                        "volCcy24h": "200",
                        "ts": str(SERVER_MS - 1000),
                    }
                ]
            ),
        ),
        component(
            "MARK_PRICE",
            "/api/v5/public/mark-price",
            {"instId": "BTC-USDT-SWAP", "instType": "SWAP"},
            okx_body(
                [
                    {
                        "instId": "BTC-USDT-SWAP",
                        "markPx": "60000",
                        "ts": str(SERVER_MS - 1000),
                    }
                ]
            ),
        ),
        component(
            "CLOSED_CANDLES_15M",
            "/api/v5/market/history-candles",
            {
                "after": str(bucket["15M"]),
                "bar": "15m",
                "instId": "BTC-USDT-SWAP",
                "limit": "96",
            },
            okx_body(candle_rows(900_000)),
        ),
        component(
            "CLOSED_CANDLES_1H",
            "/api/v5/market/history-candles",
            {
                "after": str(bucket["1H"]),
                "bar": "1H",
                "instId": "BTC-USDT-SWAP",
                "limit": "168",
            },
            okx_body(candle_rows(3_600_000)),
        ),
        component(
            "CLOSED_CANDLES_4H",
            "/api/v5/market/history-candles",
            {
                "after": str(bucket["4H"]),
                "bar": "4H",
                "instId": "BTC-USDT-SWAP",
                "limit": "90",
            },
            okx_body(candle_rows(14_400_000)),
        ),
        component(
            "CLOSED_CANDLES_1D",
            "/api/v5/market/history-candles",
            {
                "after": str(bucket["1D"]),
                "bar": "1Dutc",
                "instId": "BTC-USDT-SWAP",
                "limit": "60",
            },
            okx_body(candle_rows(86_400_000)),
        ),
        component(
            "OPEN_INTEREST",
            "/api/v5/public/open-interest",
            {"instId": "BTC-USDT-SWAP", "instType": "SWAP"},
            (
                okx_body(
                    [
                        {
                            "instId": "BTC-USDT-SWAP",
                            "oiCcy": "25000",
                            "ts": str(SERVER_MS - 1000),
                        }
                    ]
                )
                if optional
                else None
            ),
            error_code=None if optional else "PUBLIC_OPEN_INTEREST_UNAVAILABLE",
        ),
        component(
            "FUNDING_RATE",
            "/api/v5/public/funding-rate",
            {"instId": "BTC-USDT-SWAP"},
            (
                okx_body(
                    [
                        {
                            "instId": "BTC-USDT-SWAP",
                            "fundingRate": "-0.0001",
                            "fundingTime": str(SERVER_MS - 1000),
                        }
                    ]
                )
                if optional
                else None
            ),
            error_code=None if optional else "PUBLIC_FUNDING_UNAVAILABLE",
        ),
        component(
            "ORDER_BOOK",
            "/api/v5/market/books",
            {"instId": "BTC-USDT-SWAP", "sz": "50"},
            (
                okx_body(
                    [
                        {
                            "bids": [["59999", "10", "0", "1"]],
                            "asks": [["60001", "8", "0", "1"]],
                            "ts": str(SERVER_MS - 1000),
                        }
                    ]
                )
                if optional
                else None
            ),
            error_code=None if optional else "PUBLIC_BOOK_UNAVAILABLE",
        ),
        component(
            "RECENT_TRADES",
            "/api/v5/market/trades",
            {"instId": "BTC-USDT-SWAP", "limit": "100"},
            (
                okx_body(
                    [
                        {
                            "instId": "BTC-USDT-SWAP",
                            "side": "buy",
                            "sz": "2",
                            "ts": str(SERVER_MS - 1000),
                        },
                        {
                            "instId": "BTC-USDT-SWAP",
                            "side": "sell",
                            "sz": "1",
                            "ts": str(SERVER_MS - 1000),
                        },
                    ]
                )
                if optional
                else None
            ),
            error_code=None if optional else "PUBLIC_TRADES_UNAVAILABLE",
        ),
    ]
    return {
        "schema_id": RAW_BUNDLE_SCHEMA_ID,
        "schema_version": "1.0.0",
        "base_url": "https://www.okx.com",
        "venue": "OKX",
        "instrument_id": "BTC-USDT-SWAP",
        "source_scope": "PUBLIC_NON_ACCOUNT_ONLY",
        "components": components,
    }


class SequenceClock:
    def __init__(self) -> None:
        self.values = iter(
            [
                ts(BASE + timedelta(seconds=1)),
                ts(BASE + timedelta(seconds=2)),
                ts(BASE + timedelta(seconds=4)),
                ts(BASE + timedelta(seconds=5)),
                ts(BASE + timedelta(seconds=6)),
            ]
        )

    def __call__(self) -> str:
        return next(self.values)


class BundleTransport:
    def __init__(self, bundle: dict | None, *, fail: bool = False) -> None:
        self.bundle = bundle
        self.fail = fail
        self.calls = 0

    def fetch_once(self, *, instrument_id: str) -> bytes:
        self.calls += 1
        if instrument_id != "BTC-USDT-SWAP":
            raise AssertionError("instrument drift")
        if self.fail:
            raise TimeoutError("fixture transport failure")
        assert self.bundle is not None
        return canonical_bytes(self.bundle)


class RecordingStore(LocalV32CycleSourceAdmissionStore):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.writes: list[str] = []

    def write_raw(self, *, relative_ref: str, payload: bytes) -> dict[str, str]:
        self.writes.append(relative_ref)
        return super().write_raw(relative_ref=relative_ref, payload=payload)


def authority() -> dict:
    return build_v32_active_authority_projection(
        run_id=RUN_ID,
        recorded_at=ts(BASE),
        experiment_contract_digest=CONTRACT_DIGEST,
        governing_authority_binding={
            "relative_ref": "config/v32/governing-authority.json",
            "schema_id": "theory_paper_v32_current_research_authority_v1",
            "digest_field": "authority_digest",
            "semantic_digest": "a" * 64,
            "physical_sha256": "b" * 64,
        },
    )


class V32PublicSourceCollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def execute(
        self, *, bundle: dict | None = None, qid: str = "q-v32-public-source"
    ):
        store = RecordingStore(self.root / qid)
        transport = BundleTransport(bundle or raw_bundle())
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=transport,
            clock=SequenceClock(),
            store=store,
        )
        result = collector.collect_and_qualify(
            qualification_id=qid,
            run_id=RUN_ID,
            cycle_index=1,
            active_authority=authority(),
        )
        return store, transport, collector, result

    def test_single_transaction_raw_first_builds_complete_typed_analysis_bundle(self) -> None:
        store, transport, _, result = self.execute()
        self.assertEqual(1, transport.calls)
        analysis = result.public_market_analysis_bundle
        self.assertEqual(ANALYSIS_BUNDLE_SCHEMA_ID, analysis["schema_id"])
        self.assertEqual(
            analysis[ANALYSIS_BUNDLE_DIGEST_FIELD],
            verify_v32_public_market_analysis_bundle(analysis),
        )
        self.assertEqual(12, len(analysis["request_raw_bindings"]))
        self.assertTrue(
            all(row["attempt_number"] == 1 for row in analysis["request_raw_bindings"])
        )
        self.assertGreaterEqual(len(analysis["datums"]), 500)
        self.assertEqual({"15M", "1H", "4H", "1D"}, set(analysis["closed_bar_series"]))
        self.assertTrue(all(len(rows) == 20 for rows in analysis["closed_bar_series"].values()))
        self.assertEqual(
            [
                "PRICE_DIRECTIONAL_PRESSURE",
                "STRUCTURE_PERSISTENCE",
                "PARTICIPATION_AND_ACTIVE_FLOW",
                "CROWDING_DIRECTION",
                "LEVERAGE_CHANGE",
                "FORCED_DELEVERAGING_PRESSURE",
                "LIQUIDITY_RESILIENCE",
                "VOLATILITY_AND_TAIL_STRESS",
                "EVENT_AND_NARRATIVE_REACTION",
                "ATTENTION_AND_AUDIENCE_RESPONSE",
                "CROSS_MARKET_RISK_APPETITE_AND_REGIME",
                "TIMEFRAME_COHERENCE",
                "OTHER",
            ],
            [row["axis_id"] for row in analysis["axis_source_evidence"]],
        )
        raw_index = store.writes.index(
            "qualifications/q-v32-public-source/raw/public-market-bundle.body"
        )
        capture_index = store.writes.index(
            "qualifications/q-v32-public-source/capture.json"
        )
        request_raw_indices = [
            index
            for index, ref in enumerate(store.writes)
            if "/raw/requests/" in ref
        ]
        self.assertEqual(12, len(request_raw_indices))
        self.assertLess(raw_index, min(request_raw_indices))
        self.assertLess(max(request_raw_indices), capture_index)
        replay = verify_durable_v32_public_source_qualification(
            store=store,
            qualification_id="q-v32-public-source",
            active_authority=authority(),
        )
        self.assertEqual(
            result.public_market_analysis_bundle_binding,
            replay.public_market_analysis_bundle_binding,
        )

    def test_optional_sources_remain_unknown_not_zero_and_other_is_retained(self) -> None:
        _, _, _, result = self.execute(
            bundle=raw_bundle(unknown_optional=True), qid="q-unknown-optional"
        )
        analysis = result.public_market_analysis_bundle
        by_id = {row["datum_id"]: row for row in analysis["datums"]}
        for datum_id in (
            "open-interest-btc",
            "funding-rate",
            "book-best-bid",
            "recent-trade-count",
        ):
            self.assertEqual("UNKNOWN", by_id[datum_id]["status"])
            self.assertIsNone(by_id[datum_id]["value"])
            self.assertFalse(by_id[datum_id]["missing_is_zero"])
        self.assertEqual("UNKNOWN", result.market_snapshot["open_interest_status"])
        self.assertFalse(result.market_snapshot["open_interest_zero_imputed"])
        axes = {row["axis_id"]: row for row in analysis["axis_source_evidence"]}
        self.assertEqual(
            "SOURCE_COMPONENT_UNKNOWN:OPEN_INTEREST",
            axes["LEVERAGE_CHANGE"]["reason_code"],
        )
        self.assertEqual(
            "SOURCE_COMPONENT_UNKNOWN:ORDER_BOOK",
            axes["LIQUIDITY_RESILIENCE"]["reason_code"],
        )
        self.assertEqual(
            "UNKNOWN",
            axes["LIQUIDITY_RESILIENCE"]["source_assessments"][0][
                "admission_status"
            ],
        )
        other = analysis["axis_source_evidence"][-1]
        self.assertEqual("OTHER", other["status"])
        self.assertTrue(other["other_retained"])

    def test_axis_rows_bind_exact_frozen_source_roles_and_claim_ceilings(self) -> None:
        _, _, _, result = self.execute(qid="q-axis-source-roles")
        analysis = result.public_market_analysis_bundle
        registry = build_v31_native_sentiment_source_registry()
        registry_digest = verify_v31_native_sentiment_source_registry(registry)
        self.assertEqual(registry_digest, analysis["axis_source_registry_digest"])
        axes = {row["axis_id"]: row for row in analysis["axis_source_evidence"]}

        liquidity = axes["LIQUIDITY_RESILIENCE"]
        self.assertEqual("UNKNOWN", liquidity["status"])
        self.assertEqual("UNKNOWN", liquidity["admission_status"])
        self.assertFalse(liquidity["native_external_direct_admitted"])
        self.assertEqual(
            {
                "source_kind": "PUBLIC_ORDER_BOOK_SNAPSHOT",
                "evidence_role": "UNKNOWN",
                "admission_status": "REJECTED",
                "claim_ceiling": "SINGLE_BOOK_STATE_NOT_RESILIENCE",
            },
            {
                key: liquidity["source_assessments"][0][key]
                for key in (
                    "source_kind",
                    "evidence_role",
                    "admission_status",
                    "claim_ceiling",
                )
            },
        )

        leverage = axes["LEVERAGE_CHANGE"]
        self.assertEqual("UNKNOWN", leverage["status"])
        self.assertEqual("UNKNOWN", leverage["admission_status"])
        self.assertEqual(
            ("DIRECT", "ADMITTED", "OPEN_INTEREST_LEVEL_ONLY"),
            tuple(
                leverage["source_assessments"][0][key]
                for key in (
                    "evidence_role",
                    "admission_status",
                    "claim_ceiling",
                )
            ),
        )

        coherence = axes["TIMEFRAME_COHERENCE"]
        self.assertEqual("UNKNOWN", coherence["status"])
        self.assertEqual("DERIVED", coherence["source_assessments"][0]["evidence_role"])
        self.assertEqual("UNKNOWN", coherence["source_assessments"][0]["admission_status"])
        self.assertEqual(
            "DERIVED_MEASURE_NOT_MATERIALIZED",
            coherence["source_assessments"][0]["reason_code"],
        )

    def test_self_resigned_book_snapshot_cannot_be_promoted_to_direct_resilience(self) -> None:
        _, _, _, result = self.execute(qid="q-book-promotion-forgery")
        forged = deepcopy(result.public_market_analysis_bundle)
        liquidity = next(
            row
            for row in forged["axis_source_evidence"]
            if row["axis_id"] == "LIQUIDITY_RESILIENCE"
        )
        assessment = liquidity["source_assessments"][0]
        assessment.update(
            {
                "evidence_role": "DIRECT",
                "admission_status": "ADMITTED",
                "reason_code": None,
            }
        )
        assessment.update(
            self_digest(assessment, AXIS_SOURCE_ASSESSMENT_DIGEST_FIELD)
        )
        liquidity.update(
            {
                "status": "OBSERVED",
                "admission_status": "ADMITTED",
                "native_external_direct_admitted": True,
                "observed_at": forged["as_of"],
                "claim_ceiling": "ADMITTED_SOURCE_COVERAGE_NOT_DIRECTIONAL_STATE",
                "reason_code": None,
            }
        )
        liquidity.update(self_digest(liquidity, AXIS_EVIDENCE_DIGEST_FIELD))
        forged["pit_member_digests"] = sorted(
            [row[PIT_DATUM_DIGEST_FIELD] for row in forged["datums"]]
            + [row["public_source_event_digest"] for row in forged["information_events"]]
            + [row[AXIS_EVIDENCE_DIGEST_FIELD] for row in forged["axis_source_evidence"]]
        )
        forged = self_digest(forged, ANALYSIS_BUNDLE_DIGEST_FIELD)
        with self.assertRaisesRegex(
            V32PublicSourceCollectorError, "AXIS_RECONSTRUCTION_MISMATCH"
        ):
            verify_v32_public_market_analysis_bundle(forged)

    def test_self_resigned_oi_level_cannot_be_promoted_to_leverage_change(self) -> None:
        _, _, _, result = self.execute(qid="q-oi-change-forgery")
        forged = deepcopy(result.public_market_analysis_bundle)
        leverage = next(
            row
            for row in forged["axis_source_evidence"]
            if row["axis_id"] == "LEVERAGE_CHANGE"
        )
        leverage.update(
            {
                "status": "OBSERVED",
                "admission_status": "ADMITTED",
                "native_external_direct_admitted": True,
                "observed_at": forged["as_of"],
                "claim_ceiling": "ADMITTED_SOURCE_COVERAGE_NOT_DIRECTIONAL_STATE",
                "reason_code": None,
            }
        )
        leverage.update(self_digest(leverage, AXIS_EVIDENCE_DIGEST_FIELD))
        forged["pit_member_digests"] = sorted(
            [row[PIT_DATUM_DIGEST_FIELD] for row in forged["datums"]]
            + [row["public_source_event_digest"] for row in forged["information_events"]]
            + [row[AXIS_EVIDENCE_DIGEST_FIELD] for row in forged["axis_source_evidence"]]
        )
        forged = self_digest(forged, ANALYSIS_BUNDLE_DIGEST_FIELD)
        with self.assertRaisesRegex(
            V32PublicSourceCollectorError, "AXIS_RECONSTRUCTION_MISMATCH"
        ):
            verify_v32_public_market_analysis_bundle(forged)

    def test_provider_time_travel_seals_all_raw_then_fails_and_cannot_retry(self) -> None:
        bundle = raw_bundle()
        mark = next(row for row in bundle["components"] if row["component_id"] == "MARK_PRICE")
        mark["body_utf8"] = okx_body(
            [
                {
                    "instId": "BTC-USDT-SWAP",
                    "markPx": "60000",
                    "ts": str(int((BASE + timedelta(seconds=5)).timestamp() * 1000)),
                }
            ]
        )
        store = RecordingStore(self.root / "time-travel")
        transport = BundleTransport(bundle)
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=transport, clock=SequenceClock(), store=store
        )
        with self.assertRaisesRegex(V32PublicSourceCollectorError, "PROVIDER_TIME_TRAVEL"):
            collector.collect_and_qualify(
                qualification_id="q-time-travel",
                run_id=RUN_ID,
                cycle_index=1,
                active_authority=authority(),
            )
        self.assertEqual(1, transport.calls)
        self.assertTrue(
            store.artifact_exists(
                relative_ref="qualifications/q-time-travel/raw/public-market-bundle.body"
            )
        )
        self.assertEqual(12, len([ref for ref in store.writes if "/raw/requests/" in ref]))
        with self.assertRaisesRegex(V32PublicSourceCollectorError, "ATTEMPT_ALREADY_CONSUMED"):
            collector.collect_and_qualify(
                qualification_id="q-time-travel",
                run_id=RUN_ID,
                cycle_index=1,
                active_authority=authority(),
            )
        self.assertEqual(1, transport.calls)

    def test_missing_or_wrong_source_fails_after_aggregate_raw_is_sealed(self) -> None:
        cases = []
        missing = raw_bundle()
        missing["components"] = [
            row for row in missing["components"] if row["component_id"] != "TICKER"
        ]
        cases.append(("missing", missing, "COMPONENT_SET_INVALID"))
        wrong = raw_bundle()
        wrong["venue"] = "BINANCE"
        cases.append(("wrong", wrong, "IDENTITY_INVALID"))
        for label, bundle, code in cases:
            store = RecordingStore(self.root / label)
            transport = BundleTransport(bundle)
            collector = V32RawFirstOkxPublicBundleCollector(
                transport=transport, clock=SequenceClock(), store=store
            )
            with self.assertRaisesRegex(V32PublicSourceCollectorError, code):
                collector.collect_and_qualify(
                    qualification_id=f"q-{label}",
                    run_id=RUN_ID,
                    cycle_index=1,
                    active_authority=authority(),
                )
            self.assertEqual(1, transport.calls)
            self.assertTrue(
                store.artifact_exists(
                    relative_ref=f"qualifications/q-{label}/raw/public-market-bundle.body"
                )
            )

    def test_transport_failure_consumes_attempt_without_retry(self) -> None:
        store = RecordingStore(self.root / "transport-failure")
        transport = BundleTransport(None, fail=True)
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=transport, clock=SequenceClock(), store=store
        )
        with self.assertRaisesRegex(V32PublicSourceCollectorError, "TRANSPORT_FAILED"):
            collector.collect_and_qualify(
                qualification_id="q-transport-failure",
                run_id=RUN_ID,
                cycle_index=1,
                active_authority=authority(),
            )
        with self.assertRaisesRegex(V32PublicSourceCollectorError, "ATTEMPT_ALREADY_CONSUMED"):
            collector.collect_and_qualify(
                qualification_id="q-transport-failure",
                run_id=RUN_ID,
                cycle_index=1,
                active_authority=authority(),
            )
        self.assertEqual(1, transport.calls)

    def test_adapter_programming_defect_is_not_relabelled_as_transport(self) -> None:
        class DefectiveTransport:
            def fetch_once(self, *, instrument_id: str) -> bytes:
                raise ValueError("adapter schema defect")

        store = RecordingStore(self.root / "adapter-defect")
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=DefectiveTransport(), clock=SequenceClock(), store=store
        )
        with self.assertRaisesRegex(
            V32PublicSourceCollectorError,
            "QUALIFICATION_FAILED",
        ) as raised:
            collector.collect_and_qualify(
                qualification_id="q-adapter-defect",
                run_id=RUN_ID,
                cycle_index=1,
                active_authority=authority(),
            )
        self.assertNotIn("TRANSPORT_FAILED", str(raised.exception))
        self.assertTrue(
            store.artifact_exists(
                relative_ref=(
                    "qualifications/q-adapter-defect/attempt-reservation.json"
                )
            )
        )

    def test_component_raw_tamper_breaks_durable_derivation_binding(self) -> None:
        store, _, _, _ = self.execute(qid="q-tamper")
        component_path = (
            store.root
            / "qualifications/q-tamper/raw/requests/mark-price.body"
        )
        component_path.write_bytes(b"{}")
        with self.assertRaisesRegex(
            V32PublicSourceCollectorError,
            "COMPONENT_RAW_REPLAY_MISMATCH|DURABLE_REPLAY_FAILED",
        ):
            verify_durable_v32_public_source_qualification(
                store=store,
                qualification_id="q-tamper",
                active_authority=authority(),
            )

    def test_self_resigned_analysis_datum_cannot_drop_its_raw_binding(self) -> None:
        _, _, _, result = self.execute(qid="q-analysis-resign")
        forged = deepcopy(result.public_market_analysis_bundle)
        forged["datums"] = [dict(row) for row in forged["datums"]]
        observed = next(row for row in forged["datums"] if row["status"] == "OBSERVED")
        observed["raw_binding"] = None
        observed.update(self_digest(observed, PIT_DATUM_DIGEST_FIELD))
        forged["pit_member_digests"] = sorted(
            [
                row[PIT_DATUM_DIGEST_FIELD] for row in forged["datums"]
            ]
            + [
                row["public_source_event_digest"]
                for row in forged["information_events"]
            ]
            + [
                row["axis_source_evidence_digest"]
                for row in forged["axis_source_evidence"]
            ]
        )
        forged = self_digest(forged, ANALYSIS_BUNDLE_DIGEST_FIELD)
        with self.assertRaises(V32PublicSourceCollectorError):
            verify_v32_public_market_analysis_bundle(forged)


if __name__ == "__main__":
    unittest.main()
