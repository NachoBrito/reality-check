"""Offline unit tests for deterministic QueryService traversal, alias, and hybrid retrieval."""

from reality_check.application.ports import ValidatedBatch
from reality_check.application.query_service import QueryService
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import (
    EdgeType,
    LifecycleStatus,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.nodes import (
    DomainEntity,
    Endpoint,
    TermAlias,
    UIComponent,
    make_domain_entity_id,
    make_endpoint_id,
    make_term_alias_id,
    make_ui_component_id,
)
from reality_check.domain.query import HybridQuery, TraversalQuery, VectorSearchQuery
from tests.unit.application.fakes import InMemoryKnowledgeGraphRepository


def _build_seeded_repo() -> InMemoryKnowledgeGraphRepository:
    repo = InMemoryKnowledgeGraphRepository()
    p_id = make_domain_entity_id("Product")
    product = DomainEntity(p_id, p_id, "Product", "Sellable item", "Catalog", (1.0, 0.0), "m")
    a_id = make_term_alias_id("SKU", "PRD")
    alias = TermAlias(a_id, "SKU", "PRD", "glossary", (0.9, 0.1), "m")
    ui_id = make_ui_component_id("@ui/Card", "ProductCard")
    ui = UIComponent(ui_id, "ProductCard", "@ui/Card", "Card", "{}", (0.8, 0.2), "m")
    ep_id = make_endpoint_id("Catalog", "oldGet")
    ep_dep = Endpoint(
        ep_id,
        "Catalog",
        "oldGet",
        "GET",
        "/old",
        "Old",
        "",
        LifecycleStatus.DEPRECATED,
        (1.0, 0.0),
        "m",
    )
    edges = (
        GraphEdge(
            make_edge_id(EdgeType.REFERS_TO, a_id, p_id),
            EdgeType.REFERS_TO,
            a_id,
            p_id,
            confidence=0.95,
        ),
        GraphEdge(
            make_edge_id(EdgeType.RENDERS, ui_id, p_id),
            EdgeType.RENDERS,
            ui_id,
            p_id,
            verified=False,
            confidence=0.7,
        ),
        GraphEdge(
            make_edge_id(EdgeType.READS, ep_id, p_id, "get"),
            EdgeType.READS,
            ep_id,
            p_id,
            discriminator="get",
            verified=True,
            operation="get",
        ),
    )
    repo.apply_ingestion_batch(ValidatedBatch(nodes=(product, alias, ui, ep_dep), edges=edges))
    return repo


def test_query_service_get_node_and_alias_resolution() -> None:
    qs = QueryService(_build_seeded_repo())
    assert qs.get_node("   ") is None
    assert qs.get_node("  entity:Product  ") is not None

    matches = qs.resolve_term_alias("sku", context="PRD")
    assert len(matches) == 1
    assert matches[0].entity.canonical_name == "Product"
    assert matches[0].confidence == 0.95
    assert qs.resolve_term_alias("sku", context="Other") == ()
    assert len(qs.resolve_term_alias("sku")) == 1


def test_query_service_traverse_filters_verified_and_deprecated() -> None:
    qs = QueryService(_build_seeded_repo())
    all_res = qs.traverse(
        TraversalQuery(
            start_node_ids=("entity:Product",),
            direction=TraversalDirection.INCOMING,
            max_hops=1,
            verified_only=False,
            include_deprecated=True,
        )
    )
    assert len(all_res.nodes) == 4
    assert len(all_res.edges) == 3

    strict_res = qs.traverse(
        TraversalQuery(
            start_node_ids=("entity:Product",),
            direction=TraversalDirection.INCOMING,
            max_hops=1,
            verified_only=True,
            include_deprecated=False,
        )
    )
    assert strict_res.evidence_node_ids == ("alias:PRD:sku", "entity:Product")
    assert len(strict_res.evidence_edge_ids) == 1


def test_query_service_vector_search_and_hybrid_retrieve() -> None:
    qs = QueryService(_build_seeded_repo())
    vec_active = qs.vector_search(
        VectorSearchQuery(
            query_vector=(1.0, 0.0),
            node_types=(NodeType.ENDPOINT,),
            top_k=5,
            include_deprecated=False,
        )
    )
    assert vec_active == ()
    vec_with_dep = qs.vector_search(
        VectorSearchQuery(
            query_vector=(1.0, 0.0),
            node_types=(NodeType.ENDPOINT,),
            top_k=5,
            include_deprecated=True,
        )
    )
    assert [h.node_id for h in vec_with_dep] == ["endpoint:Catalog:oldGet"]

    hybrid_0 = qs.hybrid_retrieve(
        HybridQuery(
            query_vector=(1.0, 0.0),
            seed_node_types=(NodeType.DOMAIN_ENTITY,),
            top_k=1,
            max_hops=0,
        )
    )
    assert [m.node_id for m in hybrid_0.seed_matches] == ["entity:Product"]
    assert [n.node_id for n in hybrid_0.nodes] == ["entity:Product"]
    assert hybrid_0.edges == ()
    assert hybrid_0.evidence_node_ids == ("entity:Product",)
    assert hybrid_0.evidence_edge_ids == ()

    hybrid_filtered = qs.hybrid_retrieve(
        HybridQuery(
            query_vector=(1.0, 0.0),
            seed_node_types=(NodeType.DOMAIN_ENTITY,),
            top_k=1,
            max_hops=1,
            edge_types=(EdgeType.RENDERS,),
            verified_only=False,
            include_deprecated=False,
        )
    )
    assert hybrid_filtered.evidence_node_ids == ("entity:Product", "ui:@ui/Card:ProductCard")
    assert len(hybrid_filtered.evidence_edge_ids) == 1

    hybrid_with_dep = qs.hybrid_retrieve(
        HybridQuery(
            query_vector=(1.0, 0.0),
            seed_node_types=(NodeType.DOMAIN_ENTITY,),
            top_k=1,
            max_hops=1,
            edge_types=(EdgeType.READS,),
            verified_only=True,
            include_deprecated=True,
        )
    )
    assert hybrid_with_dep.evidence_node_ids == ("endpoint:Catalog:oldGet", "entity:Product")

    no_hits = qs.hybrid_retrieve(
        HybridQuery(
            query_vector=(0.0, 1.0),
            seed_node_types=(NodeType.DOMAIN_ENTITY,),
            min_score=0.99,
        )
    )
    assert no_hits.seed_matches == ()
    assert no_hits.nodes == ()
    assert no_hits.edges == ()
    assert no_hits.evidence_node_ids == ()
    assert no_hits.evidence_edge_ids == ()
