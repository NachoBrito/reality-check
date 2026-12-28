"""Pure domain validation, cross-artifact integrity checks, and vector math."""

import math
from dataclasses import dataclass

from reality_check.domain.edges import EDGE_ENDPOINTS, CandidateLink, CrossLayerKey, GraphEdge
from reality_check.domain.enums import NodeType
from reality_check.domain.nodes import GraphNode
from reality_check.domain.query import StoredEmbedding, VectorMatch
from reality_check.domain.report import ValidationIssue


@dataclass(frozen=True, slots=True)
class PendingNode:
    node: GraphNode
    source_file: str
    location: str


@dataclass(frozen=True, slots=True)
class PendingEdge:
    edge: GraphEdge
    source_file: str
    location: str


@dataclass(frozen=True, slots=True)
class ReferenceIndex:
    """Snapshot of existing graph identities used for strict pre-write validation."""

    node_types_by_id: tuple[tuple[str, NodeType], ...] = ()
    active_endpoints_by_service: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def node_type_map(self) -> dict[str, NodeType]:
        return dict(self.node_types_by_id)

    def active_endpoints_map(self) -> dict[str, frozenset[str]]:
        return {svc: frozenset(eps) for svc, eps in self.active_endpoints_by_service}


def _deduplicate_nodes(
    pending_nodes: tuple[PendingNode, ...],
) -> tuple[dict[str, GraphNode], list[ValidationIssue]]:
    nodes_by_id: dict[str, GraphNode] = {}
    seen_origin: dict[str, tuple[str, str]] = {}
    issues: list[ValidationIssue] = []

    for item in pending_nodes:
        nid = item.node.node_id
        if nid in nodes_by_id:
            prev_file, prev_loc = seen_origin[nid]
            issues.append(
                ValidationIssue(
                    code="DUPLICATE_KEY",
                    file=item.source_file,
                    location=item.location,
                    message=(
                        f"Duplicate {item.node.node_type.value} identifier '{nid}' "
                        f"(first seen at {prev_file}:{prev_loc})."
                    ),
                )
            )
            continue
        nodes_by_id[nid] = item.node
        seen_origin[nid] = (item.source_file, item.location)

    return nodes_by_id, issues


def _validate_edge_endpoint(
    node_id: str,
    expected_type: NodeType,
    known_types: dict[str, NodeType],
    item: PendingEdge,
    role: str,
) -> ValidationIssue | None:
    actual_type = known_types.get(node_id)
    if actual_type is None:
        return ValidationIssue(
            code="UNRESOLVED_REFERENCE",
            file=item.source_file,
            location=item.location,
            message=(
                f"Unresolved {role} {expected_type.value} reference '{node_id}' "
                f"for {item.edge.edge_type.value} edge."
            ),
        )
    if actual_type is not expected_type:
        return ValidationIssue(
            code="UNRESOLVED_REFERENCE",
            file=item.source_file,
            location=item.location,
            message=(
                f"Invalid {role} type for {item.edge.edge_type.value}: expected "
                f"{expected_type.value} for '{node_id}', found {actual_type.value}."
            ),
        )
    return None


def validate_ingestion_batch(
    pending_nodes: tuple[PendingNode, ...],
    pending_edges: tuple[PendingEdge, ...],
    existing_index: ReferenceIndex,
) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...], tuple[ValidationIssue, ...]]:
    """Validate duplicate keys and strict cross-artifact references prior to mutation."""
    nodes_by_id, issues = _deduplicate_nodes(pending_nodes)
    known_types = existing_index.node_type_map()
    for nid, node in nodes_by_id.items():
        known_types[nid] = node.node_type

    edges_by_id: dict[str, GraphEdge] = {}
    for item in pending_edges:
        expected_src, expected_tgt = EDGE_ENDPOINTS[item.edge.edge_type]
        src_err = _validate_edge_endpoint(
            item.edge.source_id, expected_src, known_types, item, "source"
        )
        tgt_err = _validate_edge_endpoint(
            item.edge.target_id, expected_tgt, known_types, item, "target"
        )
        if src_err is not None:
            issues.append(src_err)
        if tgt_err is not None:
            issues.append(tgt_err)
        if src_err is None and tgt_err is None:
            edges_by_id[item.edge.edge_id] = item.edge

    sorted_nodes = tuple(nodes_by_id[nid] for nid in sorted(nodes_by_id))
    sorted_edges = tuple(edges_by_id[eid] for eid in sorted(edges_by_id))
    return sorted_nodes, sorted_edges, tuple(issues)


def filter_stage2_candidates(
    candidates: tuple[CandidateLink, ...],
    verified_keys: frozenset[CrossLayerKey],
    known_types: dict[str, NodeType],
) -> tuple[tuple[GraphEdge, ...], tuple[ValidationIssue, ...]]:
    """Filter Stage 2 candidate links against verified-link immutability and known nodes."""
    accepted: dict[str, GraphEdge] = {}
    warnings: list[ValidationIssue] = []

    for candidate in candidates:
        expected_src, expected_tgt = EDGE_ENDPOINTS[candidate.edge_type]
        if (
            known_types.get(candidate.source_id) is not expected_src
            or known_types.get(candidate.target_id) is not expected_tgt
        ):
            warnings.append(
                ValidationIssue(
                    code="STAGE2_INVALID_TARGET",
                    file="stage2",
                    location=(
                        f"{candidate.edge_type.value}:{candidate.source_id}->{candidate.target_id}"
                    ),
                    message=(
                        "Skipped Stage 2 candidate referencing unknown or mismatched node type."
                    ),
                )
            )
            continue

        edge = candidate.to_unverified_edge()
        if edge.cross_layer_key in verified_keys:
            continue
        accepted[edge.edge_id] = edge

    return tuple(accepted[eid] for eid in sorted(accepted)), tuple(warnings)


def cosine_similarity(vec_a: tuple[float, ...], vec_b: tuple[float, ...]) -> float:
    """Compute deterministic cosine similarity between two equal-length finite vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        msg = "Vectors must be non-empty and have matching dimensions"
        raise ValueError(msg)
    if not all(math.isfinite(x) for x in vec_a) or not all(math.isfinite(y) for y in vec_b):
        msg = "Vectors must contain only finite floats"
        raise ValueError(msg)

    norm_a = math.sqrt(math.fsum(x * x for x in vec_a))
    norm_b = math.sqrt(math.fsum(y * y for y in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    raw = math.fsum(x * y for x, y in zip(vec_a, vec_b, strict=True)) / (norm_a * norm_b)
    return max(-1.0, min(1.0, raw))


def rank_embeddings(
    query_vector: tuple[float, ...],
    stored: tuple[StoredEmbedding, ...],
    top_k: int,
    min_score: float = -1.0,
) -> tuple[VectorMatch, ...]:
    """Deterministically rank stored embeddings by cosine similarity with node_id tie-break."""
    matches: list[VectorMatch] = []
    query_dim = len(query_vector)
    for item in stored:
        if len(item.vector) != query_dim:
            continue
        score = cosine_similarity(query_vector, item.vector)
        if score >= min_score:
            matches.append(VectorMatch(node_id=item.node_id, node_type=item.node_type, score=score))

    matches.sort(key=lambda m: (-m.score, m.node_id))
    return tuple(matches[:top_k])
