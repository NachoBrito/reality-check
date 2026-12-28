"""Immutable ingestion diagnostics and machine-readable report value objects."""

from dataclasses import dataclass

from reality_check.domain.enums import ArtifactKind, EdgeType, NodeType

REPORT_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class SourceDescriptor:
    kind: ArtifactKind
    path: str


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: str
    file: str
    location: str
    message: str


@dataclass(frozen=True, slots=True)
class MutationCounts:
    created: int = 0
    updated: int = 0
    unchanged: int = 0


@dataclass(frozen=True, slots=True)
class NodeReportSummary:
    total_created: int
    total_updated: int
    total_unchanged: int
    by_type: tuple[tuple[NodeType, MutationCounts], ...]


@dataclass(frozen=True, slots=True)
class EdgeReportSummary:
    total_created: int
    total_updated: int
    total_unchanged: int
    verified_created: int
    verified_updated: int
    inferred_created: int
    inferred_updated: int
    by_type: tuple[tuple[EdgeType, MutationCounts], ...]


@dataclass(frozen=True, slots=True)
class EmbeddingReportSummary:
    enabled: bool
    generated: int


@dataclass(frozen=True, slots=True)
class DeprecatedEndpointSummary:
    node_id: str
    service_name: str
    operation_id: str


@dataclass(frozen=True, slots=True)
class UnmappedSummary:
    domain_entities: tuple[str, ...] = ()
    endpoints: tuple[str, ...] = ()
    schema_dtos: tuple[str, ...] = ()
    schema_properties: tuple[str, ...] = ()
    ui_components: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class InferredLinkSummary:
    edge_id: str
    edge_type: EdgeType
    source_id: str
    target_id: str
    confidence: float
    verified: bool = False


@dataclass(frozen=True, slots=True)
class IngestionReport:
    schema_version: str
    run_id: str
    status: str
    duration_ms: int
    sources: tuple[SourceDescriptor, ...]
    nodes: NodeReportSummary
    edges: EdgeReportSummary
    embeddings: EmbeddingReportSummary
    deprecated_endpoints: tuple[DeprecatedEndpointSummary, ...]
    unmapped: UnmappedSummary
    inferred_links_pending_review: tuple[InferredLinkSummary, ...]
    warnings: tuple[ValidationIssue, ...]
    errors: tuple[ValidationIssue, ...]

    def __post_init__(self) -> None:
        if self.status not in {"success", "failed"}:
            msg = f"IngestionReport.status must be 'success' or 'failed', got '{self.status}'"
            raise ValueError(msg)
        if self.status == "success" and self.errors:
            msg = "IngestionReport cannot have status 'success' when errors are present"
            raise ValueError(msg)
        if self.status == "failed" and not self.errors:
            msg = "IngestionReport cannot have status 'failed' without errors"
            raise ValueError(msg)
