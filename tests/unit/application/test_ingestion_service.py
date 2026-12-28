"""Offline unit tests for IngestionService using pure in-memory fakes."""

import logging
import math

import pytest

from reality_check.application.ingestion_service import IngestionOptions, IngestionService
from reality_check.application.ports import ArtifactSource, ParseOutcome
from reality_check.domain.edges import CandidateLink, GraphEdge, make_edge_id
from reality_check.domain.enums import (
    ArtifactKind,
    CoverageLevel,
    EdgeType,
    LifecycleStatus,
    NodeType,
    SchemaKind,
)
from reality_check.domain.nodes import (
    DomainEntity,
    Endpoint,
    SchemaDTO,
    Service,
    UIComponent,
    make_domain_entity_id,
    make_endpoint_id,
    make_schema_dto_id,
    make_service_id,
    make_ui_component_id,
)
from reality_check.domain.report import REPORT_SCHEMA_VERSION, ValidationIssue
from reality_check.domain.validation import PendingEdge, PendingNode
from tests.unit.application.fakes import (
    FakeArtifactParser,
    FakeEmbeddingProvider,
    FakeLinkInferenceProvider,
    InMemoryKnowledgeGraphRepository,
)


def _sample_domain_outcome(
    warnings: tuple[ValidationIssue, ...] = (),
) -> ParseOutcome:
    pid = make_domain_entity_id("Product")
    product = DomainEntity(pid, pid, "Product", "Item", "Catalog")
    return ParseOutcome(
        nodes=(PendingNode(product, "domain.yaml", "entities[0]"),),
        warnings=warnings,
    )


def _sample_service_outcome(include_legacy: bool = True) -> ParseOutcome:
    sid = make_service_id("Shop")
    svc = Service(sid, "Shop", "1.0", "https://shop", "core")
    ep1_id = make_endpoint_id("Shop", "getProduct")
    ep1 = Endpoint(ep1_id, "Shop", "getProduct", "GET", "/products", "Get", "")
    dto_id = make_schema_dto_id("Shop", SchemaKind.SHARED, "ProductDTO")
    dto = SchemaDTO(dto_id, "Shop", "ProductDTO", SchemaKind.SHARED, "{}")

    nodes = [
        PendingNode(svc, "api.yaml", "info"),
        PendingNode(ep1, "api.yaml", "paths./products.get"),
        PendingNode(dto, "api.yaml", "components.schemas.ProductDTO"),
    ]
    edges = [
        PendingEdge(
            GraphEdge(make_edge_id(EdgeType.EXPOSES, sid, ep1_id), EdgeType.EXPOSES, sid, ep1_id),
            "api.yaml",
            "paths./products.get",
        ),
        PendingEdge(
            GraphEdge(
                make_edge_id(EdgeType.IMPLEMENTS, dto_id, make_domain_entity_id("Product")),
                EdgeType.IMPLEMENTS,
                dto_id,
                make_domain_entity_id("Product"),
                verified=True,
                coverage=CoverageLevel.FULL,
            ),
            "api.yaml",
            "components.schemas.ProductDTO",
        ),
    ]
    ep_ids = [ep1_id]
    if include_legacy:
        ep2_id = make_endpoint_id("Shop", "legacyOp")
        ep2 = Endpoint(ep2_id, "Shop", "legacyOp", "POST", "/legacy", "Legacy", "")
        nodes.append(PendingNode(ep2, "api.yaml", "paths./legacy.post"))
        edges.append(
            PendingEdge(
                GraphEdge(
                    make_edge_id(EdgeType.EXPOSES, sid, ep2_id), EdgeType.EXPOSES, sid, ep2_id
                ),
                "api.yaml",
                "paths./legacy.post",
            )
        )
        ep_ids.append(ep2_id)
    return ParseOutcome(
        nodes=tuple(nodes),
        edges=tuple(edges),
        service_endpoints=(("Shop", tuple(ep_ids)),),
    )


def test_ingest_rejects_empty_sources_and_missing_parser(caplog: pytest.LogCaptureFixture) -> None:
    repo = InMemoryKnowledgeGraphRepository()
    service = IngestionService(repo, {})

    with caplog.at_level(logging.INFO, logger="reality_check.ingestion"):
        empty_report = service.ingest(())

    assert empty_report.schema_version == REPORT_SCHEMA_VERSION
    assert empty_report.status == "failed"
    assert empty_report.duration_ms >= 0
    assert empty_report.sources == ()
    assert empty_report.nodes.total_created == 0
    assert empty_report.nodes.total_updated == 0
    assert empty_report.nodes.total_unchanged == 0
    assert empty_report.edges.total_created == 0
    assert empty_report.edges.verified_created == 0
    assert empty_report.edges.inferred_created == 0
    assert empty_report.embeddings.enabled is False
    assert empty_report.embeddings.generated == 0
    assert empty_report.deprecated_endpoints == ()
    assert empty_report.inferred_links_pending_review == ()
    assert empty_report.errors[0].code == "SCHEMA_VALIDATION_ERROR"
    assert empty_report.errors[0].file == "<input>"
    assert empty_report.errors[0].location == "$"
    assert "At least one input artifact" in empty_report.errors[0].message
    assert any(
        f"run_id={empty_report.run_id}" in rec.message
        and "status=failed" in rec.message
        and "sources=0" in rec.message
        and "errors=1" in rec.message
        for rec in caplog.records
    )

    missing_parser = service.ingest(
        (ArtifactSource(ArtifactKind.DOMAIN_MODEL, "d.yaml", "entities: []"),)
    )
    assert missing_parser.status == "failed"
    assert missing_parser.errors[0].code == "UNSUPPORTED_ARTIFACT_KIND"
    assert missing_parser.errors[0].file == "d.yaml"
    assert missing_parser.errors[0].location == "$"
    assert "domain_model" in missing_parser.errors[0].message
    assert not repo.nodes


def test_ingest_domain_service_idempotency_and_endpoint_deprecation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repo = InMemoryKnowledgeGraphRepository()
    parse_warn = ValidationIssue("WARN", "domain.yaml", "entities[0]", "minor warning")
    service = IngestionService(
        repo,
        {
            ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(
                ArtifactKind.DOMAIN_MODEL, _sample_domain_outcome(warnings=(parse_warn,))
            ),
            ArtifactKind.OPENAPI: FakeArtifactParser(
                ArtifactKind.OPENAPI, _sample_service_outcome(include_legacy=True)
            ),
        },
    )
    sources = (
        ArtifactSource(ArtifactKind.DOMAIN_MODEL, "domain.yaml", ""),
        ArtifactSource(ArtifactKind.OPENAPI, "api.yaml", ""),
    )

    with caplog.at_level(logging.INFO, logger="reality_check.ingestion"):
        first = service.ingest(sources)

    assert first.schema_version == REPORT_SCHEMA_VERSION
    assert first.status == "success"
    assert first.duration_ms >= 0
    assert len(first.sources) == 2
    assert first.sources[0].kind is ArtifactKind.DOMAIN_MODEL
    assert first.sources[0].path == "domain.yaml"
    assert first.nodes.total_created == 5
    assert first.nodes.total_updated == 0
    assert first.nodes.total_unchanged == 0
    assert first.edges.total_created == 3
    assert first.edges.total_updated == 0
    assert first.edges.total_unchanged == 0
    assert first.edges.verified_created == 1
    assert first.edges.verified_updated == 0
    assert first.edges.inferred_created == 0
    assert first.edges.inferred_updated == 0
    assert first.warnings == (parse_warn,)
    assert first.unmapped.endpoints == (
        "endpoint:Shop:getProduct",
        "endpoint:Shop:legacyOp",
    )
    assert any(
        f"run_id={first.run_id}" in rec.message
        and "status=success" in rec.message
        and "sources=2" in rec.message
        and "nodes_created=5" in rec.message
        and "nodes_updated=0" in rec.message
        and "edges_created=3" in rec.message
        and "edges_updated=0" in rec.message
        and "errors=0" in rec.message
        for rec in caplog.records
    )

    second = service.ingest(sources)
    assert second.status == "success"
    assert second.nodes.total_created == 0
    assert second.nodes.total_updated == 0
    assert second.nodes.total_unchanged == 5
    assert second.edges.total_created == 0
    assert second.edges.total_unchanged == 3

    # Re-ingest v2 without legacyOp
    v2_service = IngestionService(
        repo,
        {
            ArtifactKind.OPENAPI: FakeArtifactParser(
                ArtifactKind.OPENAPI, _sample_service_outcome(include_legacy=False)
            )
        },
    )
    v2_report = v2_service.ingest((ArtifactSource(ArtifactKind.OPENAPI, "api_v2.yaml", ""),))
    assert v2_report.status == "success"
    assert len(v2_report.deprecated_endpoints) == 1
    assert v2_report.deprecated_endpoints[0].operation_id == "legacyOp"
    legacy_node = repo.get_node("endpoint:Shop:legacyOp")
    assert isinstance(legacy_node, Endpoint)
    assert legacy_node.status is LifecycleStatus.DEPRECATED


def test_ingest_aborts_atomically_on_parse_or_reference_error() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    warn = ValidationIssue("W", "bad.yaml", "$", "note")
    bad_parse = ParseOutcome(
        warnings=(warn,),
        errors=(ValidationIssue("SCHEMA_VALIDATION_ERROR", "bad.yaml", "$", "syntax"),),
    )
    service = IngestionService(
        repo, {ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(ArtifactKind.DOMAIN_MODEL, bad_parse)}
    )
    report = service.ingest((ArtifactSource(ArtifactKind.DOMAIN_MODEL, "bad.yaml", ""),))
    assert report.status == "failed"
    assert report.warnings == (warn,)
    assert report.nodes.total_created == 0
    assert not repo.nodes

    # Unresolved reference in OpenAPI without domain model
    ref_service = IngestionService(
        repo,
        {
            ArtifactKind.OPENAPI: FakeArtifactParser(
                ArtifactKind.OPENAPI, _sample_service_outcome(include_legacy=False)
            )
        },
    )
    ref_report = ref_service.ingest((ArtifactSource(ArtifactKind.OPENAPI, "api.yaml", ""),))
    assert ref_report.status == "failed"
    assert ref_report.errors[0].code == "UNRESOLVED_REFERENCE"
    assert not repo.nodes


def test_embeddings_and_stage2_linking_with_verified_protection_and_edge_merge() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    ui_id = make_ui_component_id("@ui/Banner", "PromoBanner")
    dto2_id = make_schema_dto_id("Shop", SchemaKind.SHARED, "ExtraDTO")
    ui_outcome = ParseOutcome(
        nodes=(
            PendingNode(
                UIComponent(ui_id, "PromoBanner", "@ui/Banner", "Banner", "{}"),
                "ui.json",
                "components[0]",
            ),
            PendingNode(
                SchemaDTO(dto2_id, "Shop", "ExtraDTO", SchemaKind.SHARED, "{}"),
                "ui.json",
                "components[1]",
            ),
        )
    )
    service = IngestionService(
        repo,
        {
            ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(
                ArtifactKind.DOMAIN_MODEL, _sample_domain_outcome()
            ),
            ArtifactKind.OPENAPI: FakeArtifactParser(
                ArtifactKind.OPENAPI, _sample_service_outcome(include_legacy=False)
            ),
            ArtifactKind.UI_CATALOG: FakeArtifactParser(ArtifactKind.UI_CATALOG, ui_outcome),
        },
    )
    sources = (
        ArtifactSource(ArtifactKind.DOMAIN_MODEL, "domain.yaml", ""),
        ArtifactSource(ArtifactKind.OPENAPI, "api.yaml", ""),
        ArtifactSource(ArtifactKind.UI_CATALOG, "ui.json", ""),
    )

    # Candidate tries to overwrite verified IMPLEMENTS + proposes new IMPLEMENTS (merges count!)
    # + proposes new RENDERS + proposes invalid target (triggers warning!)
    linker = FakeLinkInferenceProvider(
        candidates=(
            CandidateLink(
                EdgeType.IMPLEMENTS,
                make_schema_dto_id("Shop", SchemaKind.SHARED, "ProductDTO"),
                make_domain_entity_id("Product"),
                confidence=0.4,
                coverage=CoverageLevel.PARTIAL,
            ),
            CandidateLink(
                EdgeType.IMPLEMENTS,
                dto2_id,
                make_domain_entity_id("Product"),
                confidence=0.66,
                coverage=CoverageLevel.PARTIAL,
            ),
            CandidateLink(
                EdgeType.RENDERS,
                ui_id,
                make_domain_entity_id("Product"),
                confidence=0.75,
            ),
            CandidateLink(
                EdgeType.RENDERS,
                ui_id,
                "entity:Ghost",
                confidence=0.5,
            ),
        )
    )
    embedder = FakeEmbeddingProvider(model="embed-v1")
    report = service.ingest(
        sources,
        options=IngestionOptions(embedding_provider=embedder, link_inference_provider=linker),
    )
    assert report.status == "success"
    assert report.embeddings.enabled is True
    assert report.embeddings.generated == 3
    assert report.edges.verified_created == 1
    assert report.edges.inferred_created == 2
    assert report.edges.inferred_updated == 0
    assert (
        report.edges.total_created == 4
    )  # EXPOSES + verified IMPLEMENTS + inferred IMPLEMENTS + RENDERS
    by_type = dict(report.edges.by_type)
    assert by_type[EdgeType.IMPLEMENTS].created == 2
    assert len(report.inferred_links_pending_review) == 2
    assert all(link.verified is False for link in report.inferred_links_pending_review)
    assert len(report.warnings) == 1
    assert report.warnings[0].code == "STAGE2_INVALID_TARGET"

    persisted_entity = repo.get_node(make_domain_entity_id("Product"))
    assert isinstance(persisted_entity, DomainEntity)
    assert persisted_entity.embedding_model == "embed-v1"
    assert persisted_entity.embedding is not None

    impl_id = make_edge_id(
        EdgeType.IMPLEMENTS,
        make_schema_dto_id("Shop", SchemaKind.SHARED, "ProductDTO"),
        make_domain_entity_id("Product"),
    )
    assert repo.edges[impl_id].verified is True

    # Re-run Stage 2 with updated confidence -> updates idempotently without duplicates
    linker_v2 = FakeLinkInferenceProvider(
        candidates=(
            CandidateLink(
                EdgeType.RENDERS, ui_id, make_domain_entity_id("Product"), confidence=0.88
            ),
            CandidateLink(
                EdgeType.IMPLEMENTS,
                dto2_id,
                make_domain_entity_id("Product"),
                confidence=0.66,
                coverage=CoverageLevel.PARTIAL,
            ),
        )
    )
    report2 = service.ingest(
        sources,
        options=IngestionOptions(embedding_provider=embedder, link_inference_provider=linker_v2),
    )
    assert report2.status == "success"
    assert report2.edges.inferred_created == 0
    assert report2.edges.inferred_updated == 1
    by_type2 = dict(report2.edges.by_type)
    assert by_type2[EdgeType.IMPLEMENTS].unchanged == 2
    assert by_type2[EdgeType.RENDERS].updated == 1


def test_stage2_skips_when_nothing_unmapped_and_embeddings_skip_non_searchable() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    svc_id = make_service_id("OnlySvc")
    svc_outcome = ParseOutcome(
        nodes=(PendingNode(Service(svc_id, "OnlySvc", "1.0", "", ""), "s.yaml", "info"),)
    )
    service = IngestionService(
        repo,
        {
            ArtifactKind.OPENAPI: FakeArtifactParser(ArtifactKind.OPENAPI, svc_outcome),
        },
    )
    # Embedding provider raises if called; must NOT be called because Service is not searchable
    report = service.ingest(
        (ArtifactSource(ArtifactKind.OPENAPI, "s.yaml", ""),),
        options=IngestionOptions(
            embedding_provider=FakeEmbeddingProvider(error=AssertionError("should not be called")),
            link_inference_provider=FakeLinkInferenceProvider(
                error=AssertionError("should not be called")
            ),
        ),
    )
    assert report.status == "success"
    assert report.embeddings.enabled is True
    assert report.embeddings.generated == 0
    assert report.nodes.by_type[0][0] is NodeType.SERVICE


def test_embedding_and_stage2_provider_errors_are_handled_cleanly() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    service = IngestionService(
        repo,
        {
            ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(
                ArtifactKind.DOMAIN_MODEL, _sample_domain_outcome()
            )
        },
    )
    src = (ArtifactSource(ArtifactKind.DOMAIN_MODEL, "domain.yaml", ""),)

    err_report = service.ingest(
        src,
        options=IngestionOptions(
            embedding_provider=FakeEmbeddingProvider(model="m-err", error=TimeoutError("t"))
        ),
    )
    assert err_report.status == "failed"
    assert err_report.embeddings.enabled is True
    assert err_report.errors[0].code == "PROVIDER_ERROR"
    assert err_report.errors[0].file == "embedding_provider"
    assert err_report.errors[0].location == "m-err"
    assert not repo.nodes

    bad_cnt = service.ingest(
        src, options=IngestionOptions(embedding_provider=FakeEmbeddingProvider(vectors=()))
    )
    assert bad_cnt.status == "failed"
    assert bad_cnt.errors[0].code == "PROVIDER_ERROR"
    assert "expected 1, got 0" in bad_cnt.errors[0].message

    empty_vec = service.ingest(
        src, options=IngestionOptions(embedding_provider=FakeEmbeddingProvider(vectors=((),)))
    )
    assert empty_vec.status == "failed"
    assert "uniform dimensionality" in empty_vec.errors[0].message

    # Mismatched vector dimensions across 2 searchable nodes
    p1 = DomainEntity("entity:A", "entity:A", "A", "d", "C")
    p2 = DomainEntity("entity:B", "entity:B", "B", "d", "C")
    two_service = IngestionService(
        repo,
        {
            ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(
                ArtifactKind.DOMAIN_MODEL,
                ParseOutcome(
                    nodes=(
                        PendingNode(p1, "d.yaml", "e[0]"),
                        PendingNode(p2, "d.yaml", "e[1]"),
                    )
                ),
            )
        },
    )
    mismatch_dims = two_service.ingest(
        src,
        options=IngestionOptions(
            embedding_provider=FakeEmbeddingProvider(vectors=((1.0,), (1.0, 2.0)))
        ),
    )
    assert mismatch_dims.status == "failed"
    assert "uniform dimensionality" in mismatch_dims.errors[0].message

    bad_nan = service.ingest(
        src,
        options=IngestionOptions(
            embedding_provider=FakeEmbeddingProvider(vectors=((math.nan, 1.0),))
        ),
    )
    assert bad_nan.status == "failed"
    assert "finite floats" in bad_nan.errors[0].message

    service_full = IngestionService(
        repo,
        {
            ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(
                ArtifactKind.DOMAIN_MODEL, _sample_domain_outcome()
            ),
            ArtifactKind.OPENAPI: FakeArtifactParser(
                ArtifactKind.OPENAPI, _sample_service_outcome(include_legacy=False)
            ),
        },
    )
    stage2_err = service_full.ingest(
        (
            ArtifactSource(ArtifactKind.DOMAIN_MODEL, "domain.yaml", ""),
            ArtifactSource(ArtifactKind.OPENAPI, "api.yaml", ""),
        ),
        options=IngestionOptions(
            link_inference_provider=FakeLinkInferenceProvider(
                model="llm-err", error=RuntimeError("boom")
            )
        ),
    )
    assert stage2_err.status == "failed"
    assert stage2_err.errors[0].code == "PROVIDER_ERROR"
    assert stage2_err.errors[0].file == "stage2_provider"
    assert stage2_err.errors[0].location == "llm-err"
    assert "boom" in stage2_err.errors[0].message
