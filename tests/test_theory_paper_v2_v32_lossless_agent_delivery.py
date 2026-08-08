from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from tests import test_theory_paper_v2_v32_agent_lifecycle as lifecycle_fixture
from trade_system.theory_paper_v2.domain import v32_agent_lifecycle as lifecycle
from trade_system.theory_paper_v2.domain.contracts.canonical import (
    canonical_bytes,
    self_digest,
)
from trade_system.theory_paper_v2.domain.v32_agent_lifecycle import (
    AGENT_INPUT_CONTEXT_DIGEST_FIELD,
    AGENT_INPUT_CONTEXT_SCHEMA_ID,
    PROPOSAL_PACKET_DIGEST_FIELD,
    PROPOSAL_PACKET_SCHEMA_ID,
    build_v32_agent_input_context_v1,
    resolve_v32_agent_canonical_packet_v1,
    verify_v32_agent_input_context_v1,
)
from trade_system.theory_paper_v2.domain.v32_context_compaction import (
    MANIFEST_DIGEST_FIELD,
    MANIFEST_SCHEMA_ID,
    SELECTION_DIGEST_FIELD,
    SELECTION_SCHEMA_ID,
    SHARD_DIGEST_FIELD,
    SHARD_SCHEMA_ID,
    build_v32_context_compaction_bundle_v1,
    build_v32_context_shard_selection_v1,
)
from trade_system.theory_paper_v2.domain.v32_current_root_agent_mailbox import (
    CHECKPOINT_DIGEST_FIELD,
)
from trade_system.theory_paper_v2.infrastructure.v32_current_root_agent_mailbox import (
    LocalV32CurrentRootAgentMailbox,
)


NOW = "2026-08-07T00:16:00Z"


def _binding(
    name: str, document: dict, schema_id: str, digest_field: str
) -> dict[str, str]:
    return lifecycle_fixture._embedded(name, document, schema_id, digest_field)


def _lossless_package(packet: dict, packet_binding: dict) -> dict:
    bundle = build_v32_context_compaction_bundle_v1(
        run_id=packet["run_id"],
        cycle_index=packet["cycle_index"],
        created_at=NOW,
        source_artifacts=[
            {
                "artifact_binding": packet_binding,
                "canonical_bytes": len(canonical_bytes(packet)),
            }
        ],
        original_documents=[packet],
        max_shard_canonical_bytes=65_536,
    )
    manifest = bundle["manifest"]
    shards = bundle["shards"]
    manifest_binding = _binding(
        "lossless/manifest", manifest, MANIFEST_SCHEMA_ID, MANIFEST_DIGEST_FIELD
    )
    shard_bindings = [
        _binding(
            f"lossless/shard-{index:04d}",
            shard,
            SHARD_SCHEMA_ID,
            SHARD_DIGEST_FIELD,
        )
        for index, shard in enumerate(shards)
    ]
    selection = build_v32_context_shard_selection_v1(
        manifest=manifest,
        manifest_binding=manifest_binding,
        shards=shards,
        original_documents=[packet],
        caller_required_member_ids=[],
        selected_at=NOW,
        max_agent_context_canonical_bytes=1_048_576,
        shard_bindings=shard_bindings,
    )
    return {
        "manifest": manifest,
        "shards": shards,
        "original_documents": [packet],
        "selection": selection,
        "manifest_binding": manifest_binding,
        "shard_bindings": shard_bindings,
        "selection_binding": _binding(
            "lossless/selection",
            selection,
            SELECTION_SCHEMA_ID,
            SELECTION_DIGEST_FIELD,
        ),
    }


class V32LosslessAgentDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.packet = lifecycle_fixture._proposal_packet()
        cls.packet_binding = _binding(
            "lossless/proposal-packet",
            cls.packet,
            PROPOSAL_PACKET_SCHEMA_ID,
            PROPOSAL_PACKET_DIGEST_FIELD,
        )
        cls.package = _lossless_package(cls.packet, cls.packet_binding)
        if len(cls.package["shards"]) < 2:
            raise AssertionError("fixture must exercise ordered multi-shard delivery")
        with mock.patch.object(
            lifecycle, "MAX_PROPOSAL_CANONICAL_PACKET_BYTES", 2_048
        ):
            cls.context = build_v32_agent_input_context_v1(
                agent_stage="PROPOSAL",
                canonical_packet=cls.packet,
                canonical_packet_binding=cls.packet_binding,
                created_at=NOW,
                lossless_context_package=cls.package,
            )
        cls.context_binding = _binding(
            "lossless/proposal-context",
            cls.context,
            AGENT_INPUT_CONTEXT_SCHEMA_ID,
            AGENT_INPUT_CONTEXT_DIGEST_FIELD,
        )

    def test_forced_all_shards_reconstructs_the_exact_original(self) -> None:
        selection = self.package["selection"]
        self.assertEqual(self.context["context_delivery_mode"], "LOSSLESS_SHARDED")
        self.assertIsNone(self.context["canonical_packet"])
        self.assertEqual(
            selection["selected_member_count"],
            self.package["manifest"]["member_count"],
        )
        self.assertEqual(
            selection["selected_shard_count"], len(self.package["shards"])
        )
        self.assertEqual(
            verify_v32_agent_input_context_v1(
                self.context, lossless_context_package=self.package
            ),
            self.context[AGENT_INPUT_CONTEXT_DIGEST_FIELD],
        )
        self.assertEqual(
            resolve_v32_agent_canonical_packet_v1(
                self.context, lossless_context_package=self.package
            ),
            self.packet,
        )

    def test_omitted_reordered_or_tampered_shards_fail_closed(self) -> None:
        omitted = deepcopy(self.package)
        omitted["shards"].pop()
        omitted["shard_bindings"].pop()
        with self.assertRaises(ValueError):
            verify_v32_agent_input_context_v1(
                self.context, lossless_context_package=omitted
            )

        reordered = deepcopy(self.package)
        reordered["shards"] = list(reversed(reordered["shards"]))
        reordered["shard_bindings"] = list(
            reversed(reordered["shard_bindings"])
        )
        with self.assertRaises(ValueError):
            verify_v32_agent_input_context_v1(
                self.context, lossless_context_package=reordered
            )

        tampered = deepcopy(self.package)
        tampered["shards"][0]["member_rows"][0]["json_pointer"] = "/tampered"
        tampered["shards"][0] = self_digest(
            tampered["shards"][0], SHARD_DIGEST_FIELD
        )
        tampered["shard_bindings"][0] = _binding(
            "lossless/tampered-shard",
            tampered["shards"][0],
            SHARD_SCHEMA_ID,
            SHARD_DIGEST_FIELD,
        )
        with self.assertRaises(ValueError):
            verify_v32_agent_input_context_v1(
                self.context, lossless_context_package=tampered
            )

    def test_mailbox_persists_and_replays_one_exact_ordered_attempt(self) -> None:
        with TemporaryDirectory() as temporary:
            mailbox = LocalV32CurrentRootAgentMailbox(Path(temporary))
            checkpoint = mailbox.initialize_checkpoint(
                mailbox_id=f"mailbox::{self.packet['run_id']}::0001",
                run_id=self.packet["run_id"],
                cycle_index=1,
                created_at=NOW,
            )
            opened = mailbox.enqueue_request(
                run_id=self.packet["run_id"],
                cycle_index=1,
                expected_checkpoint_digest=checkpoint[CHECKPOINT_DIGEST_FIELD],
                agent_input_context=self.context,
                agent_input_context_binding=self.context_binding,
                reserved_at="2026-08-07T00:16:05Z",
                lossless_context_package=self.package,
            )
            pending = mailbox.next_pending_request(
                run_id=self.packet["run_id"], cycle_index=1
            )
            self.assertEqual(
                pending["ordered_agent_input_delivery_units"],
                opened["ordered_agent_input_delivery_units"],
            )
            self.assertEqual(
                len(pending["ordered_agent_input_delivery_units"]),
                2 + len(self.package["shards"]),
            )
            claimed = mailbox.claim_request(
                run_id=self.packet["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=opened["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                claimed_at="2026-08-07T00:16:10Z",
            )
            delivered = mailbox.submit_delivery(
                run_id=self.packet["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=claimed["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                delivered_at="2026-08-07T00:16:20Z",
                payload_utf8='{"stage":"PROPOSAL","result":"complete"}',
            )
            consumed = mailbox.consume_delivery(
                run_id=self.packet["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
                expected_checkpoint_digest=delivered["checkpoint"][
                    CHECKPOINT_DIGEST_FIELD
                ],
                consumed_at="2026-08-07T00:16:30Z",
            )
            replay = mailbox.load_stage_chain(
                run_id=self.packet["run_id"],
                cycle_index=1,
                stage="PROPOSAL",
            )
            self.assertEqual(replay["stage_status"], "CONSUMED")
            self.assertEqual(
                replay["canonical_packet_original"], self.packet
            )
            self.assertEqual(replay["lossless_context_package"], self.package)
            self.assertEqual(
                replay["ordered_agent_input_delivery_units"],
                pending["ordered_agent_input_delivery_units"],
            )
            self.assertEqual(
                replay["agent_consumption"], consumed["agent_consumption"]
            )
            self.assertTrue(
                replay["agent_consumption"]["complete_ordered_input_consumed"]
            )
            self.assertEqual(
                consumed["checkpoint"]["stage_states"]["PROPOSAL"][
                    "attempt_count"
                ],
                1,
            )


if __name__ == "__main__":
    unittest.main()
