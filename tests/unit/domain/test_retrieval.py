"""Offline unit tests for deterministic GraphRAG lexical ranking and subgraph bounding."""

from reality_check.domain.assessment import RequirementInput
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import EdgeType, LifecycleStatus, RuleSeverity, SchemaKind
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
from reality_check.domain.retrieval import (
    bound_subgraph,
    extract_search_tokens,
    merge_seed_ids,
    rank_lexical_seeds,
)


def _catalog_nodes() -> tuple[GraphNode, ...]:
    cart_id = make_domain_entity_id("Cart")
    prod_id = make_domain_entity_id("Product")
    dto_id = make_schema_dto_id("Orders", SchemaKind.REQUEST, "CartRequest")
    return (
        TermAlias(make_term_alias_id("basket", "PRD"), "basket", "PRD", "glossary"),
        DomainEntity(cart_id, "e-cart", "Cart", "Customer shopping container", "Checkout"),
        DomainEntity(prod_id, "e-prod", "Product", "Sellable catalog merchandise", "Catalog"),
        Attribute(make_attribute_id("Product", "sku"), "a1", "Product", "sku", "string", True, ""),
        BusinessRule(
            make_business_rule_id("BR-SHIP"),
            "BR-SHIP",
            "Shipped orders cannot be cancelled",
            RuleSeverity.ERROR,
        ),
        StandardConcept(
            make_standard_concept_id("Schema.org", "Offer"),
            "Offer",
            "Schema.org",
            "Offer",
            "28.1",
            "Commercial pricing offer",
        ),
        Service(make_service_id("Orders"), "Orders", "1.0", "https://api", "checkout"),
        Endpoint(
            make_endpoint_id("Orders", "removeCartItem"),
            "Orders",
            "removeCartItem",
            "DELETE",
            "/carts/{id}/items/{sku}",
            "Remove item from cart",
            "Deletes item",
            LifecycleStatus.DEPRECATED,
        ),
        SchemaDTO(dto_id, "Orders", "CartRequest", SchemaKind.REQUEST, "{}"),
        SchemaProperty(
            make_schema_property_id("Orders", SchemaKind.REQUEST, "CartRequest", "quantity"),
            dto_id,
            "quantity",
            "integer",
            True,
        ),
        UIComponent(
            make_ui_component_id("@ui/CartDrawer", "CartDrawer"),
            "CartDrawer",
            "@ui/CartDrawer",
            "Slide-over drawer displaying cart items",
            "{}",
        ),
    )


def test_extract_search_tokens_splits_camel_case_and_removes_stop_words() -> None:
    tokens = extract_search_tokens("The CartDrawer removes a product_sku when clicked")
    assert "cart" in tokens
    assert "drawer" in tokens
    assert "product" in tokens
    assert "sku" in tokens
    assert "the" not in tokens
    assert "when" not in tokens
    assert "a" not in tokens


def test_rank_lexical_seeds_prioritizes_aliases_and_entities_deterministically() -> None:
    nodes = _catalog_nodes()
    req = RequirementInput(
        description="Allow buyers to clear their basket and update quantity in CartDrawer.",
        user_story="As a shopper, remove SKU from basket.",
    )
    ranked = rank_lexical_seeds(req, nodes, max_seeds=5)
    assert ranked[0] == make_term_alias_id("basket", "PRD")
    assert make_ui_component_id("@ui/CartDrawer", "CartDrawer") in ranked
    assert make_attribute_id("Product", "sku") in ranked
    assert len(ranked) == 5

    # Exact repeatability across calls and reversed input order
    assert rank_lexical_seeds(req, tuple(reversed(nodes)), max_seeds=5) == ranked

    # Edge cases: empty nodes, max_seeds <= 0, no match
    assert rank_lexical_seeds(req, (), max_seeds=5) == ()
    assert rank_lexical_seeds(req, nodes, max_seeds=0) == ()
    unrelated = RequirementInput(description="Quantum spacecraft telemetry encryption")
    assert rank_lexical_seeds(unrelated, nodes, max_seeds=5) == ()

    # Tie-break priority across node types (TermAlias > DomainEntity > Attribute > ...)
    tie_nodes = (
        DomainEntity(make_domain_entity_id("Alpha"), "a", "Alpha", "", "C"),
        TermAlias(make_term_alias_id("Alpha", "PRD"), "Alpha", "PRD", ""),
        Service(make_service_id("Alpha"), "Alpha", "1.0", "", ""),
    )
    tie_ranked = rank_lexical_seeds(RequirementInput(description="Alpha"), tie_nodes, max_seeds=3)
    assert tie_ranked == (
        make_term_alias_id("Alpha", "PRD"),
        make_domain_entity_id("Alpha"),
        make_service_id("Alpha"),
    )

    # Secondary-only description match (BusinessRule) & technical profile matches
    rule_req = RequirementInput(description="Prevent cancelling shipped orders")
    assert make_business_rule_id("BR-SHIP") in rank_lexical_seeds(rule_req, nodes, max_seeds=5)
    offer_req = RequirementInput(description="Commercial Offer pricing")
    assert make_standard_concept_id("Schema.org", "Offer") in rank_lexical_seeds(
        offer_req, nodes, max_seeds=5
    )
    ep_req = RequirementInput(description="removeCartItem endpoint")
    assert make_endpoint_id("Orders", "removeCartItem") in rank_lexical_seeds(
        ep_req, nodes, max_seeds=5
    )


def test_merge_seed_ids_preserves_lexical_priority_and_deduplicates() -> None:
    merged = merge_seed_ids(("a", "b"), ("b", "c", "d"), max_seeds=3)
    assert merged == ("a", "b", "c")
    assert merge_seed_ids(("a",), ("b",), max_seeds=0) == ()


def test_bound_subgraph_preserves_seeds_and_marks_truncation() -> None:
    nodes = tuple(
        DomainEntity(f"entity:N{i:02d}", f"id{i}", f"N{i:02d}", "desc", "Ctx") for i in range(6)
    )
    edges = tuple(
        GraphEdge(
            make_edge_id(EdgeType.RELATES_TO, nodes[0].node_id, nodes[i].node_id),
            EdgeType.RELATES_TO,
            nodes[0].node_id,
            nodes[i].node_id,
            relation_type="links",
            cardinality="1..1",
        )
        for i in range(1, 6)
    )
    # Seed is nodes[5] (last alphabetically) -> MUST still be kept when capped at 3 nodes
    ctx = bound_subgraph(
        seed_ids=(nodes[5].node_id, nodes[0].node_id, "entity:missing"),
        nodes=nodes,
        edges=edges,
        max_nodes=3,
        max_edges=1,
    )
    assert ctx.truncated is True
    assert ctx.seed_node_ids == (nodes[5].node_id, nodes[0].node_id)
    assert nodes[5].node_id in ctx.evidence.node_ids
    assert nodes[0].node_id in ctx.evidence.node_ids
    assert len(ctx.nodes) == 3
    assert len(ctx.edges) == 1
    assert ctx.evidence.node_ids == tuple(n.node_id for n in ctx.nodes)
    assert ctx.evidence.edge_ids == tuple(e.edge_id for e in ctx.edges)

    # Non-truncated case
    full_ctx = bound_subgraph(
        seed_ids=(nodes[0].node_id,),
        nodes=nodes[:2],
        edges=edges[:1],
        max_nodes=10,
        max_edges=10,
    )
    assert full_ctx.truncated is False
    assert len(full_ctx.nodes) == 2
    assert len(full_ctx.edges) == 1
