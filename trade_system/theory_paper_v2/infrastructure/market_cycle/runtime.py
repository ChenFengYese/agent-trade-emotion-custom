"""Identity-gated dependency composition for the shared market-cycle route."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from pathlib import PurePosixPath
import stat
from typing import Any, Mapping

from ...application.market_cycle.data_profiles import (
    AssetDataProfileMarketDataAdapter,
)
from ...application.market_cycle.agent_session import AgentSessionService
from ...application.market_cycle.attention import AttentionService
from ...application.market_cycle.ports import ClockPort, MarketDataPort
from ...application.market_cycle.service import AdvanceResult, CycleService
from ...domain.contracts.canonical import (
    CanonicalContractError,
    canonical_bytes,
    loads_json_strict,
)
from ...domain.market_cycle.contracts import (
    MEMORY_ITEM_MAX_UTF8_BYTES,
    ArtifactRef,
    CycleRequest,
    InputSnapshot,
    Review,
    RunState,
    VerifiedMemoryItem,
    normalize_verified_memory_items,
)
from ...domain.market_cycle.experiment import (
    ExperimentPolicyError,
    ExperimentPolicyV1,
)
from ...domain.market_cycle.theory import (
    CURRENT_THEORY_IDENTITY,
    V332_THEORY_IDENTITY,
    TheoryIdentity,
    TheoryIdentityError,
    require_supported_theory_identity,
)
from ...v32_durable_json import ensure_directory_tree, write_once_json
from ..market_data.optional_context import OkxOptionalContextMarketData
from ..market_data.okx_profiles import (
    HYPE_OKX_CONTRACT_IDENTITY,
    HYPE_OKX_DATA_PROFILE,
    HYPE_OKX_INSTRUMENT_ID,
    HYPE_OKX_PROFILE_ID,
    HypeOkxPublicCollector,
    build_hype_data_profile_service,
)
from ..market_data.okx_snapshot import OkxBaselineMarketData
from ..market_data.okx_transport import OkxPublicTransport
from ..market_data.raw_capture import FileRawCaptureStore
from .clock import SystemUTCMonotonicClock
from .attention_repository import FileAttentionRepository
from .codex_mailbox import LocalMarketCycleAgentMailbox
from .controller_state import FileControllerState
from .goal_identity import current_codex_goal_identity
from .okx_outcome import OkxMarkOutcome
from .paper_context import PaperDecisionContextProvider
from .paper_ledger import FilePaperLedger
from .repository import FileCycleRepository, MarketCycleRepositoryError
from .theory_package import FileTheoryPackageLoader


_PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_THEORY_PACKAGE = _PROJECT_ROOT / "theory" / "versions" / "v3.3.1"
DEFAULT_RUNTIME_ROOT = (
    Path.home() / ".local" / "state" / "agent-trade-emotion" / "market-cycle"
)

RUN_MANIFEST_RELATIVE_PATH = Path("controller/run.json")
EXPERIMENT_POLICY_RELATIVE_PATH = Path("controller/experiment-policy.json")
_EXPERIMENT_POLICY_MAX_BYTES = 256 * 1024
RUN_MANIFEST_SCHEMA_ID = "agent_trade_emotion_v331_runtime_run"
RUN_MANIFEST_SCHEMA_VERSION = "1.0.0"
RUN_MANIFEST_STATUSES = frozenset({"OPEN", "CLOSED"})
AGENT_FIRST_CONTRACT_IDENTITY = "V331_AGENT_FIRST_VERBATIM_DECISION_REVIEW_V1"
V332_RUNTIME_CONTRACT_IDENTITY = "V332_MULTI_ASSET_AGENT_ATTENTION_PAPER_V1"
_RUN_MANIFEST_MAX_BYTES = 64 * 1024
_RUN_MANIFEST_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "theory_manifest_sha256",
        "implementation_sha256",
        "contract_identity",
        "market_contract_identity",
        "experiment_identity",
        "status",
    }
)
RUN_IDENTITY_REGISTRY_DIRECTORY = Path(".controller-run-identities")
RUN_IDENTITY_SEAL_SCHEMA_ID = "agent_trade_emotion_v331_runtime_run_identity_seal"
RUN_IDENTITY_SEAL_SCHEMA_VERSION = "1.0.0"
_RUN_IDENTITY_SEAL_MAX_BYTES = 64 * 1024
_RUN_IDENTITY_SEAL_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "run_root_canonical_path",
        "theory_manifest_sha256",
        "implementation_sha256",
        "contract_identity",
        "market_contract_identity",
        "experiment_identity",
        "run_manifest_identity_sha256",
    }
)
RUN_CLOSURE_RELATIVE_PATH = Path("controller/run-closed.json")
RUN_CLOSURE_SCHEMA_ID = "agent_trade_emotion_v331_runtime_run_closure"
RUN_CLOSURE_SCHEMA_VERSION = "1.0.0"
_RUN_CLOSURE_MAX_BYTES = 64 * 1024
_RUN_CLOSURE_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "run_manifest_identity_sha256",
        "status",
    }
)
_IMPLEMENTATION_DIRECTORIES = (
    "trade_system/theory_paper_v2/application/market_cycle",
    "trade_system/theory_paper_v2/domain/market_cycle",
    "trade_system/theory_paper_v2/infrastructure/market_cycle",
    "trade_system/theory_paper_v2/infrastructure/market_data",
)
_IMPLEMENTATION_SINGLE_FILES = (
    "trade_system/theory_paper_v2/presentation/market_cycle.py",
    "trade_system/theory_paper_v2/presentation/paper_agent.py",
    "trade_system/theory_paper_v2/domain/contracts/canonical.py",
    "trade_system/theory_paper_v2/v32_durable_json.py",
)
MEMORY_CONTEXT_RELATIVE_PATH = Path("controller/memory-context.json")
MEMORY_CONTEXT_SCHEMA_ID = "agent_trade_emotion_v331_memory_context"
MEMORY_CONTEXT_SCHEMA_VERSION = "2.0.0"
_MEMORY_DESCRIPTOR_MAX_BYTES = 64 * 1024
_MEMORY_DESCRIPTOR_FIELDS = frozenset({"schema_id", "schema_version", "items"})
_MEMORY_ITEM_DESCRIPTOR_FIELDS = frozenset(
    {
        "kind",
        "source_run_id",
        "source_cycle_id",
        "source_ref",
    }
)
_MEMORY_SOURCE_ARTIFACT_TYPES = {
    "RECENT_FULL_DAILY": frozenset({"InputSnapshot"}),
    "RELATED_DECISION_REVIEW": frozenset(
        {"HypothesisRecord", "BehaviorPlan", "Review"}
    ),
    "DERIVED_OLDER_SUMMARY": frozenset({"Review"}),
}
CYCLE_RUN_BINDING_RELATIVE_PATH = Path("transport/run-binding.json")
CYCLE_RUN_BINDING_SCHEMA_ID = "agent_trade_emotion_v331_cycle_run_binding"
CYCLE_RUN_BINDING_SCHEMA_VERSION = "1.0.0"
_CYCLE_RUN_BINDING_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "cycle_id",
        "run_manifest_identity_sha256",
        "run_id",
        "theory_manifest_sha256",
        "implementation_sha256",
        "contract_identity",
        "market_contract_identity",
        "experiment_identity",
    }
)


class MarketCycleRuntimeError(ValueError):
    """The explicit runtime composition or run-identity boundary is invalid."""


def _runtime_contract_identity(identity: TheoryIdentity) -> str:
    """Keep V3.3.1 run bytes distinct from the V3.3.2 system contract."""

    supported = require_supported_theory_identity(identity)
    return (
        AGENT_FIRST_CONTRACT_IDENTITY
        if supported == CURRENT_THEORY_IDENTITY
        else V332_RUNTIME_CONTRACT_IDENTITY
    )


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _implementation_source_paths(project_root: Path = _PROJECT_ROOT) -> tuple[Path, ...]:
    """Return the blueprint source set, sorted by project-relative POSIX path."""

    paths: set[Path] = set()
    for relative_directory in _IMPLEMENTATION_DIRECTORIES:
        directory = project_root / relative_directory
        try:
            directory_metadata = directory.lstat()
        except FileNotFoundError as exc:
            raise MarketCycleRuntimeError(
                f"RUN_IMPLEMENTATION_SCOPE_MISSING:{relative_directory}"
            ) from exc
        if stat.S_ISLNK(directory_metadata.st_mode) or not stat.S_ISDIR(
            directory_metadata.st_mode
        ):
            raise MarketCycleRuntimeError(
                f"RUN_IMPLEMENTATION_SCOPE_UNSAFE:{relative_directory}"
            )
        for root, directory_names, file_names in os.walk(directory, followlinks=False):
            root_path = Path(root)
            for name in tuple(directory_names) + tuple(file_names):
                candidate = root_path / name
                if candidate.is_symlink():
                    relative = candidate.relative_to(project_root).as_posix()
                    raise MarketCycleRuntimeError(
                        f"RUN_IMPLEMENTATION_SOURCE_SYMLINK:{relative}"
                    )
            for name in file_names:
                if name.endswith(".py"):
                    paths.add(root_path / name)
    for relative_file in _IMPLEMENTATION_SINGLE_FILES:
        paths.add(project_root / relative_file)
    return tuple(
        sorted(paths, key=lambda path: path.relative_to(project_root).as_posix())
    )


def current_implementation_identity(project_root: Path = _PROJECT_ROOT) -> str:
    """Hash the live blueprint source set without embedding a self-referential digest."""

    identity = hashlib.sha256()
    for source_path in _implementation_source_paths(project_root):
        relative = source_path.relative_to(project_root).as_posix()
        try:
            metadata = source_path.lstat()
        except FileNotFoundError as exc:
            raise MarketCycleRuntimeError(
                f"RUN_IMPLEMENTATION_SOURCE_MISSING:{relative}"
            ) from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise MarketCycleRuntimeError(
                f"RUN_IMPLEMENTATION_SOURCE_UNSAFE:{relative}"
            )
        identity.update(f"{_sha256(source_path.read_bytes())}  {relative}\n".encode("utf-8"))
    return identity.hexdigest()


def _bounded_identity(value: object, *, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value.encode("utf-8")) > 512
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in value)
    ):
        raise MarketCycleRuntimeError(f"RUN_MANIFEST_{field_name}_INVALID")
    return value


def _digest(value: object, *, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise MarketCycleRuntimeError(f"RUN_MANIFEST_{field_name}_INVALID")
    return value


@dataclass(frozen=True, slots=True)
class FrozenRunManifest:
    """Exact controller-owned identity required by every active runtime entry."""

    run_id: str
    theory_manifest_sha256: str
    implementation_sha256: str
    contract_identity: str
    market_contract_identity: str
    experiment_identity: str
    status: str
    raw_sha256: str

    def to_dict(self) -> dict[str, str]:
        return {
            "schema_id": RUN_MANIFEST_SCHEMA_ID,
            "schema_version": RUN_MANIFEST_SCHEMA_VERSION,
            "run_id": self.run_id,
            "theory_manifest_sha256": self.theory_manifest_sha256,
            "implementation_sha256": self.implementation_sha256,
            "contract_identity": self.contract_identity,
            "market_contract_identity": self.market_contract_identity,
            "experiment_identity": self.experiment_identity,
            "status": self.status,
        }

    def identity_dict(self) -> dict[str, str]:
        """Return the immutable identity fields, excluding OPEN/CLOSED state."""

        value = self.to_dict()
        value.pop("status")
        return value

    @property
    def identity_sha256(self) -> str:
        return _sha256(canonical_bytes(self.identity_dict()))

    @property
    def initial_open_raw_sha256(self) -> str:
        """Digest the canonical initial OPEN manifest independent of later closure."""

        value = self.to_dict()
        value["status"] = "OPEN"
        return _sha256(canonical_bytes(value) + b"\n")


def _canonical_run_root(runtime_root: Path | str) -> Path:
    root = Path(runtime_root).absolute()
    try:
        metadata = root.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("RUN_ROOT_MISSING") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise MarketCycleRuntimeError("RUN_ROOT_UNSAFE")
    return root.resolve(strict=True)


def run_identity_seal_path(runtime_root: Path | str) -> Path:
    """Return the controller registry anchor outside the replaceable run root."""

    root = _canonical_run_root(runtime_root)
    return root.parent / RUN_IDENTITY_REGISTRY_DIRECTORY / f"{root.name}.json"


def run_identity_seal_document(
    runtime_root: Path | str, manifest: FrozenRunManifest
) -> dict[str, str]:
    """Return the exact controller document that must be published create-once."""

    if not isinstance(manifest, FrozenRunManifest):
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_MANIFEST_INVALID")
    root = _canonical_run_root(runtime_root)
    if manifest.run_id != root.name or manifest.status not in RUN_MANIFEST_STATUSES:
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_MANIFEST_INVALID")
    return {
        "schema_id": RUN_IDENTITY_SEAL_SCHEMA_ID,
        "schema_version": RUN_IDENTITY_SEAL_SCHEMA_VERSION,
        "run_id": manifest.run_id,
        "run_root_canonical_path": str(root),
        "theory_manifest_sha256": manifest.theory_manifest_sha256,
        "implementation_sha256": manifest.implementation_sha256,
        "contract_identity": manifest.contract_identity,
        "market_contract_identity": manifest.market_contract_identity,
        "experiment_identity": manifest.experiment_identity,
        "run_manifest_identity_sha256": manifest.identity_sha256,
    }


def initialize_run_identity_seal(
    runtime_root: Path | str, manifest: FrozenRunManifest
) -> str:
    """Controller-only O_EXCL publication; active runtime never calls this."""

    if not isinstance(manifest, FrozenRunManifest) or manifest.status != "OPEN":
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_MANIFEST_INVALID")
    path = run_identity_seal_path(runtime_root)
    return write_once_json(
        path, run_identity_seal_document(runtime_root, manifest)
    )


def initialize_v332_run(
    runtime_root: Path | str,
    *,
    theory_package: Path | str,
    experiment_policy: ExperimentPolicyV1,
) -> FrozenRunManifest:
    """Create one fresh V3.3.2 run bound to a create-once experiment policy.

    The caller chooses the exact run path and policy.  This function creates no
    market request and performs no network, paper, account, or order action.
    A partially initialized root is never reused; callers must choose a new
    run id after any failure.
    """

    if not isinstance(experiment_policy, ExperimentPolicyV1):
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_REQUIRED")
    root = Path(runtime_root).absolute()
    if root.name != experiment_policy.run_id:
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_RUN_ROOT_MISMATCH")
    package_path = Path(theory_package).absolute()
    if not package_path.is_dir():
        raise MarketCycleRuntimeError("THEORY_PACKAGE_REQUIRED")
    package = FileTheoryPackageLoader(package_path).load(V332_THEORY_IDENTITY)
    if (
        experiment_policy.venue_id != "OKX"
        or experiment_policy.instrument_id != HYPE_OKX_INSTRUMENT_ID
        or experiment_policy.market_contract_identity != HYPE_OKX_CONTRACT_IDENTITY
        or experiment_policy.data_profile
        != HYPE_OKX_DATA_PROFILE.market_data_profile
    ):
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_MARKET_NOT_ADMITTED")
    if root.exists() or root.is_symlink():
        raise MarketCycleRuntimeError("RUN_ROOT_ALREADY_EXISTS")
    ensure_directory_tree(root.parent)
    try:
        os.mkdir(root, 0o700)
    except FileExistsError as exc:
        raise MarketCycleRuntimeError("RUN_ROOT_ALREADY_EXISTS") from exc
    ensure_directory_tree(root / RUN_MANIFEST_RELATIVE_PATH.parent)
    write_once_json(
        root / EXPERIMENT_POLICY_RELATIVE_PATH,
        experiment_policy.to_dict(),
    )
    implementation_sha256 = current_implementation_identity()
    manifest_document = {
        "schema_id": RUN_MANIFEST_SCHEMA_ID,
        "schema_version": RUN_MANIFEST_SCHEMA_VERSION,
        "run_id": root.name,
        "theory_manifest_sha256": package.identity.manifest_digest,
        "implementation_sha256": implementation_sha256,
        "contract_identity": V332_RUNTIME_CONTRACT_IDENTITY,
        "market_contract_identity": HYPE_OKX_CONTRACT_IDENTITY,
        "experiment_identity": experiment_policy.policy_sha256,
        "status": "OPEN",
    }
    raw = canonical_bytes(manifest_document) + b"\n"
    write_once_json(root / RUN_MANIFEST_RELATIVE_PATH, manifest_document)
    manifest = FrozenRunManifest(
        run_id=root.name,
        theory_manifest_sha256=package.identity.manifest_digest,
        implementation_sha256=implementation_sha256,
        contract_identity=V332_RUNTIME_CONTRACT_IDENTITY,
        market_contract_identity=HYPE_OKX_CONTRACT_IDENTITY,
        experiment_identity=experiment_policy.policy_sha256,
        status="OPEN",
        raw_sha256=_sha256(raw),
    )
    initialize_run_identity_seal(root, manifest)
    return manifest


def _read_experiment_policy(
    runtime_root: Path, manifest: FrozenRunManifest
) -> ExperimentPolicyV1:
    path = runtime_root / EXPERIMENT_POLICY_RELATIVE_PATH
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_MISSING") from exc
    if (
        stat.S_ISLNK(metadata.st_mode)
        or not stat.S_ISREG(metadata.st_mode)
        or metadata.st_size <= 0
        or metadata.st_size > _EXPERIMENT_POLICY_MAX_BYTES
    ):
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_UNSAFE")
    raw = path.read_bytes()
    try:
        value = loads_json_strict(raw)
        if not isinstance(value, Mapping) or canonical_bytes(value) + b"\n" != raw:
            raise MarketCycleRuntimeError("EXPERIMENT_POLICY_NONCANONICAL")
        policy = ExperimentPolicyV1.from_dict(value)
    except (CanonicalContractError, ExperimentPolicyError) as exc:
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_INVALID") from exc
    if (
        policy.run_id != manifest.run_id
        or policy.market_contract_identity != manifest.market_contract_identity
        or policy.policy_sha256 != manifest.experiment_identity
    ):
        raise MarketCycleRuntimeError("EXPERIMENT_POLICY_IDENTITY_MISMATCH")
    return policy


def _validate_run_identity_seal(
    runtime_root: Path, manifest: FrozenRunManifest
) -> None:
    """Bind one run_id to one immutable identity across fresh processes."""

    path = run_identity_seal_path(runtime_root)
    registry = path.parent
    try:
        registry_metadata = registry.lstat()
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_MISSING") from exc
    if (
        stat.S_ISLNK(registry_metadata.st_mode)
        or not stat.S_ISDIR(registry_metadata.st_mode)
        or stat.S_ISLNK(metadata.st_mode)
        or not stat.S_ISREG(metadata.st_mode)
    ):
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_UNSAFE")
    raw = path.read_bytes()
    if not raw or len(raw) > _RUN_IDENTITY_SEAL_MAX_BYTES:
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_CAPACITY_INVALID")
    try:
        value = loads_json_strict(raw)
    except CanonicalContractError as exc:
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_JSON_INVALID") from exc
    if (
        not isinstance(value, Mapping)
        or frozenset(value) != _RUN_IDENTITY_SEAL_FIELDS
        or canonical_bytes(value) + b"\n" != raw
        or dict(value) != run_identity_seal_document(runtime_root, manifest)
    ):
        raise MarketCycleRuntimeError("RUN_IDENTITY_SEAL_MISMATCH")


def _validate_run_closure(runtime_root: Path, manifest: FrozenRunManifest) -> None:
    """Require one controller-owned marker and make CLOSED irreversible."""

    path = runtime_root / RUN_CLOSURE_RELATIVE_PATH
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        if manifest.status == "CLOSED":
            raise MarketCycleRuntimeError("RUN_CLOSURE_MARKER_MISSING")
        return
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise MarketCycleRuntimeError("RUN_CLOSURE_MARKER_UNSAFE")
    raw = path.read_bytes()
    if not raw or len(raw) > _RUN_CLOSURE_MAX_BYTES:
        raise MarketCycleRuntimeError("RUN_CLOSURE_MARKER_CAPACITY_INVALID")
    try:
        value = loads_json_strict(raw)
    except CanonicalContractError as exc:
        raise MarketCycleRuntimeError("RUN_CLOSURE_MARKER_JSON_INVALID") from exc
    expected = {
        "schema_id": RUN_CLOSURE_SCHEMA_ID,
        "schema_version": RUN_CLOSURE_SCHEMA_VERSION,
        "run_id": manifest.run_id,
        "run_manifest_identity_sha256": manifest.identity_sha256,
        "status": "CLOSED",
    }
    if (
        not isinstance(value, Mapping)
        or frozenset(value) != _RUN_CLOSURE_FIELDS
        or canonical_bytes(value) + b"\n" != raw
        or dict(value) != expected
    ):
        raise MarketCycleRuntimeError("RUN_CLOSURE_MARKER_IDENTITY_MISMATCH")
    if manifest.status != "CLOSED":
        raise MarketCycleRuntimeError("RUN_CLOSURE_REOPEN_FORBIDDEN")


def _memory_source_run_root(runtime_root: Path, source_run_id: object) -> Path:
    run_id = _bounded_identity(source_run_id, field_name="MEMORY_SOURCE_RUN_ID")
    if (
        run_id in {".", ".."}
        or "/" in run_id
        or "\\" in run_id
        or Path(run_id).name != run_id
    ):
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_RUN_ID_UNSAFE")
    current_root = _canonical_run_root(runtime_root)
    if run_id != current_root.name:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_RUN_MISMATCH")
    runs_parent = current_root.parent.resolve(strict=True)
    source_root = runs_parent / run_id
    try:
        metadata = source_root.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_RUN_MISSING") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_RUN_UNSAFE")
    resolved_source = source_root.resolve(strict=True)
    if resolved_source.parent != runs_parent or resolved_source != current_root:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_RUN_ESCAPE")
    return resolved_source


def _verified_memory_from_descriptor(
    runtime_root: Path,
    descriptor: Mapping[str, Any],
    *,
    expected_theory_identity: TheoryIdentity,
) -> VerifiedMemoryItem:
    """Derive provenance only from one existing, content-addressed source cycle."""

    kind = descriptor.get("kind")
    allowed_artifacts = _MEMORY_SOURCE_ARTIFACT_TYPES.get(kind)
    if allowed_artifacts is None:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_KIND_INVALID")
    source_run_id = _bounded_identity(
        descriptor.get("source_run_id"), field_name="MEMORY_SOURCE_RUN_ID"
    )
    source_cycle_id = _bounded_identity(
        descriptor.get("source_cycle_id"), field_name="MEMORY_SOURCE_CYCLE_ID"
    )
    source_ref_value = descriptor.get("source_ref")
    if not isinstance(source_ref_value, Mapping):
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_REF_INVALID")
    try:
        source_ref = ArtifactRef.from_dict(source_ref_value)
    except (KeyError, TypeError, ValueError) as exc:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_REF_INVALID") from exc
    if source_ref.artifact_type not in allowed_artifacts:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_KIND_REF_MISMATCH")

    source_root = _memory_source_run_root(runtime_root, source_run_id)
    source_raw_store = FileRawCaptureStore(source_root)
    repository = FileCycleRepository(
        source_root / "cycles", raw_capture_verifier=source_raw_store
    )
    try:
        state = repository.load_state(source_cycle_id)
        request = repository.load_request(source_cycle_id)
        snapshot = InputSnapshot.from_dict(
            repository.load_artifact(source_cycle_id, "InputSnapshot")
        )
    except (KeyError, TypeError, ValueError, MarketCycleRepositoryError) as exc:
        raise MarketCycleRuntimeError(
            "MEMORY_CONTEXT_SOURCE_CYCLE_INVALID"
        ) from exc
    if (
        request.cycle_id != source_cycle_id
        or snapshot.cycle_id != source_cycle_id
        or request.request_id != snapshot.request_id
        or request.venue_id != snapshot.venue_id
        or request.instrument_id != snapshot.instrument_id
        or request.contract_identity != snapshot.contract_identity
        or request.theory_identity != snapshot.theory_identity
        or request.theory_identity != expected_theory_identity
        or state.theory_identity != expected_theory_identity
        or source_ref not in state.artifact_refs
    ):
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_IDENTITY_MISMATCH")

    try:
        source_value = repository.load_artifact(
            source_cycle_id, source_ref.artifact_type
        )
        source_payload = canonical_bytes(source_value)
    except (CanonicalContractError, MarketCycleRepositoryError) as exc:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_REF_INVALID") from exc
    if (
        len(source_payload) != source_ref.size_bytes
        or _sha256(source_payload) != source_ref.sha256
        or len(source_payload) > MEMORY_ITEM_MAX_UTF8_BYTES
    ):
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_SOURCE_REF_INVALID")

    if source_ref.artifact_type == "InputSnapshot":
        availability_basis = "SEALED_AT"
        source_available_at = snapshot.sealed_at
    else:
        try:
            review = Review.from_dict(
                repository.load_artifact(source_cycle_id, "Review")
            )
        except (KeyError, TypeError, ValueError, MarketCycleRepositoryError) as exc:
            raise MarketCycleRuntimeError(
                "MEMORY_CONTEXT_SOURCE_REVIEW_UNAVAILABLE"
            ) from exc
        if (
            review.cycle_id != source_cycle_id
            or review.theory_identity != expected_theory_identity
        ):
            raise MarketCycleRuntimeError(
                "MEMORY_CONTEXT_SOURCE_IDENTITY_MISMATCH"
            )
        availability_basis = "REVIEWED_AT"
        source_available_at = review.reviewed_at

    source_path = (
        PurePosixPath(source_run_id)
        / "cycles"
        / source_cycle_id
        / source_ref.path
    ).as_posix()
    return VerifiedMemoryItem(
        kind=str(kind),
        status="AVAILABLE",
        source_path=source_path,
        source_sha256=source_ref.sha256,
        source_cycle_id=source_cycle_id,
        venue_id=snapshot.venue_id,
        instrument_id=snapshot.instrument_id,
        contract_identity=snapshot.contract_identity,
        availability_basis=availability_basis,
        source_available_at=source_available_at,
        verbatim_text=source_payload.decode("utf-8", errors="strict"),
    )


def load_verified_memory_context(
    runtime_root: Path | str,
    *,
    expected_theory_identity: TheoryIdentity = CURRENT_THEORY_IDENTITY,
) -> tuple[VerifiedMemoryItem, ...]:
    """Load an optional all-or-nothing controller descriptor; invalid means UNKNOWN."""

    try:
        identity = require_supported_theory_identity(expected_theory_identity)
    except TheoryIdentityError as exc:
        raise MarketCycleRuntimeError("MEMORY_CONTEXT_THEORY_IDENTITY_INVALID") from exc
    root = Path(runtime_root).absolute()
    descriptor_path = root / MEMORY_CONTEXT_RELATIVE_PATH
    try:
        controller_metadata = descriptor_path.parent.lstat()
        if stat.S_ISLNK(controller_metadata.st_mode) or not stat.S_ISDIR(
            controller_metadata.st_mode
        ):
            return ()
        metadata = descriptor_path.lstat()
    except FileNotFoundError:
        return ()
    except OSError:
        return ()
    try:
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise MarketCycleRuntimeError("MEMORY_CONTEXT_DESCRIPTOR_UNSAFE")
        raw = descriptor_path.read_bytes()
        if not raw or len(raw) > _MEMORY_DESCRIPTOR_MAX_BYTES:
            raise MarketCycleRuntimeError("MEMORY_CONTEXT_DESCRIPTOR_CAPACITY_INVALID")
        value = loads_json_strict(raw)
        if (
            not isinstance(value, Mapping)
            or frozenset(value) != _MEMORY_DESCRIPTOR_FIELDS
            or value.get("schema_id") != MEMORY_CONTEXT_SCHEMA_ID
            or value.get("schema_version") != MEMORY_CONTEXT_SCHEMA_VERSION
            or canonical_bytes(value) + b"\n" != raw
        ):
            raise MarketCycleRuntimeError("MEMORY_CONTEXT_DESCRIPTOR_INVALID")
        descriptors = value.get("items")
        if not isinstance(descriptors, list):
            raise MarketCycleRuntimeError("MEMORY_CONTEXT_ITEMS_INVALID")
        items: list[VerifiedMemoryItem] = []
        for descriptor in descriptors:
            if (
                not isinstance(descriptor, Mapping)
                or frozenset(descriptor) != _MEMORY_ITEM_DESCRIPTOR_FIELDS
            ):
                raise MarketCycleRuntimeError("MEMORY_CONTEXT_ITEM_INVALID")
            items.append(
                _verified_memory_from_descriptor(
                    root,
                    descriptor,
                    expected_theory_identity=identity,
                )
            )
        return normalize_verified_memory_items(items)
    except (CanonicalContractError, OSError, TypeError, UnicodeError, ValueError):
        return ()


def _cycle_run_binding_document(
    manifest: FrozenRunManifest, *, cycle_id: str
) -> dict[str, str]:
    return {
        "schema_id": CYCLE_RUN_BINDING_SCHEMA_ID,
        "schema_version": CYCLE_RUN_BINDING_SCHEMA_VERSION,
        "cycle_id": cycle_id,
        "run_manifest_identity_sha256": manifest.identity_sha256,
        "run_id": manifest.run_id,
        "theory_manifest_sha256": manifest.theory_manifest_sha256,
        "implementation_sha256": manifest.implementation_sha256,
        "contract_identity": manifest.contract_identity,
        "market_contract_identity": manifest.market_contract_identity,
        "experiment_identity": manifest.experiment_identity,
    }


def _read_run_manifest(
    runtime_root: Path,
    *,
    theory_manifest_sha256: str,
    implementation_sha256: str,
    expected_contract_identity: str = AGENT_FIRST_CONTRACT_IDENTITY,
) -> FrozenRunManifest:
    try:
        root_metadata = runtime_root.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("RUN_ROOT_MISSING") from exc
    if stat.S_ISLNK(root_metadata.st_mode) or not stat.S_ISDIR(root_metadata.st_mode):
        raise MarketCycleRuntimeError("RUN_ROOT_UNSAFE")

    controller_directory = runtime_root / RUN_MANIFEST_RELATIVE_PATH.parent
    try:
        controller_metadata = controller_directory.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("RUN_MANIFEST_DIRECTORY_MISSING") from exc
    if stat.S_ISLNK(controller_metadata.st_mode) or not stat.S_ISDIR(
        controller_metadata.st_mode
    ):
        raise MarketCycleRuntimeError("RUN_MANIFEST_DIRECTORY_UNSAFE")
    path = runtime_root / RUN_MANIFEST_RELATIVE_PATH
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise MarketCycleRuntimeError("RUN_MANIFEST_MISSING") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise MarketCycleRuntimeError("RUN_MANIFEST_UNSAFE")
    raw = path.read_bytes()
    if not raw or len(raw) > _RUN_MANIFEST_MAX_BYTES:
        raise MarketCycleRuntimeError("RUN_MANIFEST_TRANSPORT_CAPACITY_INVALID")
    try:
        value = loads_json_strict(raw)
    except CanonicalContractError as exc:
        raise MarketCycleRuntimeError("RUN_MANIFEST_JSON_INVALID") from exc
    if (
        not isinstance(value, Mapping)
        or canonical_bytes(value) + b"\n" != raw
        or frozenset(value) != _RUN_MANIFEST_FIELDS
    ):
        raise MarketCycleRuntimeError("RUN_MANIFEST_FIELDS_INVALID")
    if value.get("schema_id") != RUN_MANIFEST_SCHEMA_ID:
        raise MarketCycleRuntimeError("RUN_MANIFEST_SCHEMA_ID_INVALID")
    if value.get("schema_version") != RUN_MANIFEST_SCHEMA_VERSION:
        raise MarketCycleRuntimeError("RUN_MANIFEST_SCHEMA_VERSION_INVALID")

    run_id = _bounded_identity(value.get("run_id"), field_name="RUN_ID")
    if runtime_root.name != run_id:
        raise MarketCycleRuntimeError("RUN_MANIFEST_RUN_ROOT_MISMATCH")
    observed_theory = _digest(
        value.get("theory_manifest_sha256"), field_name="THEORY_SHA256"
    )
    if observed_theory != theory_manifest_sha256:
        raise MarketCycleRuntimeError("RUN_MANIFEST_THEORY_IDENTITY_MISMATCH")
    observed_implementation = _digest(
        value.get("implementation_sha256"), field_name="IMPLEMENTATION_SHA256"
    )
    if observed_implementation != implementation_sha256:
        raise MarketCycleRuntimeError("RUN_MANIFEST_IMPLEMENTATION_IDENTITY_MISMATCH")
    status = value.get("status")
    if status not in RUN_MANIFEST_STATUSES:
        raise MarketCycleRuntimeError("RUN_MANIFEST_STATUS_INVALID")
    contract_identity = _bounded_identity(
        value.get("contract_identity"), field_name="CONTRACT_IDENTITY"
    )
    if contract_identity != _bounded_identity(
        expected_contract_identity, field_name="EXPECTED_CONTRACT_IDENTITY"
    ):
        raise MarketCycleRuntimeError("RUN_MANIFEST_CONTRACT_IDENTITY_MISMATCH")
    manifest = FrozenRunManifest(
        run_id=run_id,
        theory_manifest_sha256=observed_theory,
        implementation_sha256=observed_implementation,
        contract_identity=contract_identity,
        market_contract_identity=_bounded_identity(
            value.get("market_contract_identity"),
            field_name="MARKET_CONTRACT_IDENTITY",
        ),
        experiment_identity=_bounded_identity(
            value.get("experiment_identity"), field_name="EXPERIMENT_IDENTITY"
        ),
        status=str(status),
        raw_sha256=_sha256(raw),
    )
    _validate_run_identity_seal(runtime_root, manifest)
    _validate_run_closure(runtime_root, manifest)
    return manifest


@dataclass(frozen=True, slots=True)
class RunManifestGate:
    """Recheck immutable identity, one-way closure and live code before each entry."""

    runtime_root: Path
    manifest: FrozenRunManifest
    expected_theory_identity: TheoryIdentity = CURRENT_THEORY_IDENTITY

    def verify(self, *, require_open: bool) -> FrozenRunManifest:
        try:
            identity = require_supported_theory_identity(
                self.expected_theory_identity
            )
        except TheoryIdentityError as exc:
            raise MarketCycleRuntimeError("RUN_THEORY_IDENTITY_INVALID") from exc
        current_implementation = current_implementation_identity()
        observed = _read_run_manifest(
            self.runtime_root,
            theory_manifest_sha256=identity.manifest_digest,
            implementation_sha256=current_implementation,
            expected_contract_identity=_runtime_contract_identity(identity),
        )
        if observed.identity_dict() != self.manifest.identity_dict():
            raise MarketCycleRuntimeError("RUN_MANIFEST_IMMUTABLE_IDENTITY_CHANGED")
        if require_open and observed.status != "OPEN":
            raise MarketCycleRuntimeError("RUN_MANIFEST_NOT_OPEN")
        return observed


class V332GoalRegistryGate:
    """Verify that this process is the exact policy-bound persistent Goal."""

    def __init__(
        self,
        runtime_root: Path,
        *,
        paper_account_policy: Mapping[str, Any],
    ) -> None:
        logical_agent_id = paper_account_policy.get("logical_agent_id")
        agent_generation = paper_account_policy.get("agent_generation")
        if (
            not isinstance(logical_agent_id, str)
            or not logical_agent_id
            or type(agent_generation) is not int
            or agent_generation < 1
        ):
            raise MarketCycleRuntimeError("V332_GOAL_POLICY_BINDING_INVALID")
        self._logical_agent_id = logical_agent_id
        self._agent_generation = agent_generation
        self._repository = FileAttentionRepository(runtime_root / "attention")
        self._sessions = AgentSessionService(self._repository)

    def verify(
        self, *, physical_goal_id: str | None = None
    ):  # noqa: ANN201 - domain value is intentionally returned
        """Replay the registry and match it to the host-only current identity."""

        try:
            observed_goal_id = (
                current_codex_goal_identity()
                if physical_goal_id is None
                else physical_goal_id
            )
            registry = self._sessions.current(self._logical_agent_id)
            head = self._repository.load(self._logical_agent_id)
        except (OSError, ValueError) as exc:
            raise MarketCycleRuntimeError("V332_GOAL_REGISTRY_INVALID") from exc
        if (
            head.revision < 1
            or registry.logical_agent_id != self._logical_agent_id
            or registry.generation != self._agent_generation
            or registry.symbol != HYPE_OKX_INSTRUMENT_ID
            or registry.status not in {"ACTIVE", "IDLE"}
            or registry.physical_task_id != observed_goal_id
        ):
            raise MarketCycleRuntimeError("V332_GOAL_REGISTRY_MISMATCH")
        return registry


class ManifestBoundCycleService:
    """Guard every mutating/recovery use case before delegating to Application."""

    def __init__(
        self,
        *,
        service: CycleService,
        repository: FileCycleRepository,
        gate: RunManifestGate,
        goal_registry_gate: V332GoalRegistryGate | None = None,
    ) -> None:
        self._service = service
        self._repository = repository
        self._gate = gate
        self._goal_registry_gate = goal_registry_gate

    def _require_current_v332_goal(self) -> None:
        if self._gate.expected_theory_identity != V332_THEORY_IDENTITY:
            raise MarketCycleRuntimeError("RUN_V332_GOAL_ROUTE_NOT_APPLICABLE")
        try:
            physical_goal_id = current_codex_goal_identity()
        except ValueError as exc:
            raise MarketCycleRuntimeError(
                "RUN_V332_GOAL_IDENTITY_REQUIRED"
            ) from exc
        if self._goal_registry_gate is not None:
            self._goal_registry_gate.verify(physical_goal_id=physical_goal_id)

    def _forbid_v332_goal_worker_control(self, worker_id: str) -> None:
        if (
            self._gate.expected_theory_identity == V332_THEORY_IDENTITY
            and worker_id in {"decision-v1", "review-v1"}
        ):
            raise MarketCycleRuntimeError(
                "RUN_V332_GOAL_WORKER_CONTROL_FORBIDDEN"
            )

    def _binding_path(self, cycle_id: str) -> Path:
        return self._repository.root / cycle_id / CYCLE_RUN_BINDING_RELATIVE_PATH

    def _cycle_present(self, cycle_id: str) -> bool:
        path = self._repository.root / cycle_id
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise MarketCycleRuntimeError("RUN_CYCLE_PRESENCE_UNAVAILABLE") from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise MarketCycleRuntimeError("RUN_CYCLE_DIRECTORY_UNSAFE")
        return True

    def _write_cycle_binding(
        self, manifest: FrozenRunManifest, *, cycle_id: str
    ) -> None:
        expected = _cycle_run_binding_document(manifest, cycle_id=cycle_id)
        try:
            write_once_json(self._binding_path(cycle_id), expected)
        except (CanonicalContractError, OSError) as exc:
            raise MarketCycleRuntimeError("RUN_BINDING_WRITE_ONCE_FAILED") from exc

    def _verify_cycle_binding(
        self, manifest: FrozenRunManifest, *, cycle_id: str
    ) -> None:
        path = self._binding_path(cycle_id)
        try:
            parent_metadata = path.parent.lstat()
            if stat.S_ISLNK(parent_metadata.st_mode) or not stat.S_ISDIR(
                parent_metadata.st_mode
            ):
                raise MarketCycleRuntimeError("RUN_BINDING_DIRECTORY_UNSAFE")
            metadata = path.lstat()
        except FileNotFoundError as exc:
            raise MarketCycleRuntimeError("RUN_BINDING_MISSING") from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise MarketCycleRuntimeError("RUN_BINDING_UNSAFE")
        raw = path.read_bytes()
        try:
            value = loads_json_strict(raw)
        except CanonicalContractError as exc:
            raise MarketCycleRuntimeError("RUN_BINDING_JSON_INVALID") from exc
        if (
            not isinstance(value, Mapping)
            or frozenset(value) != _CYCLE_RUN_BINDING_FIELDS
            or canonical_bytes(value) + b"\n" != raw
            or dict(value)
            != _cycle_run_binding_document(manifest, cycle_id=cycle_id)
        ):
            raise MarketCycleRuntimeError("RUN_BINDING_IDENTITY_MISMATCH")

    def _require_cycle_binding(
        self, cycle_id: str, *, require_open: bool
    ) -> FrozenRunManifest:
        manifest = self._gate.verify(require_open=require_open)
        request = self._repository.load_request(cycle_id)
        if request.contract_identity != manifest.market_contract_identity:
            raise MarketCycleRuntimeError("RUN_MANIFEST_CYCLE_CONTRACT_MISMATCH")
        if (
            request.theory_identity != self._gate.expected_theory_identity
            or request.theory_identity.manifest_digest
            != manifest.theory_manifest_sha256
        ):
            raise MarketCycleRuntimeError("RUN_MANIFEST_CYCLE_THEORY_MISMATCH")
        self._verify_cycle_binding(manifest, cycle_id=request.cycle_id)
        return manifest

    def create(self, request: CycleRequest) -> RunState:
        manifest = self._gate.verify(require_open=True)
        if request.contract_identity != manifest.market_contract_identity:
            raise MarketCycleRuntimeError("RUN_MANIFEST_CREATE_CONTRACT_MISMATCH")
        if (
            request.theory_identity != self._gate.expected_theory_identity
            or request.theory_identity.manifest_digest
            != manifest.theory_manifest_sha256
        ):
            raise MarketCycleRuntimeError("RUN_MANIFEST_CREATE_THEORY_MISMATCH")
        with self._repository.locked(request.cycle_id):
            existing = self._cycle_present(request.cycle_id)
            if existing:
                self._verify_cycle_binding(manifest, cycle_id=request.cycle_id)
            state = self._service.create(request)
            if not existing:
                self._write_cycle_binding(manifest, cycle_id=state.cycle_id)
            return state

    def status(self, cycle_id: str) -> RunState:
        self._require_cycle_binding(cycle_id, require_open=False)
        return self._service.status(cycle_id)

    def verify_cycle_read(self, cycle_id: str) -> FrozenRunManifest:
        """Validate identity for read-only sidecar inspection, including CLOSED runs."""

        return self._require_cycle_binding(cycle_id, require_open=False)

    def deliver_agent_decision(
        self,
        cycle_id: str,
        decision_bytes: bytes,
        *,
        media_type: str = "text/markdown",
    ) -> str:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            if self._gate.expected_theory_identity == V332_THEORY_IDENTITY:
                self._require_current_v332_goal()
                return self._service.deliver_goal_decision(
                    cycle_id, decision_bytes, media_type=media_type
                )
            return self._service.deliver_agent_decision(
                cycle_id, decision_bytes, media_type=media_type
            )

    def deliver_agent_review(
        self,
        cycle_id: str,
        review_bytes: bytes,
        *,
        media_type: str = "text/markdown",
    ) -> str:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            if self._gate.expected_theory_identity == V332_THEORY_IDENTITY:
                self._require_current_v332_goal()
                return self._service.deliver_goal_review(
                    cycle_id, review_bytes, media_type=media_type
                )
            return self._service.deliver_agent_review(
                cycle_id, review_bytes, media_type=media_type
            )

    def deliver_worker_result(
        self,
        cycle_id: str,
        worker_id: str,
        *,
        media_type: str = "text/markdown",
    ) -> Mapping[str, Any]:
        """Reject the retired V3.3.2 Worker-result delivery route."""

        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            raise MarketCycleRuntimeError(
                "RUN_WORKER_RESULT_DELIVERY_NOT_SUPPORTED"
            )

    def run_next(self, cycle_id: str) -> AdvanceResult:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            return self._service.run_next(cycle_id)

    def controller_status(self) -> Mapping[str, Any]:
        """Read internal Worker deadline/dispatch state without mutating it."""

        observed = self._gate.verify(require_open=False)
        value = dict(self._service.controller_status())
        value["run_status"] = observed.status
        value["controller_mode"] = (
            "ACTIVE_OPEN" if observed.status == "OPEN" else "READ_ONLY_CLOSED"
        )
        value["mutations_allowed"] = observed.status == "OPEN"
        return value

    def controller_prepare_worker(
        self,
        cycle_id: str,
        worker_id: str,
    ) -> Mapping[str, Any]:
        self._require_cycle_binding(cycle_id, require_open=True)
        self._forbid_v332_goal_worker_control(worker_id)
        task_path = self._service.controller_materialize_worker_task(
            cycle_id, worker_id
        )
        return self._service.controller_prepare_worker(cycle_id, worker_id, task_path)

    def controller_mark_worker_spawn_requested(
        self, cycle_id: str, worker_id: str, dispatch_id: str
    ) -> Mapping[str, Any]:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            return self._service.controller_mark_worker_spawn_requested(
                cycle_id, worker_id, dispatch_id
            )

    def controller_acknowledge_worker_spawn(
        self,
        cycle_id: str,
        worker_id: str,
        dispatch_id: str,
        execution_ref: str,
    ) -> Mapping[str, Any]:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            return self._service.controller_acknowledge_worker_spawn(
                cycle_id, worker_id, dispatch_id, execution_ref
            )

    def controller_admit_worker_result_for_delivery(
        self, cycle_id: str, worker_id: str
    ) -> Mapping[str, Any]:
        """Read-only V3.3.2 result admission; creates no delivery."""

        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            if self._gate.expected_theory_identity != V332_THEORY_IDENTITY:
                raise MarketCycleRuntimeError(
                    "RUN_WORKER_RESULT_ADMISSION_NOT_SUPPORTED"
                )
            return self._service.controller_admit_worker_result_for_delivery(
                cycle_id, worker_id
            )

    def controller_complete_worker(
        self,
        cycle_id: str,
        worker_id: str,
        dispatch_id: str,
        output_sha256: str,
    ) -> Mapping[str, Any]:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            return self._service.controller_complete_worker(
                cycle_id, worker_id, dispatch_id, output_sha256
            )

    def controller_recover_worker(
        self, cycle_id: str, worker_id: str
    ) -> Mapping[str, Any]:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            return self._service.controller_recover_worker(cycle_id, worker_id)

    def controller_expire_worker(
        self, cycle_id: str, worker_id: str
    ) -> Mapping[str, Any]:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            self._forbid_v332_goal_worker_control(worker_id)
            return self._service.controller_expire_worker(cycle_id, worker_id)

    def controller_prepare_agent_decision(
        self,
        cycle_id: str,
    ) -> Mapping[str, Any]:
        return self.controller_prepare_worker(cycle_id, "decision-v1")

    def controller_mark_spawn_requested(
        self, cycle_id: str, dispatch_id: str
    ) -> Mapping[str, Any]:
        return self.controller_mark_worker_spawn_requested(
            cycle_id, "decision-v1", dispatch_id
        )

    def controller_acknowledge_spawn(
        self, cycle_id: str, dispatch_id: str, execution_ref: str
    ) -> Mapping[str, Any]:
        return self.controller_acknowledge_worker_spawn(
            cycle_id, "decision-v1", dispatch_id, execution_ref
        )

    def controller_complete_agent_decision(
        self, cycle_id: str, dispatch_id: str, delivery_sha256: str
    ) -> Mapping[str, Any]:
        return self.controller_complete_worker(
            cycle_id, "decision-v1", dispatch_id, delivery_sha256
        )

    def controller_recover_agent_decision(
        self, cycle_id: str
    ) -> Mapping[str, Any]:
        return self.controller_recover_worker(cycle_id, "decision-v1")

    def controller_expire_agent_decision(
        self, cycle_id: str, reason_code: str
    ) -> AdvanceResult:
        with self._repository.locked(cycle_id):
            self._require_cycle_binding(cycle_id, require_open=True)
            if self._gate.expected_theory_identity == V332_THEORY_IDENTITY:
                raise MarketCycleRuntimeError(
                    "RUN_V332_GOAL_WORKER_CONTROL_FORBIDDEN"
                )
            return self._service.controller_expire_agent_decision(
                cycle_id, reason_code
            )


@dataclass(frozen=True, slots=True)
class MarketCycleRuntime:
    service: ManifestBoundCycleService
    repository: FileCycleRepository
    mailbox: LocalMarketCycleAgentMailbox
    controller_state: FileControllerState
    identity: TheoryIdentity
    run_manifest: FrozenRunManifest
    experiment_policy: ExperimentPolicyV1 | None
    verified_memory: tuple[VerifiedMemoryItem, ...]
    runtime_root: Path


def build_market_cycle_runtime(
    *,
    runtime_root: Path | str = DEFAULT_RUNTIME_ROOT,
    theory_package: Path | str | None = None,
    expected_theory_identity: TheoryIdentity = CURRENT_THEORY_IDENTITY,
    clock: ClockPort | None = None,
    allow_public_collection: bool = False,
) -> MarketCycleRuntime:
    """Verify identities and wire adapters; public acquisition is explicit opt-in."""

    if type(allow_public_collection) is not bool:
        raise MarketCycleRuntimeError("PUBLIC_COLLECTION_MODE_INVALID")

    try:
        identity = require_supported_theory_identity(expected_theory_identity)
    except TheoryIdentityError as exc:
        raise MarketCycleRuntimeError("THEORY_IDENTITY_UNSUPPORTED") from exc
    root = Path(runtime_root).absolute()
    if theory_package is None and identity != CURRENT_THEORY_IDENTITY:
        raise MarketCycleRuntimeError(
            "THEORY_PACKAGE_REQUIRED: non-default identity requires an explicit package"
        )
    package_path = (
        DEFAULT_THEORY_PACKAGE if theory_package is None else Path(theory_package)
    )
    if not package_path.is_dir():
        raise MarketCycleRuntimeError(
            "THEORY_PACKAGE_REQUIRED: pass the expected frozen theory directory"
        )
    package = FileTheoryPackageLoader(package_path).load(identity)
    implementation_identity = current_implementation_identity()
    manifest = _read_run_manifest(
        root,
        theory_manifest_sha256=package.identity.manifest_digest,
        implementation_sha256=implementation_identity,
        expected_contract_identity=_runtime_contract_identity(identity),
    )
    experiment_policy: ExperimentPolicyV1 | None = None
    if identity == V332_THEORY_IDENTITY:
        policy_path = root / EXPERIMENT_POLICY_RELATIVE_PATH
        try:
            policy_path.lstat()
        except FileNotFoundError:
            if (
                len(manifest.experiment_identity) == 64
                and all(
                    character in "0123456789abcdef"
                    for character in manifest.experiment_identity
                )
            ):
                raise MarketCycleRuntimeError("EXPERIMENT_POLICY_MISSING")
        else:
            experiment_policy = _read_experiment_policy(root, manifest)
        if allow_public_collection and (
            experiment_policy is None
            or not experiment_policy.public_data_authorized
        ):
            raise MarketCycleRuntimeError("PUBLIC_COLLECTION_NOT_AUTHORIZED_BY_POLICY")
    gate = RunManifestGate(root, manifest, expected_theory_identity=identity)
    verified_memory = load_verified_memory_context(
        root, expected_theory_identity=identity
    )
    runtime_clock = SystemUTCMonotonicClock() if clock is None else clock
    if not callable(runtime_clock) or not callable(
        getattr(runtime_clock, "monotonic_ns", None)
    ):
        raise MarketCycleRuntimeError("RUNTIME_CLOCK_PORT_INVALID")
    cycles_root = root / "cycles"
    raw_store = FileRawCaptureStore(root)
    repository = FileCycleRepository(
        cycles_root,
        raw_capture_verifier=raw_store,
    )
    transport = OkxPublicTransport(raw_sink=raw_store, clock=runtime_clock)
    profile_service = None
    if identity == CURRENT_THEORY_IDENTITY:
        market_data: MarketDataPort = OkxOptionalContextMarketData(
            core=OkxBaselineMarketData(transport=transport),
            transport=transport,
        )
    else:
        if manifest.market_contract_identity != HYPE_OKX_CONTRACT_IDENTITY:
            raise MarketCycleRuntimeError(
                "V332_MARKET_DATA_PROFILE_NOT_ADMITTED:"
                f"{manifest.market_contract_identity}"
            )
        profile_service = build_hype_data_profile_service(raw_store=raw_store)
        market_data = AssetDataProfileMarketDataAdapter(
            service=profile_service,
            profile_id=HYPE_OKX_PROFILE_ID,
            collector=(
                HypeOkxPublicCollector(transport=transport)
                if allow_public_collection
                else None
            ),
        )
    outcome = OkxMarkOutcome(
        transport=transport,
        clock=runtime_clock,
        allow_public_collection=(
            True if identity == CURRENT_THEORY_IDENTITY else allow_public_collection
        ),
    )
    decision_context = None
    if experiment_policy is not None and experiment_policy.local_paper_authorized:
        if profile_service is None or experiment_policy.paper_account is None:
            raise MarketCycleRuntimeError("V332_PAPER_CONTEXT_CONFIGURATION_INVALID")
        attention_repository = FileAttentionRepository(root / "attention")
        decision_context = PaperDecisionContextProvider(
            ledger=FilePaperLedger(root / "paper"),
            profiles=profile_service,
            profile_id=HYPE_OKX_PROFILE_ID,
            account_id=str(experiment_policy.paper_account["account_id"]),
            paper_account_policy=experiment_policy.paper_account,
            experiment_policy_sha256=experiment_policy.policy_sha256,
            attention_repository=attention_repository,
            attention_service=AttentionService(attention_repository),
            cycle_repository=repository,
        )
    mailbox = LocalMarketCycleAgentMailbox(
        cycles_root,
        clock=runtime_clock,
        local_paper_authorized=bool(
            experiment_policy is not None
            and experiment_policy.local_paper_authorized
        ),
        decision_context=decision_context,
    )
    controller_state = FileControllerState(
        root,
        run_id=manifest.run_id,
        run_manifest_identity_sha256=manifest.identity_sha256,
        run_manifest_raw_sha256=manifest.initial_open_raw_sha256,
        theory_manifest_sha256=manifest.theory_manifest_sha256,
        implementation_sha256=manifest.implementation_sha256,
        contract_identity=manifest.contract_identity,
        market_contract_identity=manifest.market_contract_identity,
        experiment_identity=manifest.experiment_identity,
        clock=runtime_clock,
        allow_initialize=manifest.status == "OPEN",
    )
    application_service = CycleService(
        market_data=market_data,
        agent=mailbox,
        clock=runtime_clock,
        repository=repository,
        outcome=outcome,
        theory_fragments=package.hot_path_fragments,
        verified_memory=verified_memory,
        controller_dispatch=controller_state,
        decision_context=decision_context,
    )
    goal_registry_gate = None
    if (
        identity == V332_THEORY_IDENTITY
        and experiment_policy is not None
        and isinstance(experiment_policy.paper_account, Mapping)
    ):
        goal_registry_gate = V332GoalRegistryGate(
            root,
            paper_account_policy=experiment_policy.paper_account,
        )
    service = ManifestBoundCycleService(
        service=application_service,
        repository=repository,
        gate=gate,
        goal_registry_gate=goal_registry_gate,
    )
    return MarketCycleRuntime(
        service=service,
        repository=repository,
        mailbox=mailbox,
        controller_state=controller_state,
        identity=package.identity,
        run_manifest=manifest,
        experiment_policy=experiment_policy,
        verified_memory=verified_memory,
        runtime_root=root,
    )


__all__ = [
    "AGENT_FIRST_CONTRACT_IDENTITY",
    "V332_RUNTIME_CONTRACT_IDENTITY",
    "DEFAULT_RUNTIME_ROOT",
    "DEFAULT_THEORY_PACKAGE",
    "EXPERIMENT_POLICY_RELATIVE_PATH",
    "CYCLE_RUN_BINDING_RELATIVE_PATH",
    "CYCLE_RUN_BINDING_SCHEMA_ID",
    "CYCLE_RUN_BINDING_SCHEMA_VERSION",
    "FileControllerState",
    "FrozenRunManifest",
    "ManifestBoundCycleService",
    "MEMORY_CONTEXT_RELATIVE_PATH",
    "MEMORY_CONTEXT_SCHEMA_ID",
    "MEMORY_CONTEXT_SCHEMA_VERSION",
    "MarketCycleRuntime",
    "MarketCycleRuntimeError",
    "RUN_MANIFEST_RELATIVE_PATH",
    "RUN_MANIFEST_SCHEMA_ID",
    "RUN_MANIFEST_SCHEMA_VERSION",
    "RUN_IDENTITY_REGISTRY_DIRECTORY",
    "RUN_IDENTITY_SEAL_SCHEMA_ID",
    "RUN_IDENTITY_SEAL_SCHEMA_VERSION",
    "RUN_CLOSURE_RELATIVE_PATH",
    "RUN_CLOSURE_SCHEMA_ID",
    "RUN_CLOSURE_SCHEMA_VERSION",
    "RunManifestGate",
    "build_market_cycle_runtime",
    "current_implementation_identity",
    "initialize_v332_run",
    "initialize_run_identity_seal",
    "load_verified_memory_context",
    "run_identity_seal_document",
    "run_identity_seal_path",
]
