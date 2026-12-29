"""Immutable read-only knowledge graph snapshot value objects and pure builder."""

from dataclasses import dataclass

from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import (
    CROSS_LAYER_EDGE_TYPES,
    DOMAIN_PLANE_NODE_TYPES,
    EdgeType,
    GraphPlane,
    LifecycleStatus,
    NodeType,
)
from reality_check.domain.nodes import (
    Attribute,
    BusinessRule,
    DomainEntity,
    Endpoint,
    GraphNode,
    SchemaDTO,
    SchemaProperty,
    Service,
    StandardConcept,
    TermAlias,
    UIComponent,
)

SNAPSHOT_SCHEMA_VERSION = "1.0"

type SnapshotPropertyValue = str | int | float | bool | tuple[str, ...] | None


def _require_non_empty(value: str, field_name: str) -> None:
    if not value.strip():
        msg = f"{field_name} must not be empty"
        raise ValueError(msg)


def _require_non_negative(value: int, field_name: str) -> None:
    if value < 0:
        msg = f"{field_name} must be non-negative"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SnapshotNode:
    """Embedding-free, self-describing node projection for GET /api/knowledge-graph."""

    id: str
    node_type: NodeType
    plane: GraphPlane
    label: str
    has_embedding: bool
    status: LifecycleStatus | None = None
    properties: tuple[tuple[str, SnapshotPropertyValue], ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "SnapshotNode.id")
        _require_non_empty(self.label, "SnapshotNode.label")


@dataclass(frozen=True, slots=True)
class SnapshotEdge:
    """Directed relationship projection with explicit verification provenance."""

    id: str
    edge_type: EdgeType
    source: str
    target: str
    verified: bool | None = None
    confidence: float | None = None
    properties: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "SnapshotEdge.id")
        _require_non_empty(self.source, "SnapshotEdge.source")
        _require_non_empty(self.target, "SnapshotEdge.target")


@dataclass(frozen=True, slots=True)
class PlaneNodeSummary:
    domain: int
    technical: int

    def __post_init__(self) -> None:
        _require_non_negative(self.domain, "PlaneNodeSummary.domain")
        _require_non_negative(self.technical, "PlaneNodeSummary.technical")


@dataclass(frozen=True, slots=True)
class CrossLayerEdgeSummary:
    verified: int
    unverified: int

    def __post_init__(self) -> None:
        _require_non_negative(self.verified, "CrossLayerEdgeSummary.verified")
        _require_non_negative(self.unverified, "CrossLayerEdgeSummary.unverified")


@dataclass(frozen=True, slots=True)
class GraphSnapshotSummary:
    total_nodes: int
    total_edges: int
    nodes_by_type: tuple[tuple[NodeType, int], ...]
    edges_by_type: tuple[tuple[EdgeType, int], ...]
    nodes_by_plane: PlaneNodeSummary
    cross_layer_edges: CrossLayerEdgeSummary

    def __post_init__(self) -> None:
        _require_non_negative(self.total_nodes, "GraphSnapshotSummary.total_nodes")
        _require_non_negative(self.total_edges, "GraphSnapshotSummary.total_edges")


@dataclass(frozen=True, slots=True)
class KnowledgeGraphSnapshot:
    """Complete deterministic snapshot of the local knowledge graph."""

    summary: GraphSnapshotSummary
    nodes: tuple[SnapshotNode, ...]
    edges: tuple[SnapshotEdge, ...]
    schema_version: str = SNAPSHOT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _require_non_empty(self.schema_version, "KnowledgeGraphSnapshot.schema_version")


def _extract_domain_node_projection(
    node: DomainEntity | Attribute | TermAlias | BusinessRule | StandardConcept,
) -> tuple[str, bool, LifecycleStatus | None, dict[str, SnapshotPropertyValue]]:
    if isinstance(node, DomainEntity):
        has_emb = bool(node.embedding)
        props: dict[str, SnapshotPropertyValue] = {
            "bounded_context": node.bounded_context,
            "canonical_name": node.canonical_name,
            "description": node.description,
            "entity_id": node.entity_id,
        }
        if has_emb:
            props["embedding_model"] = node.embedding_model
        return node.canonical_name, has_emb, None, props
    if isinstance(node, Attribute):
        return (
            f"{node.entity_canonical_name}.{node.name}",
            False,
            None,
            {
                "attribute_id": node.attribute_id,
                "data_type": node.data_type,
                "description": node.description,
                "entity_canonical_name": node.entity_canonical_name,
                "name": node.name,
                "required": node.required,
            },
        )
    if isinstance(node, TermAlias):
        has_emb = bool(node.embedding)
        props = {"context": node.context, "source": node.source, "term": node.term}
        if has_emb:
            props["embedding_model"] = node.embedding_model
        return node.term, has_emb, None, props
    if isinstance(node, BusinessRule):
        return (
            node.rule_id,
            False,
            None,
            {
                "description": node.description,
                "rule_id": node.rule_id,
                "severity": node.severity.value,
            },
        )
    return (
        f"{node.vocabulary}:{node.type_name}",
        False,
        None,
        {
            "concept_id": node.concept_id,
            "description": node.description,
            "type_name": node.type_name,
            "version": node.version,
            "vocabulary": node.vocabulary,
        },
    )


def _extract_technical_node_projection(
    node: Service | Endpoint | SchemaDTO | SchemaProperty | UIComponent,
) -> tuple[str, bool, LifecycleStatus | None, dict[str, SnapshotPropertyValue]]:
    if isinstance(node, Service):
        return (
            node.name,
            False,
            node.status,
            {
                "base_url": node.base_url,
                "name": node.name,
                "owner_team": node.owner_team,
                "version": node.version,
            },
        )
    if isinstance(node, Endpoint):
        has_emb = bool(node.embedding)
        props: dict[str, SnapshotPropertyValue] = {
            "description": node.description,
            "method": node.method,
            "operation_id": node.operation_id,
            "path": node.path,
            "service_name": node.service_name,
            "summary": node.summary,
        }
        if has_emb:
            props["embedding_model"] = node.embedding_model
        return f"{node.method} {node.path}", has_emb, node.status, props
    if isinstance(node, SchemaDTO):
        return (
            node.name,
            False,
            None,
            {
                "json_schema": node.json_schema,
                "name": node.name,
                "schema_type": node.schema_type.value,
                "service_name": node.service_name,
            },
        )
    if isinstance(node, SchemaProperty):
        return (
            node.name,
            False,
            None,
            {
                "enum_values": node.enum_values,
                "name": node.name,
                "prop_type": node.prop_type,
                "required": node.required,
                "schema_dto_id": node.schema_dto_id,
            },
        )
    has_emb = bool(node.embedding)
    props = {
        "component_name": node.component_name,
        "description": node.description,
        "library_path": node.library_path,
        "props_schema": node.props_schema,
    }
    if has_emb:
        props["embedding_model"] = node.embedding_model
    return node.component_name, has_emb, None, props


def _project_node(node: GraphNode) -> SnapshotNode:
    plane = GraphPlane.DOMAIN if node.node_type in DOMAIN_PLANE_NODE_TYPES else GraphPlane.TECHNICAL
    if isinstance(node, (DomainEntity, Attribute, TermAlias, BusinessRule, StandardConcept)):
        label, has_emb, status, props = _extract_domain_node_projection(node)
    else:
        label, has_emb, status, props = _extract_technical_node_projection(node)
    return SnapshotNode(
        id=node.node_id,
        node_type=node.node_type,
        plane=plane,
        label=label,
        has_embedding=has_emb,
        status=status,
        properties=tuple(sorted(props.items(), key=lambda item: item[0])),
    )


def _project_edge(edge: GraphEdge) -> SnapshotEdge:
    props: dict[str, str] = {}
    if edge.relation_type:
        props["relation_type"] = edge.relation_type
    if edge.cardinality:
        props["cardinality"] = edge.cardinality
    if edge.status_code:
        props["status_code"] = edge.status_code
    if edge.coverage is not None:
        props["coverage"] = edge.coverage.value
    if edge.operation:
        props["operation"] = edge.operation
    return SnapshotEdge(
        id=edge.edge_id,
        edge_type=edge.edge_type,
        source=edge.source_id,
        target=edge.target_id,
        verified=edge.verified,
        confidence=edge.confidence,
        properties=tuple(sorted(props.items(), key=lambda item: item[0])),
    )


def build_knowledge_graph_snapshot(
    nodes: tuple[GraphNode, ...],
    edges: tuple[GraphEdge, ...],
) -> KnowledgeGraphSnapshot:
    """Build a deterministically sorted, embedding-free knowledge graph snapshot."""
    snap_nodes = tuple(sorted((_project_node(n) for n in nodes), key=lambda n: n.id))
    snap_edges = tuple(sorted((_project_edge(e) for e in edges), key=lambda e: e.id))

    node_counts: dict[NodeType, int] = {}
    domain_count = 0
    technical_count = 0
    for snode in snap_nodes:
        node_counts[snode.node_type] = node_counts.get(snode.node_type, 0) + 1
        if snode.plane is GraphPlane.DOMAIN:
            domain_count += 1
        else:
            technical_count += 1

    edge_counts: dict[EdgeType, int] = {}
    verified_cross = 0
    unverified_cross = 0
    for sedge in snap_edges:
        edge_counts[sedge.edge_type] = edge_counts.get(sedge.edge_type, 0) + 1
        if sedge.edge_type in CROSS_LAYER_EDGE_TYPES:
            if sedge.verified is True:
                verified_cross += 1
            else:
                unverified_cross += 1

    summary = GraphSnapshotSummary(
        total_nodes=len(snap_nodes),
        total_edges=len(snap_edges),
        nodes_by_type=tuple(sorted(node_counts.items(), key=lambda item: item[0].value)),
        edges_by_type=tuple(sorted(edge_counts.items(), key=lambda item: item[0].value)),
        nodes_by_plane=PlaneNodeSummary(domain=domain_count, technical=technical_count),
        cross_layer_edges=CrossLayerEdgeSummary(
            verified=verified_cross,
            unverified=unverified_cross,
        ),
    )
    return KnowledgeGraphSnapshot(
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        summary=summary,
        nodes=snap_nodes,
        edges=snap_edges,
    )
