"""Application-owned identities and verifier port for V3.2 public evidence."""

from __future__ import annotations

from typing import Any, Mapping, Protocol


ANALYSIS_BUNDLE_SCHEMA_ID = "theory_paper_v32_public_market_analysis_bundle_v1"
ANALYSIS_BUNDLE_DIGEST_FIELD = "public_market_analysis_bundle_digest"
SOURCE_ATTEMPT_SCHEMA_ID = "theory_paper_v32_public_source_attempt_reservation_v1"
SOURCE_ATTEMPT_DIGEST_FIELD = "source_attempt_reservation_digest"
INFORMATION_EVENT_DIGEST_FIELD = "public_source_event_digest"
GRAPH_PROJECTION_SCHEMA_ID = "theory_paper_v32_public_market_graph_projection_v1"
GRAPH_PROJECTION_DIGEST_FIELD = "public_market_graph_projection_digest"
GRAPH_REGISTRY_SCHEMA_ID = "theory_paper_v32_verified_graph_dependency_registry_v1"
GRAPH_REGISTRY_DIGEST_FIELD = "graph_dependency_registry_digest"


class V32PublicEvidenceVerificationError(ValueError):
    """A concrete public-evidence verifier failed closed."""


class V32PublicEvidenceVerifierPort(Protocol):
    """Full semantic verification implemented by an outer adapter."""

    def verify_public_market_analysis_bundle(
        self, document: Mapping[str, Any]
    ) -> str: ...

    def replay_durable_public_source_qualification(
        self,
        *,
        store: Any,
        qualification_id: str,
        active_authority: Mapping[str, Any],
    ) -> Any: ...

    def verify_public_market_graph_projection(
        self,
        document: Mapping[str, Any],
        *,
        analysis_bundle: Mapping[str, Any],
        previous_projection: Mapping[str, Any] | None,
    ) -> str: ...

    def verify_graph_dependency_registry(
        self,
        document: Mapping[str, Any],
        *,
        graph_projection: Mapping[str, Any],
        analysis_bundle: Mapping[str, Any],
        previous_projection: Mapping[str, Any] | None,
    ) -> str: ...


__all__ = [
    "ANALYSIS_BUNDLE_DIGEST_FIELD",
    "ANALYSIS_BUNDLE_SCHEMA_ID",
    "GRAPH_PROJECTION_DIGEST_FIELD",
    "GRAPH_PROJECTION_SCHEMA_ID",
    "GRAPH_REGISTRY_DIGEST_FIELD",
    "GRAPH_REGISTRY_SCHEMA_ID",
    "INFORMATION_EVENT_DIGEST_FIELD",
    "SOURCE_ATTEMPT_DIGEST_FIELD",
    "SOURCE_ATTEMPT_SCHEMA_ID",
    "V32PublicEvidenceVerificationError",
    "V32PublicEvidenceVerifierPort",
]
