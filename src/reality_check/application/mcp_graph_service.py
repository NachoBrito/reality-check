"""Read-only deterministic Knowledge Graph MCP tool service and in-process MCP client."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from reality_check.application.ports import EmbeddingProvider, GraphReadRepository
from reality_check.domain.assessment import (
    MAX_CONTEXT_EDGES,
    MAX_CONTEXT_NODES,
    GraphEvidence,
)
from reality_check.domain.enums import (
    EdgeType,
    GraphPlane,
    LifecycleStatus,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.mcp import (
    BUILTIN_KG_SERVER_ID,
    DEFAULT_MCP_SEARCH_LIMIT,
    MAX_MCP_NODE_NEIGHBORS,
    MAX_MCP_SEARCH_LIMIT,
    MAX_MCP_TRAVERSAL_HOPS,
    MAX_MCP_TRAVERSAL_SEEDS,
    AliasResolveRequest,
    AliasResolveResult,
    GraphSearchHit,
    GraphSearchRequest,
    GraphSearchResult,
    McpToolCallResult,
    McpToolDefinition,
    NeighborhoodRequest,
    NeighborhoodResult,
    NodeDetailRequest,
    NodeDetailResult,
)
from reality_check.domain.nodes import Endpoint, GraphNode, Service
from reality_check.domain.query import TraversalQuery
from reality_check.domain.retrieval import bound_subgraph, rank_lexical_query
from reality_check.domain.snapshot import (
    GraphSnapshotSummary,
    SnapshotEdge,
    SnapshotNode,
    build_knowledge_graph_snapshot,
    project_edge,
    project_node,
)
from reality_check.domain.validation import rank_embeddings

TOOL_GET_OVERVIEW = "kg_get_overview"
TOOL_SEARCH_NODES = "kg_search_nodes"
TOOL_RESOLVE_ALIAS = "kg_resolve_alias"
TOOL_GET_NODE = "kg_get_node"
TOOL_TRAVERSE_NEIGHBORHOOD = "kg_traverse_neighborhood"

_VECTOR_MIN_SCORE = 0.25
_DOMAIN_SEED_FALLBACK_LIMIT = 3
_MULTI_HOP_THRESHOLD = 2
_TRACKED_ARTIFACT_TYPES: tuple[str, ...] = (
    NodeType.BUSINESS_RULE.value,
    NodeType.ENDPOINT.value,
    NodeType.SCHEMA_DTO.value,
    NodeType.UI_COMPONENT.value,
)

_TOOL_SCHEMAS: tuple[tuple[str, str, dict[str, object]], ...] = (
    (
        TOOL_GET_OVERVIEW,
        (
            "Return summary counts for the knowledge graph: total nodes, total edges, "
            "counts by node type, edge type, semantic plane, and verified and unverified "
            "cross-layer edges."
        ),
        {"type": "object", "properties": {}, "additionalProperties": False},
    ),
    (
        TOOL_SEARCH_NODES,
        (
            "Search knowledge graph nodes by lexical, alias, and vector similarity. "
            "This tool returns node summaries without edges. "
            "Search every named target first, then call kg_traverse_neighborhood once "
            "with all matching node IDs in one start_node_ids list, even when a "
            "description says unmapped."
        ),
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 500,
                    "description": (
                        "Plain name or keyword from the prompt without prefixes "
                        "such as entity:, for example Order or Product."
                    ),
                },
                "node_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": [nt.value for nt in NodeType]},
                    "uniqueItems": True,
                    "maxItems": len(NodeType),
                    "description": (
                        "Optional list of exact NodeType values. "
                        "Omit this field to search all node types. "
                        "For cross-layer queries, omit node_types to return "
                        "DomainEntity seed IDs."
                    ),
                },
                "include_deprecated": {
                    "type": "boolean",
                    "default": True,
                    "description": (
                        "Include deprecated services and endpoints when true. "
                        "Set to false to exclude deprecated nodes."
                    ),
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_MCP_SEARCH_LIMIT,
                    "default": DEFAULT_MCP_SEARCH_LIMIT,
                    "description": "Maximum number of hits to return.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    ),
    (
        TOOL_RESOLVE_ALIAS,
        (
            "Resolve an informal business alias to canonical DomainEntity summaries only. "
            "Call kg_traverse_neighborhood after alias resolution to inspect attributes, "
            "standard concepts, rules, endpoints, schemas, or UI components. "
            "Use kg_search_nodes for canonical entities or empty alias results."
        ),
        {
            "type": "object",
            "properties": {
                "term": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "description": "Informal business term or alias to resolve.",
                },
                "context": {
                    "type": "string",
                    "description": (
                        "If the prompt writes an uppercase acronym tag verbatim, "
                        "for example PRD, ERP, or CRM, pass that exact tag. "
                        "Otherwise, omit context. "
                        "Never pass generic words such as business, glossary, or entity."
                    ),
                },
            },
            "required": ["term"],
            "additionalProperties": False,
        },
    ),
    (
        TOOL_GET_NODE,
        (
            "Inspect one node by an exact node ID that the user supplies. "
            "This tool returns node properties and direct incident edges. "
            "Use kg_traverse_neighborhood instead of kg_get_node for cross-layer mapping."
        ),
        {
            "type": "object",
            "properties": {
                "node_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Exact node ID to inspect, for example entity:Order or "
                        "endpoint:Commerce Core API:cancelOrderLegacy."
                    ),
                }
            },
            "required": ["node_id"],
            "additionalProperties": False,
        },
    ),
    (
        TOOL_TRAVERSE_NEIGHBORHOOD,
        (
            "Traverse a bounded multi-hop neighborhood from exact seed node IDs. "
            "Returns nodes, directed edges with verified and confidence metadata, "
            "truncation status, and sorted evidence IDs."
        ),
        {
            "type": "object",
            "properties": {
                "start_node_ids": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                    "minItems": 1,
                    "maxItems": MAX_MCP_TRAVERSAL_SEEDS,
                    "description": (
                        "All exact seed node IDs for the prompt targets, for example "
                        "entity:Product. Search or resolve every target first, then pass "
                        "all seed IDs in one start_node_ids list."
                    ),
                },
                "edge_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": [et.value for et in EdgeType]},
                    "uniqueItems": True,
                    "maxItems": len(EdgeType),
                    "description": (
                        "Optional edge filter. Do not set this field for entity mapping "
                        "or cross-layer queries. Omit edge_types to return all connected "
                        "edge types. Set edge_types only if the user names one exact "
                        "edge type in ALL CAPS."
                    ),
                },
                "direction": {
                    "type": "string",
                    "enum": ["outgoing", "incoming", "both"],
                    "default": "both",
                    "description": (
                        "Traversal direction: outgoing, incoming, or both. "
                        "WRITES, READS, IMPLEMENTS, RENDERS, and APPLIES_TO edges point "
                        "into DomainEntity nodes. "
                        "Keep direction set to both for cross-layer queries."
                    ),
                },
                "max_hops": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_MCP_TRAVERSAL_HOPS,
                    "default": 1,
                    "description": "Maximum number of hops to traverse from seed nodes.",
                },
                "verified_only": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Set to true only if the user excludes inferred links. "
                        "Keep false when comparing verified and inferred links."
                    ),
                },
                "include_deprecated": {
                    "type": "boolean",
                    "default": True,
                    "description": (
                        "Keep true when the user asks which endpoints are deprecated "
                        "or inspects all endpoints. "
                        "Set to false only if the user excludes deprecated endpoints."
                    ),
                },
            },
            "required": ["start_node_ids"],
            "additionalProperties": False,
        },
    ),
)

KNOWN_KG_TOOL_NAMES: frozenset[str] = frozenset(name for name, _, _ in _TOOL_SCHEMAS)


def _is_deprecated(node: GraphNode) -> bool:
    return isinstance(node, (Service, Endpoint)) and node.status is LifecycleStatus.DEPRECATED


def encode_snapshot_node(node: SnapshotNode) -> dict[str, object]:
    encoded_props: dict[str, object] = {
        key: list(val) if isinstance(val, tuple) else val for key, val in node.properties
    }
    return {
        "id": node.id,
        "node_type": node.node_type.value,
        "plane": node.plane.value,
        "label": node.label,
        "has_embedding": node.has_embedding,
        "status": node.status.value if node.status is not None else None,
        "properties": encoded_props,
    }


def encode_snapshot_edge(edge: SnapshotEdge) -> dict[str, object]:
    return {
        "id": edge.id,
        "edge_type": edge.edge_type.value,
        "source": edge.source,
        "target": edge.target,
        "verified": edge.verified,
        "confidence": edge.confidence,
        "properties": dict(edge.properties),
    }


def _encode_evidence(evidence: GraphEvidence) -> dict[str, object]:
    return {"node_ids": list(evidence.node_ids), "edge_ids": list(evidence.edge_ids)}


def _parse_json_object(arguments_json: str) -> dict[str, object]:
    try:
        decoded: object = json.loads(arguments_json) if arguments_json.strip() else {}
    except json.JSONDecodeError as exc:
        msg = f"Tool arguments must be valid JSON: {exc}"
        raise ValueError(msg) from exc
    if not isinstance(decoded, dict):
        msg = "Tool arguments must be a JSON object."
        raise TypeError(msg)
    return {str(k): v for k, v in decoded.items()}


def _reject_unknown_keys(args: dict[str, object], allowed: frozenset[str]) -> None:
    extra = sorted(set(args) - allowed)
    if extra:
        msg = f"Unexpected arguments: {', '.join(extra)}"
        raise ValueError(msg)


def _parse_string_list(raw: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        msg = f"Field '{field_name}' must be an array of strings."
        raise ValueError(msg)
    return tuple(item.strip() for item in raw)


def _parse_node_types(raw: object) -> tuple[NodeType, ...]:
    if raw is None:
        return ()
    names = _parse_string_list(raw, "node_types")
    try:
        return tuple(NodeType(name) for name in names)
    except ValueError as exc:
        msg = f"Invalid node_types value: {exc}"
        raise ValueError(msg) from exc


def _parse_edge_types(raw: object) -> tuple[EdgeType, ...]:
    if raw is None:
        return ()
    names = _parse_string_list(raw, "edge_types")
    try:
        return tuple(EdgeType(name) for name in names)
    except ValueError as exc:
        msg = f"Invalid edge_types value: {exc}"
        raise ValueError(msg) from exc


def _parse_bool(raw: object, field_name: str, default: bool) -> bool:
    if raw is None:
        return default
    if not isinstance(raw, bool):
        msg = f"Field '{field_name}' must be a boolean."
        raise TypeError(msg)
    return raw


def _parse_int(raw: object, field_name: str, default: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        msg = f"Field '{field_name}' must be an integer."
        raise TypeError(msg)
    return raw


def _require_str(raw: object, field_name: str) -> str:
    if not isinstance(raw, str):
        msg = f"Field '{field_name}' must be a string."
        raise TypeError(msg)
    return raw


def _build_search_next_step(
    *,
    has_hits: bool,
    matching_domain_entities: list[str],
) -> str:
    if has_hits:
        parts = [
            "This search covers only this query and omits graph edges. "
            "Node descriptions can be stale. "
            "It never proves another unsearched target from the prompt is absent. "
            "If the prompt names other entities or artifacts, call kg_search_nodes "
            "for each one first. "
            "After you search all targets, call kg_traverse_neighborhood once with "
            "all matching node IDs in one start_node_ids list."
        ]
    else:
        parts = [
            "This search covers only this query and never proves another unsearched "
            "target is absent. "
            "If the prompt names other entities or artifacts, call kg_search_nodes "
            "for each one."
        ]
    if matching_domain_entities:
        parts.append(
            f"The node_types filter excluded DomainEntity IDs {matching_domain_entities}, "
            "so seed kg_traverse_neighborhood with them."
        )
    return " ".join(parts)


def _build_resolve_alias_match_next_step(resolved_ids: list[str]) -> str:
    return (
        "This result returns only the canonical entity summary and zero "
        "standard concepts, such as Schema.org, attributes, rules, "
        "endpoints, schemas, or UI components. "
        "Never infer attributes or UI components from an entity description. "
        "Report the exact confidence decimal for every alias match in your final answer. "
        "If the user asked for any related concepts or artifacts, do not answer yet. "
        f"Pass {resolved_ids} and all resolved entity IDs from other alias calls "
        "together in one start_node_ids list to kg_traverse_neighborhood. "
        "If the user asked solely for the canonical entity, stop here."
    )


@dataclass(frozen=True)
class _TraverseHints:
    missing_seeds: tuple[str, ...]
    inferred_edges: tuple[dict[str, object], ...]
    returned_attributes: tuple[str, ...]
    excluded_edge_types: tuple[str, ...]
    absent_artifact_types: tuple[str, ...]
    unexpanded_domain_entities: tuple[str, ...]
    unmapped_technical_seeds: tuple[str, ...]


def _is_unfiltered_traverse(req: NeighborhoodRequest) -> bool:
    return (
        not req.edge_types
        and req.direction is TraversalDirection.BOTH
        and req.include_deprecated
        and not req.verified_only
    )


def _build_traverse_filter_hints(
    req: NeighborhoodRequest,
    hints: _TraverseHints,
) -> list[str]:
    parts: list[str] = []
    if hints.excluded_edge_types:
        parts.append(
            f"The edge_types filter excluded connected edge types "
            f"{list(hints.excluded_edge_types)}. "
            "To map attributes, rules, UI components, or cross-layer links, "
            "call kg_traverse_neighborhood again and omit edge_types."
        )
    if not req.include_deprecated:
        parts.append(
            "Deprecated endpoints were excluded because include_deprecated is false. "
            "Keep this result if the user excluded deprecated endpoints. "
            "If the user asked which endpoints are deprecated, call "
            "kg_traverse_neighborhood with include_deprecated set to true."
        )
    if req.verified_only:
        parts.append(
            "Inferred links (verified=false) stayed excluded because verified_only is true. "
            "If the user excludes inferred links, keep this result."
        )
        if not hints.excluded_edge_types:
            parts.append("Do not repeat this call.")
    if _is_unfiltered_traverse(req):
        parts.append(
            "All edge types for these seeds are included. "
            "Do not repeat this call. "
            "Any artifact type absent from returned_node_types does not exist "
            "for these seeds."
        )
    if hints.absent_artifact_types:
        parts.append(
            f"Zero artifacts exist for these seeds in absent_artifact_types: "
            f"{list(hints.absent_artifact_types)}. "
            "Do not suggest further searches or write example paths for those types."
        )
    return parts


def _build_traverse_content_hints(hints: _TraverseHints) -> list[str]:
    parts: list[str] = []
    if hints.inferred_edges:
        inferred_sources = [str(edge["source"]) for edge in hints.inferred_edges]
        parts.append(
            f"Inferred links returned: {inferred_sources}. "
            "Report every entry in inferred_edges separately as inferred "
            "with its exact confidence decimal. "
            "Do not omit inferred links from your answer."
        )
    if hints.returned_attributes:
        parts.append(
            "Report all returned_attributes alongside relationships and "
            "standard concepts, even when zero technical artifacts exist."
        )
    if hints.unexpanded_domain_entities:
        parts.append(
            f"Unexpanded non-seed entities: {list(hints.unexpanded_domain_entities)}. "
            "Their attributes and UI components are incomplete. "
            "To inspect them, include those entity IDs in start_node_ids."
        )
    if hints.unmapped_technical_seeds:
        parts.append(
            f"Technical seeds with zero DomainEntity links: "
            f"{list(hints.unmapped_technical_seeds)}. "
            "Report them as unmapped to any DomainEntity. "
            "Do not link them to another seed's DomainEntity through a Service or EXPOSES edge."
        )
    return parts


def _build_traverse_next_step(
    req: NeighborhoodRequest,
    hints: _TraverseHints,
) -> str:
    if hints.missing_seeds:
        return (
            f"Seed node IDs not found in the graph: {list(hints.missing_seeds)}. "
            "Never guess node IDs. "
            "Call kg_search_nodes for each missing target to get its exact node ID, "
            "then call kg_traverse_neighborhood with all valid seed IDs."
        )
    parts: list[str] = [
        "This neighborhood covers only the listed seed_node_ids. "
        "It never proves an unsearched target from the prompt is absent. "
        "If any named entity or artifact remains unsearched, call "
        "kg_search_nodes for it first. "
        "If seed_node_ids omits another resolved entity, call kg_traverse_neighborhood "
        "with all resolved entity IDs in start_node_ids, not its summary description."
    ]
    parts.extend(_build_traverse_filter_hints(req, hints))
    parts.extend(_build_traverse_content_hints(hints))
    parts.append(
        "Never write example or hypothetical URL paths, endpoints, "
        "schemas, rules, or UI components for absent artifact types."
    )
    parts.append("Otherwise, answer from these results.")
    return " ".join(parts)


def _collect_inferred_edges(result: NeighborhoodResult) -> tuple[dict[str, object], ...]:
    return tuple(
        {
            "id": edge.id,
            "edge_type": edge.edge_type.value,
            "source": edge.source,
            "target": edge.target,
            "confidence": edge.confidence,
        }
        for edge in result.edges
        if edge.verified is False
    )


def _collect_absent_artifact_types(
    req: NeighborhoodRequest,
    result: NeighborhoodResult,
    missing_seeds: tuple[str, ...],
) -> tuple[str, ...]:
    if missing_seeds or not _is_unfiltered_traverse(req):
        return ()
    returned_types = {node.node_type.value for node in result.nodes}
    return tuple(atype for atype in _TRACKED_ARTIFACT_TYPES if atype not in returned_types)


def _collect_unexpanded_domain_entities(
    req: NeighborhoodRequest,
    result: NeighborhoodResult,
) -> tuple[str, ...]:
    if req.max_hops < _MULTI_HOP_THRESHOLD:
        return ()
    seed_set = set(req.start_node_ids)
    return tuple(
        sorted(
            node.id
            for node in result.nodes
            if node.node_type is NodeType.DOMAIN_ENTITY and node.id not in seed_set
        )
    )


def _collect_unmapped_technical_seeds(
    req: NeighborhoodRequest,
    result: NeighborhoodResult,
    missing_seeds: tuple[str, ...],
) -> tuple[str, ...]:
    if missing_seeds or not _is_unfiltered_traverse(req):
        return ()
    seed_set = set(req.start_node_ids)
    domain_entity_ids = {
        node.id for node in result.nodes if node.node_type is NodeType.DOMAIN_ENTITY
    }
    mapped_seeds: set[str] = set()
    for edge in result.edges:
        if edge.source in seed_set and edge.target in domain_entity_ids:
            mapped_seeds.add(edge.source)
        elif edge.target in seed_set and edge.source in domain_entity_ids:
            mapped_seeds.add(edge.target)
    return tuple(
        sorted(
            node.id
            for node in result.nodes
            if node.id in seed_set
            and node.plane is GraphPlane.TECHNICAL
            and node.id not in mapped_seeds
        )
    )


def _attach_optional_traverse_fields(
    payload: dict[str, object],
    hints: _TraverseHints,
) -> None:
    optional_fields: tuple[tuple[str, Sequence[object]], ...] = (
        ("missing_seed_node_ids", hints.missing_seeds),
        ("inferred_edges", hints.inferred_edges),
        ("returned_attributes", hints.returned_attributes),
        ("excluded_edge_types", hints.excluded_edge_types),
        ("absent_artifact_types", hints.absent_artifact_types),
        ("unexpanded_domain_entities", hints.unexpanded_domain_entities),
        ("unmapped_technical_seeds", hints.unmapped_technical_seeds),
    )
    for key, values in optional_fields:
        if values:
            payload[key] = list(values)


class KnowledgeGraphMcpService:
    """Deterministic read-only Knowledge Graph MCP tool catalog and executor."""

    def __init__(
        self,
        repository: GraphReadRepository,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self._repository = repository
        self._embedder = embedding_provider

    def list_tools(self) -> tuple[McpToolDefinition, ...]:
        return tuple(
            McpToolDefinition(
                server_id=BUILTIN_KG_SERVER_ID,
                raw_name=name,
                qualified_name=name,
                description=description,
                input_schema_json=json.dumps(schema, sort_keys=True),
            )
            for name, description, schema in _TOOL_SCHEMAS
        )

    def get_overview(self) -> GraphSnapshotSummary:
        nodes, edges = self._repository.load_all_nodes_and_edges()
        return build_knowledge_graph_snapshot(nodes, edges).summary

    def search_nodes(self, request: GraphSearchRequest) -> GraphSearchResult:
        all_nodes, _ = self._repository.load_all_nodes_and_edges()
        allowed_types = set(request.node_types)
        filtered = tuple(
            node
            for node in all_nodes
            if (not allowed_types or node.node_type in allowed_types)
            and (request.include_deprecated or not _is_deprecated(node))
        )
        node_map = {node.node_id: node for node in filtered}
        lexical_ranked = rank_lexical_query(request.query, filtered, max_results=len(filtered))
        lexical_scores = dict(lexical_ranked)
        vector_scores = self._vector_scores(request, allowed_types)

        combined: list[tuple[float, str, str]] = []
        for nid in sorted(set(lexical_scores) | set(vector_scores)):
            if nid not in node_map:
                continue
            lex = lexical_scores.get(nid)
            vec = vector_scores.get(nid)
            if lex is not None and vec is not None:
                combined.append((lex + vec, "hybrid", nid))
            elif lex is not None:
                combined.append((lex, "lexical", nid))
            elif vec is not None:
                combined.append((vec, "vector", nid))

        combined.sort(key=lambda item: (-item[0], item[2]))
        top_items = combined[: request.limit]
        hits = tuple(
            GraphSearchHit(
                node=project_node(node_map[nid]),
                score=round(score, 4),
                match_source=source,
            )
            for score, source, nid in top_items
        )
        evidence = GraphEvidence(node_ids=tuple(sorted(hit.node.id for hit in hits)))
        return GraphSearchResult(hits=hits, evidence=evidence, total_candidates=len(combined))

    def _vector_scores(
        self,
        request: GraphSearchRequest,
        allowed_types: set[NodeType],
    ) -> dict[str, float]:
        if self._embedder is None:
            return {}
        stored = self._repository.load_embeddings(
            tuple(sorted(allowed_types, key=lambda nt: nt.value)),
            include_deprecated=request.include_deprecated,
        )
        if not stored:
            return {}
        try:
            vectors = self._embedder.embed_texts((request.query,))
        except Exception:  # noqa: BLE001 - graceful fallback to deterministic lexical search
            return {}
        if not vectors:
            return {}
        matches = rank_embeddings(
            query_vector=vectors[0],
            stored=stored,
            top_k=request.limit,
            min_score=_VECTOR_MIN_SCORE,
        )
        return {match.node_id: match.score for match in matches}

    def resolve_alias(self, request: AliasResolveRequest) -> AliasResolveResult:
        matches = self._repository.find_aliases(request.term.strip(), context=request.context)
        evidence_ids = sorted(
            {nid for match in matches for nid in (match.alias.node_id, match.entity.node_id)}
        )
        return AliasResolveResult(
            matches=matches,
            evidence=GraphEvidence(node_ids=tuple(evidence_ids)),
        )

    def get_node(self, request: NodeDetailRequest) -> NodeDetailResult | None:
        target = self._repository.get_node(request.node_id.strip())
        if target is None:
            return None
        traversal = self._repository.traverse(
            TraversalQuery(
                start_node_ids=(target.node_id,),
                direction=TraversalDirection.BOTH,
                max_hops=1,
                verified_only=False,
                include_deprecated=True,
            )
        )
        all_edges = sorted(traversal.edges, key=lambda edge: edge.edge_id)
        truncated = len(all_edges) > MAX_MCP_NODE_NEIGHBORS
        kept_edges = tuple(all_edges[:MAX_MCP_NODE_NEIGHBORS])
        connected_ids = {
            nid
            for edge in kept_edges
            for nid in (edge.source_id, edge.target_id)
            if nid != target.node_id
        }
        node_map = {node.node_id: node for node in traversal.nodes}
        neighbors = tuple(
            project_node(node_map[nid]) for nid in sorted(connected_ids) if nid in node_map
        )
        evidence_nodes = tuple(sorted({target.node_id, *(n.id for n in neighbors)}))
        evidence_edges = tuple(sorted(edge.edge_id for edge in kept_edges))
        return NodeDetailResult(
            node=project_node(target),
            incident_edges=tuple(project_edge(edge) for edge in kept_edges),
            neighbor_nodes=neighbors,
            evidence=GraphEvidence(node_ids=evidence_nodes, edge_ids=evidence_edges),
            truncated=truncated,
        )

    def traverse_neighborhood(self, request: NeighborhoodRequest) -> NeighborhoodResult:
        traversal = self._repository.traverse(
            TraversalQuery(
                start_node_ids=request.start_node_ids,
                edge_types=request.edge_types,
                direction=request.direction,
                max_hops=request.max_hops,
                verified_only=request.verified_only,
                include_deprecated=request.include_deprecated,
            )
        )
        bounded = bound_subgraph(
            seed_ids=request.start_node_ids,
            nodes=traversal.nodes,
            edges=traversal.edges,
            max_nodes=MAX_CONTEXT_NODES,
            max_edges=MAX_CONTEXT_EDGES,
        )
        return NeighborhoodResult(
            seed_node_ids=bounded.seed_node_ids,
            nodes=tuple(project_node(node) for node in bounded.nodes),
            edges=tuple(project_edge(edge) for edge in bounded.edges),
            evidence=bounded.evidence,
            truncated=bounded.truncated,
        )

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
    ) -> McpToolCallResult:
        """Validate JSON arguments and execute one read-only Knowledge Graph MCP tool."""
        try:
            args = _parse_json_object(arguments_json)
            payload, evidence = self._dispatch(tool_name, args)
        except (ValueError, TypeError) as exc:
            return McpToolCallResult(
                call_id=call_id,
                tool_name=tool_name,
                content_text=str(exc),
                is_error=True,
            )
        return McpToolCallResult(
            call_id=call_id,
            tool_name=tool_name,
            content_text=json.dumps(payload, sort_keys=False),
            is_error=False,
            evidence=evidence,
        )

    def _dispatch(
        self,
        tool_name: str,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        if tool_name == TOOL_GET_OVERVIEW:
            return self._exec_get_overview(args)
        if tool_name == TOOL_SEARCH_NODES:
            return self._exec_search_nodes(args)
        if tool_name == TOOL_RESOLVE_ALIAS:
            return self._exec_resolve_alias(args)
        if tool_name == TOOL_GET_NODE:
            return self._exec_get_node(args)
        if tool_name == TOOL_TRAVERSE_NEIGHBORHOOD:
            return self._exec_traverse(args)
        msg = f"Unknown Knowledge Graph MCP tool '{tool_name}'."
        raise ValueError(msg)

    def _exec_get_overview(
        self,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        _reject_unknown_keys(args, frozenset())
        summary = self.get_overview()
        evidence = GraphEvidence()
        return (
            {
                "summary": {
                    "total_nodes": summary.total_nodes,
                    "total_edges": summary.total_edges,
                    "nodes_by_type": {nt.value: c for nt, c in summary.nodes_by_type},
                    "edges_by_type": {et.value: c for et, c in summary.edges_by_type},
                    "nodes_by_plane": {
                        "domain": summary.nodes_by_plane.domain,
                        "technical": summary.nodes_by_plane.technical,
                    },
                    "cross_layer_edges": {
                        "verified": summary.cross_layer_edges.verified,
                        "unverified": summary.cross_layer_edges.unverified,
                    },
                },
                "evidence": _encode_evidence(evidence),
            },
            evidence,
        )

    def _find_excluded_domain_entities(self, req: GraphSearchRequest) -> list[str]:
        if not req.node_types or NodeType.DOMAIN_ENTITY in req.node_types:
            return []
        domain_result = self.search_nodes(
            GraphSearchRequest(
                query=req.query,
                node_types=(NodeType.DOMAIN_ENTITY,),
                include_deprecated=req.include_deprecated,
                limit=_DOMAIN_SEED_FALLBACK_LIMIT,
            )
        )
        return sorted(hit.node.id for hit in domain_result.hits)

    def _exec_search_nodes(
        self,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        _reject_unknown_keys(
            args,
            frozenset({"query", "node_types", "include_deprecated", "limit"}),
        )
        raw_query = _require_str(args.get("query"), "query")
        req = GraphSearchRequest(
            query=raw_query,
            node_types=_parse_node_types(args.get("node_types")),
            include_deprecated=_parse_bool(
                args.get("include_deprecated"), "include_deprecated", True
            ),
            limit=_parse_int(args.get("limit"), "limit", DEFAULT_MCP_SEARCH_LIMIT),
        )
        result = self.search_nodes(req)
        matching_domain_entities = self._find_excluded_domain_entities(req)
        payload: dict[str, object] = {
            "hits": [
                {
                    "node": encode_snapshot_node(hit.node),
                    "score": hit.score,
                    "match_source": hit.match_source,
                }
                for hit in result.hits
            ],
            "total_candidates": result.total_candidates,
            "evidence": _encode_evidence(result.evidence),
        }
        if matching_domain_entities:
            payload["matching_domain_entities"] = matching_domain_entities
        if result.hits:
            payload["edges_included"] = False
        payload["next_step"] = _build_search_next_step(
            has_hits=bool(result.hits),
            matching_domain_entities=matching_domain_entities,
        )
        return payload, result.evidence

    def _exec_resolve_alias(
        self,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        _reject_unknown_keys(args, frozenset({"term", "context"}))
        raw_term = _require_str(args.get("term"), "term")
        raw_context = args.get("context")
        if raw_context is not None and not isinstance(raw_context, str):
            msg = "Field 'context' must be a string."
            raise TypeError(msg)
        normalized_context = raw_context.strip() or None if isinstance(raw_context, str) else None
        req = AliasResolveRequest(term=raw_term, context=normalized_context)
        result = self.resolve_alias(req)
        unmatched_context: str | None = None
        if not result.matches and normalized_context is not None:
            fallback = self.resolve_alias(AliasResolveRequest(term=raw_term, context=None))
            if fallback.matches:
                result = fallback
                unmatched_context = normalized_context
        payload: dict[str, object] = {
            "matches": [
                {
                    "alias": encode_snapshot_node(project_node(match.alias)),
                    "entity": encode_snapshot_node(project_node(match.entity)),
                    "confidence": match.confidence,
                }
                for match in result.matches
            ],
            "evidence": _encode_evidence(result.evidence),
        }
        if unmatched_context is not None:
            payload["context_filter_unmatched"] = unmatched_context
        if result.matches:
            resolved_ids = sorted({match.entity.node_id for match in result.matches})
            payload["edges_included"] = False
            payload["next_step"] = _build_resolve_alias_match_next_step(resolved_ids)
        else:
            payload["next_step"] = (
                "Zero aliases matched this term. "
                "If you did not already search this term in this turn, call "
                "kg_search_nodes before you report it as absent. "
                "Do not repeat a search that already ran in this turn."
            )
        return payload, result.evidence

    def _exec_get_node(
        self,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        _reject_unknown_keys(args, frozenset({"node_id"}))
        raw_node_id = _require_str(args.get("node_id"), "node_id")
        req = NodeDetailRequest(node_id=raw_node_id)
        result = self.get_node(req)
        if result is None:
            msg = f"Node '{req.node_id}' not found."
            raise ValueError(msg)
        return (
            {
                "node": encode_snapshot_node(result.node),
                "incident_edges": [encode_snapshot_edge(edge) for edge in result.incident_edges],
                "neighbor_nodes": [encode_snapshot_node(node) for node in result.neighbor_nodes],
                "truncated": result.truncated,
                "evidence": _encode_evidence(result.evidence),
            },
            result.evidence,
        )

    def _find_excluded_edge_types(
        self,
        req: NeighborhoodRequest,
        result: NeighborhoodResult,
    ) -> list[str]:
        if not req.edge_types:
            return []
        unfiltered = self.traverse_neighborhood(
            NeighborhoodRequest(
                start_node_ids=req.start_node_ids,
                edge_types=(),
                direction=req.direction,
                max_hops=req.max_hops,
                verified_only=req.verified_only,
                include_deprecated=req.include_deprecated,
            )
        )
        returned_edge_types = {edge.edge_type.value for edge in result.edges}
        unfiltered_edge_types = {edge.edge_type.value for edge in unfiltered.edges}
        return sorted(unfiltered_edge_types - returned_edge_types)

    def _compute_traverse_hints(
        self,
        req: NeighborhoodRequest,
        result: NeighborhoodResult,
    ) -> _TraverseHints:
        returned_node_ids = {node.id for node in result.nodes}
        missing_seeds = tuple(sid for sid in req.start_node_ids if sid not in returned_node_ids)
        returned_attributes = tuple(
            sorted({node.label for node in result.nodes if node.node_type is NodeType.ATTRIBUTE})
        )
        return _TraverseHints(
            missing_seeds=missing_seeds,
            inferred_edges=_collect_inferred_edges(result),
            returned_attributes=returned_attributes,
            excluded_edge_types=tuple(self._find_excluded_edge_types(req, result)),
            absent_artifact_types=_collect_absent_artifact_types(req, result, missing_seeds),
            unexpanded_domain_entities=_collect_unexpanded_domain_entities(req, result),
            unmapped_technical_seeds=_collect_unmapped_technical_seeds(req, result, missing_seeds),
        )

    def _exec_traverse(
        self,
        args: dict[str, object],
    ) -> tuple[dict[str, object], GraphEvidence]:
        _reject_unknown_keys(
            args,
            frozenset(
                {
                    "start_node_ids",
                    "edge_types",
                    "direction",
                    "max_hops",
                    "verified_only",
                    "include_deprecated",
                }
            ),
        )
        raw_starts = _parse_string_list(args.get("start_node_ids"), "start_node_ids")
        raw_dir = _require_str(args.get("direction", TraversalDirection.BOTH.value), "direction")
        try:
            direction = TraversalDirection(raw_dir)
        except ValueError as exc:
            msg = f"Invalid direction '{raw_dir}'; expected outgoing, incoming, or both."
            raise ValueError(msg) from exc

        req = NeighborhoodRequest(
            start_node_ids=raw_starts,
            edge_types=_parse_edge_types(args.get("edge_types")),
            direction=direction,
            max_hops=_parse_int(args.get("max_hops"), "max_hops", 1),
            verified_only=_parse_bool(args.get("verified_only"), "verified_only", False),
            include_deprecated=_parse_bool(
                args.get("include_deprecated"), "include_deprecated", True
            ),
        )
        result = self.traverse_neighborhood(req)
        hints = self._compute_traverse_hints(req, result)
        payload: dict[str, object] = {
            "seed_node_ids": list(result.seed_node_ids),
            "nodes": [encode_snapshot_node(node) for node in result.nodes],
            "edges": [encode_snapshot_edge(edge) for edge in result.edges],
            "returned_node_types": sorted({node.node_type.value for node in result.nodes}),
            "truncated": result.truncated,
            "evidence": _encode_evidence(result.evidence),
            "next_step": _build_traverse_next_step(req, hints),
        }
        _attach_optional_traverse_fields(payload, hints)
        return payload, result.evidence


class InProcessKnowledgeGraphMcpClient:
    """In-process McpServerClient routing chat tool calls directly to KnowledgeGraphMcpService."""

    def __init__(self, service: KnowledgeGraphMcpService) -> None:
        self._service = service

    @property
    def server_id(self) -> str:
        return BUILTIN_KG_SERVER_ID

    def list_tools(self) -> tuple[McpToolDefinition, ...]:
        return self._service.list_tools()

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult:
        _ = timeout_seconds
        return self._service.call_tool(tool_name, arguments_json, call_id=call_id)
