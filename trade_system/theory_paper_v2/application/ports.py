"""Application-facing protocols; implementations live in Infrastructure."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Protocol, Sequence


class ContentStorePort(Protocol):
    def put(self, namespace: str, artifact_id: str, payload: bytes) -> str: ...

    def get(self, namespace: str, artifact_id: str, digest: str) -> bytes: ...


class RoleAgentPort(Protocol):
    def invoke(
        self, role_id: str, canonical_input: bytes, expected_output_schema_id: str
    ) -> bytes: ...


class LegacySourcePort(Protocol):
    def load_cycle(
        self, run_root: Path, cycle_id: int, expected_manifest_digest: str
    ) -> Mapping[str, object]: ...


class UnitOfWorkPort(Protocol):
    def commit(self, plan: object) -> object: ...


class OfflinePortfolioPort(Protocol):
    def replay(
        self, initial_state: object, actions: Sequence[object], market_bars: Sequence[object]
    ) -> object: ...

