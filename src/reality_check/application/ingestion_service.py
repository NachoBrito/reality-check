"""Application use case orchestrating deterministic multi-format ingestion."""

import logging
import math
import time
import uuid
from dataclasses import dataclass, replace

from reality_check.application.ports import (
    ArtifactParser,
    ArtifactSource,
    EmbeddingProvider,
    InferredMutationCounts,
    KnowledgeGraphRepository,
    LinkInferenceProvider,
    PersistenceDelta,
    ValidatedBatch,
)
from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import ArtifactKind, EdgeType
from reality_check.domain.nodes import (
    DomainEntity,
    Endpoint,
    GraphNode,
    TermAlias,
    UIComponent,
)
from reality_check.domain.report import (
    REPORT_SCHEMA_VERSION,
    EdgeReportSummary,
    EmbeddingReportSummary,
    InferredLinkSummary,
    IngestionReport,
    MutationCounts,
    NodeReportSummary,
    SourceDescriptor,
    UnmappedSummary,
    ValidationIssue,
)
from reality_check.domain.validation import (
    PendingEdge,
    PendingNode,
    filter_stage2_candidates,
    validate_ingestion_batch,
)

LOGGER = logging.getLogger("reality_check.ingestion")


@dataclass(frozen=True, slots=True)
class IngestionOptions:
    """Optional providers for embeddings and Stage 2 assisted cross-layer linking."""

    embedding_provider: EmbeddingProvider | None = None
    link_inference_provider: LinkInferenceProvider | None = None
    max_stage2_items: int = 50


@dataclass(frozen=True, slots=True)
class _RunContext:
    run_id: str
    started: float
    descriptors: tuple[SourceDescriptor, ...]
    options: IngestionOptions


@dataclass(frozen=True, slots=True)
class _SuccessPayload:
    delta: PersistenceDelta
    inferred_edges: tuple[GraphEdge, ...]
    inferred_delta: InferredMutationCounts
    embeddings: EmbeddingReportSummary
    unmapped: UnmappedSummary
    warnings: tuple[ValidationIssue, ...]


class IngestionService:
    """Validates, embeds, persists, and reports multi-format knowledge-graph runs."""

    def __init__(
        self,
        repository: KnowledgeGraphRepository,
        parsers: dict[ArtifactKind, ArtifactParser],
    ) -> None:
        self._repository = repository
        self._parsers = dict(parsers)

    def ingest(
        self,
        sources: tuple[ArtifactSource, ...],
        options: IngestionOptions | None = None,
    ) -> IngestionReport:
        active_options = options or IngestionOptions()
        run_ctx = _RunContext(
            run_id=str(uuid.uuid4()),
            started=time.perf_counter(),
            descriptors=tuple(SourceDescriptor(kind=s.kind, path=s.source_path) for s in sources),
            options=active_options,
        )

        if not sources:
            issue = ValidationIssue(
                code="SCHEMA_VALIDATION_ERROR",
                file="<input>",
                location="$",
                message="At least one input artifact source is required.",
            )
            return self._build_failed_report(run_ctx, (issue,))

        pending_nodes, pending_edges, svc_eps, warnings, parse_errors = self._parse_all(sources)
        if parse_errors:
            return self._build_failed_report(run_ctx, parse_errors, warnings=warnings)

        existing_index = self._repository.load_reference_index()
        valid_nodes, valid_edges, val_errors = validate_ingestion_batch(
            pending_nodes, pending_edges, existing_index
        )
        if val_errors:
            return self._build_failed_report(run_ctx, val_errors, warnings=warnings)

        enriched_nodes, embed_count, embed_err = self._attach_embeddings(
            valid_nodes, active_options.embedding_provider
        )
        if embed_err is not None:
            return self._build_failed_report(run_ctx, (embed_err,), warnings=warnings)

        batch = ValidatedBatch(
            nodes=enriched_nodes,
            edges=valid_edges,
            service_endpoints=svc_eps,
        )
        delta = self._repository.apply_ingestion_batch(batch)

        inferred_edges, inferred_delta, stage2_warnings, stage2_err = self._run_stage2(
            active_options
        )
        all_warnings = (*warnings, *stage2_warnings)
        if stage2_err is not None:
            return self._build_failed_report(run_ctx, (stage2_err,), warnings=all_warnings)

        unmapped = self._repository.list_unmapped_artifacts()
        report = self._build_success_report(
            run_ctx,
            _SuccessPayload(
                delta=delta,
                inferred_edges=inferred_edges,
                inferred_delta=inferred_delta,
                embeddings=EmbeddingReportSummary(
                    enabled=active_options.embedding_provider is not None,
                    generated=embed_count,
                ),
                unmapped=unmapped,
                warnings=all_warnings,
            ),
        )
        self._log_summary(report)
        return report

    def _parse_all(
        self,
        sources: tuple[ArtifactSource, ...],
    ) -> tuple[
        tuple[PendingNode, ...],
        tuple[PendingEdge, ...],
        tuple[tuple[str, tuple[str, ...]], ...],
        tuple[ValidationIssue, ...],
        tuple[ValidationIssue, ...],
    ]:
        nodes: list[PendingNode] = []
        edges: list[PendingEdge] = []
        service_endpoints: list[tuple[str, tuple[str, ...]]] = []
        warnings: list[ValidationIssue] = []
        errors: list[ValidationIssue] = []

        for source in sources:
            parser = self._parsers.get(source.kind)
            if parser is None:
                errors.append(
                    ValidationIssue(
                        code="UNSUPPORTED_ARTIFACT_KIND",
                        file=source.source_path,
                        location="$",
                        message=f"No parser registered for artifact kind '{source.kind.value}'.",
                    )
                )
                continue
            outcome = parser.parse(source)
            nodes.extend(outcome.nodes)
            edges.extend(outcome.edges)
            service_endpoints.extend(outcome.service_endpoints)
            warnings.extend(outcome.warnings)
            errors.extend(outcome.errors)

        return (
            tuple(nodes),
            tuple(edges),
            tuple(service_endpoints),
            tuple(warnings),
            tuple(errors),
        )

    def _attach_embeddings(
        self,
        nodes: tuple[GraphNode, ...],
        provider: EmbeddingProvider | None,
    ) -> tuple[tuple[GraphNode, ...], int, ValidationIssue | None]:
        if provider is None:
            return nodes, 0, None

        searchable_indices: list[int] = []
        texts: list[str] = []
        for idx, node in enumerate(nodes):
            if isinstance(node, (DomainEntity, TermAlias, Endpoint, UIComponent)):
                searchable_indices.append(idx)
                texts.append(node.searchable_text())

        if not texts:
            return nodes, 0, None

        try:
            vectors = provider.embed_texts(tuple(texts))
        except Exception as exc:  # noqa: BLE001 - boundary provider error converted to report issue
            return (
                nodes,
                0,
                ValidationIssue(
                    code="PROVIDER_ERROR",
                    file="embedding_provider",
                    location=provider.model_name,
                    message=f"Embedding generation failed: {exc}",
                ),
            )

        err = self._validate_vectors(vectors, len(texts), provider.model_name)
        if err is not None:
            return nodes, 0, err

        updated = list(nodes)
        for pos, vec in zip(searchable_indices, vectors, strict=True):
            target = updated[pos]
            if isinstance(target, (DomainEntity, TermAlias, Endpoint, UIComponent)):
                updated[pos] = replace(target, embedding=vec, embedding_model=provider.model_name)
        return tuple(updated), len(vectors), None

    @staticmethod
    def _validate_vectors(
        vectors: tuple[tuple[float, ...], ...],
        expected_count: int,
        model_name: str,
    ) -> ValidationIssue | None:
        if len(vectors) != expected_count:
            return ValidationIssue(
                code="PROVIDER_ERROR",
                file="embedding_provider",
                location=model_name,
                message=(
                    f"Embedding count mismatch: expected {expected_count}, got {len(vectors)}."
                ),
            )
        dims = {len(v) for v in vectors}
        if 0 in dims or len(dims) > 1:
            return ValidationIssue(
                code="PROVIDER_ERROR",
                file="embedding_provider",
                location=model_name,
                message="Embedding vectors must be non-empty with uniform dimensionality.",
            )
        if any(not math.isfinite(val) for vec in vectors for val in vec):
            return ValidationIssue(
                code="PROVIDER_ERROR",
                file="embedding_provider",
                location=model_name,
                message="Embedding vectors must contain only finite floats.",
            )
        return None

    def _run_stage2(
        self,
        options: IngestionOptions,
    ) -> tuple[
        tuple[GraphEdge, ...],
        InferredMutationCounts,
        tuple[ValidationIssue, ...],
        ValidationIssue | None,
    ]:
        empty_counts = InferredMutationCounts(created=0, updated=0, unchanged=0, by_type=())
        provider = options.link_inference_provider
        if provider is None:
            return (), empty_counts, (), None

        context = self._repository.load_unmapped_linking_context(max_items=options.max_stage2_items)
        has_unmapped = bool(
            context.unmapped_dtos
            or context.unmapped_properties
            or context.unmapped_endpoints
            or context.unmapped_ui_components
        )
        if not has_unmapped or not context.domain_entities:
            return (), empty_counts, (), None

        try:
            candidates = provider.propose_links(context)
        except Exception as exc:  # noqa: BLE001 - boundary provider error converted to report issue
            issue = ValidationIssue(
                code="PROVIDER_ERROR",
                file="stage2_provider",
                location=provider.model_name,
                message=f"Stage 2 link inference failed: {exc}",
            )
            return (), empty_counts, (), issue

        verified_keys = self._repository.load_verified_cross_layer_keys()
        known_types = self._repository.load_reference_index().node_type_map()
        accepted_edges, warnings = filter_stage2_candidates(candidates, verified_keys, known_types)
        counts = self._repository.apply_inferred_links(accepted_edges)
        return accepted_edges, counts, warnings, None

    def _build_success_report(
        self,
        run_ctx: _RunContext,
        payload: _SuccessPayload,
    ) -> IngestionReport:
        delta = payload.delta
        merged_edges = _merge_edge_counts(delta.edge_counts, payload.inferred_delta.by_type)
        node_summary = NodeReportSummary(
            total_created=sum(c.created for _, c in delta.node_counts),
            total_updated=sum(c.updated for _, c in delta.node_counts),
            total_unchanged=sum(c.unchanged for _, c in delta.node_counts),
            by_type=delta.node_counts,
        )
        edge_summary = EdgeReportSummary(
            total_created=sum(c.created for _, c in merged_edges),
            total_updated=sum(c.updated for _, c in merged_edges),
            total_unchanged=sum(c.unchanged for _, c in merged_edges),
            verified_created=delta.verified_created,
            verified_updated=delta.verified_updated,
            inferred_created=payload.inferred_delta.created,
            inferred_updated=payload.inferred_delta.updated,
            by_type=merged_edges,
        )
        pending_review = tuple(
            InferredLinkSummary(
                edge_id=e.edge_id,
                edge_type=e.edge_type,
                source_id=e.source_id,
                target_id=e.target_id,
                confidence=e.confidence if e.confidence is not None else 0.0,
                verified=False,
            )
            for e in payload.inferred_edges
        )
        duration_ms = int((time.perf_counter() - run_ctx.started) * 1000)
        return IngestionReport(
            schema_version=REPORT_SCHEMA_VERSION,
            run_id=run_ctx.run_id,
            status="success",
            duration_ms=duration_ms,
            sources=run_ctx.descriptors,
            nodes=node_summary,
            edges=edge_summary,
            embeddings=payload.embeddings,
            deprecated_endpoints=delta.deprecated_endpoints,
            unmapped=payload.unmapped,
            inferred_links_pending_review=pending_review,
            warnings=payload.warnings,
            errors=(),
        )

    def _build_failed_report(
        self,
        run_ctx: _RunContext,
        errors: tuple[ValidationIssue, ...],
        *,
        warnings: tuple[ValidationIssue, ...] = (),
    ) -> IngestionReport:
        duration_ms = int((time.perf_counter() - run_ctx.started) * 1000)
        report = IngestionReport(
            schema_version=REPORT_SCHEMA_VERSION,
            run_id=run_ctx.run_id,
            status="failed",
            duration_ms=duration_ms,
            sources=run_ctx.descriptors,
            nodes=NodeReportSummary(0, 0, 0, ()),
            edges=EdgeReportSummary(0, 0, 0, 0, 0, 0, 0, ()),
            embeddings=EmbeddingReportSummary(
                enabled=run_ctx.options.embedding_provider is not None,
                generated=0,
            ),
            deprecated_endpoints=(),
            unmapped=UnmappedSummary(),
            inferred_links_pending_review=(),
            warnings=warnings,
            errors=errors,
        )
        self._log_summary(report)
        return report

    @staticmethod
    def _log_summary(report: IngestionReport) -> None:
        LOGGER.info(
            "ingestion_completed run_id=%s status=%s sources=%d "
            "nodes_created=%d nodes_updated=%d edges_created=%d edges_updated=%d "
            "duration_ms=%d errors=%d",
            report.run_id,
            report.status,
            len(report.sources),
            report.nodes.total_created,
            report.nodes.total_updated,
            report.edges.total_created,
            report.edges.total_updated,
            report.duration_ms,
            len(report.errors),
        )


def _merge_edge_counts(
    base: tuple[tuple[EdgeType, MutationCounts], ...],
    extra: tuple[tuple[EdgeType, MutationCounts], ...],
) -> tuple[tuple[EdgeType, MutationCounts], ...]:
    merged: dict[EdgeType, MutationCounts] = dict(base)
    for et, counts in extra:
        prev = merged.get(et, MutationCounts())
        merged[et] = MutationCounts(
            created=prev.created + counts.created,
            updated=prev.updated + counts.updated,
            unchanged=prev.unchanged + counts.unchanged,
        )
    return tuple((et, merged[et]) for et in sorted(merged, key=lambda x: x.value))
