"""Offline unit tests for deterministic read-only KnowledgeGraphMcpService tools."""

import json

from reality_check.application.mcp_graph_service import (
    TOOL_GET_NODE,
    TOOL_GET_OVERVIEW,
    TOOL_RESOLVE_ALIAS,
    TOOL_SEARCH_NODES,
    TOOL_TRAVERSE_NEIGHBORHOOD,
    InProcessKnowledgeGraphMcpClient,
    KnowledgeGraphMcpService,
)
from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import (
    EdgeType,
    LifecycleStatus,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.mcp import (
    BUILTIN_KG_SERVER_ID,
    AliasResolveRequest,
    GraphSearchRequest,
    NeighborhoodRequest,
    NodeDetailRequest,
)
from reality_check.domain.nodes import (
    Attribute,
    DomainEntity,
    Endpoint,
    Service,
    TermAlias,
    UIComponent,
)
from tests.unit.application.fakes import FakeEmbeddingProvider, InMemoryKnowledgeGraphRepository


def _build_populated_repo() -> InMemoryKnowledgeGraphRepository:
    repo = InMemoryKnowledgeGraphRepository()
    cart = DomainEntity(
        node_id="domain_entity:Cart",
        entity_id="Cart",
        canonical_name="Cart",
        bounded_context="checkout",
        description="Customer shopping cart holding selected items",
        embedding=(1.0, 0.0, 0.0),
        embedding_model="test-embed",
    )
    alias = TermAlias(
        node_id="term_alias:checkout:basket",
        term="basket",
        context="checkout",
        source="glossary",
    )
    active_ep = Endpoint(
        node_id="endpoint:cart-svc:addCartItem",
        service_name="cart-svc",
        operation_id="addCartItem",
        method="POST",
        path="/carts/{id}/items",
        summary="Add item to cart",
        description="Adds a product to the shopping cart",
        status=LifecycleStatus.ACTIVE,
        embedding=(0.0, 1.0, 0.0),
        embedding_model="test-embed",
    )
    deprecated_ep = Endpoint(
        node_id="endpoint:cart-svc:legacyClearCart",
        service_name="cart-svc",
        operation_id="legacyClearCart",
        method="DELETE",
        path="/legacy/cart",
        summary="Deprecated cart clear",
        description="Legacy endpoint clearing cart",
        status=LifecycleStatus.DEPRECATED,
    )
    for node in (cart, alias, active_ep, deprecated_ep):
        repo.nodes[node.node_id] = node

    refers_edge = GraphEdge(
        edge_id="edge:refers_to:basket->Cart",
        edge_type=EdgeType.REFERS_TO,
        source_id=alias.node_id,
        target_id=cart.node_id,
        confidence=0.95,
    )
    writes_verified = GraphEdge(
        edge_id="edge:writes:addCartItem->Cart",
        edge_type=EdgeType.WRITES,
        source_id=active_ep.node_id,
        target_id=cart.node_id,
        verified=True,
        operation="write",
    )
    writes_inferred = GraphEdge(
        edge_id="edge:writes:legacyClearCart->Cart",
        edge_type=EdgeType.WRITES,
        source_id=deprecated_ep.node_id,
        target_id=cart.node_id,
        verified=False,
        confidence=0.62,
        operation="delete",
    )
    for edge in (refers_edge, writes_verified, writes_inferred):
        repo.edges[edge.edge_id] = edge
    return repo


def test_list_tools_and_overview_summary_are_deterministic() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)
    client = InProcessKnowledgeGraphMcpClient(service)

    assert client.server_id == BUILTIN_KG_SERVER_ID
    tools = client.list_tools()
    assert [t.raw_name for t in tools] == [
        TOOL_GET_OVERVIEW,
        TOOL_SEARCH_NODES,
        TOOL_RESOLVE_ALIAS,
        TOOL_GET_NODE,
        TOOL_TRAVERSE_NEIGHBORHOOD,
    ]

    first = client.call_tool(TOOL_GET_OVERVIEW, "{}", call_id="c1", timeout_seconds=5.0)
    second = client.call_tool(TOOL_GET_OVERVIEW, "{}", call_id="c2", timeout_seconds=5.0)
    assert not first.is_error
    assert first.content_text == second.content_text
    parsed = json.loads(first.content_text)
    assert parsed["summary"]["total_nodes"] == 4
    assert parsed["summary"]["total_edges"] == 3
    assert parsed["summary"]["cross_layer_edges"] == {"verified": 1, "unverified": 1}


def test_search_nodes_lexical_filters_and_hybrid_embeddings() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)

    res = service.search_nodes(GraphSearchRequest(query="cart", include_deprecated=False))
    hit_ids = [h.node.id for h in res.hits]
    assert "domain_entity:Cart" in hit_ids
    assert "endpoint:cart-svc:legacyClearCart" not in hit_ids
    assert res.evidence.node_ids == tuple(sorted(hit_ids))

    ep_only = service.search_nodes(
        GraphSearchRequest(
            query="cart",
            node_types=(NodeType.ENDPOINT,),
            include_deprecated=True,
        )
    )
    assert all(h.node.node_type is NodeType.ENDPOINT for h in ep_only.hits)
    assert any(h.node.status is LifecycleStatus.DEPRECATED for h in ep_only.hits)

    hybrid_service = KnowledgeGraphMcpService(
        repository=repo,
        embedding_provider=FakeEmbeddingProvider(vectors=((1.0, 0.0, 0.0),)),
    )
    hybrid = hybrid_service.search_nodes(GraphSearchRequest(query="Cart"))
    cart_hit = next(h for h in hybrid.hits if h.node.id == "domain_entity:Cart")
    assert cart_hit.match_source == "hybrid"

    failing_embed = KnowledgeGraphMcpService(
        repository=repo,
        embedding_provider=FakeEmbeddingProvider(error=RuntimeError("offline")),
    )
    fallback = failing_embed.search_nodes(GraphSearchRequest(query="Cart"))
    assert fallback.hits[0].match_source == "lexical"


def test_resolve_alias_and_get_node_and_traverse_preserve_provenance() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)
    initial_nodes = dict(repo.nodes)
    initial_edges = dict(repo.edges)

    alias_res = service.resolve_alias(AliasResolveRequest(term="basket", context="checkout"))
    assert len(alias_res.matches) == 1
    assert alias_res.matches[0].entity.canonical_name == "Cart"
    assert alias_res.evidence.node_ids == ("domain_entity:Cart", "term_alias:checkout:basket")

    detail = service.get_node(NodeDetailRequest(node_id="domain_entity:Cart"))
    assert detail is not None
    assert detail.node.has_embedding is True
    assert "embedding" not in dict(detail.node.properties)
    assert len(detail.incident_edges) == 3
    assert any(e.verified is False and e.confidence == 0.62 for e in detail.incident_edges)

    assert service.get_node(NodeDetailRequest(node_id="domain_entity:Missing")) is None

    verified_only = service.traverse_neighborhood(
        NeighborhoodRequest(
            start_node_ids=("domain_entity:Cart",),
            direction=TraversalDirection.BOTH,
            max_hops=1,
            verified_only=True,
        )
    )
    assert all(e.verified is not False for e in verified_only.edges)
    assert "endpoint:cart-svc:legacyClearCart" not in verified_only.evidence.node_ids

    assert repo.nodes == initial_nodes
    assert repo.edges == initial_edges


def test_call_tool_validation_errors_return_is_error_true() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)

    bad_json = service.call_tool(TOOL_SEARCH_NODES, "{not json", call_id="c1")
    assert bad_json.is_error
    bad_args = service.call_tool(TOOL_GET_OVERVIEW, '{"extra": 1}', call_id="c2")
    assert bad_args.is_error
    missing_node = service.call_tool(
        TOOL_GET_NODE,
        '{"node_id": "domain_entity:Nope"}',
        call_id="c3",
    )
    assert missing_node.is_error
    assert "not found" in missing_node.content_text
    bad_dir = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        '{"start_node_ids": ["domain_entity:Cart"], "direction": "sideways"}',
        call_id="c4",
    )
    assert bad_dir.is_error
    unknown = service.call_tool("kg_unknown", "{}", call_id="c5")
    assert unknown.is_error


def test_call_tool_json_payloads_and_parameter_validation_for_all_tools() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)

    # 1. kg_search_nodes full JSON output + filters + validation errors
    search_res = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps(
            {
                "query": "Cart",
                "node_types": ["DomainEntity", "Endpoint"],
                "include_deprecated": True,
                "limit": 5,
            }
        ),
        call_id="s1",
    )
    assert not search_res.is_error
    search_data = json.loads(search_res.content_text)
    assert search_data["total_candidates"] >= 1
    assert search_data["evidence"]["node_ids"] == sorted(search_data["evidence"]["node_ids"])
    first_hit = search_data["hits"][0]
    assert first_hit["match_source"] == "lexical"
    assert first_hit["score"] > 0
    assert first_hit["node"]["id"] == "domain_entity:Cart"
    assert first_hit["node"]["node_type"] == "DomainEntity"
    assert first_hit["node"]["plane"] == "domain"
    assert first_hit["node"]["label"] == "Cart"
    assert first_hit["node"]["has_embedding"] is True
    assert first_hit["node"]["status"] is None
    assert first_hit["node"]["properties"]["canonical_name"] == "Cart"

    # 2. kg_resolve_alias full JSON output
    alias_res = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "basket", "context": "checkout"}),
        call_id="a1",
    )
    assert not alias_res.is_error
    alias_data = json.loads(alias_res.content_text)
    assert len(alias_data["matches"]) == 1
    assert alias_data["matches"][0]["alias"]["id"] == "term_alias:checkout:basket"
    assert alias_data["matches"][0]["entity"]["id"] == "domain_entity:Cart"
    assert alias_data["matches"][0]["confidence"] == 0.95
    assert alias_data["evidence"]["node_ids"] == [
        "domain_entity:Cart",
        "term_alias:checkout:basket",
    ]

    # 3. kg_get_node full JSON output including incident_edges and neighbor_nodes
    node_res = service.call_tool(
        TOOL_GET_NODE,
        json.dumps({"node_id": "domain_entity:Cart"}),
        call_id="n1",
    )
    assert not node_res.is_error
    node_data = json.loads(node_res.content_text)
    assert node_data["node"]["id"] == "domain_entity:Cart"
    assert node_data["truncated"] is False
    assert len(node_data["incident_edges"]) == 3
    assert len(node_data["neighbor_nodes"]) == 3
    inferred_edge = next(
        e for e in node_data["incident_edges"] if e["id"] == "edge:writes:legacyClearCart->Cart"
    )
    assert inferred_edge["edge_type"] == "WRITES"
    assert inferred_edge["source"] == "endpoint:cart-svc:legacyClearCart"
    assert inferred_edge["target"] == "domain_entity:Cart"
    assert inferred_edge["verified"] is False
    assert inferred_edge["confidence"] == 0.62
    assert inferred_edge["properties"]["operation"] == "delete"

    # 4. kg_traverse_neighborhood full JSON output with edge_types + direction + filters
    trav_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": ["domain_entity:Cart"],
                "edge_types": ["WRITES"],
                "direction": "incoming",
                "max_hops": 2,
                "verified_only": False,
                "include_deprecated": True,
            }
        ),
        call_id="t1",
    )
    assert not trav_res.is_error
    trav_data = json.loads(trav_res.content_text)
    assert trav_data["seed_node_ids"] == ["domain_entity:Cart"]
    assert trav_data["truncated"] is False
    assert len(trav_data["edges"]) == 2
    assert len(trav_data["nodes"]) == 3
    assert trav_data["evidence"]["edge_ids"] == sorted(e["id"] for e in trav_data["edges"])

    # 5. Systematic parameter validation errors across all tools
    bad_calls = (
        (TOOL_SEARCH_NODES, "[]"),
        (TOOL_SEARCH_NODES, '{"query": 123}'),
        (TOOL_SEARCH_NODES, '{"query": "Cart", "node_types": "Endpoint"}'),
        (TOOL_SEARCH_NODES, '{"query": "Cart", "node_types": ["NotAType"]}'),
        (TOOL_SEARCH_NODES, '{"query": "Cart", "include_deprecated": "yes"}'),
        (TOOL_SEARCH_NODES, '{"query": "Cart", "limit": true}'),
        (TOOL_SEARCH_NODES, '{"query": "Cart", "extra": 1}'),
        (TOOL_RESOLVE_ALIAS, '{"term": 123}'),
        (TOOL_RESOLVE_ALIAS, '{"term": "basket", "context": 5}'),
        (TOOL_RESOLVE_ALIAS, '{"term": "basket", "extra": 1}'),
        (TOOL_GET_NODE, '{"node_id": 42}'),
        (TOOL_GET_NODE, '{"node_id": "x", "extra": 1}'),
        (TOOL_TRAVERSE_NEIGHBORHOOD, '{"start_node_ids": "not-a-list"}'),
        (
            TOOL_TRAVERSE_NEIGHBORHOOD,
            '{"start_node_ids": ["domain_entity:Cart"], "edge_types": ["BAD"]}',
        ),
        (TOOL_TRAVERSE_NEIGHBORHOOD, '{"start_node_ids": ["domain_entity:Cart"], "direction": 1}'),
        (
            TOOL_TRAVERSE_NEIGHBORHOOD,
            '{"start_node_ids": ["domain_entity:Cart"], "max_hops": true}',
        ),
        (
            TOOL_TRAVERSE_NEIGHBORHOOD,
            '{"start_node_ids": ["domain_entity:Cart"], "verified_only": "no"}',
        ),
        (
            TOOL_TRAVERSE_NEIGHBORHOOD,
            '{"start_node_ids": ["domain_entity:Cart"], "include_deprecated": "no"}',
        ),
        (TOOL_TRAVERSE_NEIGHBORHOOD, '{"start_node_ids": ["domain_entity:Cart"], "extra": 1}'),
    )
    for tool_name, raw_args in bad_calls:
        res = service.call_tool(tool_name, raw_args, call_id="err")
        assert res.is_error, f"Expected error for {tool_name}({raw_args})"


def test_list_tools_publishes_strict_enums_and_parameter_descriptions() -> None:
    service = KnowledgeGraphMcpService(repository=_build_populated_repo())
    tools = {tool.raw_name: tool for tool in service.list_tools()}

    for tool in tools.values():
        schema = json.loads(tool.input_schema_json)
        assert schema["additionalProperties"] is False

    search_tool = tools[TOOL_SEARCH_NODES]
    assert "returns node summaries without edges" in search_tool.description
    assert "kg_traverse_neighborhood" in search_tool.description
    assert "one start_node_ids list" in search_tool.description
    assert "unmapped" in search_tool.description

    search_schema = json.loads(search_tool.input_schema_json)
    query_desc = search_schema["properties"]["query"]["description"]
    assert "without prefixes such as entity:" in query_desc
    node_types_prop = search_schema["properties"]["node_types"]
    assert node_types_prop["items"]["enum"] == [nt.value for nt in NodeType]
    assert node_types_prop["uniqueItems"] is True
    assert node_types_prop["maxItems"] == len(NodeType)
    assert (
        "Omit this field to search all node types. "
        "For cross-layer queries, omit node_types to return DomainEntity seed IDs."
        in node_types_prop["description"]
    )

    alias_tool = tools[TOOL_RESOLVE_ALIAS]
    assert "canonical DomainEntity summaries only" in alias_tool.description
    assert "kg_traverse_neighborhood" in alias_tool.description
    assert "kg_search_nodes" in alias_tool.description
    alias_schema = json.loads(alias_tool.input_schema_json)
    context_desc = alias_schema["properties"]["context"]["description"]
    assert context_desc.startswith(
        "If the prompt writes an uppercase acronym tag verbatim, for example PRD, ERP, or CRM,"
    )
    assert "Otherwise, omit context." in context_desc
    assert "Never pass generic words such as business, glossary, or entity." in context_desc

    node_tool = tools[TOOL_GET_NODE]
    assert "user supplies" in node_tool.description
    assert "kg_traverse_neighborhood" in node_tool.description
    assert "cross-layer mapping" in node_tool.description

    traverse_schema = json.loads(tools[TOOL_TRAVERSE_NEIGHBORHOOD].input_schema_json)
    traverse_props = traverse_schema["properties"]
    assert traverse_props["edge_types"]["items"]["enum"] == [et.value for et in EdgeType]
    assert traverse_props["edge_types"]["uniqueItems"] is True
    assert traverse_props["edge_types"]["maxItems"] == len(EdgeType)
    edge_types_desc = traverse_props["edge_types"]["description"]
    assert "Do not set this field for entity mapping or cross-layer queries." in edge_types_desc
    assert "Omit edge_types to return all connected edge types." in edge_types_desc
    assert "ALL CAPS" in edge_types_desc
    assert "entity:Product" in traverse_props["start_node_ids"]["description"]
    direction_desc = traverse_props["direction"]["description"]
    for edge_label in ("WRITES", "READS", "IMPLEMENTS", "RENDERS", "APPLIES_TO"):
        assert edge_label in direction_desc
    assert "point into DomainEntity nodes" in direction_desc
    assert "Keep direction set to both for cross-layer queries." in direction_desc
    verified_desc = traverse_props["verified_only"]["description"]
    assert "Set to true only if the user excludes inferred links." in verified_desc
    assert "comparing verified and inferred links" in verified_desc
    deprecated_desc = traverse_props["include_deprecated"]["description"]
    assert "Keep true when the user asks which endpoints are deprecated" in deprecated_desc
    assert "Set to false only if the user excludes deprecated endpoints." in deprecated_desc


def test_resolve_alias_treats_blank_context_as_unfiltered() -> None:
    service = KnowledgeGraphMcpService(repository=_build_populated_repo())
    res = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "basket", "context": "   "}),
        call_id="a-blank",
    )
    assert not res.is_error
    payload = json.loads(res.content_text)
    assert len(payload["matches"]) == 1
    assert payload["matches"][0]["entity"]["id"] == "domain_entity:Cart"


def test_search_alias_and_traverse_results_emit_scoped_next_step_hints() -> None:
    service = KnowledgeGraphMcpService(repository=_build_populated_repo())

    hit_search = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "Cart"}),
        call_id="s-hit",
    )
    assert not hit_search.is_error
    hit_search_payload = json.loads(hit_search.content_text)
    assert hit_search_payload["edges_included"] is False
    assert "covers only this query" in hit_search_payload["next_step"]
    assert "stale" in hit_search_payload["next_step"]
    assert "never proves another unsearched target" in hit_search_payload["next_step"]
    assert "call kg_search_nodes for each one first" in hit_search_payload["next_step"]
    assert "kg_traverse_neighborhood" in hit_search_payload["next_step"]
    assert "one start_node_ids list" in hit_search_payload["next_step"]

    hit_alias = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "basket", "context": "checkout"}),
        call_id="a-hit",
    )
    assert not hit_alias.is_error
    hit_alias_payload = json.loads(hit_alias.content_text)
    assert hit_alias_payload["edges_included"] is False
    assert "context_filter_unmatched" not in hit_alias_payload
    assert "standard concepts" in hit_alias_payload["next_step"]
    assert "Schema.org" in hit_alias_payload["next_step"]
    assert (
        "Never infer attributes or UI components from an entity description."
        in hit_alias_payload["next_step"]
    )
    assert "confidence decimal" in hit_alias_payload["next_step"]
    assert "do not answer yet" in hit_alias_payload["next_step"]
    assert "domain_entity:Cart" in hit_alias_payload["next_step"]
    assert "together in one start_node_ids list" in hit_alias_payload["next_step"]
    assert "kg_traverse_neighborhood" in hit_alias_payload["next_step"]
    assert "stop here" in hit_alias_payload["next_step"]
    assert "all resolved entity IDs" in hit_alias_payload["next_step"]

    empty_search = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "NonexistentConceptXYZ"}),
        call_id="s-empty",
    )
    assert not empty_search.is_error
    search_payload = json.loads(empty_search.content_text)
    assert search_payload["hits"] == []
    assert "edges_included" not in search_payload
    assert "covers only this query" in search_payload["next_step"]
    assert "never proves another unsearched target" in search_payload["next_step"]
    assert "call kg_search_nodes for each one" in search_payload["next_step"]


def test_resolve_alias_unmatched_context_fallback_and_empty_hints() -> None:
    service = KnowledgeGraphMcpService(repository=_build_populated_repo())

    # Typed application contract stays strict while MCP tool falls back on unmatched context.
    strict_res = service.resolve_alias(AliasResolveRequest(term="basket", context="glossary"))
    assert strict_res.matches == ()

    fallback_alias = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "basket", "context": "glossary"}),
        call_id="a-fallback-ctx",
    )
    assert not fallback_alias.is_error
    fallback_payload = json.loads(fallback_alias.content_text)
    assert len(fallback_payload["matches"]) == 1
    assert fallback_payload["matches"][0]["entity"]["id"] == "domain_entity:Cart"
    assert fallback_payload["matches"][0]["confidence"] == 0.95
    assert fallback_payload["context_filter_unmatched"] == "glossary"
    assert fallback_payload["edges_included"] is False
    assert "confidence decimal" in fallback_payload["next_step"]
    assert "kg_traverse_neighborhood" in fallback_payload["next_step"]

    empty_alias_with_context = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "unknown_term", "context": "glossary"}),
        call_id="a-empty-ctx",
    )
    assert not empty_alias_with_context.is_error
    alias_ctx_payload = json.loads(empty_alias_with_context.content_text)
    assert alias_ctx_payload["matches"] == []
    assert "context_filter_unmatched" not in alias_ctx_payload
    assert "edges_included" not in alias_ctx_payload
    assert "did not already search this term in this turn" in alias_ctx_payload["next_step"]
    assert "kg_search_nodes" in alias_ctx_payload["next_step"]
    assert "Do not repeat a search" in alias_ctx_payload["next_step"]

    empty_alias_no_context = service.call_tool(
        TOOL_RESOLVE_ALIAS,
        json.dumps({"term": "unknown_term"}),
        call_id="a-empty-no-ctx",
    )
    assert not empty_alias_no_context.is_error
    alias_no_ctx_payload = json.loads(empty_alias_no_context.content_text)
    assert alias_no_ctx_payload["matches"] == []
    assert "context_filter_unmatched" not in alias_no_ctx_payload
    assert "edges_included" not in alias_no_ctx_payload
    assert "did not already search this term in this turn" in alias_no_ctx_payload["next_step"]
    assert "kg_search_nodes" in alias_no_ctx_payload["next_step"]
    assert "before you report it as absent" in alias_no_ctx_payload["next_step"]
    assert "Do not repeat a search" in alias_no_ctx_payload["next_step"]


def test_traverse_emits_inferred_missing_seeds_and_deprecated_guidance() -> None:
    service = KnowledgeGraphMcpService(repository=_build_populated_repo())

    traverse_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart"]}),
        call_id="t-scope",
    )
    assert not traverse_res.is_error
    traverse_payload = json.loads(traverse_res.content_text)
    assert "DomainEntity" in traverse_payload["returned_node_types"]
    assert len(traverse_payload["inferred_edges"]) == 1
    assert traverse_payload["inferred_edges"][0]["confidence"] == 0.62
    assert "only the listed seed_node_ids" in traverse_payload["next_step"]
    assert "never proves an unsearched target" in traverse_payload["next_step"]
    assert "call kg_search_nodes for it first" in traverse_payload["next_step"]
    assert "omits another resolved entity" in traverse_payload["next_step"]
    assert "all resolved entity IDs in start_node_ids" in traverse_payload["next_step"]
    assert "summary description" in traverse_payload["next_step"]
    assert "excluded_edge_types" not in traverse_payload
    assert "inferred_edges" in traverse_payload["next_step"]
    assert "endpoint:cart-svc:legacyClearCart" in traverse_payload["next_step"]
    assert "Do not omit inferred links" in traverse_payload["next_step"]
    assert "Do not repeat this call." in traverse_payload["next_step"]
    assert "example or hypothetical URL paths" in traverse_payload["next_step"]
    assert "Otherwise, answer from these results." in traverse_payload["next_step"]

    missing_seed_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart", "UIComponent:Missing"]}),
        call_id="t-missing-seed",
    )
    assert not missing_seed_res.is_error
    missing_payload = json.loads(missing_seed_res.content_text)
    assert missing_payload["missing_seed_node_ids"] == ["UIComponent:Missing"]
    assert "Never guess node IDs." in missing_payload["next_step"]
    assert "kg_search_nodes" in missing_payload["next_step"]

    no_dep_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart"], "include_deprecated": False}),
        call_id="t-no-dep",
    )
    assert not no_dep_res.is_error
    no_dep_payload = json.loads(no_dep_res.content_text)
    assert "inferred_edges" not in no_dep_payload
    assert "returned_attributes" not in no_dep_payload
    assert "include_deprecated is false" in no_dep_payload["next_step"]
    assert "include_deprecated set to true" in no_dep_payload["next_step"]
    assert (
        "Never write example or hypothetical URL paths, endpoints, "
        "schemas, rules, or UI components for absent artifact types." in no_dep_payload["next_step"]
    )


def test_traverse_surfaces_returned_attributes_for_domain_only_entity() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    payment = DomainEntity(
        node_id="entity:Payment",
        entity_id="Payment",
        canonical_name="Payment",
        bounded_context="billing",
        description="Settlement record for an order",
    )
    attr_id = Attribute(
        node_id="attr:Payment:payment_id",
        attribute_id="payment_id",
        entity_canonical_name="Payment",
        name="payment_id",
        data_type="string",
        required=True,
        description="Unique payment identifier",
    )
    attr_amount = Attribute(
        node_id="attr:Payment:amount_cents",
        attribute_id="amount_cents",
        entity_canonical_name="Payment",
        name="amount_cents",
        data_type="integer",
        required=True,
        description="Payment amount in minor units",
    )
    for node in (payment, attr_id, attr_amount):
        repo.nodes[node.node_id] = node
    for attr in (attr_id, attr_amount):
        edge = GraphEdge(
            edge_id=f"edge:has_attribute:{payment.node_id}->{attr.node_id}",
            edge_type=EdgeType.HAS_ATTRIBUTE,
            source_id=payment.node_id,
            target_id=attr.node_id,
        )
        repo.edges[edge.edge_id] = edge

    service = KnowledgeGraphMcpService(repository=repo)
    res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["entity:Payment"]}),
        call_id="t-payment",
    )
    assert not res.is_error
    payload = json.loads(res.content_text)
    assert payload["returned_attributes"] == ["Payment.amount_cents", "Payment.payment_id"]
    assert "Report all returned_attributes alongside relationships" in payload["next_step"]
    assert "zero technical artifacts exist" in payload["next_step"]


def test_search_nodes_surfaces_excluded_domain_entity_seeds() -> None:
    repo = _build_populated_repo()
    service = KnowledgeGraphMcpService(repository=repo)

    # Keep the typed application contract strict when DomainEntity is excluded.
    strict_res = service.search_nodes(
        GraphSearchRequest(query="Cart", node_types=(NodeType.ENDPOINT,))
    )
    assert strict_res.hits
    assert all(hit.node.node_type is NodeType.ENDPOINT for hit in strict_res.hits)

    # Technical-only MCP search surfaces matching DomainEntity seed IDs.
    filtered_res = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "Cart", "node_types": ["Endpoint"]}),
        call_id="s-tech-only",
    )
    assert not filtered_res.is_error
    filtered_payload = json.loads(filtered_res.content_text)
    assert all(hit["node"]["node_type"] == "Endpoint" for hit in filtered_payload["hits"])
    assert filtered_payload["matching_domain_entities"] == ["domain_entity:Cart"]
    assert "domain_entity:Cart" in filtered_payload["next_step"]
    assert "node_types filter excluded DomainEntity IDs" in filtered_payload["next_step"]
    assert "seed kg_traverse_neighborhood with them" in filtered_payload["next_step"]

    # Empty technical search still surfaces excluded matching DomainEntity seeds.
    empty_tech_res = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "Cart", "node_types": ["SchemaDTO"]}),
        call_id="s-empty-tech",
    )
    assert not empty_tech_res.is_error
    empty_tech_payload = json.loads(empty_tech_res.content_text)
    assert empty_tech_payload["hits"] == []
    assert empty_tech_payload["matching_domain_entities"] == ["domain_entity:Cart"]
    assert "domain_entity:Cart" in empty_tech_payload["next_step"]

    # Including DomainEntity in node_types omits matching_domain_entities.
    with_entity_res = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "Cart", "node_types": ["DomainEntity", "Endpoint"]}),
        call_id="s-with-entity",
    )
    assert not with_entity_res.is_error
    with_entity_payload = json.loads(with_entity_res.content_text)
    assert "matching_domain_entities" not in with_entity_payload
    assert "node_types filter excluded" not in with_entity_payload["next_step"]

    # Unmatched technical-only query omits matching_domain_entities.
    miss_res = service.call_tool(
        TOOL_SEARCH_NODES,
        json.dumps({"query": "UnknownConceptXYZ", "node_types": ["Endpoint"]}),
        call_id="s-miss-tech",
    )
    assert not miss_res.is_error
    miss_payload = json.loads(miss_res.content_text)
    assert "matching_domain_entities" not in miss_payload
    assert "node_types filter excluded" not in miss_payload["next_step"]


def test_traverse_surfaces_excluded_edge_types_and_always_emits_anti_fabrication() -> None:
    repo = _build_populated_repo()
    attr = Attribute(
        node_id="attr:Cart:subtotal_cents",
        attribute_id="subtotal_cents",
        entity_canonical_name="Cart",
        name="subtotal_cents",
        data_type="integer",
        required=True,
        description="Cart subtotal in minor units",
    )
    repo.nodes[attr.node_id] = attr
    repo.edges["edge:has_attribute:Cart->subtotal_cents"] = GraphEdge(
        edge_id="edge:has_attribute:Cart->subtotal_cents",
        edge_type=EdgeType.HAS_ATTRIBUTE,
        source_id="domain_entity:Cart",
        target_id=attr.node_id,
    )
    service = KnowledgeGraphMcpService(repository=repo)

    # Filtered edge_types surfaces hidden connected edge types and anti-fabrication text.
    filtered_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart"], "edge_types": ["WRITES"]}),
        call_id="t-filtered-edges",
    )
    assert not filtered_res.is_error
    filtered_payload = json.loads(filtered_res.content_text)
    assert filtered_payload["excluded_edge_types"] == ["HAS_ATTRIBUTE", "REFERS_TO"]
    assert "HAS_ATTRIBUTE" in filtered_payload["next_step"]
    assert "REFERS_TO" in filtered_payload["next_step"]
    assert (
        "call kg_traverse_neighborhood again and omit edge_types" in filtered_payload["next_step"]
    )
    assert (
        "Never write example or hypothetical URL paths, endpoints, "
        "schemas, rules, or UI components for absent artifact types."
        in filtered_payload["next_step"]
    )
    assert "Do not repeat this call." not in filtered_payload["next_step"]

    # When edge_types covers all connected edge types, excluded_edge_types is omitted.
    all_edges_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": ["domain_entity:Cart"],
                "edge_types": ["HAS_ATTRIBUTE", "REFERS_TO", "WRITES"],
            }
        ),
        call_id="t-all-edges",
    )
    assert not all_edges_res.is_error
    all_edges_payload = json.loads(all_edges_res.content_text)
    assert "excluded_edge_types" not in all_edges_payload
    assert "edge_types filter excluded" not in all_edges_payload["next_step"]
    assert (
        "Never write example or hypothetical URL paths, endpoints, "
        "schemas, rules, or UI components for absent artifact types."
        in all_edges_payload["next_step"]
    )

    # Verified-only filtered traversal confirms exclusion, avoids repeat, and bans fabrication.
    verified_res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart"], "verified_only": True}),
        call_id="t-verified-only",
    )
    assert not verified_res.is_error
    verified_payload = json.loads(verified_res.content_text)
    assert "excluded_edge_types" not in verified_payload
    assert "absent_artifact_types" not in verified_payload
    assert (
        "Inferred links (verified=false) stayed excluded because verified_only is true."
        in verified_payload["next_step"]
    )
    assert "If the user excludes inferred links, keep this result." in verified_payload["next_step"]
    assert "Do not repeat this call." in verified_payload["next_step"]
    assert (
        "Never write example or hypothetical URL paths, endpoints, "
        "schemas, rules, or UI components for absent artifact types."
        in verified_payload["next_step"]
    )

    # Verified-only traversal with edge_types omits the no-repeat directive when edges stay hidden.
    verified_filtered = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": ["domain_entity:Cart"],
                "edge_types": ["WRITES"],
                "verified_only": True,
            }
        ),
        call_id="t-verified-edge-filter",
    )
    assert not verified_filtered.is_error
    verified_filtered_payload = json.loads(verified_filtered.content_text)
    assert (
        "Inferred links (verified=false) stayed excluded because verified_only is true."
        in verified_filtered_payload["next_step"]
    )
    assert "Do not repeat this call." not in verified_filtered_payload["next_step"]


def test_traverse_emits_absent_artifact_types_on_unfiltered_traversals_only() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    payment = DomainEntity(
        node_id="entity:Payment",
        entity_id="Payment",
        canonical_name="Payment",
        bounded_context="billing",
        description="Settlement record for an order",
    )
    repo.nodes[payment.node_id] = payment
    service = KnowledgeGraphMcpService(repository=repo)

    unfiltered = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["entity:Payment"]}),
        call_id="t-absent-all",
    )
    assert not unfiltered.is_error
    unfiltered_payload = json.loads(unfiltered.content_text)
    assert unfiltered_payload["absent_artifact_types"] == [
        "BusinessRule",
        "Endpoint",
        "SchemaDTO",
        "UIComponent",
    ]
    assert (
        "Zero artifacts exist for these seeds in absent_artifact_types:"
        in (unfiltered_payload["next_step"])
    )
    assert (
        "Do not suggest further searches or write example paths for those types."
        in unfiltered_payload["next_step"]
    )

    # Filtered traversals omit absent_artifact_types.
    for call_id, extra_args in (
        ("t-absent-ver", {"verified_only": True}),
        ("t-absent-dep", {"include_deprecated": False}),
        ("t-absent-dir", {"direction": "outgoing"}),
        ("t-absent-edge", {"edge_types": ["WRITES"]}),
    ):
        filtered = service.call_tool(
            TOOL_TRAVERSE_NEIGHBORHOOD,
            json.dumps({"start_node_ids": ["entity:Payment"], **extra_args}),
            call_id=call_id,
        )
        assert not filtered.is_error
        filtered_payload = json.loads(filtered.content_text)
        assert "absent_artifact_types" not in filtered_payload

    # Missing seed omits absent_artifact_types.
    missing = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["entity:Missing"]}),
        call_id="t-absent-missing",
    )
    assert not missing.is_error
    assert "absent_artifact_types" not in json.loads(missing.content_text)

    # Populated Cart repo returns Endpoint, so only the other three types stay absent.
    cart_service = KnowledgeGraphMcpService(repository=_build_populated_repo())
    cart_res = cart_service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["domain_entity:Cart"]}),
        call_id="t-absent-partial",
    )
    assert not cart_res.is_error
    assert json.loads(cart_res.content_text)["absent_artifact_types"] == [
        "BusinessRule",
        "SchemaDTO",
        "UIComponent",
    ]


def test_traverse_surfaces_unexpanded_domain_entities_at_two_or_more_hops() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    customer = DomainEntity(
        node_id="entity:Customer",
        entity_id="Customer",
        canonical_name="Customer",
        bounded_context="accounts",
        description="Registered buyer",
    )
    order = DomainEntity(
        node_id="entity:Order",
        entity_id="Order",
        canonical_name="Order",
        bounded_context="orders",
        description="Purchase order",
    )
    product = DomainEntity(
        node_id="entity:Product",
        entity_id="Product",
        canonical_name="Product",
        bounded_context="catalog",
        description="Catalog item",
    )
    for node in (customer, order, product):
        repo.nodes[node.node_id] = node
    repo.edges["edge:rel:Customer->Order"] = GraphEdge(
        edge_id="edge:rel:Customer->Order",
        edge_type=EdgeType.RELATES_TO,
        source_id="entity:Customer",
        target_id="entity:Order",
        relation_type="PLACES",
        cardinality="1:N",
    )
    repo.edges["edge:rel:Order->Product"] = GraphEdge(
        edge_id="edge:rel:Order->Product",
        edge_type=EdgeType.RELATES_TO,
        source_id="entity:Order",
        target_id="entity:Product",
        relation_type="CONTAINS",
        cardinality="N:M",
    )
    service = KnowledgeGraphMcpService(repository=repo)

    # One-hop traversal omits unexpanded_domain_entities.
    one_hop = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["entity:Customer"], "max_hops": 1}),
        call_id="t-unexp-1hop",
    )
    assert not one_hop.is_error
    one_hop_payload = json.loads(one_hop.content_text)
    assert "unexpanded_domain_entities" not in one_hop_payload

    # Two-hop traversal flags non-seed DomainEntity nodes in sorted order.
    two_hop = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps({"start_node_ids": ["entity:Customer"], "max_hops": 2}),
        call_id="t-unexp-2hop",
    )
    assert not two_hop.is_error
    two_hop_payload = json.loads(two_hop.content_text)
    assert two_hop_payload["unexpanded_domain_entities"] == ["entity:Order", "entity:Product"]
    assert (
        "Unexpanded non-seed entities: ['entity:Order', 'entity:Product']."
        in (two_hop_payload["next_step"])
    )
    assert "Their attributes and UI components are incomplete." in two_hop_payload["next_step"]
    assert (
        "To inspect them, include those entity IDs in start_node_ids."
        in (two_hop_payload["next_step"])
    )

    # Including all returned entities as seeds omits unexpanded_domain_entities.
    all_seeded = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": ["entity:Customer", "entity:Order", "entity:Product"],
                "max_hops": 2,
            }
        ),
        call_id="t-unexp-seeded",
    )
    assert not all_seeded.is_error
    assert "unexpanded_domain_entities" not in json.loads(all_seeded.content_text)


def test_traverse_flags_unmapped_technical_seeds_in_multi_seed_queries() -> None:
    repo = InMemoryKnowledgeGraphRepository()
    svc = Service(
        node_id="service:Commerce Core API",
        name="Commerce Core API",
        version="1.0.0",
        base_url="https://api.example.com",
        owner_team="platform",
    )
    health_ep = Endpoint(
        node_id="endpoint:Commerce Core API:getHealth",
        service_name="Commerce Core API",
        operation_id="getHealth",
        method="GET",
        path="/health",
        summary="Health check",
        description="Operational liveness endpoint",
        status=LifecycleStatus.ACTIVE,
    )
    banner_ui = UIComponent(
        node_id="ui:@acme/ui:PromoBanner",
        component_name="PromoBanner",
        library_path="@acme/ui",
        description="Promotional banner",
        props_schema="{}",
    )
    product = DomainEntity(
        node_id="entity:Product",
        entity_id="Product",
        canonical_name="Product",
        bounded_context="catalog",
        description="Catalog product",
    )
    for node in (svc, health_ep, banner_ui, product):
        repo.nodes[node.node_id] = node
    repo.edges["edge:exposes:svc->getHealth"] = GraphEdge(
        edge_id="edge:exposes:svc->getHealth",
        edge_type=EdgeType.EXPOSES,
        source_id=svc.node_id,
        target_id=health_ep.node_id,
    )
    repo.edges["edge:renders:PromoBanner->Product"] = GraphEdge(
        edge_id="edge:renders:PromoBanner->Product",
        edge_type=EdgeType.RENDERS,
        source_id=banner_ui.node_id,
        target_id=product.node_id,
        verified=False,
        confidence=0.5,
    )
    service = KnowledgeGraphMcpService(repository=repo)

    res = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": [
                    "endpoint:Commerce Core API:getHealth",
                    "ui:@acme/ui:PromoBanner",
                ]
            }
        ),
        call_id="t-unmapped-tech",
    )
    assert not res.is_error
    payload = json.loads(res.content_text)
    assert payload["unmapped_technical_seeds"] == ["endpoint:Commerce Core API:getHealth"]
    assert (
        "Technical seeds with zero DomainEntity links: "
        "['endpoint:Commerce Core API:getHealth']." in payload["next_step"]
    )
    assert "Report them as unmapped to any DomainEntity." in payload["next_step"]
    assert (
        "Do not link them to another seed's DomainEntity through a Service or EXPOSES edge."
        in payload["next_step"]
    )

    # Filtered traversal omits unmapped_technical_seeds.
    verified_only = service.call_tool(
        TOOL_TRAVERSE_NEIGHBORHOOD,
        json.dumps(
            {
                "start_node_ids": [
                    "endpoint:Commerce Core API:getHealth",
                    "ui:@acme/ui:PromoBanner",
                ],
                "verified_only": True,
            }
        ),
        call_id="t-unmapped-tech-ver",
    )
    assert not verified_only.is_error
    assert "unmapped_technical_seeds" not in json.loads(verified_only.content_text)
