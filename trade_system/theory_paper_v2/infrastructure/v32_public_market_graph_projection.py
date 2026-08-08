"""Deterministic V3.2 public-market bundle to knowledge-graph projection.

The collector proves raw-first public evidence.  This module performs the next
local-only step: every admitted source event, point-in-time datum and twelve-
axis/OTHER evidence row becomes a typed graph node, while provenance links
become explicitly non-causal associations.  The resulting dependency registry
is the finite set the Agent may cite when it creates zones, modifiers and
hypotheses.

No network, clock, account, order, fill, PnL or execution capability exists in
this module.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Mapping, Sequence

from ..domain.association_model import build_association_revision
from ..domain.contracts.canonical import self_digest, verify_self_digest
from ..domain.market_knowledge_graph import (
    apply_graph_delta,
    build_graph_delta,
    build_graph_node_revision,
    create_market_knowledge_graph,
    verify_market_knowledge_graph,
)
from ..domain.v31_sentiment_native_projection_v2 import (
    V31_NATIVE_SENTIMENT_AXES,
    build_v31_native_sentiment_source_registry,
    verify_v31_native_sentiment_source_registry,
)
from .v32_public_source_collector import (
    ANALYSIS_BUNDLE_DIGEST_FIELD,
    ANALYSIS_BUNDLE_SCHEMA_ID,
    AXIS_EVIDENCE_DIGEST_FIELD,
    INFORMATION_EVENT_DIGEST_FIELD,
    PIT_DATUM_DIGEST_FIELD,
    verify_v32_public_market_analysis_bundle,
)



_OBSERVABLE_FAMILY_BY_COMPONENT = {
    "SERVER_TIME": "PROVIDER_METADATA",
    "INSTRUMENT": "CONTRACT_SPEC",
    "TICKER": "PRICE_ACTION",
    "MARK_PRICE": "PRICE_ACTION",
    "CLOSED_CANDLES_15M": "PRICE_ACTION",
    "CLOSED_CANDLES_1H": "PRICE_ACTION",
    "CLOSED_CANDLES_4H": "PRICE_ACTION",
    "CLOSED_CANDLES_1D": "PRICE_ACTION",
    "OPEN_INTEREST": "POSITIONING",
    "FUNDING_RATE": "FUNDING_CROWDING",
    "ORDER_BOOK": "ORDERBOOK_LIQUIDITY",
    "RECENT_TRADES": "TRADE_FLOW",
}


def _observable_family_dependency(component_id: str) -> str:
    """Return the material observable family for one frozen source request."""

    try:
        family = _OBSERVABLE_FAMILY_BY_COMPONENT[component_id]
    except KeyError as exc:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_OBSERVABLE_FAMILY_UNCLASSIFIED"
        ) from exc
    return f"OBSERVABLE_FAMILY:{family}"


class V32PublicMarketGraphProjectionError(ValueError):
    """The public-market graph projection failed closed."""


SCHEMA_VERSION = "1.0.0"
GRAPH_PROJECTION_SCHEMA_ID = "theory_paper_v32_public_market_graph_projection_v1"
GRAPH_PROJECTION_DIGEST_FIELD = "public_market_graph_projection_digest"
GRAPH_REGISTRY_SCHEMA_ID = "theory_paper_v32_verified_graph_dependency_registry_v1"
GRAPH_REGISTRY_DIGEST_FIELD = "graph_dependency_registry_digest"
EVIDENCE_DEPENDENCY_CLOSURE_SCHEMA_ID = (
    "theory_paper_v32_evidence_dependency_closure_v1"
)
EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD = (
    "evidence_dependency_closure_digest"
)

SOURCE_SCOPE = "PUBLIC_NON_ACCOUNT_ONLY"
EXTERNAL_EXECUTION_AUTHORITY = "NONE_LOCAL_SIMULATION"

_PROJECTION_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "cycle_index",
        "market_as_of",
        "available_at",
        "analysis_bundle_digest",
        "axis_source_registry_digest",
        "previous_graph_projection_digest",
        "graph_delta",
        "graph_delta_digest",
        "knowledge_graph",
        "knowledge_graph_digest",
        "knowledge_graph_revision",
        "source_event_node_ids",
        "datum_node_ids",
        "axis_node_ids",
        "provenance_association_ids",
        "dependency_group_ids",
        "native_axis_ids",
        "proxy_axis_ids",
        "derived_axis_ids",
        "unknown_axis_ids",
        "twelve_axes_native",
        "unknown_retained",
        "other_retained",
        "causal_claim",
        "source_scope",
        "external_execution_authority",
        "executable",
        "account_data_accessed",
        "order_data_accessed",
        GRAPH_PROJECTION_DIGEST_FIELD,
    }
)
_REGISTRY_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "run_id",
        "cycle_index",
        "as_of",
        "members",
        "evidence_dependency_policy",
        "evidence_dependency_closure",
        "upstream_schema_id",
        "upstream_digest_field",
        "upstream_semantic_digest",
        "full_verification_receipt_digest",
        "source_scope",
        "external_execution_authority",
        "executable",
        GRAPH_REGISTRY_DIGEST_FIELD,
    }
)
_EVIDENCE_DEPENDENCY_CLOSURE_FIELDS = frozenset(
    {
        "schema_id",
        "schema_version",
        "evidence_digest",
        "evidence_refs",
        "node_ids",
        "association_ids",
        "dependency_group_ids",
        EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD,
    }
)
_EVIDENCE_DEPENDENCY_POLICY = {
    "identity_key": "PAYLOAD_DIGEST",
    "node_scope": "LATEST_NODE_REVISIONS_ONLY",
    "association_scope": "ALL_LATEST_INCIDENT_ASSOCIATIONS",
    "dependency_operation": "UNION_NO_CALLER_SUBSETS",
    "same_digest_split_allowed": False,
}


def _moment(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise V32PublicMarketGraphProjectionError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise V32PublicMarketGraphProjectionError(code) from exc
    if (
        parsed.tzinfo is None
        or parsed.astimezone(UTC).isoformat().replace("+00:00", "Z") != value
    ):
        raise V32PublicMarketGraphProjectionError(code)
    return parsed.astimezone(UTC)


def _text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise V32PublicMarketGraphProjectionError(code)
    return value


def _sorted_unique(values: Sequence[str], code: str) -> list[str]:
    result = list(values)
    if not result or any(not isinstance(row, str) or not row for row in result):
        raise V32PublicMarketGraphProjectionError(code)
    return sorted(set(result))


def _verified_axis_registry_digest() -> str:
    registry = build_v31_native_sentiment_source_registry()
    try:
        return verify_v31_native_sentiment_source_registry(registry)
    except ValueError as exc:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_AXIS_SOURCE_REGISTRY_INVALID"
        ) from exc


def _axis_coverage_sets(
    axes: Sequence[Mapping[str, Any]],
) -> tuple[list[str], list[str], list[str], list[str]]:
    native: list[str] = []
    proxy: list[str] = []
    derived: list[str] = []
    unknown: list[str] = []
    for row in axes:
        axis_id = str(row["axis_id"])
        if axis_id == "OTHER":
            continue
        if row["admission_status"] != "ADMITTED":
            unknown.append(axis_id)
            continue
        assessments = [
            item
            for item in row["source_assessments"]
            if item["admission_status"] == "ADMITTED"
        ]
        roles = {item["evidence_role"] for item in assessments}
        if row["native_external_direct_admitted"] is True:
            native.append(axis_id)
        elif "PROXY" in roles:
            proxy.append(axis_id)
        elif "DERIVED" in roles:
            derived.append(axis_id)
        else:
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_AXIS_ADMISSION_WITHOUT_LEGAL_ROLE"
            )
    partition = {*native, *proxy, *derived, *unknown}
    if (
        partition != set(V31_NATIVE_SENTIMENT_AXES)
        or sum(map(len, (native, proxy, derived, unknown)))
        != len(V31_NATIVE_SENTIMENT_AXES)
    ):
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_AXIS_COVERAGE_PARTITION_INVALID"
        )
    return sorted(native), sorted(proxy), sorted(derived), sorted(unknown)


def _build_evidence_dependency_closure(
    graph: Mapping[str, Any],
) -> list[dict[str, Any]]:
    latest_nodes = {
        row["node_id"]: row
        for row in graph["node_history"]
        if row["node_digest"]
        == graph["latest_node_digests"].get(row["node_id"])
    }
    latest_associations = {
        row["association_id"]: row
        for row in graph["association_history"]
        if row["association_digest"]
        == graph["latest_association_digests"].get(row["association_id"])
    }
    grouped: dict[str, dict[str, set[str]]] = {}
    node_to_digest: dict[str, str] = {}
    for node_id, node in latest_nodes.items():
        evidence_digest = str(node["payload_digest"])
        node_to_digest[node_id] = evidence_digest
        bucket = grouped.setdefault(
            evidence_digest,
            {
                "evidence_refs": set(),
                "node_ids": set(),
                "association_ids": set(),
                "dependency_group_ids": set(),
            },
        )
        bucket["evidence_refs"].add(str(node["payload_ref"]))
        bucket["node_ids"].add(node_id)
        bucket["dependency_group_ids"].update(node["dependency_group_ids"])
    for association_id, association in latest_associations.items():
        incident_digests = {
            node_to_digest[node_id]
            for node_id in (
                association["source_node_id"],
                association["target_node_id"],
            )
            if node_id in node_to_digest
        }
        for evidence_digest in incident_digests:
            bucket = grouped[evidence_digest]
            bucket["association_ids"].add(association_id)
            bucket["dependency_group_ids"].update(
                association["dependency_group_ids"]
            )
    rows: list[dict[str, Any]] = []
    for evidence_digest in sorted(grouped):
        bucket = grouped[evidence_digest]
        if not bucket["node_ids"] or not bucket["dependency_group_ids"]:
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_EVIDENCE_DEPENDENCY_CLOSURE_INVALID"
            )
        rows.append(
            self_digest(
                {
                    "schema_id": EVIDENCE_DEPENDENCY_CLOSURE_SCHEMA_ID,
                    "schema_version": SCHEMA_VERSION,
                    "evidence_digest": evidence_digest,
                    "evidence_refs": sorted(bucket["evidence_refs"]),
                    "node_ids": sorted(bucket["node_ids"]),
                    "association_ids": sorted(bucket["association_ids"]),
                    "dependency_group_ids": sorted(
                        bucket["dependency_group_ids"]
                    ),
                },
                EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD,
            )
        )
    if not rows or len({row["evidence_digest"] for row in rows}) != len(rows):
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_EVIDENCE_DEPENDENCY_CLOSURE_INVALID"
        )
    return rows


def _node(
    *,
    node_id: str,
    node_type: str,
    label: str,
    description: str,
    payload_ref: str,
    payload_digest: str,
    observed_at: str,
    available_at: str,
    created_at: str,
    dependency_group_ids: Sequence[str],
    limitations: Sequence[str],
    prior_revision: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    revision = 1 if prior_revision is None else int(prior_revision["revision"]) + 1
    predecessor = None if prior_revision is None else prior_revision["node_digest"]
    identity_created_at = (
        created_at if prior_revision is None else str(prior_revision["created_at"])
    )
    return build_graph_node_revision(
        {
            "schema_version": "V3_1_GRAPH_NODE_REVISION",
            "node_id": node_id,
            "revision": revision,
            "predecessor_digest": predecessor,
            "node_type": node_type,
            "label": label,
            "description": description,
            "payload_ref": payload_ref,
            "payload_digest": payload_digest,
            "observed_at": observed_at,
            "available_at": available_at,
            "validity": {"valid_from": observed_at, "valid_until": None},
            "status": "ACTIVE",
            "dependency_group_ids": _sorted_unique(
                dependency_group_ids, "V32_GRAPH_NODE_DEPENDENCY_INVALID"
            ),
            "provenance": [
                {
                    "source_ref": payload_ref,
                    "source_digest": payload_digest,
                    "observed_at": observed_at,
                    "available_at": available_at,
                    "revision_ref": "SOURCE_REVISION_1",
                }
            ],
            "created_at": identity_created_at,
            "limitations": _sorted_unique(
                limitations, "V32_GRAPH_NODE_LIMITATIONS_INVALID"
            ),
        },
        decision_at=available_at,
        prior_revision=prior_revision,
    )


def _association(
    *,
    association_id: str,
    source_node_id: str,
    target_node_id: str,
    relation: str,
    observed_at: str,
    available_at: str,
    created_at: str,
    dependency_group_ids: Sequence[str],
    analysis_bundle_digest: str,
    limitations: Sequence[str] = (),
    prior_revision: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    revision = 1 if prior_revision is None else int(prior_revision["revision"]) + 1
    predecessor = (
        None if prior_revision is None else prior_revision["association_digest"]
    )
    identity_created_at = (
        created_at if prior_revision is None else str(prior_revision["created_at"])
    )
    return build_association_revision(
        {
            "schema_version": "V3_1_ASSOCIATION_REVISION",
            "association_id": association_id,
            "revision": revision,
            "predecessor_digest": predecessor,
            "source_node_id": source_node_id,
            "target_node_id": target_node_id,
            "relation": relation,
            "association_type": "OBSERVED_ASSOCIATION",
            "method": "EXACT_TYPED_PROVENANCE_LINK",
            "interpretation_boundary": "ASSOCIATIONAL_NOT_CAUSAL",
            "estimate_interval": {
                "lower": None,
                "point": None,
                "upper": None,
                "scale": "NOT_ESTIMATED",
                "unit": "NONE",
                "interval_kind": "NOT_ESTIMATED",
            },
            "window": {
                "start_at": observed_at,
                "end_at": observed_at,
                "timeframe": "POINT_IN_TIME_PROVENANCE",
                "sample_count": 1,
            },
            "lag": {"value": 0, "unit": "SECONDS", "direction": "SYNCHRONOUS"},
            "regime": {"regime_ids": [], "condition_refs": []},
            "coverage": {"ratio": "1", "status": "COMPLETE", "limitations": []},
            "stability": {
                "assessment": "UNKNOWN",
                "evidence_window_count": 0,
                "break_refs": [],
            },
            "dependency_group_ids": _sorted_unique(
                dependency_group_ids, "V32_GRAPH_EDGE_DEPENDENCY_INVALID"
            ),
            "provenance": [
                {
                    "source_ref": "public-market-analysis-bundle",
                    "source_digest": analysis_bundle_digest,
                    "observed_at": observed_at,
                    "available_at": available_at,
                    "revision_ref": "ANALYSIS_BUNDLE_REVISION_1",
                }
            ],
            "validity": {"valid_from": observed_at, "valid_until": None},
            "identification_contract": None,
            "status": "ACTIVE",
            "created_at": identity_created_at,
            "available_at": available_at,
            "limitations": sorted(
                {
                    "PROVENANCE_LINK_ONLY",
                    "NOT_CAUSAL_NOT_PREDICTIVE_NOT_ACTOR_IDENTIFICATION",
                    *limitations,
                }
            ),
        },
        decision_at=available_at,
        prior_revision=prior_revision,
    )


def _projection_parts(
    analysis_bundle: Mapping[str, Any],
    previous_projection: Mapping[str, Any] | None,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    list[str],
    list[str],
    list[str],
    list[str],
    list[str],
]:
    analysis_digest = verify_v32_public_market_analysis_bundle(analysis_bundle)
    axis_registry_digest = _verified_axis_registry_digest()
    if analysis_bundle.get("axis_source_registry_digest") != axis_registry_digest:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_AXIS_SOURCE_REGISTRY_BINDING_INVALID"
        )
    run_id = _text(analysis_bundle.get("run_id"), "V32_GRAPH_RUN_INVALID")
    cycle_index = analysis_bundle.get("cycle_index")
    if (
        isinstance(cycle_index, bool)
        or not isinstance(cycle_index, int)
        or not 1 <= cycle_index <= 16
    ):
        raise V32PublicMarketGraphProjectionError("V32_GRAPH_CYCLE_INVALID")
    available_at = _text(
        analysis_bundle.get("available_at"), "V32_GRAPH_TIME_INVALID"
    )
    market_as_of = _text(
        analysis_bundle.get("as_of"), "V32_GRAPH_TIME_INVALID"
    )
    available = _moment(available_at, "V32_GRAPH_TIME_INVALID")
    if _moment(market_as_of, "V32_GRAPH_TIME_INVALID") > available:
        raise V32PublicMarketGraphProjectionError("V32_GRAPH_FUTURE_SOURCE_FORBIDDEN")
    requests = analysis_bundle["request_raw_bindings"]
    created_at = min(row["request_started_at"] for row in requests)
    if _moment(created_at, "V32_GRAPH_TIME_INVALID") >= available:
        raise V32PublicMarketGraphProjectionError("V32_GRAPH_TIME_ORDER_INVALID")

    if cycle_index == 1:
        if previous_projection is not None:
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_INITIAL_PREDECESSOR_FORBIDDEN"
            )
        graph = create_market_knowledge_graph(
            graph_id=f"v32-public-market:{run_id}", created_at=created_at
        )
    else:
        if (
            not isinstance(previous_projection, Mapping)
            or set(previous_projection) != _PROJECTION_FIELDS
        ):
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_PREVIOUS_PROJECTION_REQUIRED"
            )
        try:
            verify_self_digest(
                previous_projection, GRAPH_PROJECTION_DIGEST_FIELD
            )
            graph = dict(previous_projection["knowledge_graph"])
            verify_market_knowledge_graph(
                graph, decision_at=previous_projection["available_at"]
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_PREVIOUS_PROJECTION_INVALID"
            ) from exc
        if (
            previous_projection.get("run_id") != run_id
            or previous_projection.get("cycle_index") != cycle_index - 1
            or previous_projection.get("knowledge_graph_digest")
            != graph.get("graph_digest")
            or graph.get("graph_id") != f"v32-public-market:{run_id}"
            or _moment(
                previous_projection.get("available_at"),
                "V32_GRAPH_PREVIOUS_TIME_INVALID",
            )
            >= available
        ):
            raise V32PublicMarketGraphProjectionError(
                "V32_GRAPH_PREVIOUS_PROJECTION_DISCONNECTED"
            )

    latest_nodes = {
        row["node_id"]: row
        for row in graph["node_history"]
        if row["node_digest"] == graph["latest_node_digests"].get(row["node_id"])
    }
    latest_associations = {
        row["association_id"]: row
        for row in graph["association_history"]
        if row["association_digest"]
        == graph["latest_association_digests"].get(row["association_id"])
    }

    events = analysis_bundle["information_events"]
    datums = analysis_bundle["datums"]
    axes = analysis_bundle["axis_source_evidence"]
    event_by_component = {row["component_id"]: row for row in events}
    nodes: list[dict[str, Any]] = []
    event_ids: list[str] = []
    datum_ids: list[str] = []
    axis_ids: list[str] = []

    for row in events:
        node_id = f"source-event:{row['event_id']}"
        event_ids.append(node_id)
        observable_family = _observable_family_dependency(row["component_id"])
        nodes.append(
            _node(
                node_id=node_id,
                node_type="INFORMATION_EVENT",
                label=f"OKX public {row['component_id']}",
                description=(
                    "Observed official public response"
                    if row["status"] == "OBSERVED"
                    else "Typed public-source coverage unknown"
                ),
                payload_ref=f"analysis:information-event:{row['event_id']}",
                payload_digest=row[INFORMATION_EVENT_DIGEST_FIELD],
                observed_at=row["request_started_at"],
                available_at=row["available_at"],
                created_at=created_at,
                dependency_group_ids=[
                    *row["dependency_group_ids"],
                    observable_family,
                ],
                limitations=[row["claim_ceiling"], "PUBLIC_SOURCE_ONLY"],
                prior_revision=latest_nodes.get(node_id),
            )
        )

    for row in datums:
        node_id = f"market-datum:{row['datum_id']}"
        datum_ids.append(node_id)
        observable_family = _observable_family_dependency(
            row["source_component_id"]
        )
        observed_at = row["observed_at"] or row["available_at"]
        node_type = "DERIVED_MEASURE" if row["status"] == "DERIVED" else "MARKET_FACT"
        limitations = [
            row["derivation"],
            "UNKNOWN_IS_NOT_ZERO" if row["status"] == "UNKNOWN" else "VALUE_NOT_CAUSAL",
        ]
        nodes.append(
            _node(
                node_id=node_id,
                node_type=node_type,
                label=f"{row['metric_kind']} ({row['datum_id']})",
                description=(
                    "Explicit unknown point-in-time datum"
                    if row["status"] == "UNKNOWN"
                    else "Point-in-time public market datum"
                ),
                payload_ref=f"analysis:datum:{row['datum_id']}",
                payload_digest=row[PIT_DATUM_DIGEST_FIELD],
                observed_at=observed_at,
                available_at=row["available_at"],
                created_at=created_at,
                dependency_group_ids=[
                    *row["dependency_group_ids"],
                    observable_family,
                ],
                limitations=limitations,
                prior_revision=latest_nodes.get(node_id),
            )
        )

    for row in axes:
        node_id = f"market-axis:{row['axis_id']}"
        axis_ids.append(node_id)
        observed_at = row["observed_at"] or row["available_at"]
        dependencies = ["VENUE:OKX", f"AXIS:{row['axis_id']}"]
        dependencies.extend(
            f"REQUEST:{component_id}" for component_id in row["source_component_ids"]
        )
        dependencies.extend(
            _observable_family_dependency(component_id)
            for component_id in row["source_component_ids"]
        )
        if row["axis_id"] == "OTHER":
            dependencies.append("RESIDUAL:OTHER")
        for assessment in row["source_assessments"]:
            dependencies.extend(
                [
                    f"SOURCE_KIND:{assessment['source_kind']}",
                    f"EVIDENCE_ROLE:{assessment['evidence_role']}",
                    f"ADMISSION:{assessment['admission_status']}",
                    (
                        "AXIS_SOURCE:"
                        f"{row['axis_id']}:"
                        f"{assessment['source_kind']}:"
                        f"{assessment['evidence_role']}:"
                        f"{assessment['admission_status']}"
                    ),
                ]
            )
        limitations = [
            row["claim_ceiling"],
            row["reason_code"] or "NO_REASON_CODE",
            f"AXIS_ADMISSION:{row['admission_status']}",
            "SOURCE_COVERAGE_NOT_DIRECTIONAL_STATE",
        ]
        limitations.extend(
            f"SOURCE_CLAIM_CEILING:{assessment['claim_ceiling']}"
            for assessment in row["source_assessments"]
        )
        limitations.extend(
            f"SOURCE_REASON:{assessment['reason_code']}"
            for assessment in row["source_assessments"]
            if assessment["reason_code"] is not None
        )
        nodes.append(
            _node(
                node_id=node_id,
                node_type="LATENT_STATE",
                label=f"Market analysis axis {row['axis_id']}",
                description=(
                    "Source coverage for an analysis axis; no direction precomputed"
                ),
                payload_ref=f"analysis:axis:{row['axis_id']}",
                payload_digest=row[AXIS_EVIDENCE_DIGEST_FIELD],
                observed_at=observed_at,
                available_at=row["available_at"],
                created_at=created_at,
                dependency_group_ids=dependencies,
                limitations=limitations,
                prior_revision=latest_nodes.get(node_id),
            )
        )

    associations: list[dict[str, Any]] = []
    for row in datums:
        observed_at = row["observed_at"] or row["available_at"]
        component = row["source_component_id"]
        associations.append(
            _association(
                association_id=f"provenance:event-to-datum:{row['datum_id']}",
                source_node_id=f"source-event:{event_by_component[component]['event_id']}",
                target_node_id=f"market-datum:{row['datum_id']}",
                relation="PRODUCES",
                observed_at=observed_at,
                available_at=available_at,
                created_at=created_at,
                dependency_group_ids=[
                    *row["dependency_group_ids"],
                    _observable_family_dependency(component),
                    "PROJECTION:EVENT_DATUM",
                ],
                analysis_bundle_digest=analysis_digest,
                prior_revision=latest_associations.get(
                    f"provenance:event-to-datum:{row['datum_id']}"
                ),
            )
        )
    for row in axes:
        observed_at = row["observed_at"] or row["available_at"]
        for component in row["source_component_ids"]:
            component_assessments = [
                assessment
                for assessment in row["source_assessments"]
                if component in assessment["source_component_ids"]
            ]
            assessment_dependencies = [
                value
                for assessment in component_assessments
                for value in (
                    f"SOURCE_KIND:{assessment['source_kind']}",
                    f"EVIDENCE_ROLE:{assessment['evidence_role']}",
                    f"ADMISSION:{assessment['admission_status']}",
                    (
                        "AXIS_SOURCE:"
                        f"{row['axis_id']}:"
                        f"{assessment['source_kind']}:"
                        f"{assessment['evidence_role']}:"
                        f"{assessment['admission_status']}"
                    ),
                )
            ]
            assessment_limitations = [
                value
                for assessment in component_assessments
                for value in (
                    f"SOURCE_CLAIM_CEILING:{assessment['claim_ceiling']}",
                    (
                        "SOURCE_ADMISSION:"
                        f"{assessment['admission_status']}"
                    ),
                )
            ]
            associations.append(
                _association(
                    association_id=f"provenance:event-to-axis:{component}:{row['axis_id']}",
                    source_node_id=f"source-event:{event_by_component[component]['event_id']}",
                    target_node_id=f"market-axis:{row['axis_id']}",
                    relation="DESCRIBES",
                    observed_at=observed_at,
                    available_at=available_at,
                    created_at=created_at,
                    dependency_group_ids=[
                        "VENUE:OKX",
                        f"REQUEST:{component}",
                        _observable_family_dependency(component),
                        f"AXIS:{row['axis_id']}",
                        "PROJECTION:EVENT_AXIS",
                        *assessment_dependencies,
                    ],
                    analysis_bundle_digest=analysis_digest,
                    limitations=[
                        f"AXIS_ADMISSION:{row['admission_status']}",
                        *assessment_limitations,
                    ],
                    prior_revision=latest_associations.get(
                        f"provenance:event-to-axis:{component}:{row['axis_id']}"
                    ),
                )
            )
    all_dependencies = sorted(
        {
            dependency
            for item in [*nodes, *associations]
            for dependency in item["dependency_group_ids"]
        }
    )
    delta = build_graph_delta(
        {
            "schema_version": "V3_1_GRAPH_DELTA",
            "delta_id": f"v32-public-market-cycle-{cycle_index:04d}",
            "graph_id": graph["graph_id"],
            "base_graph_revision": graph["revision"],
            "base_graph_digest": graph["graph_digest"],
            "revision": graph["revision"] + 1,
            "occurred_at": created_at,
            "available_at": available_at,
            "node_revisions": nodes,
            "association_revisions": associations,
            "dependency_group_ids": all_dependencies,
            "reason": "PUBLIC_MARKET_ANALYSIS_BUNDLE_TYPED_PROJECTION",
        },
        decision_at=available_at,
        prior_graph=graph,
    )
    projected = apply_graph_delta(graph, delta, decision_at=available_at)
    verify_market_knowledge_graph(projected, decision_at=available_at)
    return (
        projected,
        delta,
        sorted(event_ids),
        sorted(datum_ids),
        sorted(axis_ids),
        sorted(row["association_id"] for row in associations),
        all_dependencies,
    )


def build_v32_public_market_graph_projection_v1(
    analysis_bundle: Mapping[str, Any],
    *,
    previous_projection: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    (
        graph,
        delta,
        event_ids,
        datum_ids,
        axis_ids,
        association_ids,
        dependencies,
    ) = _projection_parts(analysis_bundle, previous_projection)
    native_axes, proxy_axes, derived_axes, unknown_axes = _axis_coverage_sets(
        analysis_bundle["axis_source_evidence"]
    )
    axis_registry_digest = _verified_axis_registry_digest()
    return self_digest(
        {
            "schema_id": GRAPH_PROJECTION_SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "run_id": analysis_bundle["run_id"],
            "cycle_index": analysis_bundle["cycle_index"],
            "market_as_of": analysis_bundle["as_of"],
            "available_at": analysis_bundle["available_at"],
            "analysis_bundle_digest": analysis_bundle[ANALYSIS_BUNDLE_DIGEST_FIELD],
            "axis_source_registry_digest": axis_registry_digest,
            "previous_graph_projection_digest": (
                None
                if previous_projection is None
                else previous_projection[GRAPH_PROJECTION_DIGEST_FIELD]
            ),
            "graph_delta": delta,
            "graph_delta_digest": delta["graph_delta_digest"],
            "knowledge_graph": graph,
            "knowledge_graph_digest": graph["graph_digest"],
            "knowledge_graph_revision": graph["revision"],
            "source_event_node_ids": event_ids,
            "datum_node_ids": datum_ids,
            "axis_node_ids": axis_ids,
            "provenance_association_ids": association_ids,
            "dependency_group_ids": dependencies,
            "native_axis_ids": native_axes,
            "proxy_axis_ids": proxy_axes,
            "derived_axis_ids": derived_axes,
            "unknown_axis_ids": unknown_axes,
            "twelve_axes_native": native_axes
            == sorted(V31_NATIVE_SENTIMENT_AXES),
            "unknown_retained": bool(unknown_axes),
            "other_retained": "market-axis:OTHER" in axis_ids,
            "causal_claim": "NONE_PROVENANCE_ASSOCIATIONS_ONLY",
            "source_scope": SOURCE_SCOPE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
            "account_data_accessed": False,
            "order_data_accessed": False,
        },
        GRAPH_PROJECTION_DIGEST_FIELD,
    )


def verify_v32_public_market_graph_projection_v1(
    document: Mapping[str, Any],
    *,
    analysis_bundle: Mapping[str, Any],
    previous_projection: Mapping[str, Any] | None = None,
) -> str:
    if not isinstance(document, Mapping) or set(document) != _PROJECTION_FIELDS:
        raise V32PublicMarketGraphProjectionError("V32_GRAPH_PROJECTION_SCHEMA_INVALID")
    try:
        supplied = verify_self_digest(document, GRAPH_PROJECTION_DIGEST_FIELD)
        rebuilt = build_v32_public_market_graph_projection_v1(
            analysis_bundle, previous_projection=previous_projection
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, V32PublicMarketGraphProjectionError):
            raise
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_PROJECTION_INVALID"
        ) from exc
    if dict(document) != rebuilt or supplied != rebuilt[GRAPH_PROJECTION_DIGEST_FIELD]:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_PROJECTION_RECONSTRUCTION_MISMATCH"
        )
    return supplied


def build_v32_verified_graph_dependency_registry_v1(
    *,
    graph_projection: Mapping[str, Any],
    analysis_bundle: Mapping[str, Any],
    decision_time: str,
    previous_projection: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    projection_digest = verify_v32_public_market_graph_projection_v1(
        graph_projection,
        analysis_bundle=analysis_bundle,
        previous_projection=previous_projection,
    )
    decision = _moment(decision_time, "V32_GRAPH_REGISTRY_TIME_INVALID")
    if decision < _moment(
        graph_projection["available_at"], "V32_GRAPH_REGISTRY_TIME_INVALID"
    ):
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_FUTURE_PROJECTION_FORBIDDEN"
        )
    evidence_dependency_closure = _build_evidence_dependency_closure(
        graph_projection["knowledge_graph"]
    )
    closure_members = sorted(
        {
            dependency
            for row in evidence_dependency_closure
            for dependency in row["dependency_group_ids"]
        }
    )
    if closure_members != graph_projection["dependency_group_ids"]:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_EVIDENCE_CLOSURE_INCOMPLETE"
        )
    return self_digest(
        {
            "schema_id": GRAPH_REGISTRY_SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "run_id": graph_projection["run_id"],
            "cycle_index": graph_projection["cycle_index"],
            "as_of": decision_time,
            "members": list(graph_projection["dependency_group_ids"]),
            "evidence_dependency_policy": dict(
                _EVIDENCE_DEPENDENCY_POLICY
            ),
            "evidence_dependency_closure": evidence_dependency_closure,
            "upstream_schema_id": GRAPH_PROJECTION_SCHEMA_ID,
            "upstream_digest_field": GRAPH_PROJECTION_DIGEST_FIELD,
            "upstream_semantic_digest": projection_digest,
            "full_verification_receipt_digest": projection_digest,
            "source_scope": SOURCE_SCOPE,
            "external_execution_authority": EXTERNAL_EXECUTION_AUTHORITY,
            "executable": False,
        },
        GRAPH_REGISTRY_DIGEST_FIELD,
    )


def verify_v32_verified_graph_dependency_registry_v1(
    document: Mapping[str, Any],
    *,
    graph_projection: Mapping[str, Any],
    analysis_bundle: Mapping[str, Any],
    previous_projection: Mapping[str, Any] | None = None,
) -> str:
    if not isinstance(document, Mapping) or set(document) != _REGISTRY_FIELDS:
        raise V32PublicMarketGraphProjectionError("V32_GRAPH_REGISTRY_SCHEMA_INVALID")
    closure = document.get("evidence_dependency_closure")
    if (
        document.get("evidence_dependency_policy")
        != _EVIDENCE_DEPENDENCY_POLICY
        or not isinstance(closure, list)
        or not closure
        or any(
            not isinstance(row, Mapping)
            or not isinstance(row.get("evidence_digest"), str)
            for row in closure
        )
        or [row.get("evidence_digest") for row in closure]
        != sorted(
            {row.get("evidence_digest") for row in closure}
        )
    ):
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_EVIDENCE_CLOSURE_INVALID"
        )
    try:
        for row in closure:
            if (
                not isinstance(row, Mapping)
                or set(row) != _EVIDENCE_DEPENDENCY_CLOSURE_FIELDS
                or row.get("schema_id")
                != EVIDENCE_DEPENDENCY_CLOSURE_SCHEMA_ID
                or row.get("schema_version") != SCHEMA_VERSION
                or not isinstance(row.get("evidence_digest"), str)
                or len(row["evidence_digest"]) != 64
                or any(
                    character not in "0123456789abcdef"
                    for character in row["evidence_digest"]
                )
            ):
                raise V32PublicMarketGraphProjectionError(
                    "V32_GRAPH_REGISTRY_EVIDENCE_CLOSURE_INVALID"
                )
            for field, allow_empty in (
                ("evidence_refs", False),
                ("node_ids", False),
                ("association_ids", True),
                ("dependency_group_ids", False),
            ):
                values = row.get(field)
                if (
                    not isinstance(values, list)
                    or (not allow_empty and not values)
                    or values != sorted(set(values))
                    or any(not isinstance(value, str) or not value for value in values)
                ):
                    raise V32PublicMarketGraphProjectionError(
                        "V32_GRAPH_REGISTRY_EVIDENCE_CLOSURE_INVALID"
                    )
            verify_self_digest(
                row, EVIDENCE_DEPENDENCY_CLOSURE_DIGEST_FIELD
            )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, V32PublicMarketGraphProjectionError):
            raise
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_EVIDENCE_CLOSURE_INVALID"
        ) from exc
    try:
        supplied = verify_self_digest(document, GRAPH_REGISTRY_DIGEST_FIELD)
        rebuilt = build_v32_verified_graph_dependency_registry_v1(
            graph_projection=graph_projection,
            analysis_bundle=analysis_bundle,
            decision_time=document["as_of"],
            previous_projection=previous_projection,
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, V32PublicMarketGraphProjectionError):
            raise
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_INVALID"
        ) from exc
    if dict(document) != rebuilt or supplied != rebuilt[GRAPH_REGISTRY_DIGEST_FIELD]:
        raise V32PublicMarketGraphProjectionError(
            "V32_GRAPH_REGISTRY_RECONSTRUCTION_MISMATCH"
        )
    return supplied


__all__ = [
    "GRAPH_PROJECTION_DIGEST_FIELD",
    "GRAPH_PROJECTION_SCHEMA_ID",
    "GRAPH_REGISTRY_DIGEST_FIELD",
    "GRAPH_REGISTRY_SCHEMA_ID",
    "V32PublicMarketGraphProjectionError",
    "build_v32_public_market_graph_projection_v1",
    "build_v32_verified_graph_dependency_registry_v1",
    "verify_v32_public_market_graph_projection_v1",
    "verify_v32_verified_graph_dependency_registry_v1",
]
