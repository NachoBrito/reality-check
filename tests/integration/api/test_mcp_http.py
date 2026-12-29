"""Offline integration tests for POST /mcp Streamable HTTP JSON-RPC 2.0 endpoint."""

import json
import logging

import pytest

from reality_check.api.http_server import AgenticHttpExtensions, GraphRagHttpApplication
from reality_check.application.assessment_service import (
    KnowledgeGraphSnapshotService,
    RequirementAssessmentService,
)
from reality_check.application.mcp_graph_service import KnowledgeGraphMcpService
from reality_check.application.ports import ValidatedBatch
from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import EdgeType, LifecycleStatus
from reality_check.domain.mcp import MCP_PROTOCOL_VERSION
from reality_check.domain.nodes import DomainEntity, Endpoint, TermAlias
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository
from tests.unit.application.fakes import FakeAssessmentLlmProvider


def _make_app_with_ladybug(
    tmp_path: object,
) -> tuple[GraphRagHttpApplication, LadybugGraphRepository]:
    db_file = str(tmp_path) + "/mcp_test.lbdb"
    writer = LadybugGraphRepository(db_path=db_file, read_only=False)
    try:
        cart = DomainEntity(
            node_id="domain_entity:Cart",
            entity_id="Cart",
            canonical_name="Cart",
            bounded_context="checkout",
            description="Shopping cart entity",
        )
        alias = TermAlias(
            node_id="term_alias:checkout:basket",
            term="basket",
            context="checkout",
            source="glossary",
        )
        ep = Endpoint(
            node_id="endpoint:cart-svc:getCart",
            service_name="cart-svc",
            operation_id="getCart",
            method="GET",
            path="/carts/{id}",
            summary="Fetch cart",
            description="Reads cart",
            status=LifecycleStatus.DEPRECATED,
        )
        writer.apply_ingestion_batch(
            ValidatedBatch(
                nodes=(cart, alias, ep),
                edges=(
                    GraphEdge(
                        edge_id="edge:refers_to:basket->Cart",
                        edge_type=EdgeType.REFERS_TO,
                        source_id=alias.node_id,
                        target_id=cart.node_id,
                        confidence=1.0,
                    ),
                    GraphEdge(
                        edge_id="edge:reads:getCart->Cart",
                        edge_type=EdgeType.READS,
                        source_id=ep.node_id,
                        target_id=cart.node_id,
                        verified=False,
                        confidence=0.75,
                        operation="read",
                    ),
                ),
            )
        )
    finally:
        writer.close()

    reader = LadybugGraphRepository(db_path=db_file, read_only=True)
    app = GraphRagHttpApplication(
        snapshot_service=KnowledgeGraphSnapshotService(repository=reader),
        assessment_service=RequirementAssessmentService(
            repository=reader,
            llm_provider=FakeAssessmentLlmProvider(),
        ),
        extensions=AgenticHttpExtensions(
            mcp_service=KnowledgeGraphMcpService(repository=reader),
        ),
    )
    return app, reader


def _post_mcp(
    app: GraphRagHttpApplication, payload: dict[str, object]
) -> tuple[int, dict[str, object]]:
    resp = app.handle_request("POST", "/mcp", json.dumps(payload).encode("utf-8"))
    headers = dict(resp.headers)
    assert headers.get("MCP-Protocol-Version") == MCP_PROTOCOL_VERSION
    body = json.loads(resp.body.decode("utf-8")) if resp.body else {}
    return resp.status_code, body


def test_mcp_streamable_http_lifecycle_and_all_five_tools(
    tmp_path: object,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app, repo = _make_app_with_ladybug(tmp_path)
    try:
        caplog.set_level(logging.INFO, logger="reality_check")

        get_resp = app.handle_request("GET", "/mcp", b"")
        assert get_resp.status_code == 405
        assert dict(get_resp.headers).get("Allow") == "POST"

        status, init = _post_mcp(
            app,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": MCP_PROTOCOL_VERSION},
            },
        )
        assert status == 200
        assert init["result"]["protocolVersion"] == MCP_PROTOCOL_VERSION  # type: ignore[index]

        notif_resp = app.handle_request(
            "POST",
            "/mcp",
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8"),
        )
        assert notif_resp.status_code == 202
        assert notif_resp.body == b""

        status, ping = _post_mcp(app, {"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert status == 200
        assert ping["result"] == {}

        status, listed = _post_mcp(app, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        assert status == 200
        tool_names = [t["name"] for t in listed["result"]["tools"]]  # type: ignore[index]
        assert tool_names == [
            "kg_get_overview",
            "kg_search_nodes",
            "kg_resolve_alias",
            "kg_get_node",
            "kg_traverse_neighborhood",
        ]

        before_nodes, before_edges = repo.load_all_nodes_and_edges()

        for req_id, tool_name, args in (
            (4, "kg_get_overview", {}),
            (5, "kg_search_nodes", {"query": "Cart", "limit": 5}),
            (6, "kg_resolve_alias", {"term": "basket"}),
            (7, "kg_get_node", {"node_id": "domain_entity:Cart"}),
            (
                8,
                "kg_traverse_neighborhood",
                {"start_node_ids": ["domain_entity:Cart"], "max_hops": 1},
            ),
        ):
            st, body = _post_mcp(
                app,
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": args},
                },
            )
            assert st == 200
            assert body["result"]["isError"] is False  # type: ignore[index]
            assert "structuredContent" in body["result"]  # type: ignore[operator]

        after_nodes, after_edges = repo.load_all_nodes_and_edges()
        assert after_nodes == before_nodes
        assert after_edges == before_edges
        assert any("event=mcp_tool_call tool=kg_search_nodes" in r.message for r in caplog.records)
    finally:
        repo.close()


def test_mcp_jsonrpc_error_codes(tmp_path: object) -> None:
    app, repo = _make_app_with_ladybug(tmp_path)
    try:
        bad_json = app.handle_request("POST", "/mcp", b"{bad")
        assert bad_json.status_code == 400
        assert json.loads(bad_json.body)["error"]["code"] == -32700

        _, invalid_req = _post_mcp(app, {"jsonrpc": "1.0", "id": 1, "method": "ping"})
        assert invalid_req["error"]["code"] == -32600  # type: ignore[index]

        _, unknown_method = _post_mcp(app, {"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        assert unknown_method["error"]["code"] == -32601  # type: ignore[index]

        _, unknown_tool = _post_mcp(
            app,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "no_such_tool", "arguments": {}},
            },
        )
        assert unknown_tool["error"]["code"] == -32602  # type: ignore[index]
    finally:
        repo.close()
