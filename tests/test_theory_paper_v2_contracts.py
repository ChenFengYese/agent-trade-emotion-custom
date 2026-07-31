from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trade_system.theory_paper_v2.domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    load_json_strict,
    self_digest,
    verify_self_digest,
)
from trade_system.theory_paper_v2.domain.contracts.catalog import (
    build_canonical_manifest,
    schema_documents_from_manifest,
)
from trade_system.theory_paper_v2.infrastructure.contract_bundle import (
    FrozenManifestError,
    assert_byte_identical_trees,
    freeze_or_load_manifest,
    load_and_verify_frozen_manifest,
    materialize_contract_bundle,
)
from trade_system.theory_paper_v2.infrastructure.contract_bundle import (
    materialize as materialize_module,
)


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = (
    ROOT / "config" / "theory_agent_v2.canonical_contract_manifest.v1.json"
)
BUNDLE_PATH = ROOT / "agent-cluster" / "contracts"
NESTED_REGISTRY_NAMES = (
    "schema_registry",
    "object_owner_registry",
    "closed_error_registry",
    "closed_event_registry",
    "constraint_registry",
    "plugin_policy_registry",
)


class TheoryPaperV2ContractTests(unittest.TestCase):
    def test_frozen_manifest_matches_bootstrap_catalog_exactly(self) -> None:
        frozen = load_and_verify_frozen_manifest(MANIFEST_PATH)
        bootstrap = build_canonical_manifest()
        self.assertEqual(canonical_bytes(frozen), canonical_bytes(bootstrap))

    def test_manifest_and_every_nested_registry_self_digest_verify(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        self.assertEqual(
            verify_self_digest(manifest, "manifest_digest"),
            manifest["manifest_digest"],
        )
        for registry_name in NESTED_REGISTRY_NAMES:
            registry = manifest[registry_name]
            self.assertEqual(
                verify_self_digest(registry, "registry_digest"),
                registry["registry_digest"],
            )

    def test_schema_identity_set_is_closed_and_materialized(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        entries = manifest["schema_registry"]["entries"]
        registered = {entry["schema_id"] for entry in entries}
        rendered = {
            schema_id for schema_id, _ in schema_documents_from_manifest(manifest)
        }
        materialized = {
            path.name.removesuffix(".schema.json")
            for path in (BUNDLE_PATH / "schemas").glob("*.schema.json")
        }
        self.assertEqual(142, len(registered))
        self.assertEqual(registered, rendered)
        self.assertEqual(registered, materialized)
        self.assertNotIn("stage_activation_receipt", registered)

    def test_all_schemas_are_closed_objects(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        for schema_id, document in schema_documents_from_manifest(manifest):
            with self.subTest(schema_id=schema_id):
                self.assertEqual("object", document["type"])
                self.assertIs(document["additionalProperties"], False)
                self.assertTrue(set(document["required"]).issubset(document["properties"]))

    def test_action_intents_have_no_e0_suffix(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        values = manifest["closed_enums"]["ActionIntent"]
        self.assertEqual(
            [
                "KEEP_CORE",
                "ACTIVATE_REGISTERED_STAGE",
                "REDUCE_TACTICAL",
                "PARTIAL_PROFIT",
                "EXIT_STRATEGIC",
                "EXIT_TO_REENTRY_PENDING",
                "REENTER_PARTIAL",
                "NO_ACTION_WITH_OBLIGATION",
            ],
            values,
        )
        self.assertFalse(any(value.endswith("_E0") for value in values))

    def test_object_owner_registry_has_unique_registered_payloads(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        registered = {
            entry["schema_id"]
            for entry in manifest["schema_registry"]["entries"]
        }
        owner_ids = [
            entry["object_schema_id"]
            for entry in manifest["object_owner_registry"]["entries"]
        ]
        self.assertEqual(135, len(owner_ids))
        self.assertEqual(len(owner_ids), len(set(owner_ids)))
        self.assertTrue(set(owner_ids).issubset(registered))

    def test_e0_plugin_registry_is_empty_and_permissionless(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        plugin = manifest["plugin_policy_registry"]
        self.assertEqual([], plugin["entries"])
        self.assertEqual([], plugin["required_plugin_ids"])
        self.assertEqual([], plugin["optional_plugin_ids"])
        self.assertEqual(
            {
                "network": "DENIED",
                "filesystem": "DENIED",
                "process": "DENIED",
                "environment": "DENIED",
                "ambient_clock": "DENIED",
                "randomness": "DENIED",
            },
            plugin["environment_permissions"],
        )

    def test_unit_of_work_committed_is_post_commit_only(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        entries = [
            entry
            for entry in manifest["closed_event_registry"]["entries"]
            if entry["event_type"] == "UNIT_OF_WORK_COMMITTED"
        ]
        self.assertEqual(1, len(entries))
        self.assertEqual("POST_COMMIT_NOTIFICATION", entries[0]["trigger_class"])
        self.assertIs(entries[0]["same_batch_commit_receipt_reference"], False)
        self.assertEqual(
            "FORBIDDEN",
            manifest["event_name_resolution"][
                "same_batch_commit_receipt_reference"
            ],
        )

    def test_strict_loader_rejects_float_duplicate_and_nonfinite(self) -> None:
        payloads = (
            b'{"value":1.5}\\n',
            b'{"value":1,"value":2}\\n',
            b'{"value":NaN}\\n',
        )
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            for index, payload in enumerate(payloads):
                with self.subTest(index=index):
                    path = root / f"{index}.json"
                    path.write_bytes(payload)
                    with self.assertRaises(CanonicalContractError):
                        load_json_strict(path)

    def test_ordinary_mode_never_rebuilds_catalog(self) -> None:
        with mock.patch.object(
            materialize_module,
            "build_canonical_manifest",
            side_effect=AssertionError("ordinary mode rebuilt catalog"),
        ):
            manifest, status = freeze_or_load_manifest(
                MANIFEST_PATH,
                freeze_manifest=False,
            )
        self.assertEqual("READ_ONLY_EXISTING", status)
        self.assertEqual(
            "THEORY_AGENT_V2_CANONICAL_CONTRACT_MANIFEST",
            manifest["manifest_id"],
        )

    def test_explicit_freeze_is_write_once_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "manifest.json"
            first, first_status = freeze_or_load_manifest(
                target,
                freeze_manifest=True,
            )
            second, second_status = freeze_or_load_manifest(
                target,
                freeze_manifest=True,
            )
        self.assertEqual("CREATED", first_status)
        self.assertEqual("EXISTING_IDENTICAL", second_status)
        self.assertEqual(canonical_bytes(first), canonical_bytes(second))

    def test_nested_registry_digest_is_independently_enforced(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        manifest["constraint_registry"]["entries"][0]["constraint_id"] = (
            "TAMPERED_CONSTRAINT"
        )
        manifest = self_digest(manifest, "manifest_digest")
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "tampered.json"
            target.write_bytes(canonical_bytes(manifest) + b"\n")
            with self.assertRaisesRegex(
                FrozenManifestError,
                "NESTED_REGISTRY_DIGEST_INVALID:constraint_registry",
            ):
                load_and_verify_frozen_manifest(target)

    def test_two_isolated_materializations_are_byte_identical(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        with tempfile.TemporaryDirectory() as left_raw:
            with tempfile.TemporaryDirectory() as right_raw:
                left = Path(left_raw)
                right = Path(right_raw)
                left_result = materialize_contract_bundle(manifest, left)
                right_result = materialize_contract_bundle(manifest, right)
                self.assertEqual(
                    left_result.bundle_index_digest,
                    right_result.bundle_index_digest,
                )
                self.assertEqual(
                    left_result.file_count,
                    assert_byte_identical_trees(left, right),
                )

    def test_project_bundle_matches_fresh_materialization(self) -> None:
        manifest = load_and_verify_frozen_manifest(MANIFEST_PATH)
        with tempfile.TemporaryDirectory() as raw:
            fresh = Path(raw)
            materialize_contract_bundle(manifest, fresh)
            self.assertEqual(
                len(
                    [
                        path
                        for path in BUNDLE_PATH.rglob("*")
                        if path.is_file()
                    ]
                ),
                assert_byte_identical_trees(BUNDLE_PATH, fresh),
            )


if __name__ == "__main__":
    unittest.main()
