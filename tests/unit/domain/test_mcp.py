"""Unit tests for immutable MCP domain models and collision-safe tool naming."""

import pytest

from reality_check.domain.assessment import GraphEvidence
from reality_check.domain.enums import EdgeType, GraphPlane, NodeType, TraversalDirection
from reality_check.domain.mcp import (
    BUILTIN_KG_SERVER_ID,
    MAX_MCP_NODE_NEIGHBORS,
    MAX_MCP_SEARCH_LIMIT,
    MAX_MCP_TRAVERSAL_HOPS,
    MAX_MCP_TRAVERSAL_SEEDS,
    AliasResolveRequest,
    AliasResolveResult,
    GraphSearchHit,
    GraphSearchRequest,
    GraphSearchResult,
    McpServerConfig,
    McpToolCallResult,
    McpToolDefinition,
    NeighborhoodRequest,
    NeighborhoodResult,
    NodeDetailRequest,
    NodeDetailResult,
    resolve_qualified_tool_names,
)
from reality_check.domain.snapshot import SnapshotEdge, SnapshotNode


def _sample_node() -> SnapshotNode:
    return SnapshotNode(
        id="domain_entity:Cart",
        node_type=NodeType.DOMAIN_ENTITY,
        plane=GraphPlane.DOMAIN,
        label="Cart",
        has_embedding=False,
    )


def test_mcp_server_config_validates_id_url_headers_and_timeout() -> None:
    cfg = McpServerConfig(
        server_id="docs-server",
        url="https://example.local:8443/mcp",
        headers=(("Authorization", "Bearer tok"), ("X-Env", "dev")),
        timeout_seconds=15.0,
    )
    assert cfg.server_id == "docs-server"

    with pytest.raises(ValueError, match="server_id"):
        McpServerConfig(server_id="bad id!", url="http://localhost:9000/mcp")
    with pytest.raises(ValueError, match="reserved"):
        McpServerConfig(server_id=BUILTIN_KG_SERVER_ID, url="http://localhost:9000/mcp")
    with pytest.raises(ValueError, match="url"):
        McpServerConfig(server_id="docs", url="ftp://localhost/mcp")
    with pytest.raises(ValueError, match="unique and sorted"):
        McpServerConfig(
            server_id="docs",
            url="http://localhost:9000/mcp",
            headers=(("Z-Header", "1"), ("A-Header", "2")),
        )
    with pytest.raises(ValueError, match="headers key"):
        McpServerConfig(
            server_id="docs",
            url="http://localhost:9000/mcp",
            headers=(("   ", "1"),),
        )
    with pytest.raises(ValueError, match="positive finite"):
        McpServerConfig(server_id="docs", url="http://localhost:9000/mcp", timeout_seconds=0.0)
    with pytest.raises(ValueError, match="positive finite"):
        McpServerConfig(server_id="docs", url="http://localhost:9000/mcp", timeout_seconds=True)


def test_mcp_tool_definition_and_result_validation() -> None:
    tool = McpToolDefinition(
        server_id="knowledge_graph",
        raw_name="kg_get_overview",
        qualified_name="kg_get_overview",
        description="Overview",
        input_schema_json='{"type":"object"}',
    )
    result = McpToolCallResult(call_id="c1", tool_name=tool.qualified_name, content_text="{}")
    assert not result.is_error

    with pytest.raises(ValueError, match="qualified tool name"):
        McpToolDefinition(
            server_id="s",
            raw_name="a",
            qualified_name="bad name!",
            description="d",
            input_schema_json="{}",
        )
    with pytest.raises(ValueError, match="call_id"):
        McpToolCallResult(call_id=" ", tool_name="t", content_text="ok")


def test_kg_tool_requests_and_results_enforce_bounds() -> None:
    req = GraphSearchRequest(query="Cart", limit=5)
    assert req.limit == 5
    with pytest.raises(ValueError, match="query"):
        GraphSearchRequest(query="   ")
    with pytest.raises(ValueError, match="limit"):
        GraphSearchRequest(query="Cart", limit=MAX_MCP_SEARCH_LIMIT + 1)
    with pytest.raises(ValueError, match="limit"):
        GraphSearchRequest(query="Cart", limit=True)

    node = _sample_node()
    hit = GraphSearchHit(node=node, score=10.0, match_source="lexical")
    res = GraphSearchResult(
        hits=(hit,), evidence=GraphEvidence(node_ids=(node.id,)), total_candidates=1
    )
    assert res.total_candidates == 1
    with pytest.raises(ValueError, match="finite float"):
        GraphSearchHit(node=node, score=float("nan"), match_source="lexical")
    with pytest.raises(ValueError, match="match_source"):
        GraphSearchHit(node=node, score=1.0, match_source="fuzzy")
    with pytest.raises(ValueError, match="total_candidates"):
        GraphSearchResult(hits=(hit,), evidence=GraphEvidence(), total_candidates=0)

    alias_req = AliasResolveRequest(term="basket", context="checkout")
    assert alias_req.context == "checkout"
    assert AliasResolveResult(matches=(), evidence=GraphEvidence()).matches == ()
    with pytest.raises(ValueError, match="term"):
        AliasResolveRequest(term="")
    with pytest.raises(ValueError, match="context"):
        AliasResolveRequest(term="basket", context="  ")

    detail_req = NodeDetailRequest(node_id=node.id)
    assert detail_req.node_id == node.id
    with pytest.raises(ValueError, match="node_id"):
        NodeDetailRequest(node_id=" ")

    too_many_edges = tuple(
        SnapshotEdge(
            id=f"e:{i}",
            edge_type=EdgeType.HAS_ATTRIBUTE,
            source=node.id,
            target=f"attr:{i}",
        )
        for i in range(MAX_MCP_NODE_NEIGHBORS + 1)
    )
    with pytest.raises(ValueError, match="incident_edges"):
        NodeDetailResult(
            node=node,
            incident_edges=too_many_edges,
            neighbor_nodes=(),
            evidence=GraphEvidence(),
        )

    nb_req = NeighborhoodRequest(
        start_node_ids=(node.id,),
        direction=TraversalDirection.BOTH,
        max_hops=2,
    )
    nb_res = NeighborhoodResult(
        seed_node_ids=(node.id,),
        nodes=(node,),
        edges=(),
        evidence=GraphEvidence(node_ids=(node.id,)),
    )
    assert nb_req.max_hops == 2
    assert nb_res.truncated is False

    with pytest.raises(ValueError, match="start_node_ids"):
        NeighborhoodRequest(start_node_ids=())
    with pytest.raises(ValueError, match="start_node_ids"):
        NeighborhoodRequest(
            start_node_ids=tuple(f"n:{i}" for i in range(MAX_MCP_TRAVERSAL_SEEDS + 1))
        )
    with pytest.raises(ValueError, match="empty IDs"):
        NeighborhoodRequest(start_node_ids=("  ",))
    with pytest.raises(ValueError, match="max_hops"):
        NeighborhoodRequest(start_node_ids=(node.id,), max_hops=MAX_MCP_TRAVERSAL_HOPS + 1)
    with pytest.raises(ValueError, match="max_hops"):
        NeighborhoodRequest(start_node_ids=(node.id,), max_hops=True)


def test_resolve_qualified_tool_names_disambiguates_collisions_and_reserved() -> None:
    tools = (
        McpToolDefinition("zeta", "search", "search", "Zeta search", "{}"),
        McpToolDefinition("alpha", "search", "search", "Alpha search", "{}"),
        McpToolDefinition("alpha", "unique_tool", "unique_tool", "Unique", "{}"),
        McpToolDefinition("beta", "activate_skill", "activate_skill", "Reserved collision", "{}"),
    )
    resolved = resolve_qualified_tool_names(tools, reserved_names=frozenset({"activate_skill"}))
    by_pair = {(t.server_id, t.raw_name): t.qualified_name for t in resolved}

    assert by_pair[("alpha", "unique_tool")] == "unique_tool"
    assert by_pair[("alpha", "search")] == "alpha__search"
    assert by_pair[("zeta", "search")] == "zeta__search"
    assert by_pair[("beta", "activate_skill")] == "beta__activate_skill"

    # Extra boundaries for tool definition, result, and collision suffixing
    with pytest.raises(ValueError, match="server_id"):
        McpToolDefinition(" ", "raw", "qual", "desc", "{}")
    with pytest.raises(ValueError, match="raw_name"):
        McpToolDefinition("srv", " ", "qual", "desc", "{}")
    with pytest.raises(ValueError, match="description"):
        McpToolDefinition("srv", "raw", "qual", " ", "{}")
    with pytest.raises(ValueError, match="input_schema_json"):
        McpToolDefinition("srv", "raw", "qual", "desc", " ")
    with pytest.raises(ValueError, match="tool_name"):
        McpToolCallResult(call_id="c1", tool_name=" ", content_text="ok")

    dup_sanitized = (
        McpToolDefinition("s1", "a.b", "a_b", "d1", "{}"),
        McpToolDefinition("s1", "a/b", "a_b", "d2", "{}"),
        McpToolDefinition("s1", "!!!", "tool", "d3", "{}"),
    )
    resolved_dup = resolve_qualified_tool_names(dup_sanitized)
    names = [t.qualified_name for t in resolved_dup]
    assert len(set(names)) == 3
    assert "___" in names
    assert "s1__a_b_2" in names
