from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import tempfile
import unittest

from trade_system.theory_paper_v2.application.market_cycle.agent_session import (
    AgentSessionService,
)
from trade_system.theory_paper_v2.application.market_cycle.attention import (
    AttentionApplicationError,
    AttentionService,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import (
    AgentRegistry,
    AttentionContractError,
    AttentionRequest,
    WakePacket,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    AttentionRepositoryCASConflict,
    FileAttentionRepository,
)


class _IdempotentWakeTransport:
    def __init__(self) -> None:
        self.attempts: list[str] = []
        self.deliveries: dict[str, str] = {}

    def dispatch(self, packet: WakePacket, *, dispatch_ref: str) -> None:
        self.attempts.append(dispatch_ref)
        existing = self.deliveries.get(dispatch_ref)
        if existing is not None and existing != packet.sha256:
            raise AssertionError("idempotency key reused for a different packet")
        self.deliveries.setdefault(dispatch_ref, packet.sha256)


class V332AttentionLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repository = FileAttentionRepository(self.root)
        self.sessions = AgentSessionService(self.repository)
        self.attention = AttentionService(self.repository)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @staticmethod
    def _registry(
        logical_agent_id: str = "HYPE_TRADER",
        symbol: str = "HYPEUSDT",
        *,
        continuity_nonce: str = "ctx-hype-g1",
        physical_task_id: str = "task-hype-g1",
    ) -> AgentRegistry:
        return AgentRegistry(
            logical_agent_id=logical_agent_id,
            symbol=symbol,
            generation=1,
            continuity_nonce=continuity_nonce,
            physical_task_id=physical_task_id,
            status="ACTIVE",
            registered_at="2026-08-13T00:00:00+00:00",
        )

    @staticmethod
    def _request(
        request_id: str = "wake-hype-001",
        *,
        logical_agent_id: str = "HYPE_TRADER",
        symbol: str = "HYPEUSDT",
        generation: int = 1,
        continuity_nonce: str = "ctx-hype-g1",
        issued_at: str = "2026-08-13T00:00:01+00:00",
        earliest_wake_at: str = "2026-08-13T00:05:00+00:00",
        latest_useful_at: str = "2026-08-13T00:10:00+00:00",
        supersedes: str | None = None,
        requested_focus: str = "Re-check the Agent-selected path invalidation.",
    ) -> AttentionRequest:
        return AttentionRequest(
            request_id=request_id,
            logical_agent_id=logical_agent_id,
            agent_generation=generation,
            continuity_nonce=continuity_nonce,
            symbol=symbol,
            mode="WAKE_AFTER",
            issued_at=issued_at,
            continue_until=None,
            earliest_wake_at=earliest_wake_at,
            latest_useful_at=latest_useful_at,
            reason_summary="The trading Agent chose a later review window.",
            requested_focus=requested_focus,
            hypothesis_or_episode_ref="episode-hype-001",
            position_and_open_order_ref="paper-state-hype-001",
            data_cursor="cursor-hype-001",
            supersedes=supersedes,
        )

    def _register_hype_and_request(self) -> AttentionRequest:
        self.sessions.register(self._registry())
        request = self._request()
        self.attention.submit_request(request)
        return request

    def _admit_hype(self) -> None:
        self.attention.admit_request(
            "HYPE_TRADER",
            "wake-hype-001",
            decision="APPROVED",
            decided_at="2026-08-13T00:00:02+00:00",
            scheduled_wake_at="2026-08-13T00:05:00+00:00",
            runtime_reason="REQUEST_ADMITTED",
            dispatch_ref="dispatch-hype-001",
        )

    def _hype_packet(self, sessions: AgentSessionService | None = None) -> WakePacket:
        owner = sessions or self.sessions
        return owner.build_wake_packet(
            "HYPE_TRADER",
            "wake-hype-001",
            actual_wake_at="2026-08-13T00:05:03+00:00",
            last_agent_decision_ref="agent-decision-hype-001",
            last_agent_review_ref=None,
            market_delta={
                "from_data_cursor": "cursor-hype-001",
                "new_raw_refs": ["raw-hype-002"],
            },
            paper_state={
                "account_version": 2,
                "position_fact": "UNCHANGED",
                "open_order_refs": [],
            },
            absence_events=({"event_type": "NO_FILL", "event_ref": "event-001"},),
            shared_context={"snapshot_ref": "macro-002"},
            unknowns=("LIQUIDATION_COVERAGE_UNKNOWN",),
        )

    def test_exactly_once_dispatch_ack_and_prepared_recovery(self) -> None:
        self._register_hype_and_request()
        self._admit_hype()
        packet = self._hype_packet()
        prepared = self.attention.prepare_dispatch(
            packet, prepared_at="2026-08-13T00:05:03+00:00"
        )
        self.assertEqual("PREPARED", prepared.status)

        # Simulate a crash after the external call but before SENT reached disk.
        transport = _IdempotentWakeTransport()
        transport.dispatch(packet, dispatch_ref=prepared.dispatch_ref)
        restarted = AttentionService(FileAttentionRepository(self.root))
        recovery = restarted.recover_dispatch("HYPE_TRADER", "wake-hype-001")
        self.assertEqual("REDISPATCH_SAME_REF", recovery.action)
        dispatched = restarted.dispatch_once(
            packet,
            transport,
            prepared_at="2026-08-13T00:05:03+00:00",
            dispatched_at="2026-08-13T00:05:04+00:00",
        )
        self.assertEqual("DISPATCHED", dispatched.status)
        self.assertEqual(2, len(transport.attempts))
        self.assertEqual(1, len(transport.deliveries))

        # A durable SENT state is never delivered again.
        restarted.dispatch_once(
            packet,
            transport,
            prepared_at="2026-08-13T00:05:03+00:00",
        )
        self.assertEqual(2, len(transport.attempts))
        acknowledged = restarted.acknowledge_dispatch(
            "HYPE_TRADER",
            "wake-hype-001",
            dispatch_ref="dispatch-hype-001",
            acknowledged_at="2026-08-13T00:05:05+00:00",
        )
        revision_after_ack = restarted.status("HYPE_TRADER").revision
        duplicate = restarted.acknowledge_dispatch(
            "HYPE_TRADER",
            "wake-hype-001",
            dispatch_ref="dispatch-hype-001",
            acknowledged_at="2026-08-13T00:05:06+00:00",
        )
        self.assertEqual("ACKNOWLEDGED", acknowledged.status)
        self.assertEqual(acknowledged, duplicate)
        self.assertEqual(revision_after_ack, restarted.status("HYPE_TRADER").revision)
        self.assertEqual(
            "NONE",
            restarted.recover_dispatch("HYPE_TRADER", "wake-hype-001").action,
        )

    def test_supersede_then_expire_never_dispatches_old_or_late_request(self) -> None:
        self.sessions.register(self._registry())
        first = self._request()
        self.attention.submit_request(first)
        second = self._request(
            "wake-hype-002",
            issued_at="2026-08-13T00:01:00+00:00",
            earliest_wake_at="2026-08-13T00:06:00+00:00",
            latest_useful_at="2026-08-13T00:11:00+00:00",
            supersedes=first.request_id,
        )
        self.attention.submit_request(second)
        state = self.attention.status("HYPE_TRADER")
        self.assertEqual("SUPERSEDED", state.request_statuses[first.request_id])
        self.assertEqual(second.request_id, state.active_request_id)
        with self.assertRaises(AttentionApplicationError):
            self.attention.admit_request(
                "HYPE_TRADER",
                first.request_id,
                decision="APPROVED",
                decided_at="2026-08-13T00:02:00+00:00",
                scheduled_wake_at="2026-08-13T00:05:00+00:00",
                runtime_reason="REQUEST_ADMITTED",
                dispatch_ref="dispatch-old",
            )

        expired = self.attention.expire_request(
            "HYPE_TRADER",
            second.request_id,
            expired_at="2026-08-13T00:11:01+00:00",
        )
        state = self.attention.status("HYPE_TRADER")
        self.assertEqual("EXPIRED", expired.decision)
        self.assertEqual("EXPIRED", state.request_statuses[second.request_id])
        self.assertIsNone(state.active_request_id)
        self.assertEqual("NONE", self.attention.recover_dispatch(
            "HYPE_TRADER", second.request_id
        ).action)

    def test_generation_plus_one_recovers_same_logical_agent_from_capsule(self) -> None:
        request = self._register_hype_and_request()
        self._admit_hype()
        recovered = self.sessions.recover_generation(
            "HYPE_TRADER",
            failed_generation=1,
            new_physical_task_id="task-hype-g2",
            new_continuity_nonce="ctx-hype-g2",
            resume_capsule_ref="resume-hype-g1",
            recovered_at="2026-08-13T00:04:00+00:00",
        )
        self.assertEqual(request.logical_agent_id, recovered.logical_agent_id)
        self.assertEqual(2, recovered.generation)
        self.assertEqual("ctx-hype-g1", recovered.prior_continuity_nonce)
        packet = self._hype_packet()
        self.assertEqual(1, packet.request.agent_generation)
        self.assertEqual(2, packet.target_generation)
        self.assertEqual("resume-hype-g1", packet.registry.resume_capsule_ref)
        self.assertEqual(
            recovered,
            self.sessions.recover_generation(
                "HYPE_TRADER",
                failed_generation=1,
                new_physical_task_id="task-hype-g2",
                new_continuity_nonce="ctx-hype-g2",
                resume_capsule_ref="resume-hype-g1",
                recovered_at="2026-08-13T00:04:00+00:00",
            ),
        )
        with self.assertRaises(AttentionApplicationError):
            self.sessions.recover_generation(
                "HYPE_TRADER",
                failed_generation=1,
                new_physical_task_id="task-hype-g3",
                new_continuity_nonce="ctx-hype-g3",
                resume_capsule_ref="resume-hype-wrong",
                recovered_at="2026-08-13T00:04:01+00:00",
            )

    def test_assets_have_isolated_streams_and_symbol_bindings(self) -> None:
        self.sessions.register(self._registry())
        self.sessions.register(
            self._registry(
                "SNDK_TRADER",
                "SNDKUSDT",
                continuity_nonce="ctx-sndk-g1",
                physical_task_id="task-sndk-g1",
            )
        )
        # Request ids can coincide because the durable identity includes the
        # isolated logical-Agent stream.
        self.attention.submit_request(self._request("wake-shared-001"))
        self.attention.submit_request(
            self._request(
                "wake-shared-001",
                logical_agent_id="SNDK_TRADER",
                symbol="SNDKUSDT",
                continuity_nonce="ctx-sndk-g1",
            )
        )
        hype = self.attention.status("HYPE_TRADER")
        sndk = self.attention.status("SNDK_TRADER")
        self.assertEqual("HYPEUSDT", hype.requests["wake-shared-001"].symbol)
        self.assertEqual("SNDKUSDT", sndk.requests["wake-shared-001"].symbol)
        self.assertNotEqual(
            self.repository.load("HYPE_TRADER").event_sha256,
            self.repository.load("SNDK_TRADER").event_sha256,
        )
        with self.assertRaises(AttentionApplicationError):
            self.attention.submit_request(
                self._request(
                    "wake-hype-bad-symbol",
                    symbol="SNDKUSDT",
                    supersedes="wake-shared-001",
                )
            )

    def test_repository_compare_and_swap_rejects_stale_writer(self) -> None:
        self.repository.compare_and_swap(
            "HYPE_TRADER",
            expected_revision=0,
            event_id="test-event-1",
            event_type="TEST_EVENT",
            occurred_at="2026-08-13T00:00:00+00:00",
            payload={"value": 1},
        )
        with self.assertRaises(AttentionRepositoryCASConflict):
            self.repository.compare_and_swap(
                "HYPE_TRADER",
                expected_revision=0,
                event_id="test-event-2",
                event_type="TEST_EVENT",
                occurred_at="2026-08-13T00:00:01+00:00",
                payload={"value": 2},
            )

    def test_restart_replay_restores_request_receipt_packet_and_dispatch(self) -> None:
        request = self._register_hype_and_request()
        self._admit_hype()
        packet = self._hype_packet()
        self.attention.prepare_dispatch(
            packet, prepared_at="2026-08-13T00:05:03+00:00"
        )
        restarted_repository = FileAttentionRepository(self.root)
        restarted_attention = AttentionService(restarted_repository)
        restarted_sessions = AgentSessionService(restarted_repository)
        state = restarted_attention.status("HYPE_TRADER")
        self.assertEqual(request, state.requests[request.request_id])
        self.assertEqual(packet, state.packets[request.request_id])
        self.assertEqual("PREPARED", state.dispatches[request.request_id].status)
        self.assertEqual(
            self.sessions.current("HYPE_TRADER"),
            restarted_sessions.current("HYPE_TRADER"),
        )
        revisions = [
            event.revision for event in restarted_repository.replay("HYPE_TRADER")
        ]
        self.assertEqual(list(range(1, len(revisions) + 1)), revisions)

    def test_monitor_cannot_mutate_or_smuggle_agent_market_fields(self) -> None:
        request = self._register_hype_and_request()
        original = request.to_dict()
        with self.assertRaises(FrozenInstanceError):
            request.requested_focus = "monitor replacement"  # type: ignore[misc]
        with self.assertRaises(AttentionApplicationError):
            self.attention.submit_request(
                replace(request, requested_focus="monitor replacement")
            )
        with self.assertRaises(AttentionApplicationError):
            self.attention.admit_request(
                "HYPE_TRADER",
                request.request_id,
                decision="REJECTED",
                decided_at="2026-08-13T00:00:02+00:00",
                scheduled_wake_at=None,
                runtime_reason="MONITOR_MARKET_DISAGREEMENT",
                dispatch_ref=None,
            )
        self._admit_hype()
        state = self.attention.status("HYPE_TRADER")
        self.assertEqual(original, state.requests[request.request_id].to_dict())
        self.assertTrue(
            {
                "market_judgment",
                "reference_action",
                "target_position",
                "requested_focus",
            }.isdisjoint(state.receipts[request.request_id].to_dict())
        )
        with self.assertRaises(AttentionContractError):
            self.sessions.build_wake_packet(
                "HYPE_TRADER",
                request.request_id,
                actual_wake_at="2026-08-13T00:05:03+00:00",
                last_agent_decision_ref="agent-decision-hype-001",
                last_agent_review_ref=None,
                market_delta={
                    "raw_ref": "raw-hype-002",
                    "market_judgment": "monitor says LONG",
                },
                paper_state={"account_version": 2},
                shared_context={"snapshot_ref": "macro-002"},
            )


if __name__ == "__main__":
    unittest.main()
