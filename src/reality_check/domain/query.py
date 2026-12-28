"""Immutable query and hybrid retrieval value objects with explicit provenance."""

import math
from dataclasses import dataclass

from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import (
    SEARCHABLE_NODE_TYPES,
    EdgeType,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.nodes import DomainEntity, GraphNode, TermAlias

MAX_TRAVERSAL_HOPS = 5
MAX_VECTOR_TOP_K = 100
MAX_HYBRID_TOP_K = 50
MAX_HYBRID_HOPS = 4


def _validate_query_vector(vector: tuple[float, ...]) -> None:
    if not vector:
        msg = "query_vector must not be empty"
        raise ValueError(msg)
    if not all(math.isfinite(val) for val in vector):
        msg = "query_vector must contain only finite floats"
        raise ValueError(msg)


def _validate_searchable_types(node_types: tuple[NodeType, ...]) -> None:
    invalid = [nt.value for nt in node_types if nt not in SEARCHABLE_NODE_TYPES]
    if invalid:
        msg = f"Unsupported searchable node types: {', '.join(invalid)}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AliasMatch:
    alias: TermAlias
    entity: DomainEntity
    confidence: float


@dataclass(frozen=True, slots=True)
class StoredEmbedding:
    node_id: str
    node_type: NodeType
    model_name: str
    vector: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class TraversalQuery:
    start_node_ids: tuple[str, ...]
    edge_types: tuple[EdgeType, ...] = ()
    direction: TraversalDirection = TraversalDirection.OUTGOING
    max_hops: int = 1
    verified_only: bool = False
    include_deprecated: bool = False

    def __post_init__(self) -> None:
        if not self.start_node_ids:
            msg = "TraversalQuery.start_node_ids must not be empty"
            raise ValueError(msg)
        if not (1 <= self.max_hops <= MAX_TRAVERSAL_HOPS):
            msg = f"TraversalQuery.max_hops must be between 1 and {MAX_TRAVERSAL_HOPS}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class TraversalResult:
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]

    @property
    def evidence_node_ids(self) -> tuple[str, ...]:
        return tuple(sorted(node.node_id for node in self.nodes))

    @property
    def evidence_edge_ids(self) -> tuple[str, ...]:
        return tuple(sorted(edge.edge_id for edge in self.edges))


@dataclass(frozen=True, slots=True)
class VectorSearchQuery:
    query_vector: tuple[float, ...]
    node_types: tuple[NodeType, ...] = ()
    top_k: int = 10
    min_score: float = -1.0
    include_deprecated: bool = False

    def __post_init__(self) -> None:
        _validate_query_vector(self.query_vector)
        _validate_searchable_types(self.node_types)
        if not (1 <= self.top_k <= MAX_VECTOR_TOP_K):
            msg = f"VectorSearchQuery.top_k must be between 1 and {MAX_VECTOR_TOP_K}"
            raise ValueError(msg)
        if not math.isfinite(self.min_score) or not (-1.0 <= self.min_score <= 1.0):
            msg = "VectorSearchQuery.min_score must be within [-1.0, 1.0]"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class VectorMatch:
    node_id: str
    node_type: NodeType
    score: float


@dataclass(frozen=True, slots=True)
class HybridQuery:
    query_vector: tuple[float, ...]
    seed_node_types: tuple[NodeType, ...] = ()
    top_k: int = 5
    max_hops: int = 1
    edge_types: tuple[EdgeType, ...] = ()
    verified_only: bool = False
    include_deprecated: bool = False
    min_score: float = -1.0

    def __post_init__(self) -> None:
        _validate_query_vector(self.query_vector)
        _validate_searchable_types(self.seed_node_types)
        if not (1 <= self.top_k <= MAX_HYBRID_TOP_K):
            msg = f"HybridQuery.top_k must be between 1 and {MAX_HYBRID_TOP_K}"
            raise ValueError(msg)
        if not (0 <= self.max_hops <= MAX_HYBRID_HOPS):
            msg = f"HybridQuery.max_hops must be between 0 and {MAX_HYBRID_HOPS}"
            raise ValueError(msg)
        if not math.isfinite(self.min_score) or not (-1.0 <= self.min_score <= 1.0):
            msg = "HybridQuery.min_score must be within [-1.0, 1.0]"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class HybridQueryResult:
    seed_matches: tuple[VectorMatch, ...]
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    evidence_node_ids: tuple[str, ...]
    evidence_edge_ids: tuple[str, ...]
