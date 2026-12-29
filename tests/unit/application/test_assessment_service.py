"""Offline unit tests for RequirementAssessmentService (RAG-enabled & RAG-disabled)."""

import logging

import pytest

from reality_check.application.assessment_service import (
    AssessmentConfig,
    KnowledgeGraphSnapshotService,
    RequirementAssessmentService,
)
from reality_check.application.ports import AssessmentProviderError, AssessmentProviderErrorCode
from reality_check.domain.assessment import RequirementInput
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import EdgeType, LifecycleStatus
from reality_check.domain.nodes import (
    DomainEntity,
    Endpoint,
    TermAlias,
    make_domain_entity_id,
    make_endpoint_id,
    make_term_alias_id,
)
from tests.unit.application.fakes import (
    FakeAssessmentLlmProvider,
    FakeEmbeddingProvider,
    InMemoryKnowledgeGraphRepository,
)


def _populated_repo() -> InMemoryKnowledgeGraphRepository:
    repo = InMemoryKnowledgeGraphRepository()
    cart_id = make_domain_entity_id("Cart")
    alias_id = make_term_alias_id("basket", "PRD")
    ep_id = make_endpoint_id("Orders", "deleteCartItemLegacy")

    repo.nodes[cart_id] = DomainEntity(
        cart_id, "cart", "Cart", "Shopping cart", "Checkout", (1.0, 0.0), "embed-v1"
    )
    repo.nodes[alias_id] = TermAlias(alias_id, "basket", "PRD", "glossary")
    repo.nodes[ep_id] = Endpoint(
        ep_id,
        "Orders",
        "deleteCartItemLegacy",
        "DELETE",
        "/v1/carts/{id}/items",
        "Legacy remove",
        "Deprecated endpoint",
        LifecycleStatus.DEPRECATED,
    )
    e1 = GraphEdge(
        make_edge_id(EdgeType.REFERS_TO, alias_id, cart_id),
        EdgeType.REFERS_TO,
        alias_id,
        cart_id,
        confidence=0.95,
    )
    e2 = GraphEdge(
        make_edge_id(EdgeType.WRITES, ep_id, cart_id, "delete"),
        EdgeType.WRITES,
        ep_id,
        cart_id,
        discriminator="delete",
        verified=True,
        operation="delete",
    )
    repo.edges[e1.edge_id] = e1
    repo.edges[e2.edge_id] = e2
    return repo


def test_rag_assessment_resolves_aliases_preserves_deprecated_and_is_deterministic(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repo = _populated_repo()
    llm = FakeAssessmentLlmProvider()
    svc = RequirementAssessmentService(repository=repo, llm_provider=llm)
    req = RequirementInput(description="Allow shoppers to remove items from their basket.")

    with caplog.at_level(logging.INFO, logger="reality_check"):
        first = svc.assess(req)
    second = svc.assess(req, use_rag=True)

    assert first.rag_enabled is True
    assert first.schema_version == "1.0"
    assert first.rationale == "Grounded assessment rationale."
    assert first.suggested_user_story == "As a Customer, I want to manage my Cart."
    assert first.suggested_acceptance_criteria == (
        "Given a Customer with a Cart, when an item is removed, then total updates.",
    )
    assert first.scores.overall_score == 4.1
    assert make_term_alias_id("basket", "PRD") in first.graph_evidence.node_ids
    assert make_domain_entity_id("Cart") in first.graph_evidence.node_ids
    # Deprecated endpoint linked to Cart is preserved for feasibility warnings
    assert make_endpoint_id("Orders", "deleteCartItemLegacy") in first.graph_evidence.node_ids
    assert len(first.graph_evidence.edge_ids) == 2
    assert first.graph_evidence == second.graph_evidence
    assert llm.calls[0][1] is not None
    assert any(
        "event=requirement_assessed" in rec.message
        and "use_rag=True" in rec.message
        and "model=fake-assess-llm" in rec.message
        and "evidence_nodes=3" in rec.message
        and "evidence_edges=2" in rec.message
        and "duration_ms=" in rec.message
        for rec in caplog.records
    )

    # Custom tight AssessmentConfig bounds cap context nodes & edges
    tight_svc = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        config=AssessmentConfig(max_seeds=1, max_hops=1, max_context_nodes=2, max_context_edges=1),
    )
    tight_res = tight_svc.assess(req, use_rag=True)
    assert len(tight_res.graph_evidence.node_ids) == 2
    assert len(tight_res.graph_evidence.edge_ids) == 1


def test_rag_assessment_handles_empty_graph_gracefully() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    llm = FakeAssessmentLlmProvider()
    svc = RequirementAssessmentService(repository=repo, llm_provider=llm)

    result = svc.assess(RequirementInput(description="Support gift cards"), use_rag=True)
    assert result.rag_enabled is True
    assert result.graph_evidence.node_ids == ()
    assert result.graph_evidence.edge_ids == ()
    assert llm.calls[0][1] is not None
    assert llm.calls[0][1].nodes == ()


def test_rag_assessment_uses_optional_embeddings_only_when_graph_has_embeddings() -> None:
    repo = _populated_repo()
    llm = FakeAssessmentLlmProvider()
    embedder = FakeEmbeddingProvider(vectors=((1.0, 0.0),))
    svc = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        embedding_provider=embedder,
        config=AssessmentConfig(vector_min_score=0.5),
    )

    # Requirement has no lexical match, so semantic vector seed must find Cart
    result = svc.assess(RequirementInput(description="Unrelated wording"), use_rag=True)
    assert make_domain_entity_id("Cart") in result.graph_evidence.node_ids

    # If graph has NO stored embeddings, embedder error is never triggered
    empty_repo = InMemoryKnowledgeGraphRepository()
    failing_embedder = FakeEmbeddingProvider(error=RuntimeError("should not be called"))
    svc_no_embs = RequirementAssessmentService(
        repository=empty_repo,
        llm_provider=llm,
        embedding_provider=failing_embedder,
    )
    res_empty = svc_no_embs.assess(RequirementInput(description="Anything"), use_rag=True)
    assert res_empty.graph_evidence.node_ids == ()

    # If graph HAS stored embeddings and embedder fails, raise typed AssessmentProviderError
    svc_fail = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        embedding_provider=FakeEmbeddingProvider(error=RuntimeError("conn refused")),
    )
    with pytest.raises(AssessmentProviderError) as exc_info:
        svc_fail.assess(RequirementInput(description="Test"), use_rag=True)
    assert exc_info.value.code is AssessmentProviderErrorCode.LLM_UNAVAILABLE

    # Existing AssessmentProviderError (e.g. timeout) propagates unchanged
    svc_timeout = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        embedding_provider=FakeEmbeddingProvider(
            error=AssessmentProviderError(AssessmentProviderErrorCode.LLM_TIMEOUT, "timed out")
        ),
    )
    with pytest.raises(AssessmentProviderError) as exc_t:
        svc_timeout.assess(RequirementInput(description="Test"), use_rag=True)
    assert exc_t.value.code is AssessmentProviderErrorCode.LLM_TIMEOUT

    # Empty vector list returned by embedder degrades cleanly
    svc_empty_vec = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        embedding_provider=FakeEmbeddingProvider(vectors=()),
    )
    res_empty_vec = svc_empty_vec.assess(RequirementInput(description="Unrelated"), use_rag=True)
    assert res_empty_vec.graph_evidence.node_ids == ()


def test_rag_disabled_executes_zero_repository_calls_and_matches_schema() -> None:
    repo = _populated_repo()
    llm = FakeAssessmentLlmProvider()
    embedder = FakeEmbeddingProvider(error=RuntimeError("must not call embedder"))
    svc = RequirementAssessmentService(
        repository=repo,
        llm_provider=llm,
        embedding_provider=embedder,
    )
    req = RequirementInput(description="Allow shoppers to remove items from their basket.")

    baseline = svc.assess(req, use_rag=False)
    assert repo.read_calls == 0
    assert baseline.rag_enabled is False
    assert baseline.schema_version == "1.0"
    assert baseline.graph_evidence.node_ids == ()
    assert baseline.graph_evidence.edge_ids == ()
    assert llm.calls[0][1] is None


def test_knowledge_graph_snapshot_service_builds_sorted_snapshot() -> None:
    repo = _populated_repo()
    svc = KnowledgeGraphSnapshotService(repository=repo)
    snap = svc.get_snapshot()
    assert snap.schema_version == "1.0"
    assert snap.summary.total_nodes == 3
    assert snap.summary.total_edges == 2
    assert snap.summary.nodes_by_plane.domain == 2
    assert snap.summary.nodes_by_plane.technical == 1
    assert snap.summary.cross_layer_edges.verified == 1
    assert snap.summary.cross_layer_edges.unverified == 0
