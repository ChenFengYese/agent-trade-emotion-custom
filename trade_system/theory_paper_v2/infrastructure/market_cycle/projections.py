"""Rebuildable workbench projection over data, attention, and paper owners."""

from __future__ import annotations

from typing import Sequence

from ...application.market_cycle.attention import AttentionService
from ...application.market_cycle.paper import replay_paper_account
from ...application.market_cycle.read_models import (
    WorkbenchSnapshotV1,
    project_agent_state,
    project_data_coverage,
    project_fact_timeline,
    project_orders_and_fills,
    project_paper_account,
    project_portfolio,
)
from ...domain.market_cycle.data import AssetDataSliceV1
from .attention_repository import FileAttentionRepository
from .paper_ledger import FilePaperLedger
from .repository import FileCycleRepository


class WorkbenchProjectionError(RuntimeError):
    """A requested fact owner cannot be projected into the workbench."""


class WorkbenchProjectionService:
    """Read owner facts and create a disposable six-view snapshot."""

    def __init__(
        self,
        *,
        attention_repository: FileAttentionRepository,
        paper_ledger: FilePaperLedger,
        cycle_repository: FileCycleRepository | None = None,
    ) -> None:
        self._attention_repository = attention_repository
        self._paper_ledger = paper_ledger
        self._cycle_repository = cycle_repository

    def build(
        self,
        *,
        logical_agent_ids: Sequence[str],
        account_ids: Sequence[str],
        data_slices: Sequence[AssetDataSliceV1] = (),
        cycle_ids: Sequence[str] = (),
    ) -> WorkbenchSnapshotV1:
        if len(set(logical_agent_ids)) != len(logical_agent_ids):
            raise WorkbenchProjectionError("WORKBENCH_AGENT_ID_DUPLICATE")
        if len(set(account_ids)) != len(account_ids):
            raise WorkbenchProjectionError("WORKBENCH_ACCOUNT_ID_DUPLICATE")
        if len(set(cycle_ids)) != len(cycle_ids):
            raise WorkbenchProjectionError("WORKBENCH_CYCLE_ID_DUPLICATE")
        if cycle_ids and self._cycle_repository is None:
            raise WorkbenchProjectionError("WORKBENCH_CYCLE_REPOSITORY_REQUIRED")
        attention_service = AttentionService(self._attention_repository)
        attention_projections = tuple(
            attention_service.status(logical_agent_id)
            for logical_agent_id in logical_agent_ids
        )
        paper_records = tuple(
            self._paper_ledger.load_records(account_id) for account_id in account_ids
        )
        accounts = tuple(replay_paper_account(records) for records in paper_records)
        cycle_artifacts: list[dict[str, object]] = []
        if self._cycle_repository is not None:
            for cycle_id in cycle_ids:
                state = self._cycle_repository.load_state(cycle_id)
                for revision, reference in enumerate(state.artifact_refs, start=1):
                    artifact = self._cycle_repository.load_artifact(
                        cycle_id, reference.artifact_type
                    )
                    sealed_at = artifact.get("sealed_at")
                    if not isinstance(sealed_at, str):
                        raise WorkbenchProjectionError(
                            "WORKBENCH_CYCLE_ARTIFACT_TIME_INVALID"
                        )
                    cycle_artifacts.append(
                        {
                            "cycle_id": cycle_id,
                            "revision": revision,
                            "sealed_at": sealed_at,
                            "artifact_ref": reference.to_dict(),
                        }
                    )
        return WorkbenchSnapshotV1(
            data_coverage=tuple(project_data_coverage(item) for item in data_slices),
            agent_states=tuple(project_agent_state(item) for item in attention_projections),
            paper_accounts=tuple(project_paper_account(item) for item in accounts),
            orders_and_fills=tuple(
                project_orders_and_fills(account, records)
                for account, records in zip(accounts, paper_records)
            ),
            timeline=project_fact_timeline(
                tuple(
                    event
                    for logical_agent_id in logical_agent_ids
                    for event in self._attention_repository.replay(logical_agent_id)
                ),
                tuple(record for records in paper_records for record in records),
                tuple(cycle_artifacts),
            ),
            portfolio=project_portfolio(accounts),
        )
