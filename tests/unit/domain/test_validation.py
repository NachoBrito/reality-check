"""Unit tests for pure domain batch validation, referential integrity, and Stage 2 filtering."""

from reality_check.domain.edges import CandidateLink, CrossLayerKey, GraphEdge, make_edge_id
from reality_check.domain.enums import CoverageLevel, EdgeType, NodeType, SchemaKind
from reality_check.domain.nodes import (
    DomainEntity,
    SchemaDTO,
    UIComponent,
    make_domain_entity_id,
    make_schema_dto_id,
    make_ui_component_id,
)
from reality_check.domain.validation import (
    PendingEdge,
    PendingNode,
    ReferenceIndex,
    filter_stage2_candidates,
    validate_ingestion_batch,
)


def _product_entity() -> DomainEntity:
    nid = make_domain_entity_id("Product")
    return DomainEntity(nid, nid, "Product", "Catalog item", "Catalog")


def test_reference_index_active_endpoints_map() -> None:
    idx = ReferenceIndex(
        node_types_by_id=(("entity:Product", NodeType.DOMAIN_ENTITY),),
        active_endpoints_by_service=(("Shop", ("endpoint:Shop:a", "endpoint:Shop:b")),),
    )
    assert idx.node_type_map() == {"entity:Product": NodeType.DOMAIN_ENTITY}
    assert idx.active_endpoints_map() == {"Shop": frozenset({"endpoint:Shop:a", "endpoint:Shop:b"})}


def test_validate_batch_detects_duplicate_natural_keys() -> None:
    ent = _product_entity()
    nodes, edges, issues = validate_ingestion_batch(
        pending_nodes=(
            PendingNode(ent, "domain.yaml", "entities[0]"),
            PendingNode(ent, "domain.yaml", "entities[1]"),
        ),
        pending_edges=(),
        existing_index=ReferenceIndex(),
    )
    assert len(nodes) == 1
    assert edges == ()
    assert len(issues) == 1
    assert issues[0].code == "DUPLICATE_KEY"
    assert issues[0].file == "domain.yaml"
    assert issues[0].location == "entities[1]"
    assert "DomainEntity" in issues[0].message
    assert "domain.yaml:entities[0]" in issues[0].message


def test_validate_batch_resolves_cross_artifact_refs_and_sorts_deterministically() -> None:
    ent_b = DomainEntity("entity:Cart", "entity:Cart", "Cart", "Cart", "Cart")
    ent_a = _product_entity()
    dto_id = make_schema_dto_id("Catalog", SchemaKind.SHARED, "ProductDTO")
    dto = SchemaDTO(dto_id, "Catalog", "ProductDTO", SchemaKind.SHARED, "{}")
    impl_edge = GraphEdge(
        edge_id=make_edge_id(EdgeType.IMPLEMENTS, dto_id, ent_a.node_id),
        edge_type=EdgeType.IMPLEMENTS,
        source_id=dto_id,
        target_id=ent_a.node_id,
        verified=True,
        coverage=CoverageLevel.FULL,
    )

    nodes, edges, issues = validate_ingestion_batch(
        pending_nodes=(
            PendingNode(dto, "api.yaml", "components.schemas.ProductDTO"),
            PendingNode(ent_b, "domain.yaml", "entities[0]"),
        ),
        pending_edges=(PendingEdge(impl_edge, "api.yaml", "components.schemas.ProductDTO"),),
        existing_index=ReferenceIndex(node_types_by_id=((ent_a.node_id, NodeType.DOMAIN_ENTITY),)),
    )
    assert issues == ()
    assert [n.node_id for n in nodes] == [dto_id, "entity:Cart"]
    assert edges == (impl_edge,)


def test_validate_batch_rejects_unresolved_source_and_target_and_type_mismatches() -> None:
    ui_id = make_ui_component_id("@ui/Card", "ProductCard")
    ui = UIComponent(ui_id, "ProductCard", "@ui/Card", "desc", "{}")
    missing_src = GraphEdge(
        edge_id=make_edge_id(EdgeType.RENDERS, "ui:@ui/Missing:M", "entity:Product"),
        edge_type=EdgeType.RENDERS,
        source_id="ui:@ui/Missing:M",
        target_id="entity:Product",
        verified=True,
    )
    bad_src_type = GraphEdge(
        edge_id=make_edge_id(EdgeType.RENDERS, "entity:Product", "entity:Product"),
        edge_type=EdgeType.RENDERS,
        source_id="entity:Product",
        target_id="entity:Product",
        verified=True,
    )
    bad_missing = GraphEdge(
        edge_id=make_edge_id(EdgeType.RENDERS, ui_id, "entity:Ghost"),
        edge_type=EdgeType.RENDERS,
        source_id=ui_id,
        target_id="entity:Ghost",
        verified=True,
    )
    bad_tgt_type = GraphEdge(
        edge_id=make_edge_id(EdgeType.RENDERS, ui_id, ui_id),
        edge_type=EdgeType.RENDERS,
        source_id=ui_id,
        target_id=ui_id,
        verified=True,
    )

    _, edges, issues = validate_ingestion_batch(
        pending_nodes=(PendingNode(ui, "ui.json", "components[0]"),),
        pending_edges=(
            PendingEdge(missing_src, "ui.json", "loc0"),
            PendingEdge(bad_src_type, "ui.json", "loc1"),
            PendingEdge(bad_missing, "ui.json", "loc2"),
            PendingEdge(bad_tgt_type, "ui.json", "loc3"),
        ),
        existing_index=ReferenceIndex(
            node_types_by_id=(("entity:Product", NodeType.DOMAIN_ENTITY),)
        ),
    )
    assert edges == ()
    assert len(issues) == 4
    assert all(issue.code == "UNRESOLVED_REFERENCE" for issue in issues)
    assert "Unresolved source UIComponent reference" in issues[0].message
    assert "Invalid source type for RENDERS" in issues[1].message
    assert "Unresolved target DomainEntity reference" in issues[2].message
    assert "Invalid target type for RENDERS" in issues[3].message


def test_filter_stage2_candidates_protects_verified_links_and_drops_invalid_targets() -> None:
    known = {
        "ui:@ui/Card:Card": NodeType.UI_COMPONENT,
        "entity:Product": NodeType.DOMAIN_ENTITY,
        "entity:Order": NodeType.DOMAIN_ENTITY,
    }
    verified_key = CrossLayerKey(
        edge_type=EdgeType.RENDERS,
        source_id="ui:@ui/Card:Card",
        target_id="entity:Product",
    )
    candidates = (
        CandidateLink(EdgeType.RENDERS, "ui:@ui/Card:Card", "entity:Product", confidence=0.5),
        CandidateLink(EdgeType.RENDERS, "ui:@ui/Card:Card", "entity:Order", confidence=0.82),
        CandidateLink(EdgeType.RENDERS, "ui:@ui/Card:Card", "entity:Missing", confidence=0.9),
        CandidateLink(EdgeType.RENDERS, "entity:Product", "entity:Order", confidence=0.9),
    )

    accepted, warnings = filter_stage2_candidates(candidates, frozenset({verified_key}), known)
    assert len(accepted) == 1
    assert accepted[0].target_id == "entity:Order"
    assert accepted[0].verified is False
    assert accepted[0].confidence == 0.82
    assert len(warnings) == 2
    assert warnings[0].code == "STAGE2_INVALID_TARGET"
    assert warnings[0].file == "stage2"
    assert warnings[0].location == "RENDERS:ui:@ui/Card:Card->entity:Missing"
    assert "unknown or mismatched" in warnings[0].message
