from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests import test_theory_paper_v2_v32_agent_lifecycle as lifecycle_fixture
from tests.test_theory_paper_v2_v32_agent_semantic_compiler import _full_fixture
from trade_system.theory_paper_v2.application.v32_agent_semantic_compiler import (
    build_v32_selection_semantic_output_v1,
    canonical_v32_agent_semantic_json_v1,
    compile_v32_proposal_delivery_v1,
)
from trade_system.theory_paper_v2.domain.v32_agent_lifecycle import (
    ACTION_EVALUATION_DIGEST_FIELD,
    ACTION_EVALUATION_SCHEMA_ID,
    AGENT_INPUT_CONTEXT_DIGEST_FIELD,
    AGENT_INPUT_CONTEXT_SCHEMA_ID,
    SELECTION_PACKET_DIGEST_FIELD,
    SELECTION_PACKET_SCHEMA_ID,
    build_v32_agent_input_context_v1,
    build_v32_selection_canonical_packet_v1,
)
from trade_system.theory_paper_v2.domain.v32_current_root_agent_mailbox import (
    CHECKPOINT_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
    V32CurrentRootAgentMailboxStoreError,
)


class V32CurrentRootAgentMailboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fx = _full_fixture()

    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = LocalV32CurrentRootAgentMailbox(self.root)
        self.run_id = self.fx["proposal_context"]["run_id"]
        self.cycle_index = self.fx["proposal_context"]["cycle_index"]
        self.checkpoint = self.store.initialize_checkpoint(
            mailbox_id=f"mailbox::{self.run_id}::{self.cycle_index}",
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            created_at="2026-08-07T00:16:00Z",
        )

    def _enqueue_proposal(self) -> dict:
        return dict(
            self.store.enqueue_request(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                expected_checkpoint_digest=self.checkpoint[
                    CHECKPOINT_DIGEST_FIELD
                ],
                agent_input_context=self.fx["proposal_context"],
                agent_input_context_binding=self.fx[
                    "proposal_context_binding"
                ],
                reserved_at="2026-08-07T00:16:05Z",
            )
        )

    def _complete_proposal(self) -> dict:
        opened = self._enqueue_proposal()
        claimed = self.store.claim_request(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=opened["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            claimed_at="2026-08-07T00:16:10Z",
        )
        delivered = self.store.submit_delivery(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=claimed["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            delivered_at="2026-08-07T00:16:20Z",
            payload_utf8=self.fx["proposal_payload"],
        )
        return dict(
            self.store.consume_delivery(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                stage="PROPOSAL",
                expected_checkpoint_digest=delivered["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                consumed_at="2026-08-07T00:16:30Z",
            )
        )

    def _selection_context(
        self, proposal: dict, *, forge_delivery_ref: bool = False
    ) -> tuple[dict, dict, str]:
        proposal_receipt = compile_v32_proposal_delivery_v1(
            proposal_input_context=self.fx["proposal_context"],
            proposal_delivery=proposal["agent_delivery"],
            proposal_consumption=proposal["agent_consumption"],
            compiled_at="2026-08-07T00:16:40Z",
        )
        dynamic = proposal_receipt["compiled_dynamic_research_state"]
        evaluation = proposal_receipt["sealed_action_evaluation"]
        dynamic_binding = lifecycle_fixture._embedded(
            "mailbox-selection/compiled-dynamic.json",
            dynamic,
            "theory_paper_v32_dynamic_research_state_v1",
            "dynamic_research_state_digest",
        )
        evaluation_binding = lifecycle_fixture._embedded(
            "mailbox-selection/sealed-action-evaluation.json",
            evaluation,
            ACTION_EVALUATION_SCHEMA_ID,
            ACTION_EVALUATION_DIGEST_FIELD,
        )
        delivery_binding = dict(proposal["agent_delivery_binding"])
        if forge_delivery_ref:
            delivery_binding["relative_ref"] = (
                "mailbox-selection/forged-proposal-delivery.json"
            )
        packet = build_v32_selection_canonical_packet_v1(
            proposal_input_context=self.fx["proposal_context"],
            proposal_input_context_binding=self.fx[
                "proposal_context_binding"
            ],
            proposal_delivery=proposal["agent_delivery"],
            proposal_delivery_binding=delivery_binding,
            proposal_consumption=proposal["agent_consumption"],
            proposal_consumption_binding=proposal[
                "agent_consumption_binding"
            ],
            compiled_dynamic_research_state=dynamic,
            compiled_dynamic_research_state_binding=dynamic_binding,
            sealed_action_evaluation=evaluation,
            sealed_action_evaluation_binding=evaluation_binding,
            prepared_at="2026-08-07T00:16:45Z",
        )
        packet_binding = lifecycle_fixture._embedded(
            "mailbox-selection/selection-packet.json",
            packet,
            SELECTION_PACKET_SCHEMA_ID,
            SELECTION_PACKET_DIGEST_FIELD,
        )
        context = build_v32_agent_input_context_v1(
            agent_stage="SELECTION",
            canonical_packet=packet,
            canonical_packet_binding=packet_binding,
            created_at="2026-08-07T00:16:50Z",
        )
        context_binding = lifecycle_fixture._embedded(
            "mailbox-selection/selection-context.json",
            context,
            AGENT_INPUT_CONTEXT_SCHEMA_ID,
            AGENT_INPUT_CONTEXT_DIGEST_FIELD,
        )
        output = build_v32_selection_semantic_output_v1(
            selection_input_context=context,
            selected_candidate_id="open-short",
        )
        return context, context_binding, canonical_v32_agent_semantic_json_v1(
            output
        )

    def test_two_stage_round_trip_is_write_once_and_complete(self) -> None:
        proposal = self._complete_proposal()
        selection_context, selection_binding, selection_payload = (
            self._selection_context(proposal)
        )
        opened = self.store.enqueue_request(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            expected_checkpoint_digest=proposal["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            agent_input_context=selection_context,
            agent_input_context_binding=selection_binding,
            reserved_at="2026-08-07T00:16:55Z",
        )
        claimed = self.store.claim_request(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="SELECTION",
            expected_checkpoint_digest=opened["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            claimed_at="2026-08-07T00:17:00Z",
        )
        delivered = self.store.submit_delivery(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="SELECTION",
            expected_checkpoint_digest=claimed["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            delivered_at="2026-08-07T00:17:10Z",
            payload_utf8=selection_payload,
        )
        consumed = self.store.consume_delivery(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="SELECTION",
            expected_checkpoint_digest=delivered["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            consumed_at="2026-08-07T00:17:20Z",
        )

        final = consumed["checkpoint"]
        self.assertEqual(final["status"], "COMPLETE")
        self.assertIsNone(final["active_stage"])
        self.assertEqual(
            {stage: final["stage_states"][stage]["attempt_count"] for stage in ("PROPOSAL", "SELECTION")},
            {"PROPOSAL": 1, "SELECTION": 1},
        )
        self.assertEqual(opened["request"]["agent_input_context"], selection_context)
        self.assertEqual(
            opened["request"]["agent_input_context"]["canonical_packet"],
            selection_context["canonical_packet"],
        )
        for document in (
            opened["request"],
            claimed["claim"],
            final,
        ):
            self.assertEqual(document["network_request_count"], 0)
        for document in (
            opened["request"],
            claimed["claim"],
            delivered["agent_delivery"],
            consumed["agent_consumption"],
            final,
        ):
            self.assertIs(document["account_access"], False)
            self.assertIs(document["order_submission"], False)
            self.assertIs(document["executable"], False)
            self.assertEqual(document["source_scope"], "PUBLIC_NON_ACCOUNT_ONLY")
        self.assertIsNone(
            self.store.next_pending_request(
                run_id=self.run_id, cycle_index=self.cycle_index
            )
        )

    def test_pending_reader_tracks_claim_delivery_and_controller_consume(self) -> None:
        opened = self._enqueue_proposal()
        pending = self.store.next_pending_request(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(pending["next_action"], "CURRENT_ROOT_CODEX_CLAIM")
        self.assertIsNone(pending["claim"])
        self.assertEqual(
            pending["request"]["agent_input_context"]["canonical_packet"],
            self.fx["proposal_context"]["canonical_packet"],
        )

        claimed = self.store.claim_request(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=opened["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            claimed_at="2026-08-07T00:16:10Z",
        )
        pending = self.store.next_pending_request(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(
            pending["next_action"], "CURRENT_ROOT_CODEX_SUBMIT_DELIVERY"
        )
        self.assertEqual(pending["claim"], claimed["claim"])
        self.assertFalse(
            (
                self.root
                / "v32-current-root-agent-mailbox-v1/cycles/0001/proposal/agent-delivery.json"
            ).exists()
        )

        delivered = self.store.submit_delivery(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=claimed["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            delivered_at="2026-08-07T00:16:20Z",
            payload_utf8=self.fx["proposal_payload"],
        )
        pending = self.store.next_pending_request(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(pending["next_action"], "CONTROLLER_CONSUME_DELIVERY")
        self.assertEqual(pending["stage_status"], "DELIVERED")

        consumed = self.store.consume_delivery(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=delivered["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            consumed_at="2026-08-07T00:16:30Z",
        )
        self.assertEqual(consumed["checkpoint"]["status"], "READY_FOR_SELECTION")
        self.assertIsNone(
            self.store.next_pending_request(
                run_id=self.run_id, cycle_index=self.cycle_index
            )
        )

    def test_stale_cas_and_second_attempt_fail_closed(self) -> None:
        genesis_digest = self.checkpoint[CHECKPOINT_DIGEST_FIELD]
        opened = self._enqueue_proposal()
        with self.assertRaisesRegex(
            V32CurrentRootAgentMailboxStoreError, "V32_MAILBOX_STORE_CAS_CONFLICT"
        ):
            self.store.claim_request(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                stage="PROPOSAL",
                expected_checkpoint_digest=genesis_digest,
                claimed_at="2026-08-07T00:16:10Z",
            )
        claimed = self.store.claim_request(
            run_id=self.run_id,
            cycle_index=self.cycle_index,
            stage="PROPOSAL",
            expected_checkpoint_digest=opened["checkpoint"][
                CHECKPOINT_DIGEST_FIELD
            ],
            claimed_at="2026-08-07T00:16:10Z",
        )
        with self.assertRaises(V32CurrentRootAgentMailboxStoreError):
            self.store.claim_request(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                stage="PROPOSAL",
                expected_checkpoint_digest=claimed["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                claimed_at="2026-08-07T00:16:11Z",
            )
        current = self.store.load_checkpoint(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(current, claimed["checkpoint"])
        self.assertEqual(current["stage_states"]["PROPOSAL"]["attempt_count"], 1)

    def test_selection_is_blocked_until_exact_proposal_chain_is_consumed(self) -> None:
        context = self.fx["selection_context"]
        binding = self.fx["selection_context_binding"]
        with self.assertRaises(V32CurrentRootAgentMailboxStoreError):
            self.store.enqueue_request(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                expected_checkpoint_digest=self.checkpoint[
                    CHECKPOINT_DIGEST_FIELD
                ],
                agent_input_context=context,
                agent_input_context_binding=binding,
                reserved_at="2026-08-07T00:16:55Z",
            )
        current = self.store.load_checkpoint(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(current, self.checkpoint)

        proposal = self._complete_proposal()
        forged_context, forged_binding, _ = self._selection_context(
            proposal, forge_delivery_ref=True
        )
        with self.assertRaisesRegex(
            V32CurrentRootAgentMailboxStoreError,
            "V32_MAILBOX_STORE_SELECTION_PROPOSAL_CHAIN_INVALID",
        ):
            self.store.enqueue_request(
                run_id=self.run_id,
                cycle_index=self.cycle_index,
                expected_checkpoint_digest=proposal["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                agent_input_context=forged_context,
                agent_input_context_binding=forged_binding,
                reserved_at="2026-08-07T00:16:55Z",
            )
        current = self.store.load_checkpoint(
            run_id=self.run_id, cycle_index=self.cycle_index
        )
        self.assertEqual(current, proposal["checkpoint"])

    def test_tampered_write_once_artifact_fails_closed(self) -> None:
        self._enqueue_proposal()
        request_path = (
            self.root
            / "v32-current-root-agent-mailbox-v1/cycles/0001/proposal/request.json"
        )
        request_path.write_bytes(request_path.read_bytes() + b" ")
        with self.assertRaisesRegex(
            V32CurrentRootAgentMailboxStoreError,
            "V32_MAILBOX_STORE_NONCANONICAL_FILE",
        ):
            self.store.next_pending_request(
                run_id=self.run_id, cycle_index=self.cycle_index
            )


if __name__ == "__main__":
    unittest.main()
