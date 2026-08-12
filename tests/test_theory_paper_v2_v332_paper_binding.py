from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest

from trade_system.theory_paper_v2.application.market_cycle.agent_session import (
    AgentSessionService,
)
from trade_system.theory_paper_v2.application.market_cycle.attention import (
    AttentionService,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AgentRegistry,
    AttentionRequest,
)
from trade_system.theory_paper_v2.domain.market_cycle.paper import (
    PaperCommandV1,
    PaperMarketSliceV1,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_authority import (
    SealedCyclePaperDecisionAuthority,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.repository import (
    FileCycleRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_DATA_PROFILE,
    HYPE_OKX_INSTRUMENT_ID,
    build_hype_data_profile_service,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_transport import (
    ORDER_BOOK_PATH,
)
from trade_system.theory_paper_v2.infrastructure.market_data.paper_evidence import (
    AdmittedAssetSlicePaperMarketEvidence,
    PaperAssetEvidenceBinding,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)

from tests.test_theory_paper_v2_market_cycle_repository import (
    _behavior_plan,
    _hypothesis_record,
    _request,
    _seal_raw_reference,
    _snapshot,
)
from tests.test_theory_paper_v2_v332_hype_data import (
    _BASE,
    _json,
    _ms,
    _seal,
    _seal_core,
)


class V332PaperDecisionAuthorityBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        runtime = root / "runtime"
        self.raw_store = FileRawCaptureStore(runtime)
        self.cycles = FileCycleRepository(
            runtime / "cycles", raw_capture_verifier=self.raw_store
        )
        self.cycle_id = "cycle-btc-001"
        state = self.cycles.create(_request())
        raw_ref = _seal_raw_reference(
            self.raw_store,
            capture_id="paper-binding-input",
            payload=b"paper-binding-sealed-input",
        )
        state = self.cycles.transition(
            expected=state,
            artifacts=(_snapshot(raw_ref=raw_ref),),
            next_stage="INPUT_SEALED",
            next_action="ANALYZE",
        )
        record = _hypothesis_record(state.artifact_refs[-1])
        state = self.cycles.transition(
            expected=state,
            artifacts=(record,),
            next_stage="ANALYZED",
            next_action="COPY_AGENT_DECISION_TO_PLAN",
        )
        plan = _behavior_plan(state.artifact_refs[-1])
        self.cycles.transition(
            expected=state,
            artifacts=(plan,),
            next_stage="PLAN_SEALED",
            next_action="WAIT_FOR_OUTCOME",
        )
        self.decision_sha256 = record.agent_decision_sha256

        attention_repository = FileAttentionRepository(root / "attention")
        self.sessions = AgentSessionService(attention_repository)
        self.attention = AttentionService(attention_repository)
        self.sessions.register(
            AgentRegistry(
                logical_agent_id="btc-trader",
                symbol="BTC-USDT-SWAP",
                generation=1,
                continuity_nonce="btc-trader-generation-1",
                physical_task_id="btc-task-generation-1",
                status="ACTIVE",
                registered_at="2026-08-11T00:00:00+00:00",
            )
        )
        self.attention.submit_request(
            AttentionRequest(
                request_id="btc-attention-001",
                logical_agent_id="btc-trader",
                agent_generation=1,
                continuity_nonce="btc-trader-generation-1",
                symbol="BTC-USDT-SWAP",
                mode="WAKE_AFTER",
                issued_at="2026-08-11T00:00:04+00:00",
                continue_until=None,
                earliest_wake_at="2026-08-11T00:10:00+00:00",
                latest_useful_at="2026-08-11T01:00:00+00:00",
                reason_summary="Re-check the sealed BTC decision.",
                requested_focus="Decision path and bounded paper risk.",
                hypothesis_or_episode_ref=self.cycle_id,
                position_and_open_order_ref="paper-btc-account",
                data_cursor="btc-data-cursor-001",
            )
        )
        self.authority = SealedCyclePaperDecisionAuthority(
            sessions=self.sessions,
            attention=self.attention,
            cycle_repository=self.cycles,
            agent_cycle_bindings={"btc-trader": (self.cycle_id,)},
        )

    def _command(self, **changes: object) -> PaperCommandV1:
        values: dict[str, object] = {
            "command_id": "paper-command-001",
            "account_id": "paper-btc-account",
            "logical_agent_id": "btc-trader",
            "agent_generation": 1,
            "decision_sha256": self.decision_sha256,
            "expected_account_version": 1,
            "symbol": "BTC-USDT-SWAP",
            "command_type": "LIMIT",
            "side": "BUY",
            "quantity": "0.001",
            "limit_price": "100000",
            "trigger_price": None,
            "target_order_id": None,
            "reduce_only": False,
            "time_in_force": "GTC",
            "submitted_at": "2026-08-11T00:00:06+00:00",
            "expires_at": None,
            "cost_model_id": "paper-cost-v1",
        }
        values.update(changes)
        return PaperCommandV1(**values)  # type: ignore[arg-type]

    def test_current_generation_and_exact_sealed_decision_are_verified(self) -> None:
        self.assertEqual(1, self.authority.current_generation("btc-trader"))
        self.assertTrue(self.authority.verifies_decision(self._command()))

    def test_constant_unbound_and_stale_generation_decisions_fail_closed(self) -> None:
        self.assertFalse(
            self.authority.verifies_decision(
                self._command(decision_sha256="0" * 64)
            )
        )
        unbound = SealedCyclePaperDecisionAuthority(
            sessions=self.sessions,
            attention=self.attention,
            cycle_repository=self.cycles,
            agent_cycle_bindings={"btc-trader": ("another-cycle",)},
        )
        self.assertFalse(unbound.verifies_decision(self._command()))

        self.sessions.recover_generation(
            "btc-trader",
            failed_generation=1,
            new_physical_task_id="btc-task-generation-2",
            new_continuity_nonce="btc-trader-generation-2",
            resume_capsule_ref="btc-resume-capsule-generation-2",
            recovered_at="2026-08-11T00:00:05+00:00",
        )
        self.assertEqual(2, self.authority.current_generation("btc-trader"))
        self.assertFalse(self.authority.verifies_decision(self._command()))


class V332PaperMarketEvidenceBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.raw_store = FileRawCaptureStore(Path(self.temporary.name) / "runtime")

    def _evidence(self, *cycle_ids: str) -> AdmittedAssetSlicePaperMarketEvidence:
        return AdmittedAssetSlicePaperMarketEvidence(
            profiles=build_hype_data_profile_service(raw_store=self.raw_store),
            bindings=(
                PaperAssetEvidenceBinding(
                    symbol=HYPE_OKX_INSTRUMENT_ID,
                    profile_id=HYPE_OKX_DATA_PROFILE.profile_id,
                    cycle_ids=tuple(cycle_ids),
                ),
            ),
        )

    def test_exact_order_book_slice_is_derived_and_fabricated_quote_is_rejected(self) -> None:
        cycle_id = "hype-paper-book-001"
        _seal_core(self.raw_store, cycle_id=cycle_id)
        _seal(
            self.raw_store,
            cycle_id=cycle_id,
            capture_id="order-book",
            component_id="ORDER_BOOK",
            path=ORDER_BOOK_PATH,
            query={"instId": HYPE_OKX_INSTRUMENT_ID, "sz": "20"},
            body=_json(
                {
                    "code": "0",
                    "msg": "",
                    "data": [
                        {
                            "asks": [["43.200", "5", "0", "3"]],
                            "bids": [["43.100", "7", "0", "2"]],
                            "ts": _ms(_BASE + timedelta(seconds=13)),
                        }
                    ],
                }
            ),
            start_offset=12,
        )
        evidence = self._evidence(cycle_id)

        quote = evidence.latest_order_book_slice(HYPE_OKX_INSTRUMENT_ID)

        self.assertIsNotNone(quote)
        assert quote is not None
        self.assertEqual("43.1", quote.bid)
        self.assertEqual("43.2", quote.ask)
        self.assertEqual("5", quote.available_quantity)
        self.assertEqual("UNORDERED", quote.path_status)
        self.assertTrue(evidence.verifies_market_slice(quote))
        self.assertFalse(
            evidence.verifies_market_slice(replace(quote, ask="43.3"))
        )
        self.assertFalse(
            evidence.verifies_market_slice(replace(quote, source_sha256="0" * 64))
        )

    def test_core_only_slice_yields_non_executable_bar_not_a_fabricated_quote(self) -> None:
        cycle_id = "hype-paper-core-001"
        _seal_core(self.raw_store, cycle_id=cycle_id)
        evidence = self._evidence(cycle_id)

        derived = evidence.derive_slices(HYPE_OKX_INSTRUMENT_ID)

        self.assertEqual(1, len(derived))
        self.assertEqual("BAR", derived[0].granularity)
        self.assertTrue(evidence.verifies_market_slice(derived[0]))
        self.assertIsNone(evidence.latest_order_book_slice(HYPE_OKX_INSTRUMENT_ID))
        self.assertFalse(
            evidence.verifies_market_slice(
                PaperMarketSliceV1(
                    symbol=HYPE_OKX_INSTRUMENT_ID,
                    observed_at=derived[0].observed_at,
                    available_at=derived[0].available_at,
                    source_sha256=derived[0].source_sha256,
                    granularity="QUOTE",
                    path_status="UNORDERED",
                    bid="43.1",
                    ask="43.2",
                    available_quantity="5",
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
