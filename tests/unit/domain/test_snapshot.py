"""Offline unit tests for deterministic knowledge graph snapshot projection."""

import pytest

from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import (
    CoverageLevel,
    EdgeType,
    GraphPlane,
    LifecycleStatus,
    NodeType,
    RuleSeverity,
    SchemaKind,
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
    make_attribute_id,
    make_business_rule_id,
    make_domain_entity_id,
    make_endpoint_id,
    make_schema_dto_id,
    make_schema_property_id,
    make_service_id,
    make_standard_concept_id,
    make_term_alias_id,
    make_ui_component_id,
)
from reality_check.domain.snapshot import (
    SNAPSHOT_SCHEMA_VERSION,
    CrossLayerEdgeSummary,
    GraphSnapshotSummary,
    KnowledgeGraphSnapshot,
    PlaneNodeSummary,
    SnapshotEdge,
    SnapshotNode,
    build_knowledge_graph_snapshot,
)


def _all_ten_node_types() -> tuple[GraphNode, ...]:
    p_id = make_domain_entity_id("Product")
    dto_id = make_schema_dto_id("Catalog", SchemaKind.RESPONSE, "ProductDTO")
    return (
        DomainEntity(p_id, "e1", "Product", "Sellable item", "Catalog", (0.5, 0.5), "nomic-embed"),
        Attribute(make_attribute_id("Product", "sku"), "a1", "Product", "sku", "string", True, ""),
        TermAlias(make_term_alias_id("item", "PRD"), "item", "PRD", "glossary"),
        BusinessRule(make_business_rule_id("BR-1"), "BR-1", "SKU required", RuleSeverity.ERROR),
        StandardConcept(
            make_standard_concept_id("Schema.org", "schema:Product"),
            "schema:Product",
            "Schema.org",
            "Product",
            "28.1",
            "Standard product",
        ),
        Service(make_service_id("Catalog"), "Catalog", "1.0", "https://api", "core"),
        Endpoint(
            make_endpoint_id("Catalog", "oldGet"),
            "Catalog",
            "oldGet",
            "GET",
            "/v1/products/{id}",
            "Old get",
            "Legacy",
            LifecycleStatus.DEPRECATED,
            (0.2, 0.8),
            "nomic-embed",
        ),
        SchemaDTO(dto_id, "Catalog", "ProductDTO", SchemaKind.RESPONSE, "{}"),
        SchemaProperty(
            make_schema_property_id("Catalog", SchemaKind.RESPONSE, "ProductDTO", "sku"),
            dto_id,
            "sku",
            "string",
            True,
            ("A", "B"),
        ),
        UIComponent(
            make_ui_component_id("@ui/ProductCard", "ProductCard"),
            "ProductCard",
            "@ui/ProductCard",
            "Card UI",
            "{}",
        ),
    )


def test_build_snapshot_covers_all_ten_node_types_planes_labels_and_embeddings() -> None:
    nodes = _all_ten_node_types()
    p_id = make_domain_entity_id("Product")
    ep_id = make_endpoint_id("Catalog", "oldGet")
    dto_id = make_schema_dto_id("Catalog", SchemaKind.RESPONSE, "ProductDTO")
    ui_id = make_ui_component_id("@ui/ProductCard", "ProductCard")
    al_id = make_term_alias_id("item", "PRD")
    svc_id = make_service_id("Catalog")
    attr_id = make_attribute_id("Product", "sku")
    rule_id = make_business_rule_id("BR-1")
    std_id = make_standard_concept_id("Schema.org", "schema:Product")
    prop_id = make_schema_property_id("Catalog", SchemaKind.RESPONSE, "ProductDTO", "sku")

    edges = (
        GraphEdge(
            make_edge_id(EdgeType.REFERS_TO, al_id, p_id),
            EdgeType.REFERS_TO,
            al_id,
            p_id,
            confidence=0.95,
        ),
        GraphEdge(
            make_edge_id(EdgeType.RELATES_TO, p_id, p_id),
            EdgeType.RELATES_TO,
            p_id,
            p_id,
            relation_type="related_to",
            cardinality="0..*",
        ),
        GraphEdge(
            make_edge_id(EdgeType.IMPLEMENTS, dto_id, p_id),
            EdgeType.IMPLEMENTS,
            dto_id,
            p_id,
            verified=True,
            coverage=CoverageLevel.FULL,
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
            make_edge_id(EdgeType.RETURNS, ep_id, dto_id, "200"),
            EdgeType.RETURNS,
            ep_id,
            dto_id,
            discriminator="200",
            status_code="200",
        ),
        GraphEdge(
            make_edge_id(EdgeType.READS, ep_id, p_id, "read"),
            EdgeType.READS,
            ep_id,
            p_id,
            discriminator="read",
            verified=True,
            operation="read",
        ),
    )

    snap = build_knowledge_graph_snapshot(tuple(reversed(nodes)), tuple(reversed(edges)))
    assert snap.schema_version == SNAPSHOT_SCHEMA_VERSION
    assert snap.summary.total_nodes == 10
    assert snap.summary.total_edges == 6
    assert snap.summary.nodes_by_plane == PlaneNodeSummary(domain=5, technical=5)
    assert snap.summary.cross_layer_edges == CrossLayerEdgeSummary(verified=2, unverified=1)
    assert [n.id for n in snap.nodes] == sorted(n.id for n in snap.nodes)
    assert [e.id for e in snap.edges] == sorted(e.id for e in snap.edges)

    by_id = {n.id: n for n in snap.nodes}
    assert by_id[p_id].plane is GraphPlane.DOMAIN
    assert by_id[p_id].label == "Product"
    assert by_id[p_id].has_embedding is True
    assert dict(by_id[p_id].properties) == {
        "bounded_context": "Catalog",
        "canonical_name": "Product",
        "description": "Sellable item",
        "embedding_model": "nomic-embed",
        "entity_id": "e1",
    }
    assert by_id[al_id].has_embedding is False
    assert dict(by_id[al_id].properties) == {
        "context": "PRD",
        "source": "glossary",
        "term": "item",
    }
    assert dict(by_id[attr_id].properties) == {
        "attribute_id": "a1",
        "data_type": "string",
        "description": "",
        "entity_canonical_name": "Product",
        "name": "sku",
        "required": True,
    }
    assert dict(by_id[rule_id].properties) == {
        "description": "SKU required",
        "rule_id": "BR-1",
        "severity": "error",
    }
    assert dict(by_id[std_id].properties) == {
        "concept_id": "schema:Product",
        "description": "Standard product",
        "type_name": "Product",
        "version": "28.1",
        "vocabulary": "Schema.org",
    }
    assert by_id[svc_id].status is LifecycleStatus.ACTIVE
    assert dict(by_id[svc_id].properties) == {
        "base_url": "https://api",
        "name": "Catalog",
        "owner_team": "core",
        "version": "1.0",
    }
    assert by_id[ep_id].plane is GraphPlane.TECHNICAL
    assert by_id[ep_id].label == "GET /v1/products/{id}"
    assert by_id[ep_id].status is LifecycleStatus.DEPRECATED
    assert dict(by_id[ep_id].properties)["embedding_model"] == "nomic-embed"
    assert dict(by_id[dto_id].properties)["schema_type"] == "response"
    assert dict(by_id[prop_id].properties)["enum_values"] == ("A", "B")
    assert by_id[ui_id].label == "ProductCard"
    assert by_id[attr_id].label == "Product.sku"
    assert by_id[std_id].label == "Schema.org:Product"

    edge_by_type = {e.edge_type: e for e in snap.edges}
    assert dict(edge_by_type[EdgeType.RELATES_TO].properties) == {
        "cardinality": "0..*",
        "relation_type": "related_to",
    }
    assert dict(edge_by_type[EdgeType.IMPLEMENTS].properties) == {"coverage": "full"}
    assert dict(edge_by_type[EdgeType.RETURNS].properties) == {"status_code": "200"}
    assert dict(edge_by_type[EdgeType.READS].properties) == {"operation": "read"}


def test_build_snapshot_includes_embedding_model_on_alias_and_ui() -> None:
    al_id = make_term_alias_id("item", "PRD")
    ui_id = make_ui_component_id("@ui/ProductCard", "ProductCard")
    emb_snap = build_knowledge_graph_snapshot(
        (
            TermAlias(al_id, "item", "PRD", "glossary", (1.0,), "m1"),
            UIComponent(ui_id, "ProductCard", "@ui/ProductCard", "Card", "{}", (1.0,), "m2"),
        ),
        (),
    )
    emb_by_id = {n.id: n for n in emb_snap.nodes}
    assert emb_by_id[al_id].has_embedding is True
    assert dict(emb_by_id[al_id].properties)["embedding_model"] == "m1"
    assert emb_by_id[ui_id].has_embedding is True
    assert dict(emb_by_id[ui_id].properties)["embedding_model"] == "m2"


def test_build_snapshot_empty_graph_and_invariants() -> None:
    empty = build_knowledge_graph_snapshot((), ())
    assert empty.nodes == ()
    assert empty.edges == ()
    assert empty.summary.total_nodes == 0
    assert empty.summary.total_edges == 0
    assert empty.summary.nodes_by_type == ()
    assert empty.summary.edges_by_type == ()
    assert empty.summary.nodes_by_plane == PlaneNodeSummary(domain=0, technical=0)
    assert empty.summary.cross_layer_edges == CrossLayerEdgeSummary(verified=0, unverified=0)

    with pytest.raises(ValueError, match=r"SnapshotNode\.id"):
        SnapshotNode(" ", NodeType.DOMAIN_ENTITY, GraphPlane.DOMAIN, "L", False)
    with pytest.raises(ValueError, match=r"SnapshotNode\.label"):
        SnapshotNode("n1", NodeType.DOMAIN_ENTITY, GraphPlane.DOMAIN, " ", False)
    with pytest.raises(ValueError, match=r"SnapshotEdge\.id"):
        SnapshotEdge(" ", EdgeType.EXPOSES, "s", "t")
    with pytest.raises(ValueError, match=r"SnapshotEdge\.source"):
        SnapshotEdge("e1", EdgeType.EXPOSES, " ", "t")
    with pytest.raises(ValueError, match=r"SnapshotEdge\.target"):
        SnapshotEdge("e1", EdgeType.EXPOSES, "s", " ")
    with pytest.raises(ValueError, match=r"PlaneNodeSummary\.domain"):
        PlaneNodeSummary(-1, 0)
    with pytest.raises(ValueError, match=r"PlaneNodeSummary\.technical"):
        PlaneNodeSummary(0, -1)
    with pytest.raises(ValueError, match=r"CrossLayerEdgeSummary\.verified"):
        CrossLayerEdgeSummary(-1, 0)
    with pytest.raises(ValueError, match=r"CrossLayerEdgeSummary\.unverified"):
        CrossLayerEdgeSummary(0, -1)
    with pytest.raises(ValueError, match=r"GraphSnapshotSummary\.total_nodes"):
        GraphSnapshotSummary(-1, 0, (), (), PlaneNodeSummary(0, 0), CrossLayerEdgeSummary(0, 0))
    with pytest.raises(ValueError, match=r"GraphSnapshotSummary\.total_edges"):
        GraphSnapshotSummary(0, -1, (), (), PlaneNodeSummary(0, 0), CrossLayerEdgeSummary(0, 0))
    with pytest.raises(ValueError, match=r"KnowledgeGraphSnapshot\.schema_version"):
        KnowledgeGraphSnapshot(empty.summary, (), (), schema_version=" ")
