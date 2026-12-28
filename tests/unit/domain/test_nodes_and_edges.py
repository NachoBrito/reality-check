"""Unit tests for domain node, edge, report, and query value objects."""

import math
from collections.abc import Callable

import pytest

from reality_check.domain.edges import CandidateLink, GraphEdge, make_edge_id
from reality_check.domain.enums import (
    CoverageLevel,
    EdgeType,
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
    SchemaDTO,
    SchemaProperty,
    Service,
    StandardConcept,
    TermAlias,
    UIComponent,
    derive_operation_id,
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
    normalize_term,
)
from reality_check.domain.query import HybridQuery, TraversalQuery, VectorSearchQuery
from reality_check.domain.report import (
    REPORT_SCHEMA_VERSION,
    EdgeReportSummary,
    EmbeddingReportSummary,
    IngestionReport,
    NodeReportSummary,
    UnmappedSummary,
    ValidationIssue,
)


def test_deterministic_id_builders_and_normalizers() -> None:
    assert normalize_term("  Shopping   Basket ") == "shopping basket"
    assert derive_operation_id(" GET ", "/v1/products/{id}/") == "get_v1_products_id"
    assert derive_operation_id("POST", "/") == "post_root"
    assert make_domain_entity_id(" Product ") == "entity:Product"
    assert make_attribute_id(" Product ", " sku ") == "attr:Product:sku"
    assert make_term_alias_id("  SKU ", " PRD ") == "alias:PRD:sku"
    assert make_business_rule_id(" BR-1 ") == "rule:BR-1"
    assert make_standard_concept_id(" Schema.org ", " schema:Product ") == (
        "std:Schema.org:schema:Product"
    )
    assert make_service_id(" Orders ") == "service:Orders"
    assert make_endpoint_id(" Orders ", " createOrder ") == "endpoint:Orders:createOrder"
    assert make_schema_dto_id(" Orders ", SchemaKind.SHARED, " OrderDTO ") == (
        "dto:Orders:shared:OrderDTO"
    )
    assert make_schema_property_id(" Orders ", SchemaKind.SHARED, " OrderDTO ", " id ") == (
        "prop:Orders:shared:OrderDTO:id"
    )
    assert make_ui_component_id(" @ui/Card ", " ProductCard ") == "ui:@ui/Card:ProductCard"


@pytest.mark.parametrize(
    ("fn", "args", "match"),
    [
        (normalize_term, ("   ",), "term must not be empty"),
        (derive_operation_id, ("  ", "/x"), "method must not be empty"),
        (derive_operation_id, ("GET", "  "), "path must not be empty"),
        (make_domain_entity_id, ("  ",), "canonical_name must not be empty"),
        (make_attribute_id, ("  ", "sku"), "entity_canonical_name must not be empty"),
        (make_attribute_id, ("Product", "  "), "name must not be empty"),
        (make_term_alias_id, ("sku", "  "), "context must not be empty"),
        (make_term_alias_id, ("  ", "PRD"), "term must not be empty"),
        (make_business_rule_id, ("  ",), "rule_id must not be empty"),
        (make_standard_concept_id, ("  ", "x"), "vocabulary must not be empty"),
        (make_standard_concept_id, ("Schema.org", "  "), "concept_id must not be empty"),
        (make_service_id, ("  ",), "name must not be empty"),
        (make_endpoint_id, ("  ", "op"), "service_name must not be empty"),
        (make_endpoint_id, ("Svc", "  "), "operation_id must not be empty"),
        (make_schema_dto_id, ("  ", SchemaKind.SHARED, "O"), "service_name must not be empty"),
        (make_schema_dto_id, ("Svc", SchemaKind.SHARED, "  "), "name must not be empty"),
        (
            make_schema_property_id,
            ("  ", SchemaKind.SHARED, "O", "p"),
            "service_name must not be empty",
        ),
        (
            make_schema_property_id,
            ("Svc", SchemaKind.SHARED, "  ", "p"),
            "dto_name must not be empty",
        ),
        (
            make_schema_property_id,
            ("Svc", SchemaKind.SHARED, "O", "  "),
            "name must not be empty",
        ),
        (make_ui_component_id, ("  ", "Card"), "library_path must not be empty"),
        (make_ui_component_id, ("@ui", "  "), "component_name must not be empty"),
    ],
)
def test_id_builders_reject_blank_inputs(
    fn: Callable[..., str],
    args: tuple[object, ...],
    match: str,
) -> None:
    with pytest.raises(ValueError, match=match):
        fn(*args)


def test_all_node_types_and_exact_searchable_text() -> None:
    entity = DomainEntity("entity:Product", "e1", "Product", "Catalog item", "Catalog", (0.5, 0.5))
    attr = Attribute("attr:Product:sku", "a1", "Product", "sku", "string", True, "SKU")
    alias = TermAlias("alias:PRD:item", "item", "PRD", "glossary", (0.1, 0.9))
    rule = BusinessRule("rule:BR-1", "BR-1", "Cannot cancel shipped order", RuleSeverity.ERROR)
    concept = StandardConcept(
        "std:Schema.org:Product", "Product", "Schema.org", "Product", "28", "D"
    )
    svc = Service("service:Orders", "Orders", "1.0", "https://x", "core", LifecycleStatus.ACTIVE)
    ep = Endpoint("endpoint:Orders:get", "Orders", "get", "GET", "/orders", "List", "Desc")
    dto = SchemaDTO("dto:Orders:shared:O", "Orders", "O", SchemaKind.SHARED, "{}")
    prop = SchemaProperty("prop:Orders:shared:O:id", dto.node_id, "id", "string", True, ("a",))
    ui = UIComponent("ui:@ui/P:Card", "Card", "@ui/P", "Shows item", "{}")

    assert entity.node_type is NodeType.DOMAIN_ENTITY
    assert attr.node_type is NodeType.ATTRIBUTE
    assert alias.node_type is NodeType.TERM_ALIAS
    assert rule.node_type is NodeType.BUSINESS_RULE
    assert concept.node_type is NodeType.STANDARD_CONCEPT
    assert svc.node_type is NodeType.SERVICE
    assert ep.node_type is NodeType.ENDPOINT
    assert dto.node_type is NodeType.SCHEMA_DTO
    assert prop.node_type is NodeType.SCHEMA_PROPERTY
    assert ui.node_type is NodeType.UI_COMPONENT

    assert entity.searchable_text() == "Product (Catalog): Catalog item"
    assert alias.searchable_text() == "item [PRD] glossary"
    assert ep.searchable_text() == "Orders get GET /orders List Desc"
    assert ui.searchable_text() == "Card (@ui/P): Shows item"


@pytest.mark.parametrize(
    ("factory", "match"),
    [
        (lambda: DomainEntity(" ", "e1", "P", "d", "Cat"), "DomainEntity.node_id"),
        (lambda: DomainEntity("e:P", " ", "P", "d", "Cat"), "DomainEntity.entity_id"),
        (lambda: DomainEntity("e:P", "e1", " ", "d", "Cat"), "DomainEntity.canonical_name"),
        (lambda: DomainEntity("e:P", "e1", "P", "d", " "), "DomainEntity.bounded_context"),
        (lambda: DomainEntity("e:P", "e1", "P", "d", "Cat", ()), "DomainEntity.embedding"),
        (lambda: DomainEntity("e:P", "e1", "P", "d", "Cat", (math.nan,)), "finite floats"),
        (lambda: Attribute(" ", "a1", "P", "sku", "str", True, ""), "Attribute.node_id"),
        (lambda: Attribute("a:1", " ", "P", "sku", "str", True, ""), "Attribute.attribute_id"),
        (
            lambda: Attribute("a:1", "a1", " ", "sku", "str", True, ""),
            "Attribute.entity_canonical_name",
        ),
        (lambda: Attribute("a:1", "a1", "P", " ", "str", True, ""), "Attribute.name"),
        (lambda: Attribute("a:1", "a1", "P", "sku", " ", True, ""), "Attribute.data_type"),
        (lambda: TermAlias(" ", "sku", "PRD", "s"), "TermAlias.node_id"),
        (lambda: TermAlias("al:1", " ", "PRD", "s"), "TermAlias.term"),
        (lambda: TermAlias("al:1", "sku", " ", "s"), "TermAlias.context"),
        (lambda: TermAlias("al:1", "sku", "PRD", "s", ()), "TermAlias.embedding"),
        (lambda: BusinessRule(" ", "BR-1", "d", RuleSeverity.INFO), "BusinessRule.node_id"),
        (lambda: BusinessRule("r:1", " ", "d", RuleSeverity.INFO), "BusinessRule.rule_id"),
        (lambda: BusinessRule("r:1", "BR-1", " ", RuleSeverity.INFO), "BusinessRule.description"),
        (lambda: StandardConcept(" ", "c", "v", "t", "1", ""), "StandardConcept.node_id"),
        (lambda: StandardConcept("s:1", " ", "v", "t", "1", ""), "StandardConcept.concept_id"),
        (lambda: StandardConcept("s:1", "c", " ", "t", "1", ""), "StandardConcept.vocabulary"),
        (lambda: StandardConcept("s:1", "c", "v", " ", "1", ""), "StandardConcept.type_name"),
        (lambda: Service(" ", "S", "1", "", ""), "Service.node_id"),
        (lambda: Service("svc:1", " ", "1", "", ""), "Service.name"),
        (lambda: Service("svc:1", "S", " ", "", ""), "Service.version"),
        (lambda: Endpoint(" ", "S", "op", "GET", "/x", "", ""), "Endpoint.node_id"),
        (lambda: Endpoint("ep:1", " ", "op", "GET", "/x", "", ""), "Endpoint.service_name"),
        (lambda: Endpoint("ep:1", "S", " ", "GET", "/x", "", ""), "Endpoint.operation_id"),
        (lambda: Endpoint("ep:1", "S", "op", "fetch", "/x", "", ""), "uppercase HTTP verb"),
        (lambda: Endpoint("ep:1", "S", "op", "GET", "orders", "", ""), "must start with '/'"),
        (
            lambda: Endpoint("ep:1", "S", "op", "GET", "/x", "", "", embedding=()),
            "Endpoint.embedding",
        ),
        (lambda: SchemaDTO(" ", "S", "O", SchemaKind.SHARED, "{}"), "SchemaDTO.node_id"),
        (lambda: SchemaDTO("d:1", " ", "O", SchemaKind.SHARED, "{}"), "SchemaDTO.service_name"),
        (lambda: SchemaDTO("d:1", "S", " ", SchemaKind.SHARED, "{}"), "SchemaDTO.name"),
        (lambda: SchemaDTO("d:1", "S", "O", SchemaKind.SHARED, " "), "SchemaDTO.json_schema"),
        (lambda: SchemaProperty(" ", "d:1", "p", "str", True), "SchemaProperty.node_id"),
        (lambda: SchemaProperty("p:1", " ", "p", "str", True), "SchemaProperty.schema_dto_id"),
        (lambda: SchemaProperty("p:1", "d:1", " ", "str", True), "SchemaProperty.name"),
        (lambda: SchemaProperty("p:1", "d:1", "p", " ", True), "SchemaProperty.prop_type"),
        (lambda: UIComponent(" ", "C", "@ui", "d", "{}"), "UIComponent.node_id"),
        (lambda: UIComponent("ui:1", " ", "@ui", "d", "{}"), "UIComponent.component_name"),
        (lambda: UIComponent("ui:1", "C", " ", "d", "{}"), "UIComponent.library_path"),
        (lambda: UIComponent("ui:1", "C", "@ui", "d", " "), "UIComponent.props_schema"),
        (lambda: UIComponent("ui:1", "C", "@ui", "d", "{}", ()), "UIComponent.embedding"),
    ],
)
def test_node_validation_rejects_invalid_fields(
    factory: Callable[[], object],
    match: str,
) -> None:
    with pytest.raises(ValueError, match=match):
        factory()


def test_edge_and_candidate_link_invariants() -> None:
    assert (
        make_edge_id(EdgeType.EXPOSES, " svc:1 ", " ep:1 ", " d ") == "edge:EXPOSES:svc:1->ep:1:d"
    )
    ref_edge = GraphEdge(
        edge_id=make_edge_id(EdgeType.REFERS_TO, "alias:PRD:sku", "entity:Product"),
        edge_type=EdgeType.REFERS_TO,
        source_id="alias:PRD:sku",
        target_id="entity:Product",
        confidence=0.0,
    )
    assert ref_edge.confidence == 0.0
    ref_max = GraphEdge(
        edge_id=make_edge_id(EdgeType.REFERS_TO, "alias:PRD:sku", "entity:Product"),
        edge_type=EdgeType.REFERS_TO,
        source_id="alias:PRD:sku",
        target_id="entity:Product",
        confidence=1.0,
    )
    assert ref_max.confidence == 1.0

    impl_verified = GraphEdge(
        edge_id=make_edge_id(EdgeType.IMPLEMENTS, "dto:1", "entity:Product"),
        edge_type=EdgeType.IMPLEMENTS,
        source_id="dto:1",
        target_id="entity:Product",
        verified=True,
        coverage=CoverageLevel.FULL,
    )
    assert impl_verified.confidence is None
    assert impl_verified.cross_layer_key.edge_type is EdgeType.IMPLEMENTS
    assert impl_verified.cross_layer_key.source_id == "dto:1"
    assert impl_verified.cross_layer_key.target_id == "entity:Product"
    assert impl_verified.cross_layer_key.discriminator == ""

    candidate_w = CandidateLink(
        edge_type=EdgeType.WRITES,
        source_id="endpoint:S:create",
        target_id="entity:Order",
        confidence=0.77,
        operation="create",
    )
    inferred_w = candidate_w.to_unverified_edge()
    assert inferred_w.verified is False
    assert inferred_w.confidence == 0.77
    assert inferred_w.discriminator == "create"
    assert inferred_w.operation == "create"
    assert inferred_w.edge_id == "edge:WRITES:endpoint:S:create->entity:Order:create"

    candidate_impl = CandidateLink(
        edge_type=EdgeType.IMPLEMENTS,
        source_id="dto:S:shared:O",
        target_id="entity:Order",
        confidence=0.9,
        coverage=CoverageLevel.PARTIAL,
    )
    inferred_impl = candidate_impl.to_unverified_edge()
    assert inferred_impl.coverage is CoverageLevel.PARTIAL
    assert inferred_impl.discriminator == ""


@pytest.mark.parametrize(
    ("factory", "match"),
    [
        (lambda: make_edge_id(EdgeType.EXPOSES, "", "ep:1"), "source_id and target_id"),
        (lambda: make_edge_id(EdgeType.EXPOSES, "s:1", " "), "source_id and target_id"),
        (lambda: GraphEdge(" ", EdgeType.EXPOSES, "s1", "e1"), "GraphEdge.edge_id"),
        (lambda: GraphEdge("e1", EdgeType.EXPOSES, " ", "t1"), "source_id and target_id"),
        (lambda: GraphEdge("e1", EdgeType.EXPOSES, "s1", " "), "source_id and target_id"),
        (
            lambda: GraphEdge("e1", EdgeType.MAPS_TO, "p1", "a1"),
            "verified must be an explicit boolean",
        ),
        (
            lambda: GraphEdge("e1", EdgeType.MAPS_TO, "p1", "a1", verified=True, confidence=0.9),
            "confidence must be None when verified=True",
        ),
        (
            lambda: GraphEdge("e1", EdgeType.MAPS_TO, "p1", "a1", verified=False, confidence=-0.01),
            "finite float",
        ),
        (
            lambda: GraphEdge("e1", EdgeType.MAPS_TO, "p1", "a1", verified=False, confidence=1.01),
            "finite float",
        ),
        (
            lambda: GraphEdge(
                "e1", EdgeType.MAPS_TO, "p1", "a1", verified=False, confidence=math.nan
            ),
            "finite float",
        ),
        (lambda: GraphEdge("e1", EdgeType.REFERS_TO, "al1", "ent1"), "REFERS_TO.confidence"),
        (
            lambda: GraphEdge(
                "e1", EdgeType.RELATES_TO, "e1", "e2", relation_type=" ", cardinality="1:N"
            ),
            "relation_type",
        ),
        (
            lambda: GraphEdge(
                "e1", EdgeType.RELATES_TO, "e1", "e2", relation_type="X", cardinality=" "
            ),
            "cardinality",
        ),
        (lambda: GraphEdge("e1", EdgeType.RETURNS, "ep1", "dto1", status_code=" "), "status_code"),
        (lambda: GraphEdge("e1", EdgeType.IMPLEMENTS, "dto1", "ent1", verified=True), "coverage"),
        (
            lambda: GraphEdge("e1", EdgeType.READS, "ep1", "ent1", verified=True, operation=" "),
            "READS",
        ),
        (
            lambda: GraphEdge("e1", EdgeType.WRITES, "ep1", "ent1", verified=True, operation=" "),
            "WRITES",
        ),
        (lambda: CandidateLink(EdgeType.CONSUMES, "ui:1", "ep:1", confidence=0.8), "not allowed"),
        (
            lambda: CandidateLink(EdgeType.RENDERS, " ", "ent:1", confidence=0.8),
            "source_id and target_id",
        ),
        (
            lambda: CandidateLink(EdgeType.RENDERS, "ui:1", " ", confidence=0.8),
            "source_id and target_id",
        ),
        (lambda: CandidateLink(EdgeType.IMPLEMENTS, "dto:1", "ent:1", confidence=0.8), "coverage"),
        (lambda: CandidateLink(EdgeType.READS, "ep:1", "ent:1", confidence=0.8), "READS"),
        (lambda: CandidateLink(EdgeType.WRITES, "ep:1", "ent:1", confidence=0.8), "WRITES"),
    ],
)
def test_edge_validation_failures(factory: Callable[[], object], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        factory()


def test_report_and_query_invariants() -> None:
    empty_nodes = NodeReportSummary(0, 0, 0, ())
    empty_edges = EdgeReportSummary(0, 0, 0, 0, 0, 0, 0, ())
    empty_emb = EmbeddingReportSummary(False, 0)
    issue = ValidationIssue("ERR", "f.yaml", "$", "bad")

    with pytest.raises(ValueError, match="cannot have status 'success'"):
        IngestionReport(
            REPORT_SCHEMA_VERSION,
            "r",
            "success",
            0,
            (),
            empty_nodes,
            empty_edges,
            empty_emb,
            (),
            UnmappedSummary(),
            (),
            (),
            (issue,),
        )
    with pytest.raises(ValueError, match="cannot have status 'failed'"):
        IngestionReport(
            REPORT_SCHEMA_VERSION,
            "r",
            "failed",
            0,
            (),
            empty_nodes,
            empty_edges,
            empty_emb,
            (),
            UnmappedSummary(),
            (),
            (),
            (),
        )
    with pytest.raises(ValueError, match="must be 'success' or 'failed'"):
        IngestionReport(
            REPORT_SCHEMA_VERSION,
            "r",
            "unknown",
            0,
            (),
            empty_nodes,
            empty_edges,
            empty_emb,
            (),
            UnmappedSummary(),
            (),
            (),
            (),
        )

    # Boundary valid values
    assert TraversalQuery(("entity:Product",), max_hops=1).max_hops == 1
    assert TraversalQuery(("entity:Product",), max_hops=5).max_hops == 5
    assert VectorSearchQuery((1.0,), top_k=1, min_score=-1.0).top_k == 1
    assert VectorSearchQuery((1.0,), top_k=100, min_score=1.0).top_k == 100
    assert HybridQuery((1.0,), top_k=1, max_hops=0, min_score=-1.0).max_hops == 0
    assert HybridQuery((1.0,), top_k=50, max_hops=4, min_score=1.0).max_hops == 4

    with pytest.raises(ValueError, match="start_node_ids"):
        TraversalQuery(())
    with pytest.raises(ValueError, match="max_hops"):
        TraversalQuery(("entity:Product",), max_hops=0)
    with pytest.raises(ValueError, match="max_hops"):
        TraversalQuery(("entity:Product",), max_hops=6)
    with pytest.raises(ValueError, match="Unsupported searchable"):
        VectorSearchQuery((1.0,), node_types=(NodeType.SERVICE,))
    with pytest.raises(ValueError, match="top_k"):
        VectorSearchQuery((1.0,), top_k=0)
    with pytest.raises(ValueError, match="top_k"):
        VectorSearchQuery((1.0,), top_k=101)
    with pytest.raises(ValueError, match="min_score"):
        VectorSearchQuery((1.0,), min_score=-1.1)
    with pytest.raises(ValueError, match="min_score"):
        VectorSearchQuery((1.0,), min_score=math.nan)
    with pytest.raises(ValueError, match="finite floats"):
        VectorSearchQuery((math.nan,))
    with pytest.raises(ValueError, match="top_k"):
        HybridQuery((1.0,), top_k=0)
    with pytest.raises(ValueError, match="top_k"):
        HybridQuery((1.0,), top_k=51)
    with pytest.raises(ValueError, match="max_hops"):
        HybridQuery((1.0,), max_hops=-1)
    with pytest.raises(ValueError, match="max_hops"):
        HybridQuery((1.0,), max_hops=5)
    with pytest.raises(ValueError, match="min_score"):
        HybridQuery((1.0,), min_score=-1.1)
    with pytest.raises(ValueError, match="min_score"):
        HybridQuery((1.0,), min_score=1.1)
    with pytest.raises(ValueError, match="min_score"):
        HybridQuery((1.0,), min_score=math.inf)
    with pytest.raises(ValueError, match="query_vector"):
        HybridQuery(())
