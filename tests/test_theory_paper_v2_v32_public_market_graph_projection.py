from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from tests.test_theory_paper_v2_v32_public_source_collector import (
    BundleTransport,
    RUN_ID,
    SequenceClock,
    authority,
    raw_bundle,
)
from trade_system.theory_paper_v2.domain.contracts.canonical import self_digest
from trade_system.theory_paper_v2.infrastructure.v32_cycle_source_admission_store import (
    LocalV32CycleSourceAdmissionStore,
)
from trade_system.theory_paper_v2.infrastructure.v32_public_market_graph_projection import (
    EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD,
    GRAPH_PROJECTION_DIGEST_FIELD,
    GRAPH_REGISTRY_DIGEST_FIELD,
    V32PublicMarketGraphProjectionError,
    build_v32_public_market_graph_projection_v1,
    build_v32_verified_graph_dependency_registry_v1,
    verify_v32_public_market_graph_projection_v1,
    verify_v32_verified_graph_dependency_registry_v1,
)
from trade_system.theory_paper_v2.infrastructure.v32_public_source_collector import (
    ANALYSIS_BUNDLE_DIGEST_FIELD,
    V32RawFirstOkxPublicBundleCollector,
)


class V32PublicMarketGraphProjectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store = LocalV32CycleSourceAdmissionStore(Path(self.temp.name))
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=BundleTransport(raw_bundle()),
            clock=SequenceClock(),
            store=store,
        )
        result = collector.collect_and_qualify(
            qualification_id="q-v32-graph-projection",
            run_id=RUN_ID,
            cycle_index=1,
            active_authority=authority(),
        )
        self.analysis = result.public_market_analysis_bundle
        self.projection = build_v32_public_market_graph_projection_v1(self.analysis)
        self.registry = build_v32_verified_graph_dependency_registry_v1(
            graph_projection=self.projection,
            analysis_bundle=self.analysis,
            decision_time="2026-08-07T00:00:06Z",
        )

    def test_graph_node_presence_is_not_misreported_as_native_axis_coverage(self) -> None:
        self.assertEqual(12, len(self.projection["source_event_node_ids"]))
        self.assertEqual(len(self.analysis["datums"]), len(self.projection["datum_node_ids"]))
        self.assertEqual(13, len(self.projection["axis_node_ids"]))
        self.assertFalse(self.projection["twelve_axes_native"])
        self.assertEqual(
            [
                "CROWDING_DIRECTION",
                "PARTICIPATION_AND_ACTIVE_FLOW",
                "PRICE_DIRECTIONAL_PRESSURE",
                "VOLATILITY_AND_TAIL_STRESS",
            ],
            self.projection["native_axis_ids"],
        )
        self.assertEqual(
            ["STRUCTURE_PERSISTENCE"], self.projection["proxy_axis_ids"]
        )
        self.assertEqual([], self.projection["derived_axis_ids"])
        self.assertEqual(
            [
                "ATTENTION_AND_AUDIENCE_RESPONSE",
                "CROSS_MARKET_RISK_APPETITE_AND_REGIME",
                "EVENT_AND_NARRATIVE_REACTION",
                "FORCED_DELEVERAGING_PRESSURE",
                "LEVERAGE_CHANGE",
                "LIQUIDITY_RESILIENCE",
                "TIMEFRAME_COHERENCE",
            ],
            self.projection["unknown_axis_ids"],
        )
        self.assertTrue(self.projection["unknown_retained"])
        self.assertTrue(self.projection["other_retained"])
        self.assertIn("market-axis:OTHER", self.projection["axis_node_ids"])
        self.assertIn("AXIS:LIQUIDITY_RESILIENCE", self.registry["members"])
        self.assertIn("TIMEFRAME:15M", self.registry["members"])
        self.assertIn("REQUEST:ORDER_BOOK", self.registry["members"])

    def test_rejected_book_snapshot_and_oi_level_remain_explicit_in_graph(self) -> None:
        graph = self.projection["knowledge_graph"]
        latest = {
            row["node_id"]: row
            for row in graph["node_history"]
            if row["node_digest"]
            == graph["latest_node_digests"].get(row["node_id"])
        }
        liquidity = latest["market-axis:LIQUIDITY_RESILIENCE"]
        self.assertIn("ADMISSION:REJECTED", liquidity["dependency_group_ids"])
        self.assertIn("EVIDENCE_ROLE:UNKNOWN", liquidity["dependency_group_ids"])
        self.assertIn(
            "SOURCE_KIND:PUBLIC_ORDER_BOOK_SNAPSHOT",
            liquidity["dependency_group_ids"],
        )
        self.assertIn(
            "SOURCE_CLAIM_CEILING:SINGLE_BOOK_STATE_NOT_RESILIENCE",
            liquidity["limitations"],
        )
        leverage = latest["market-axis:LEVERAGE_CHANGE"]
        self.assertIn("AXIS_ADMISSION:UNKNOWN", leverage["limitations"])
        self.assertIn(
            "SOURCE_CLAIM_CEILING:OPEN_INTEREST_LEVEL_ONLY",
            leverage["limitations"],
        )

    def test_projection_and_registry_reconstruct_exactly(self) -> None:
        self.assertEqual(
            self.projection[GRAPH_PROJECTION_DIGEST_FIELD],
            verify_v32_public_market_graph_projection_v1(
                self.projection, analysis_bundle=self.analysis
            ),
        )
        self.assertEqual(
            self.registry[GRAPH_REGISTRY_DIGEST_FIELD],
            verify_v32_verified_graph_dependency_registry_v1(
                self.registry,
                graph_projection=self.projection,
                analysis_bundle=self.analysis,
            ),
        )
        self.assertEqual(
            self.analysis[ANALYSIS_BUNDLE_DIGEST_FIELD],
            self.projection["analysis_bundle_digest"],
        )

    def test_graph_edges_are_explicitly_noncausal(self) -> None:
        graph = self.projection["knowledge_graph"]
        self.assertGreater(len(graph["association_history"]), len(self.analysis["datums"]))
        self.assertTrue(
            all(
                row["association_type"] == "OBSERVED_ASSOCIATION"
                and row["interpretation_boundary"] == "ASSOCIATIONAL_NOT_CAUSAL"
                and row["estimate_interval"]["scale"] == "NOT_ESTIMATED"
                for row in graph["association_history"]
            )
        )

    def test_self_resigned_projection_cannot_drop_axis_node(self) -> None:
        forged = deepcopy(self.projection)
        forged["axis_node_ids"] = forged["axis_node_ids"][:-1]
        forged = self_digest(forged, GRAPH_PROJECTION_DIGEST_FIELD)
        with self.assertRaises(V32PublicMarketGraphProjectionError):
            verify_v32_public_market_graph_projection_v1(
                forged, analysis_bundle=self.analysis
            )

    def test_self_resigned_projection_cannot_promote_native_axis_coverage(self) -> None:
        forged = deepcopy(self.projection)
        forged["twelve_axes_native"] = True
        forged["native_axis_ids"] = sorted(
            row["axis_id"]
            for row in self.analysis["axis_source_evidence"]
            if row["axis_id"] != "OTHER"
        )
        forged["unknown_axis_ids"] = []
        forged = self_digest(forged, GRAPH_PROJECTION_DIGEST_FIELD)
        with self.assertRaises(V32PublicMarketGraphProjectionError):
            verify_v32_public_market_graph_projection_v1(
                forged, analysis_bundle=self.analysis
            )

    def test_registry_cannot_add_agent_invented_dependency(self) -> None:
        forged = deepcopy(self.registry)
        forged["members"] = sorted([*forged["members"], "ACTOR:INSTITUTION_PROVEN"])
        forged = self_digest(forged, GRAPH_REGISTRY_DIGEST_FIELD)
        with self.assertRaises(V32PublicMarketGraphProjectionError):
            verify_v32_verified_graph_dependency_registry_v1(
                forged,
                graph_projection=self.projection,
                analysis_bundle=self.analysis,
            )

    def test_registry_closes_each_evidence_digest_over_all_incident_groups(self) -> None:
        graph = self.projection["knowledge_graph"]
        datum_node = next(
            row
            for row in graph["node_history"]
            if row["node_id"] == "market-datum:open-interest-btc"
            and row["node_digest"]
            == graph["latest_node_digests"][row["node_id"]]
        )
        closure = next(
            row
            for row in self.registry["evidence_dependency_closure"]
            if row["evidence_digest"] == datum_node["payload_digest"]
        )
        self.assertEqual(
            ["market-datum:open-interest-btc"], closure["node_ids"]
        )
        self.assertIn(
            "provenance:event-to-datum:open-interest-btc",
            closure["association_ids"],
        )
        self.assertIn("PROJECTION:EVENT_DATUM", closure["dependency_group_ids"])
        self.assertTrue(
            set(datum_node["dependency_group_ids"]).issubset(
                closure["dependency_group_ids"]
            )
        )

    def test_same_datum_cannot_claim_disjoint_dependency_group_subsets(self) -> None:
        forged = deepcopy(self.registry)
        index = next(
            index
            for index, row in enumerate(forged["evidence_dependency_closure"])
            if "market-datum:open-interest-btc" in row["node_ids"]
        )
        original = forged["evidence_dependency_closure"][index]
        midpoint = max(1, len(original["dependency_group_ids"]) // 2)
        left = deepcopy(original)
        right = deepcopy(original)
        left["dependency_group_ids"] = original["dependency_group_ids"][:midpoint]
        right["dependency_group_ids"] = original["dependency_group_ids"][midpoint:]
        self.assertTrue(right["dependency_group_ids"])
        left = self_digest(left, EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD)
        right = self_digest(right, EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD)
        forged["evidence_dependency_closure"][index : index + 1] = [left, right]
        forged = self_digest(forged, GRAPH_REGISTRY_DIGEST_FIELD)
        with self.assertRaises(V32PublicMarketGraphProjectionError):
            verify_v32_verified_graph_dependency_registry_v1(
                forged,
                graph_projection=self.projection,
                analysis_bundle=self.analysis,
            )

    def test_registry_forbids_future_projection(self) -> None:
        with self.assertRaisesRegex(
            V32PublicMarketGraphProjectionError, "FUTURE_PROJECTION_FORBIDDEN"
        ):
            build_v32_verified_graph_dependency_registry_v1(
                graph_projection=self.projection,
                analysis_bundle=self.analysis,
                decision_time="2026-08-07T00:00:02Z",
            )

    def test_second_cycle_appends_graph_revision_and_binds_predecessor(self) -> None:
        class DelayedClock:
            def __init__(self) -> None:
                base = datetime(2026, 8, 7, 0, 15, tzinfo=UTC)
                self.values = iter(
                    [
                        base + timedelta(seconds=1),
                        base + timedelta(seconds=2),
                        base + timedelta(seconds=4),
                        base + timedelta(seconds=5),
                        base + timedelta(seconds=6),
                    ]
                )

            def __call__(self) -> str:
                return next(self.values).isoformat().replace("+00:00", "Z")

        bundle = raw_bundle()
        for component in bundle["components"]:
            component["request_started_at"] = "2026-08-07T00:15:02Z"
            component["response_received_at"] = "2026-08-07T00:15:03Z"
        store = LocalV32CycleSourceAdmissionStore(Path(self.temp.name) / "cycle2")
        collector = V32RawFirstOkxPublicBundleCollector(
            transport=BundleTransport(bundle), clock=DelayedClock(), store=store
        )
        second = collector.collect_and_qualify(
            qualification_id="q-v32-graph-projection-cycle2",
            run_id=RUN_ID,
            cycle_index=2,
            active_authority=authority(),
        ).public_market_analysis_bundle
        with self.assertRaisesRegex(
            V32PublicMarketGraphProjectionError,
            "PREVIOUS_PROJECTION_REQUIRED",
        ):
            build_v32_public_market_graph_projection_v1(second)
        transitioned = build_v32_public_market_graph_projection_v1(
            second, previous_projection=self.projection
        )
        self.assertEqual(2, transitioned["knowledge_graph_revision"])
        self.assertEqual(
            self.projection[GRAPH_PROJECTION_DIGEST_FIELD],
            transitioned["previous_graph_projection_digest"],
        )
        self.assertEqual(
            self.projection["knowledge_graph_digest"],
            transitioned["graph_delta"]["base_graph_digest"],
        )
        self.assertEqual(
            transitioned[GRAPH_PROJECTION_DIGEST_FIELD],
            verify_v32_public_market_graph_projection_v1(
                transitioned,
                analysis_bundle=second,
                previous_projection=self.projection,
            ),
        )
        transitioned_registry = build_v32_verified_graph_dependency_registry_v1(
            graph_projection=transitioned,
            analysis_bundle=second,
            previous_projection=self.projection,
            decision_time="2026-08-07T00:15:06Z",
        )
        self.assertEqual(
            transitioned_registry[GRAPH_REGISTRY_DIGEST_FIELD],
            verify_v32_verified_graph_dependency_registry_v1(
                transitioned_registry,
                graph_projection=transitioned,
                analysis_bundle=second,
                previous_projection=self.projection,
            ),
        )
        axis_history = [
            row
            for row in transitioned["knowledge_graph"]["node_history"]
            if row["node_id"] == "market-axis:LIQUIDITY_RESILIENCE"
        ]
        self.assertEqual([1, 2], [row["revision"] for row in axis_history])


if __name__ == "__main__":
    unittest.main()
