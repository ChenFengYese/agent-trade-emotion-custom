from __future__ import annotations

import tempfile
from pathlib import Path
import unittest
from unittest import mock

from trade_system.theory_paper_v2.domain.contracts.canonical import canonical_bytes
from trade_system.theory_paper_v2.domain.market_cycle.experiment import (
    EXPERIMENT_MISSING_DATA_POLICY,
    ExperimentPolicyError,
    ExperimentPolicyV1,
)
from trade_system.theory_paper_v2.domain.market_cycle.theory import (
    V332_THEORY_IDENTITY,
)
from trade_system.theory_paper_v2.infrastructure.market_data.okx_profiles import (
    HYPE_OKX_CONTRACT_IDENTITY,
    HYPE_OKX_DATA_PROFILE,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.runtime import (
    EXPERIMENT_POLICY_RELATIVE_PATH,
    MarketCycleRuntimeError,
    build_market_cycle_runtime,
    initialize_v332_run,
)
from trade_system.theory_paper_v2.presentation import market_cycle as market_cycle_cli


_V332_PACKAGE = Path(__file__).resolve().parents[1] / "theory" / "versions" / "v3.3.2"


def _policy(
    run_id: str,
    *,
    phase: str = "CAPABILITY_PILOT",
    duration_seconds: int = 1200,
    public_data_authorized: bool = True,
) -> ExperimentPolicyV1:
    return ExperimentPolicyV1(
        experiment_id=f"{run_id}.policy",
        run_id=run_id,
        phase=phase,
        venue_id="OKX",
        instrument_id="HYPE-USDT-SWAP",
        market_contract_identity=HYPE_OKX_CONTRACT_IDENTITY,
        data_profile=HYPE_OKX_DATA_PROFILE.market_data_profile,
        starts_at="2026-08-13T08:00:00Z",
        duration_seconds=duration_seconds,
        decision_horizon_seconds=1200,
        outcome_tolerance_seconds=60,
        base_sampling_seconds=300,
        active_sampling_seconds=60,
        capability_ids=(
            "DATA_ADMISSION",
            "SYSTEM_EXECUTION",
            "MARKET_ANALYSIS",
            "HYPOTHESIS_GENERATION",
            "TRADING_DECISION",
            "POSITION_MANAGEMENT",
            "ATTENTION_SCHEDULING",
            "RECOVERY_REPLAY",
            "OPERATIONAL_EVALUATION",
        ),
        public_data_authorized=public_data_authorized,
        local_paper_authorized=True,
        testnet_authorized=False,
        live_authorized=False,
        private_credentials_authorized=False,
        external_orders_authorized=False,
        funds_authorized=False,
        paper_account={
            "account_id": f"{run_id}.paper",
            "setup_cycle_id": f"{run_id}.paper-setup",
            "logical_agent_id": "HYPE_CAPABILITY_TRADER",
            "agent_generation": 1,
            "account_mode": "LINEAR_PERP",
            "base_currency": "USDT",
            "initial_balance": "10000",
            "max_leverage": "2",
            "max_position_notional": "10000",
            "max_decision_loss": "100",
            "max_observed_drawdown": "500",
            "cost_model": {
                "model_id": "v332-pilot-modeled-costs-v1",
                "maker_fee_bps": "2",
                "taker_fee_bps": "5",
                "market_impact_bps": "3",
                "funding_status": "UNKNOWN",
                "borrow_status": "NOT_APPLICABLE",
                "effective_from": "2026-08-13T08:00:00Z",
                "effective_to": "2026-08-15T08:00:00Z",
            },
        },
        evaluation={
            "mode": (
                "INDEPENDENT_CAPABILITY_PILOT"
                if phase == "CAPABILITY_PILOT"
                else "CONTINUITY_FORWARD_PAPER"
            ),
            "total_score_enabled": False,
            "actual_execution_status": "NOT_APPLICABLE_NOT_AUTHORIZED",
            "predictive_claim": "NOT_EVALUATED_UNTIL_FROZEN_ORDERED_OUTCOME",
            "continuity_claim": "NOT_TESTED" if phase == "CAPABILITY_PILOT" else "PRIMARY",
        },
        missing_data_policy=EXPERIMENT_MISSING_DATA_POLICY,
        restart_if=(
            "FUTURE_LEAKAGE",
            "IDENTITY_OR_PIT_MISMATCH",
            "DURABLE_FACT_CHAIN_CORRUPTION",
            "UNAUTHORIZED_EXTERNAL_SIDE_EFFECT",
        ),
        continue_if=(
            "OPTIONAL_DATA_TYPED_UNKNOWN",
            "AGENT_LEGITIMATELY_CHOSES_WAIT",
            "NON_CONTAMINATING_OBSERVABILITY_DEFECT",
        ),
    )


class V332ExperimentPolicyTests(unittest.TestCase):
    def test_policy_is_canonical_digest_bound_and_forbids_external_authority(self) -> None:
        policy = _policy("v332-capability-policy")
        self.assertEqual(
            ExperimentPolicyV1.from_dict(policy.to_dict()).to_dict(),
            policy.to_dict(),
        )
        self.assertEqual(len(policy.policy_sha256), 64)
        with self.assertRaisesRegex(
            ExperimentPolicyError, "EXTERNAL_SIDE_EFFECT_AUTHORITY_FORBIDDEN"
        ):
            ExperimentPolicyV1.from_dict(
                {**policy.to_dict(), "external_orders_authorized": True}
            )

    def test_continuity_phase_requires_exactly_24_hours(self) -> None:
        with self.assertRaisesRegex(
            ExperimentPolicyError, "PHASE_DURATION_MISMATCH"
        ):
            _policy(
                "v332-continuity-wrong-duration",
                phase="CONTINUITY_24H",
                duration_seconds=86399,
            )
        policy = _policy(
            "v332-continuity-exact-duration",
            phase="CONTINUITY_24H",
            duration_seconds=86400,
        )
        self.assertEqual(policy.duration_seconds, 86400)


class V332RunInitializationTests(unittest.TestCase):
    def test_fresh_run_binds_policy_and_public_collection_authority(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            runtime_root = Path(temporary) / "v332-authorized-run"
            policy = _policy(runtime_root.name)
            manifest = initialize_v332_run(
                runtime_root,
                theory_package=_V332_PACKAGE,
                experiment_policy=policy,
            )
            self.assertEqual(manifest.experiment_identity, policy.policy_sha256)
            self.assertEqual(
                (runtime_root / EXPERIMENT_POLICY_RELATIVE_PATH).read_bytes(),
                canonical_bytes(policy.to_dict()) + b"\n",
            )
            runtime = build_market_cycle_runtime(
                runtime_root=runtime_root,
                theory_package=_V332_PACKAGE,
                expected_theory_identity=V332_THEORY_IDENTITY,
                allow_public_collection=True,
            )
            self.assertEqual(runtime.experiment_policy, policy)
            with self.assertRaisesRegex(
                MarketCycleRuntimeError, "RUN_ROOT_ALREADY_EXISTS"
            ):
                initialize_v332_run(
                    runtime_root,
                    theory_package=_V332_PACKAGE,
                    experiment_policy=policy,
                )

    def test_policy_without_public_authority_cannot_enable_collector(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            runtime_root = Path(temporary) / "v332-replay-only-run"
            policy = _policy(runtime_root.name, public_data_authorized=False)
            initialize_v332_run(
                runtime_root,
                theory_package=_V332_PACKAGE,
                experiment_policy=policy,
            )
            replay = build_market_cycle_runtime(
                runtime_root=runtime_root,
                theory_package=_V332_PACKAGE,
                expected_theory_identity=V332_THEORY_IDENTITY,
            )
            self.assertFalse(replay.experiment_policy.public_data_authorized)
            with self.assertRaisesRegex(
                MarketCycleRuntimeError, "PUBLIC_COLLECTION_NOT_AUTHORIZED_BY_POLICY"
            ):
                build_market_cycle_runtime(
                    runtime_root=runtime_root,
                    theory_package=_V332_PACKAGE,
                    expected_theory_identity=V332_THEORY_IDENTITY,
                    allow_public_collection=True,
                )

    def test_cli_initializes_only_from_canonical_policy_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime_root = root / "v332-cli-run"
            policy = _policy(runtime_root.name)
            policy_file = root / "policy.json"
            policy_file.write_bytes(canonical_bytes(policy.to_dict()) + b"\n")
            with mock.patch.object(market_cycle_cli, "_write") as write:
                self.assertEqual(
                    market_cycle_cli.main(
                        [
                            "--runtime-root",
                            str(runtime_root),
                            "--theory-version",
                            "3.3.2",
                            "initialize-run",
                            str(policy_file),
                        ]
                    ),
                    0,
                )
            payload = write.call_args.args[0]
            self.assertEqual(payload["experiment_policy_sha256"], policy.policy_sha256)
            self.assertTrue((runtime_root / "controller" / "run.json").is_file())


if __name__ == "__main__":
    unittest.main()
