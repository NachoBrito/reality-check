"""Immutable MCP domain models, tool request/response contracts, and deterministic naming."""

import math
import re
from dataclasses import dataclass, field

from reality_check.domain.assessment import GraphEvidence
from reality_check.domain.enums import EdgeType, NodeType, TraversalDirection
from reality_check.domain.query import AliasMatch
from reality_check.domain.snapshot import SnapshotEdge, SnapshotNode

MCP_PROTOCOL_VERSION = "2025-03-26"
BUILTIN_KG_SERVER_ID = "knowledge_graph"
MAX_MCP_SEARCH_LIMIT = 25
DEFAULT_MCP_SEARCH_LIMIT = 10
MAX_MCP_SEARCH_QUERY_CHARS = 500
MAX_MCP_ALIAS_TERM_CHARS = 200
MAX_MCP_TRAVERSAL_SEEDS = 8
MAX_MCP_TRAVERSAL_HOPS = 3
MAX_MCP_NODE_NEIGHBORS = 40
MAX_QUALIFIED_TOOL_NAME_LEN = 64

_SERVER_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
_QUALIFIED_TOOL_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_HTTP_URL_RE = re.compile(r"^https?://[^\s/]+(?:/[^\s]*)?$")
_VALID_MATCH_SOURCES: frozenset[str] = frozenset({"lexical", "vector", "hybrid"})


def _require_non_empty(value: str, field_name: str) -> None:
    if not value.strip():
        msg = f"{field_name} must not be empty"
        raise ValueError(msg)


def _require_positive_finite(value: float, field_name: str) -> None:
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0.0:
        msg = f"{field_name} must be a positive finite number"
        raise ValueError(msg)


def _sanitize_tool_identifier(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", raw.strip())
    if not cleaned:
        cleaned = "tool"
    return cleaned[:MAX_QUALIFIED_TOOL_NAME_LEN]


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """Validated configuration for an external Streamable HTTP MCP server."""

    server_id: str
    url: str
    headers: tuple[tuple[str, str], ...] = ()
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if not _SERVER_ID_RE.match(self.server_id):
            msg = f"Invalid MCP server_id '{self.server_id}'"
            raise ValueError(msg)
        if self.server_id == BUILTIN_KG_SERVER_ID:
            msg = f"MCP server_id '{BUILTIN_KG_SERVER_ID}' is reserved for the built-in server"
            raise ValueError(msg)
        if not _HTTP_URL_RE.match(self.url.strip()):
            msg = f"Invalid Streamable HTTP MCP url '{self.url}'; expected http(s)://host[:port]"
            raise ValueError(msg)
        for header_name, _ in self.headers:
            _require_non_empty(header_name, "McpServerConfig.headers key")
        header_keys = tuple(name for name, _ in self.headers)
        if header_keys != tuple(sorted(set(header_keys))):
            msg = "McpServerConfig.headers keys must be unique and sorted ascending"
            raise ValueError(msg)
        _require_positive_finite(self.timeout_seconds, "McpServerConfig.timeout_seconds")


@dataclass(frozen=True, slots=True)
class McpToolDefinition:
    """Typed descriptor for a built-in Knowledge Graph, skill, or external MCP tool."""

    server_id: str
    raw_name: str
    qualified_name: str
    description: str
    input_schema_json: str

    def __post_init__(self) -> None:
        _require_non_empty(self.server_id, "McpToolDefinition.server_id")
        _require_non_empty(self.raw_name, "McpToolDefinition.raw_name")
        if not _QUALIFIED_TOOL_NAME_RE.match(self.qualified_name):
            msg = f"Invalid qualified tool name '{self.qualified_name}'"
            raise ValueError(msg)
        _require_non_empty(self.description, "McpToolDefinition.description")
        _require_non_empty(self.input_schema_json, "McpToolDefinition.input_schema_json")


@dataclass(frozen=True, slots=True)
class McpToolCallResult:
    """Bounded structured outcome of invoking an MCP or built-in skill tool."""

    call_id: str
    tool_name: str
    content_text: str
    is_error: bool = False
    evidence: GraphEvidence = field(default_factory=GraphEvidence)
    truncated: bool = False

    def __post_init__(self) -> None:
        _require_non_empty(self.call_id, "McpToolCallResult.call_id")
        _require_non_empty(self.tool_name, "McpToolCallResult.tool_name")


@dataclass(frozen=True, slots=True)
class GraphSearchRequest:
    """Typed input parameters for kg_search_nodes."""

    query: str
    node_types: tuple[NodeType, ...] = ()
    include_deprecated: bool = True
    limit: int = DEFAULT_MCP_SEARCH_LIMIT

    def __post_init__(self) -> None:
        trimmed = self.query.strip()
        if not trimmed or len(trimmed) > MAX_MCP_SEARCH_QUERY_CHARS:
            msg = f"GraphSearchRequest.query must be 1..{MAX_MCP_SEARCH_QUERY_CHARS} characters"
            raise ValueError(msg)
        if isinstance(self.limit, bool) or not (1 <= self.limit <= MAX_MCP_SEARCH_LIMIT):
            msg = f"GraphSearchRequest.limit must be between 1 and {MAX_MCP_SEARCH_LIMIT}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class GraphSearchHit:
    """One ranked node hit from kg_search_nodes."""

    node: SnapshotNode
    score: float
    match_source: str

    def __post_init__(self) -> None:
        if isinstance(self.score, bool) or not math.isfinite(self.score):
            msg = "GraphSearchHit.score must be a finite float"
            raise ValueError(msg)
        if self.match_source not in _VALID_MATCH_SOURCES:
            msg = f"Invalid match_source '{self.match_source}'"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class GraphSearchResult:
    """Bounded output for kg_search_nodes with deterministic provenance."""

    hits: tuple[GraphSearchHit, ...]
    evidence: GraphEvidence
    total_candidates: int

    def __post_init__(self) -> None:
        if self.total_candidates < len(self.hits):
            msg = "GraphSearchResult.total_candidates must be >= len(hits)"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AliasResolveRequest:
    """Typed input parameters for kg_resolve_alias."""

    term: str
    context: str | None = None

    def __post_init__(self) -> None:
        trimmed = self.term.strip()
        if not trimmed or len(trimmed) > MAX_MCP_ALIAS_TERM_CHARS:
            msg = f"AliasResolveRequest.term must be 1..{MAX_MCP_ALIAS_TERM_CHARS} characters"
            raise ValueError(msg)
        if self.context is not None and not self.context.strip():
            msg = "AliasResolveRequest.context must be None or non-empty"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AliasResolveResult:
    """Deterministic output for kg_resolve_alias."""

    matches: tuple[AliasMatch, ...]
    evidence: GraphEvidence


@dataclass(frozen=True, slots=True)
class NodeDetailRequest:
    """Typed input parameters for kg_get_node."""

    node_id: str

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "NodeDetailRequest.node_id")


@dataclass(frozen=True, slots=True)
class NodeDetailResult:
    """Full embedding-free node detail with bounded 1-hop neighborhood."""

    node: SnapshotNode
    incident_edges: tuple[SnapshotEdge, ...]
    neighbor_nodes: tuple[SnapshotNode, ...]
    evidence: GraphEvidence
    truncated: bool = False

    def __post_init__(self) -> None:
        if len(self.incident_edges) > MAX_MCP_NODE_NEIGHBORS:
            msg = f"NodeDetailResult.incident_edges exceeds max {MAX_MCP_NODE_NEIGHBORS}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class NeighborhoodRequest:
    """Typed input parameters for kg_traverse_neighborhood."""

    start_node_ids: tuple[str, ...]
    edge_types: tuple[EdgeType, ...] = ()
    direction: TraversalDirection = TraversalDirection.BOTH
    max_hops: int = 1
    verified_only: bool = False
    include_deprecated: bool = True

    def __post_init__(self) -> None:
        if not (1 <= len(self.start_node_ids) <= MAX_MCP_TRAVERSAL_SEEDS):
            msg = f"NeighborhoodRequest.start_node_ids must have 1..{MAX_MCP_TRAVERSAL_SEEDS} items"
            raise ValueError(msg)
        if any(not nid.strip() for nid in self.start_node_ids):
            msg = "NeighborhoodRequest.start_node_ids must not contain empty IDs"
            raise ValueError(msg)
        if isinstance(self.max_hops, bool) or not (1 <= self.max_hops <= MAX_MCP_TRAVERSAL_HOPS):
            msg = f"NeighborhoodRequest.max_hops must be between 1 and {MAX_MCP_TRAVERSAL_HOPS}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class NeighborhoodResult:
    """Bounded multi-hop traversal projection with provenance."""

    seed_node_ids: tuple[str, ...]
    nodes: tuple[SnapshotNode, ...]
    edges: tuple[SnapshotEdge, ...]
    evidence: GraphEvidence
    truncated: bool = False


def resolve_qualified_tool_names(
    tools: tuple[McpToolDefinition, ...],
    reserved_names: frozenset[str] = frozenset(),
) -> tuple[McpToolDefinition, ...]:
    """Deterministically assign collision-free LLM-safe qualified tool names."""
    ordered = sorted(tools, key=lambda tool: (tool.server_id, tool.raw_name))
    base_counts: dict[str, int] = {}
    for tool in ordered:
        sanitized = _sanitize_tool_identifier(tool.raw_name)
        base_counts[sanitized] = base_counts.get(sanitized, 0) + 1

    resolved: list[McpToolDefinition] = []
    used: set[str] = set(reserved_names)
    for tool in ordered:
        sanitized = _sanitize_tool_identifier(tool.raw_name)
        if base_counts[sanitized] == 1 and sanitized not in used:
            candidate = sanitized
        else:
            candidate = _sanitize_tool_identifier(f"{tool.server_id}__{tool.raw_name}")
            if candidate in used:
                suffix = 2
                while f"{candidate[: MAX_QUALIFIED_TOOL_NAME_LEN - 4]}_{suffix}" in used:
                    suffix += 1
                candidate = f"{candidate[: MAX_QUALIFIED_TOOL_NAME_LEN - 4]}_{suffix}"
        used.add(candidate)
        resolved.append(
            McpToolDefinition(
                server_id=tool.server_id,
                raw_name=tool.raw_name,
                qualified_name=candidate,
                description=tool.description,
                input_schema_json=tool.input_schema_json,
            )
        )
    return tuple(resolved)
