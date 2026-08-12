from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from tests.test_theory_paper_v2_v332_experiment_runtime import (
    _V332_PACKAGE,
    _policy,
)
from tests.test_theory_paper_v2_v332_hype_data import (
    _BASE,
    _candles_body,
    _instrument_body,
    _mark_body,
    _ms,
    _seal,
    _seal_core,
    _server_body,
)
from tests.test_theory_paper_v2_v332_offline_e2e import (
    _FixedRuntimeClock,
    _deliver_and_complete_decision,
    _v332_request,
)
from trade_system.theory_paper_v2.application.market_cycle.attention import (
    AttentionApplicationError,
    AttentionService,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AttentionRequest,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_decision_mailbox import (
    AttentionDecisionMailboxError,
    LocalAttentionDecisionMailbox,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_runtime import (
    V332HypePaperRuntime,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.runtime import (
    build_market_cycle_runtime,
    initialize_v332_run,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_INSTRUMENT_ID,
    HYPE_OKX_PROFILE_ID,
    build_hype_data_profile_service,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_transport import (
    CLOSED_CANDLES_15M_PATH,
    INSTRUMENT_PATH,
    MARK_PRICE_PATH,
    SERVER_TIME_PATH,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)
from trade_system.theory_paper_v2.v32_durable_json import write_once_json


class V332AttentionDecisionMailboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.runtime_root = Path(self.temporary.name) / "v332-attention-sidecar"
        self.setup_cycle_id = f"{self.runtime_root.name}.paper-setup"
        initialize_v332_run(
            self.runtime_root,
            theory_package=_V332_PACKAGE,
            experiment_policy=_policy(self.runtime_root.name),
        )
        self.clock = _FixedRuntimeClock()
        self.runtime = build_market_cycle_runtime(
            runtime_root=self.runtime_root,
            theory_package=_V332_PACKAGE,
            expected_theory_identity=V332_THEORY_IDENTITY,
            clock=self.clock,
        )
        self.raw_store = FileRawCaptureStore(self.runtime_root)
        _seal_core(self.raw_store, cycle_id=self.setup_cycle_id)
        self.paper = V332HypePaperRuntime(
            self.runtime,
            setup_cycle_id=self.setup_cycle_id,
        )
        self.paper.setup(
            physical_task_id="scripted-agent:v332-offline-decision-v1",
            continuity_nonce="hype-paper-agent-continuity-g1",
            registered_at="2026-08-13T12:00:11Z",
            opened_at="2026-08-13T12:00:11.500000Z",
        )
        self.attention = AttentionService(
            FileAttentionRepository(self.runtime_root / "attention")
        )

    def _seal_post_account_core(self, cycle_id: str) -> None:
        for capture_id, component_id, path, query, body, offset in (
            (
                "server-time",
                "SERVER_TIME",
                SERVER_TIME_PATH,
                {},
                _server_body(),
                12,
            ),
            (
                "instrument",
                "INSTRUMENT",
                INSTRUMENT_PATH,
                {"instId": HYPE_OKX_INSTRUMENT_ID, "instType": "SWAP"},
                _instrument_body(),
                15,
            ),
            (
                "mark-price",
                "MARK_PRICE",
                MARK_PRICE_PATH,
                {"instId": HYPE_OKX_INSTRUMENT_ID, "instType": "SWAP"},
                _mark_body(),
                18,
            ),
            (
                "closed-candles-15m",
                "CLOSED_CANDLES_15M",
                CLOSED_CANDLES_15M_PATH,
                {
                    "after": _ms(_BASE),
                    "bar": "15m",
                    "instId": HYPE_OKX_INSTRUMENT_ID,
                    "limit": "96",
                },
                _candles_body(),
                21,
            ),
        ):
            _seal(
                self.raw_store,
                cycle_id=cycle_id,
                capture_id=capture_id,
                component_id=component_id,
                path=path,
                query=query,
                body=body,
                start_offset=offset,
            )

    def _sealed_decision(self, cycle_id: str = "hype-attention-decision-001"):
        self.runtime.service.create(
            replace(
                _v332_request(cycle_id),
                requested_at="2026-08-13T12:00:11.750000+00:00",
            )
        )
        self._seal_post_account_core(cycle_id)
        self.clock.current = "2026-08-13T12:00:24+00:00"
        self.assertEqual(
            "INPUT_SEALED",
            self.runtime.service.run_next(cycle_id).state.stage,
        )
        self.assertEqual(
            "AGENT_DELIVERY_PENDING",
            self.runtime.service.run_next(cycle_id).pending_reason,
        )
        _deliver_and_complete_decision(self.runtime, cycle_id)
        self.assertEqual(
            "ANALYZED", self.runtime.service.run_next(cycle_id).state.stage
        )
        self.assertEqual(
            "PLAN_SEALED", self.runtime.service.run_next(cycle_id).state.stage
        )
        replay = build_hype_data_profile_service(
            raw_store=self.raw_store
        ).replay(HYPE_OKX_PROFILE_ID, cycle_id=cycle_id)
        self.assertEqual("ADMITTED", replay.status)
        self.assertIsNotNone(replay.data_slice)
        return cycle_id, replay.data_slice

    def _mailbox(self, *, clock=None) -> LocalAttentionDecisionMailbox:
        return LocalAttentionDecisionMailbox(
            self.runtime.repository.root,
            cycle_repository=self.runtime.repository,
            attention=self.attention,
            clock=(
                (lambda: "2026-08-13T12:00:27+00:00")
                if clock is None
                else clock
            ),
        )

    def _request(
        self,
        cycle_id: str,
        data_cursor: str,
        *,
        request_id: str = "hype-attention-agent-001",
        supersedes: str | None = None,
    ) -> AttentionRequest:
        return AttentionRequest(
            request_id=request_id,
            logical_agent_id=self.paper.logical_agent_id,
            agent_generation=1,
            continuity_nonce="hype-paper-agent-continuity-g1",
            symbol=HYPE_OKX_INSTRUMENT_ID,
            mode="WAKE_AFTER",
            issued_at="2026-08-13T12:00:26+00:00",
            continue_until=None,
            earliest_wake_at="2026-08-13T12:00:35+00:00",
            latest_useful_at="2026-08-13T12:01:00+00:00",
            reason_summary="A near-path signal requires another review.",
            requested_focus="Check the Agent hypothesis and paper transition.",
            hypothesis_or_episode_ref=cycle_id,
            position_and_open_order_ref=self.paper.account_id,
            data_cursor=data_cursor,
            supersedes=supersedes,
        )

    def test_agent_owned_decision_is_hash_bound_and_replays_after_submit(self) -> None:
        cycle_id, data_slice = self._sealed_decision()
        assert data_slice is not None
        mailbox = self._mailbox()
        issued = mailbox.issue_request(
            cycle_id,
            data_slice=data_slice,
            issued_at="2026-08-13T12:00:25+00:00",
            valid_until="2026-08-13T12:01:05+00:00",
        )
        self.assertNotIn("mode", issued.document)
        self.assertNotIn("requested_focus", issued.document)
        self.assertNotIn("reason_summary", issued.document)
        self.assertEqual(data_slice.data_cursor, issued.document["data_cursor"])

        agent_request = self._request(cycle_id, data_slice.data_cursor)
        write_once_json(mailbox.decision_path(cycle_id), agent_request.to_dict())
        received = mailbox.receive(cycle_id)
        self.assertEqual(agent_request, received.request)
        self.assertEqual(
            agent_request.agent_owned_sha256,
            self._read(mailbox.receipt_path(cycle_id))[
                "attention_request_sha256"
            ],
        )

        self.attention.submit_request(received.request)
        replay = self._mailbox(
            clock=lambda: (_ for _ in ()).throw(
                AssertionError("an immutable receipt must not consult the clock")
            )
        ).receive(cycle_id)
        self.assertEqual(received, replay)

    def test_wrong_cursor_stale_state_and_write_once_conflicts_fail_closed(self) -> None:
        cycle_id, data_slice = self._sealed_decision(
            "hype-attention-decision-002"
        )
        assert data_slice is not None
        mailbox = self._mailbox()
        mailbox.issue_request(
            cycle_id,
            data_slice=data_slice,
            issued_at="2026-08-13T12:00:25+00:00",
            valid_until="2026-08-13T12:01:05+00:00",
        )
        with self.assertRaisesRegex(
            AttentionDecisionMailboxError, "WRITE_ONCE_CONFLICT"
        ):
            mailbox.issue_request(
                cycle_id,
                data_slice=data_slice,
                issued_at="2026-08-13T12:00:25+00:00",
                valid_until="2026-08-13T12:01:04+00:00",
            )

        wrong = self._request(cycle_id, "f" * 64)
        write_once_json(mailbox.decision_path(cycle_id), wrong.to_dict())
        with self.assertRaisesRegex(
            AttentionDecisionMailboxError, "OUTPUT_BINDING_MISMATCH"
        ):
            mailbox.receive(cycle_id)

        other_cycle, other_slice = self._sealed_decision(
            "hype-attention-decision-003"
        )
        assert other_slice is not None
        other = self._mailbox()
        other.issue_request(
            other_cycle,
            data_slice=other_slice,
            issued_at="2026-08-13T12:00:25+00:00",
            valid_until="2026-08-13T12:01:05+00:00",
        )
        unexpected = self._request(
            other_cycle,
            other_slice.data_cursor,
            request_id="unexpected-active-request",
        )
        self.attention.submit_request(unexpected)
        write_once_json(
            other.decision_path(other_cycle),
            self._request(
                other_cycle,
                other_slice.data_cursor,
                request_id="stale-agent-request",
            ).to_dict(),
        )
        with self.assertRaisesRegex(
            AttentionDecisionMailboxError, "CURRENT_AGENT_STATE_MISMATCH"
        ):
            other.receive(other_cycle)

    def test_trusted_receipt_time_bounds_admission_and_replays(self) -> None:
        request = self._request(
            "hype-attention-decision-receipt-time",
            "f" * 64,
        )
        received_at = "2026-08-13T12:00:40+00:00"
        self.attention.submit_request(
            request,
            received_at=received_at,
        )

        state = self.attention.status(self.paper.logical_agent_id)
        self.assertEqual(
            "2026-08-13T12:00:40+00:00",
            state.request_accepted_ats[request.request_id],
        )
        submitted = next(
            event
            for event in self.attention._repository.replay(  # noqa: SLF001
                self.paper.logical_agent_id
            )
            if event.event_type == "ATTENTION_REQUEST_SUBMITTED"
        )
        self.assertEqual(received_at, submitted.occurred_at)
        self.assertEqual(received_at, submitted.payload["accepted_at"])
        self.assertEqual(request.issued_at, submitted.payload["request"]["issued_at"])

        with self.assertRaisesRegex(
            AttentionApplicationError, "ATTENTION_RECEIPT_BEFORE_REQUEST"
        ):
            self.attention.admit_request(
                self.paper.logical_agent_id,
                request.request_id,
                decision="APPROVED",
                decided_at="2026-08-13T12:00:39+00:00",
                scheduled_wake_at="2026-08-13T12:00:39+00:00",
                runtime_reason="REQUEST_ADMITTED",
                dispatch_ref="receipt-time-too-early",
            )
        admitted = self.attention.admit_request(
            self.paper.logical_agent_id,
            request.request_id,
            decision="APPROVED",
            decided_at="2026-08-13T12:00:41+00:00",
            scheduled_wake_at="2026-08-13T12:00:41+00:00",
            runtime_reason="REQUEST_ADMITTED",
            dispatch_ref="receipt-time-admitted",
        )
        self.assertEqual("2026-08-13T12:00:41+00:00", admitted.scheduled_wake_at)
        restarted = AttentionService(
            FileAttentionRepository(self.runtime_root / "attention")
        ).status(self.paper.logical_agent_id)
        self.assertEqual(
            received_at,
            restarted.request_accepted_ats[request.request_id],
        )
        with self.assertRaisesRegex(
            AttentionApplicationError, "ATTENTION_REQUEST_RECEIPT_TIME_CONFLICT"
        ):
            self.attention.submit_request(
                request,
                received_at="2026-08-13T12:00:42+00:00",
            )

        revision = restarted.revision
        late = replace(
            request,
            request_id="hype-attention-agent-late",
            supersedes=request.request_id,
        )
        with self.assertRaisesRegex(
            AttentionApplicationError, "ATTENTION_REQUEST_EXPIRED"
        ):
            self.attention.submit_request(
                late,
                received_at="2026-08-13T12:01:01+00:00",
            )
        self.assertEqual(
            revision,
            self.attention.status(self.paper.logical_agent_id).revision,
        )

    @staticmethod
    def _read(path: Path):
        from trade_system.theory_paper_v2.domain.contracts.canonical import (
            loads_json_strict,
        )

        return loads_json_strict(path.read_bytes())


if __name__ == "__main__":
    unittest.main()
