from __future__ import annotations

from pathlib import Path
import contextlib
import io
import json
import tempfile
import unittest

from tests.test_theory_paper_v2_v332_hype_data import _seal_core
from trade_system.theory_paper_v2.application.market_cycle.agent_session import (
    AgentSessionService,
)
from trade_system.theory_paper_v2.application.market_cycle.paper import (
    PaperTradingService,
)
from trade_system.theory_paper_v2.domain.market_cycle.attention import AgentRegistry
from trade_system.theory_paper_v2.domain.market_cycle.paper import PaperCostModelV1
from trade_system.theory_paper_v2.infrastructure.market_cycle.attention_repository import (
    FileAttentionRepository,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.paper_ledger import (
    FilePaperLedger,
)
from trade_system.theory_paper_v2.infrastructure.market_cycle.projections import (
    WorkbenchProjectionService,
)
from trade_system.theory_paper_v2.infrastructure.market_data.raw_capture import (
    FileRawCaptureStore,
)
from trade_system.theory_paper_v2.presentation.market_workbench import main


class V332WorkbenchTests(unittest.TestCase):
    def test_six_view_snapshot_is_rebuildable_and_does_not_append_facts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            attention = FileAttentionRepository(root / "attention")
            paper = FilePaperLedger(root / "paper")
            AgentSessionService(attention).register(
                AgentRegistry(
                    logical_agent_id="hype-trader",
                    symbol="HYPE-USDT-SWAP",
                    generation=1,
                    continuity_nonce="hype-context-1",
                    physical_task_id="task-hype-1",
                    status="ACTIVE",
                    registered_at="2026-08-12T12:00:00+00:00",
                )
            )
            PaperTradingService(
                paper,
                cost_models=(
                    PaperCostModelV1(
                        model_id="public-stress-v1",
                        maker_fee_bps="1",
                        taker_fee_bps="2",
                        market_impact_bps="1",
                    ),
                ),
            ).open_account(
                account_id="hype-paper",
                account_mode="LINEAR_PERP",
                owner_logical_agent_id="hype-trader",
                base_currency="USDT",
                permitted_symbol="HYPE-USDT-SWAP",
                max_leverage="5",
                initial_balance="10000",
                opened_at="2026-08-12T12:00:00+00:00",
            )
            attention_before = attention.replay("hype-trader")
            paper_before = paper.load_records("hype-paper")

            projector = WorkbenchProjectionService(
                attention_repository=attention,
                paper_ledger=paper,
            )
            first = projector.build(
                logical_agent_ids=("hype-trader",),
                account_ids=("hype-paper",),
            ).to_dict()
            second = projector.build(
                logical_agent_ids=("hype-trader",),
                account_ids=("hype-paper",),
            ).to_dict()

            self.assertEqual(first, second)
            self.assertEqual(
                set(first),
                {
                    "schema_id",
                    "schema_version",
                    "data_coverage",
                    "agent_states",
                    "paper_accounts",
                    "orders_and_fills",
                    "timeline",
                    "portfolio",
                },
            )
            self.assertEqual(first["agent_states"][0]["generation"], 1)
            self.assertEqual(first["paper_accounts"][0]["available_balance"], "10000")
            self.assertEqual(first["portfolio"]["shared_risk_status"], "UNKNOWN_NOT_MODELED")
            self.assertEqual(attention.replay("hype-trader"), attention_before)
            self.assertEqual(paper.load_records("hype-paper"), paper_before)

    def test_cli_rebuilds_data_coverage_from_primary_sealed_raw(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime_root = root / "runtime"
            runtime_root.mkdir()
            cycle_id = "hype-workbench-cycle"
            _seal_core(FileRawCaptureStore(runtime_root), cycle_id=cycle_id)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(
                    (
                        "--attention-root",
                        str(root / "attention"),
                        "--paper-root",
                        str(root / "paper"),
                        "--runtime-root",
                        str(runtime_root),
                        "--hype-cycle-id",
                        cycle_id,
                    )
                )
            document = json.loads(output.getvalue())
            self.assertEqual(status, 0)
            self.assertEqual(len(document["data_coverage"]), 1)
            self.assertEqual(
                document["data_coverage"][0]["instrument_key"],
                "OKX:HYPE-USDT-SWAP:SWAP:linear",
            )
            self.assertEqual(document["paper_accounts"], [])


if __name__ == "__main__":
    unittest.main()
