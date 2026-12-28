"""Thin programmatic facade over ingestion and deterministic hybrid retrieval use cases."""

from dataclasses import dataclass

from reality_check.application.ingestion_service import IngestionOptions, IngestionService
from reality_check.application.ports import ArtifactSource, SourceReader
from reality_check.application.query_service import QueryService
from reality_check.domain.enums import ArtifactKind
from reality_check.domain.nodes import GraphNode
from reality_check.domain.query import (
    AliasMatch,
    HybridQuery,
    HybridQueryResult,
    TraversalQuery,
    TraversalResult,
    VectorMatch,
    VectorSearchQuery,
)
from reality_check.domain.report import (
    REPORT_SCHEMA_VERSION,
    EdgeReportSummary,
    EmbeddingReportSummary,
    IngestionReport,
    NodeReportSummary,
    SourceDescriptor,
    UnmappedSummary,
    ValidationIssue,
)


@dataclass(frozen=True, slots=True)
class ArtifactFileSpec:
    kind: ArtifactKind
    path: str


@dataclass(frozen=True, slots=True)
class IngestionRequest:
    files: tuple[ArtifactFileSpec, ...]
    options: IngestionOptions | None = None


class KnowledgeGraphClient:
    """Programmatic entry point for knowledge-graph ingestion and hybrid retrieval."""

    def __init__(
        self,
        ingestion_service: IngestionService,
        query_service: QueryService,
        source_reader: SourceReader,
    ) -> None:
        self._ingestion = ingestion_service
        self._query = query_service
        self._reader = source_reader

    def ingest_sources(
        self,
        sources: tuple[ArtifactSource, ...],
        options: IngestionOptions | None = None,
    ) -> IngestionReport:
        return self._ingestion.ingest(sources, options=options)

    def ingest(self, request: IngestionRequest) -> IngestionReport:
        loaded: list[ArtifactSource] = []
        descriptors = tuple(SourceDescriptor(kind=f.kind, path=f.path) for f in request.files)
        io_errors: list[ValidationIssue] = []

        for spec in request.files:
            try:
                raw_text = self._reader.read_text(spec.path)
            except OSError as exc:
                io_errors.append(
                    ValidationIssue(
                        code="IO_ERROR",
                        file=spec.path,
                        location="$",
                        message=f"Could not read input file '{spec.path}': {exc}",
                    )
                )
                continue
            loaded.append(ArtifactSource(kind=spec.kind, source_path=spec.path, raw_text=raw_text))

        if io_errors:
            enabled = request.options is not None and request.options.embedding_provider is not None
            return IngestionReport(
                schema_version=REPORT_SCHEMA_VERSION,
                run_id="io-error",
                status="failed",
                duration_ms=0,
                sources=descriptors,
                nodes=NodeReportSummary(0, 0, 0, ()),
                edges=EdgeReportSummary(0, 0, 0, 0, 0, 0, 0, ()),
                embeddings=EmbeddingReportSummary(enabled=enabled, generated=0),
                deprecated_endpoints=(),
                unmapped=UnmappedSummary(),
                inferred_links_pending_review=(),
                warnings=(),
                errors=tuple(io_errors),
            )

        return self._ingestion.ingest(tuple(loaded), options=request.options)

    def get_node(self, node_id: str) -> GraphNode | None:
        return self._query.get_node(node_id)

    def resolve_term_alias(
        self,
        term: str,
        context: str | None = None,
    ) -> tuple[AliasMatch, ...]:
        return self._query.resolve_term_alias(term, context=context)

    def traverse(self, query: TraversalQuery) -> TraversalResult:
        return self._query.traverse(query)

    def vector_search(self, query: VectorSearchQuery) -> tuple[VectorMatch, ...]:
        return self._query.vector_search(query)

    def hybrid_retrieve(self, query: HybridQuery) -> HybridQueryResult:
        return self._query.hybrid_retrieve(query)
