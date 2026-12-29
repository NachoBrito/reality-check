"""Offline integration tests for GraphRagHttpApplication and ThreadingHTTPServer."""

import http.client
import json
import logging
import threading

import pytest

from reality_check.api.http_server import GraphRagHttpApplication, create_http_server
from reality_check.application.assessment_service import (
    KnowledgeGraphSnapshotService,
    RequirementAssessmentService,
)
from reality_check.application.ports import AssessmentProviderError, AssessmentProviderErrorCode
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
    InMemoryKnowledgeGraphRepository,
)


def _sample_repo() -> InMemoryKnowledgeGraphRepository:
    repo = InMemoryKnowledgeGraphRepository()
    cart_id = make_domain_entity_id("Cart")
    alias_id = make_term_alias_id("basket", "PRD")
    ep_id = make_endpoint_id("Orders", "legacyCart")
    repo.nodes[cart_id] = DomainEntity(
        cart_id, "c1", "Cart", "Customer cart", "Checkout", (0.1, 0.9), "nomic-embed"
    )
    repo.nodes[alias_id] = TermAlias(alias_id, "basket", "PRD", "glossary")
    repo.nodes[ep_id] = Endpoint(
        ep_id,
        "Orders",
        "legacyCart",
        "GET",
        "/v1/cart",
        "Legacy",
        "",
        LifecycleStatus.DEPRECATED,
    )
    edge = GraphEdge(
        make_edge_id(EdgeType.REFERS_TO, alias_id, cart_id),
        EdgeType.REFERS_TO,
        alias_id,
        cart_id,
        confidence=0.95,
    )
    ep_edge = GraphEdge(
        make_edge_id(EdgeType.READS, ep_id, cart_id, "read"),
        EdgeType.READS,
        ep_id,
        cart_id,
        discriminator="read",
        verified=True,
        operation="read",
    )
    repo.edges[edge.edge_id] = edge
    repo.edges[ep_edge.edge_id] = ep_edge
    return repo


def _make_app(
    repo: InMemoryKnowledgeGraphRepository,
    llm: FakeAssessmentLlmProvider | None = None,
    max_body_bytes: int = 65_536,
) -> GraphRagHttpApplication:
    return GraphRagHttpApplication(
        snapshot_service=KnowledgeGraphSnapshotService(repo),
        assessment_service=RequirementAssessmentService(repo, llm or FakeAssessmentLlmProvider()),
        max_body_bytes=max_body_bytes,
    )


def test_post_requirement_assessment_rag_on_off_and_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repo = _sample_repo()
    llm = FakeAssessmentLlmProvider()
    app = _make_app(repo, llm)

    # 1. Default RAG enabled (list acceptance_criteria)
    with caplog.at_level(logging.INFO, logger="reality_check"):
        resp = app.handle_request(
            "POST",
            "/api/requirement-assessment",
            json.dumps(
                {
                    "description": "Remove an item from the basket.",
                    "user_story": "As a buyer, remove item from basket.",
                    "acceptance_criteria": ["Given a basket, when removed, then total updates."],
                }
            ).encode("utf-8"),
        )
    assert resp.status_code == 200
    body = json.loads(resp.body.decode("utf-8"))
    assert body["schema_version"] == "1.0"
    assert body["rag_enabled"] is True
    assert make_domain_entity_id("Cart") in body["graph_evidence"]["node_ids"]
    assert body["ambiguity_score"] == 4.0
    assert isinstance(body["suggested_acceptance_criteria"], list)
    assert any(
        "event=http_request" in rec.message
        and "request_id=req-" in rec.message
        and "use_rag=true" in rec.message
        and "evidence_nodes=3" in rec.message
        and "evidence_edges=2" in rec.message
        and "status=200" in rec.message
        and "duration_ms=" in rec.message
        for rec in caplog.records
    )

    # 2. RAG disabled via ?use_rag=false (single-string acceptance_criteria)
    reads_before = repo.read_calls
    resp_off = app.handle_request(
        "POST",
        "/api/requirement-assessment?use_rag=false",
        json.dumps(
            {
                "description": "Remove an item from the basket.",
                "acceptance_criteria": "- Total updates\n- Empty state shown",
            }
        ).encode("utf-8"),
    )
    assert resp_off.status_code == 200
    assert repo.read_calls == reads_before
    body_off = json.loads(resp_off.body.decode("utf-8"))
    assert body_off["rag_enabled"] is False
    assert body_off["graph_evidence"] == {"node_ids": [], "edge_ids": []}
    assert isinstance(body_off["suggested_acceptance_criteria"], list)

    # Zero graph mutations occurred
    assert len(repo.nodes) == 3
    assert len(repo.edges) == 2


def test_get_knowledge_graph_populated_and_empty() -> None:
    repo = _sample_repo()
    app = _make_app(repo)
    resp = app.handle_request("GET", "/api/knowledge-graph", b"")
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["schema_version"] == "1.0"
    assert payload["summary"]["total_nodes"] == 3
    assert payload["summary"]["total_edges"] == 2
    assert payload["summary"]["nodes_by_plane"] == {"domain": 2, "technical": 1}
    assert payload["summary"]["cross_layer_edges"] == {"verified": 1, "unverified": 0}
    nodes_by_id = {n["id"]: n for n in payload["nodes"]}
    assert nodes_by_id[make_domain_entity_id("Cart")]["has_embedding"] is True
    assert "embedding" not in nodes_by_id[make_domain_entity_id("Cart")]["properties"]
    assert nodes_by_id[make_endpoint_id("Orders", "legacyCart")]["status"] == "deprecated"

    # Method not allowed on POST /api/knowledge-graph
    r_405 = app.handle_request("POST", "/api/knowledge-graph", b"")
    assert r_405.status_code == 405
    assert ("Allow", "GET") in r_405.headers

    # Empty initialized database returns empty nodes/edges and zero counts
    empty_app = _make_app(InMemoryKnowledgeGraphRepository())
    r_empty = empty_app.handle_request("GET", "/api/knowledge-graph", b"")
    assert r_empty.status_code == 200
    empty_body = json.loads(r_empty.body.decode("utf-8"))
    assert empty_body["nodes"] == []
    assert empty_body["edges"] == []
    assert empty_body["summary"]["total_nodes"] == 0
    assert empty_body["summary"]["total_edges"] == 0


def test_post_requirement_assessment_validation_and_provider_errors() -> None:
    repo = _sample_repo()
    llm = FakeAssessmentLlmProvider()
    app = _make_app(repo, llm, max_body_bytes=256)

    # Invalid query parameter -> 400 without calling LLM
    r_q = app.handle_request(
        "POST",
        "/api/requirement-assessment?use_rag=maybe",
        b'{"description":"ok"}',
    )
    assert r_q.status_code == 400
    assert json.loads(r_q.body)["error"]["code"] == "INVALID_REQUEST"
    assert len(llm.calls) == 0

    # Malformed JSON -> 400
    r_json = app.handle_request("POST", "/api/requirement-assessment", b"{broken")
    assert r_json.status_code == 400

    # Oversized body -> 413
    r_big = app.handle_request("POST", "/api/requirement-assessment", b"x" * 300)
    assert r_big.status_code == 413
    assert json.loads(r_big.body)["error"]["code"] == "PAYLOAD_TOO_LARGE"

    # Empty requirement -> 422
    r_empty = app.handle_request(
        "POST",
        "/api/requirement-assessment",
        b'{"description":"   ","user_story":"","acceptance_criteria":[]}',
    )
    assert r_empty.status_code == 422
    assert json.loads(r_empty.body)["error"]["code"] == "VALIDATION_ERROR"

    # Wrong method -> 405 with Allow header
    r_method = app.handle_request("GET", "/api/requirement-assessment", b"")
    assert r_method.status_code == 405
    assert ("Allow", "POST") in r_method.headers

    # Unknown route -> 404
    r_404 = app.handle_request("GET", "/api/unknown", b"")
    assert r_404.status_code == 404

    # Provider error code mappings -> 502 / 503 / 504
    for code, expected_status in (
        (AssessmentProviderErrorCode.LLM_INVALID_RESPONSE, 502),
        (AssessmentProviderErrorCode.LLM_UNAVAILABLE, 503),
        (AssessmentProviderErrorCode.LLM_TIMEOUT, 504),
    ):
        err_app = _make_app(
            repo,
            FakeAssessmentLlmProvider(error=AssessmentProviderError(code, "boom")),
        )
        r_err = err_app.handle_request(
            "POST", "/api/requirement-assessment", b'{"description":"x"}'
        )
        assert r_err.status_code == expected_status
        assert json.loads(r_err.body)["error"]["code"] == code.value


def test_live_loopback_threading_http_server_roundtrip() -> None:
    repo = _sample_repo()
    app = _make_app(repo)
    server = create_http_server("127.0.0.1", 0, app)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/api/knowledge-graph")
            kg_resp = conn.getresponse()
            assert kg_resp.status == 200
            kg_payload = json.loads(kg_resp.read().decode("utf-8"))
            assert kg_payload["summary"]["total_nodes"] == 3

            conn.request(
                "POST",
                "/api/requirement-assessment?use_rag=true",
                body=json.dumps({"description": "Basket checkout"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            assert resp.status == 200
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["rag_enabled"] is True
            assert make_domain_entity_id("Cart") in payload["graph_evidence"]["node_ids"]

            # Invalid query parameter over real HTTP returns 400
            conn.request(
                "POST",
                "/api/requirement-assessment?use_rag=nope",
                body=b'{"description": "Basket"}',
                headers={"Content-Type": "application/json"},
            )
            bad_resp = conn.getresponse()
            assert bad_resp.status == 400
            assert json.loads(bad_resp.read().decode("utf-8"))["error"]["code"] == "INVALID_REQUEST"
        finally:
            conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
