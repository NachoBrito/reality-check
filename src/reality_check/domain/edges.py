"""Immutable knowledge-graph relationship and Stage 2 candidate-link value objects."""

import math
from dataclasses import dataclass

from reality_check.domain.enums import (
    CROSS_LAYER_EDGE_TYPES,
    STAGE2_ALLOWED_EDGE_TYPES,
    CoverageLevel,
    EdgeType,
    NodeType,
)

EDGE_ENDPOINTS: dict[EdgeType, tuple[NodeType, NodeType]] = {
    EdgeType.REFERS_TO: (NodeType.TERM_ALIAS, NodeType.DOMAIN_ENTITY),
    EdgeType.RELATES_TO: (NodeType.DOMAIN_ENTITY, NodeType.DOMAIN_ENTITY),
    EdgeType.HAS_ATTRIBUTE: (NodeType.DOMAIN_ENTITY, NodeType.ATTRIBUTE),
    EdgeType.MAPPED_TO_STANDARD: (NodeType.DOMAIN_ENTITY, NodeType.STANDARD_CONCEPT),
    EdgeType.APPLIES_TO: (NodeType.BUSINESS_RULE, NodeType.DOMAIN_ENTITY),
    EdgeType.SUBCLASS_OF: (NodeType.STANDARD_CONCEPT, NodeType.STANDARD_CONCEPT),
    EdgeType.EXPOSES: (NodeType.SERVICE, NodeType.ENDPOINT),
    EdgeType.ACCEPTS: (NodeType.ENDPOINT, NodeType.SCHEMA_DTO),
    EdgeType.RETURNS: (NodeType.ENDPOINT, NodeType.SCHEMA_DTO),
    EdgeType.HAS_PROPERTY: (NodeType.SCHEMA_DTO, NodeType.SCHEMA_PROPERTY),
    EdgeType.IMPLEMENTS: (NodeType.SCHEMA_DTO, NodeType.DOMAIN_ENTITY),
    EdgeType.MAPS_TO: (NodeType.SCHEMA_PROPERTY, NodeType.ATTRIBUTE),
    EdgeType.READS: (NodeType.ENDPOINT, NodeType.DOMAIN_ENTITY),
    EdgeType.WRITES: (NodeType.ENDPOINT, NodeType.DOMAIN_ENTITY),
    EdgeType.RENDERS: (NodeType.UI_COMPONENT, NodeType.DOMAIN_ENTITY),
    EdgeType.CONSUMES: (NodeType.UI_COMPONENT, NodeType.ENDPOINT),
}


def make_edge_id(
    edge_type: EdgeType,
    source_id: str,
    target_id: str,
    discriminator: str = "",
) -> str:
    if not source_id.strip() or not target_id.strip():
        msg = "source_id and target_id must not be empty"
        raise ValueError(msg)
    return (
        f"edge:{edge_type.value}:{source_id.strip()}->{target_id.strip()}:{discriminator.strip()}"
    )


def _validate_confidence(confidence: float | None, field_name: str) -> None:
    if confidence is None or not math.isfinite(confidence) or not (0.0 <= confidence <= 1.0):
        msg = f"{field_name} must be a finite float within [0.0, 1.0]"
        raise ValueError(msg)


def _validate_cross_layer_provenance(
    edge_type: EdgeType,
    verified: bool | None,
    confidence: float | None,
) -> None:
    if verified is None:
        msg = f"{edge_type.value}.verified must be an explicit boolean"
        raise ValueError(msg)
    if verified and confidence is not None:
        msg = f"{edge_type.value}.confidence must be None when verified=True"
        raise ValueError(msg)
    if not verified:
        _validate_confidence(confidence, f"{edge_type.value}.confidence")


def _validate_edge_specific_fields(edge: GraphEdge) -> None:
    et = edge.edge_type
    if et is EdgeType.REFERS_TO:
        _validate_confidence(edge.confidence, "REFERS_TO.confidence")
    elif et is EdgeType.RELATES_TO:
        if not edge.relation_type.strip() or not edge.cardinality.strip():
            msg = "RELATES_TO requires non-empty relation_type and cardinality"
            raise ValueError(msg)
    elif et is EdgeType.RETURNS and not edge.status_code.strip():
        msg = "RETURNS requires non-empty status_code"
        raise ValueError(msg)
    elif et is EdgeType.IMPLEMENTS and edge.coverage is None:
        msg = "IMPLEMENTS requires coverage (full or partial)"
        raise ValueError(msg)
    elif et in {EdgeType.READS, EdgeType.WRITES} and not edge.operation.strip():
        msg = f"{et.value} requires non-empty operation"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class CrossLayerKey:
    """Identity key used to prevent Stage 2 from overwriting verified links."""

    edge_type: EdgeType
    source_id: str
    target_id: str
    discriminator: str = ""


@dataclass(frozen=True, slots=True)
class GraphEdge:
    edge_id: str
    edge_type: EdgeType
    source_id: str
    target_id: str
    discriminator: str = ""
    verified: bool | None = None
    confidence: float | None = None
    relation_type: str = ""
    cardinality: str = ""
    status_code: str = ""
    coverage: CoverageLevel | None = None
    operation: str = ""

    def __post_init__(self) -> None:
        if not self.edge_id.strip():
            msg = "GraphEdge.edge_id must not be empty"
            raise ValueError(msg)
        if not self.source_id.strip() or not self.target_id.strip():
            msg = "GraphEdge source_id and target_id must not be empty"
            raise ValueError(msg)
        if self.edge_type in CROSS_LAYER_EDGE_TYPES:
            _validate_cross_layer_provenance(self.edge_type, self.verified, self.confidence)
        _validate_edge_specific_fields(self)

    @property
    def cross_layer_key(self) -> CrossLayerKey:
        return CrossLayerKey(
            edge_type=self.edge_type,
            source_id=self.source_id,
            target_id=self.target_id,
            discriminator=self.discriminator,
        )


@dataclass(frozen=True, slots=True)
class CandidateLink:
    """Stage 2 assisted cross-layer link proposal awaiting human verification."""

    edge_type: EdgeType
    source_id: str
    target_id: str
    confidence: float
    coverage: CoverageLevel | None = None
    operation: str = ""

    def __post_init__(self) -> None:
        if self.edge_type not in STAGE2_ALLOWED_EDGE_TYPES:
            msg = f"Stage 2 candidate edge_type '{self.edge_type.value}' is not allowed"
            raise ValueError(msg)
        if not self.source_id.strip() or not self.target_id.strip():
            msg = "CandidateLink source_id and target_id must not be empty"
            raise ValueError(msg)
        _validate_confidence(self.confidence, f"{self.edge_type.value}.confidence")
        if self.edge_type is EdgeType.IMPLEMENTS and self.coverage is None:
            msg = "IMPLEMENTS candidate link requires coverage"
            raise ValueError(msg)
        if self.edge_type in {EdgeType.READS, EdgeType.WRITES} and not self.operation.strip():
            msg = f"{self.edge_type.value} candidate link requires non-empty operation"
            raise ValueError(msg)

    def to_unverified_edge(self) -> GraphEdge:
        discriminator = (
            self.operation if self.edge_type in {EdgeType.READS, EdgeType.WRITES} else ""
        )
        return GraphEdge(
            edge_id=make_edge_id(self.edge_type, self.source_id, self.target_id, discriminator),
            edge_type=self.edge_type,
            source_id=self.source_id,
            target_id=self.target_id,
            discriminator=discriminator,
            verified=False,
            confidence=self.confidence,
            coverage=self.coverage,
            operation=self.operation,
        )
