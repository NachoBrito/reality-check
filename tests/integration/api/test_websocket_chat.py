"""Offline integration tests for RFC 6455 /api/ws/chat streaming and basic HTML UI."""

import http.client
import json
import logging
import socket
import threading
import time
from collections.abc import Callable

import pytest

from reality_check.api.http_server import (
    AgenticHttpExtensions,
    GraphRagHttpApplication,
    create_http_server,
)
from reality_check.api.websocket import (
    OPCODE_BINARY,
    OPCODE_CLOSE,
    OPCODE_PING,
    OPCODE_PONG,
    OPCODE_TEXT,
    compute_accept_key,
    decode_ws_frame,
    encode_ws_frame,
)
from reality_check.application.agent_service import AgentChatService
from reality_check.application.assessment_service import (
    KnowledgeGraphSnapshotService,
    RequirementAssessmentService,
)
from reality_check.application.mcp_graph_service import (
    InProcessKnowledgeGraphMcpClient,
    KnowledgeGraphMcpService,
)
from reality_check.application.ports import ChatModelTurnResult, ValidatedBatch
from reality_check.domain.chat import ChatMessage, ChatToolCall
from reality_check.domain.mcp import McpToolDefinition
from reality_check.domain.nodes import DomainEntity
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository
from tests.unit.application.fakes import FakeAgentChatLlmProvider, FakeAssessmentLlmProvider


def _read_exact(sock: socket.socket, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise EOFError
        buf.extend(chunk)
    return bytes(buf)


def _ws_connect(port: int) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
    key = "dGhlIHNhbXBsZSBub25jZQ=="
    req = (
        "GET /api/ws/chat HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    ).encode("ascii")
    sock.sendall(req)
    raw = b""
    while b"\r\n\r\n" not in raw:
        raw += sock.recv(4096)
    header_text = raw.split(b"\r\n\r\n", 1)[0].decode("ascii")
    assert "101 Switching Protocols" in header_text
    assert "Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in header_text
    return sock


def test_compute_accept_key_matches_rfc6455_section_1_3_test_vector() -> None:
    assert compute_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_html_ui_renders_markdown_for_user_and_assistant_without_innerhtml() -> None:
    from reality_check.api.chat_ui import render_chat_html  # noqa: PLC0415

    html = render_chat_html().decode("utf-8")
    assert "function renderMarkdown(" in html
    assert "replaceChildren(renderMarkdown(" in html
    assert "activeRawText" in html
    assert "https://" in html
    assert "innerHTML" not in html
    assert "<script src=" not in html
    assert "<link " not in html
    for tag_css in (".msg pre", ".msg code", ".msg blockquote", ".msg table"):
        assert tag_css in html


def _ws_send_json(sock: socket.socket, payload: dict[str, object]) -> None:
    sock.sendall(encode_ws_frame(OPCODE_TEXT, json.dumps(payload).encode("utf-8"), masked=True))


def _ws_recv_event(sock: socket.socket) -> dict[str, object]:
    _, opcode, payload = decode_ws_frame(
        lambda n: _read_exact(sock, n),
        max_payload_bytes=65_536,
        require_masked=False,
    )
    assert opcode == OPCODE_TEXT
    decoded: object = json.loads(payload.decode("utf-8"))
    assert isinstance(decoded, dict)
    return decoded


def _start_test_server(
    tmp_path: object,
    llm_provider: object,
) -> tuple[int, LadybugGraphRepository, threading.Thread, object]:
    db_file = str(tmp_path) + "/ws_test.lbdb"
    writer = LadybugGraphRepository(db_path=db_file, read_only=False)
    try:
        writer.apply_ingestion_batch(
            ValidatedBatch(
                nodes=(
                    DomainEntity(
                        node_id="domain_entity:Cart",
                        entity_id="Cart",
                        canonical_name="Cart",
                        bounded_context="checkout",
                        description="Shopping cart entity",
                    ),
                ),
                edges=(),
            )
        )
    finally:
        writer.close()

    reader = LadybugGraphRepository(db_path=db_file, read_only=True)
    mcp_service = KnowledgeGraphMcpService(repository=reader)
    chat_service = AgentChatService(
        llm_provider=llm_provider,  # type: ignore[arg-type]
        mcp_clients=(InProcessKnowledgeGraphMcpClient(mcp_service),),
    )
    app = GraphRagHttpApplication(
        snapshot_service=KnowledgeGraphSnapshotService(repository=reader),
        assessment_service=RequirementAssessmentService(
            repository=reader,
            llm_provider=FakeAssessmentLlmProvider(),
        ),
        extensions=AgenticHttpExtensions(
            mcp_service=mcp_service,
            chat_service=chat_service,
        ),
    )
    server = create_http_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return int(server.server_address[1]), reader, thread, server


def test_html_ui_routes_and_non_upgrade_ws_426(tmp_path: object) -> None:
    port, repo, thread, server = _start_test_server(tmp_path, FakeAgentChatLlmProvider())
    try:
        for route in ("/", "/chat"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request("GET", route)
                resp = conn.getresponse()
                html = resp.read().decode("utf-8")
                assert resp.status == 200
                assert "text/html" in str(resp.getheader("Content-Type"))
                assert resp.getheader("Cache-Control") == "no-store"
                assert "/api/ws/chat" in html
                assert "textContent" in html
                assert "innerHTML" not in html
                assert "<script src=" not in html
                assert "<link " not in html
            finally:
                conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/")
            resp_405 = conn.getresponse()
            _ = resp_405.read()
            assert resp_405.status == 405
        finally:
            conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/api/ws/chat")
            resp_426 = conn.getresponse()
            _ = resp_426.read()
            assert resp_426.status == 426
        finally:
            conn.close()
    finally:
        server.shutdown()  # type: ignore[attr-defined]
        server.server_close()  # type: ignore[attr-defined]
        thread.join(timeout=3.0)
        repo.close()


def test_ws_streaming_multi_turn_ping_and_invalid_frames(
    tmp_path: object,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="reality_check")
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c1",
                            tool_name="kg_search_nodes",
                            arguments_json='{"query": "Cart"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Cart ", "holds items."), ChatModelTurnResult(text="Cart holds items.")),
            (("Follow-up ", "context kept."), ChatModelTurnResult(text="Follow-up context kept.")),
        )
    )
    port, repo, thread, server = _start_test_server(tmp_path, llm)
    try:
        before_nodes, before_edges = repo.load_all_nodes_and_edges()
        sock = _ws_connect(port)
        try:
            sock.sendall(encode_ws_frame(OPCODE_PING, b"ping-1", masked=True))
            _, pong_op, pong_payload = decode_ws_frame(
                lambda n: _read_exact(sock, n),
                max_payload_bytes=1024,
                require_masked=False,
            )
            assert pong_op == OPCODE_PONG
            assert pong_payload == b"ping-1"

            sock.sendall(encode_ws_frame(OPCODE_BINARY, b"\x00\x01", masked=True))
            bin_err = _ws_recv_event(sock)
            assert bin_err["type"] == "error"
            assert bin_err["error"]["code"] == "INVALID_MESSAGE"  # type: ignore[index]

            _ws_send_json(sock, {"schema_version": "1.0", "type": "chat", "message": "   "})
            empty_err = _ws_recv_event(sock)
            assert empty_err["type"] == "error"
            assert empty_err["error"]["code"] == "INVALID_MESSAGE"  # type: ignore[index]

            _ws_send_json(
                sock,
                {
                    "schema_version": "1.0",
                    "type": "chat",
                    "message": "What is Cart?",
                    "turn_id": "t1",
                },
            )
            ev1 = _ws_recv_event(sock)
            ev2 = _ws_recv_event(sock)
            done1 = _ws_recv_event(sock)
            assert ev1 == {
                "schema_version": "1.0",
                "type": "delta",
                "turn_id": "t1",
                "text": "Cart ",
            }
            assert ev2 == {
                "schema_version": "1.0",
                "type": "delta",
                "turn_id": "t1",
                "text": "holds items.",
            }
            assert done1["type"] == "done"
            assert done1["graph_evidence"] == {"node_ids": ["domain_entity:Cart"], "edge_ids": []}

            _ws_send_json(
                sock,
                {
                    "schema_version": "1.0",
                    "type": "chat",
                    "message": "Tell me more",
                    "turn_id": "t2",
                },
            )
            _ = _ws_recv_event(sock)
            _ = _ws_recv_event(sock)
            done2 = _ws_recv_event(sock)
            assert done2["type"] == "done"
            assert len(llm.calls[-1][0]) >= 5

            sock.sendall(encode_ws_frame(OPCODE_CLOSE, b"\x03\xe8", masked=True))
        finally:
            sock.close()

        time.sleep(0.05)
        after_nodes, after_edges = repo.load_all_nodes_and_edges()
        assert after_nodes == before_nodes
        assert after_edges == before_edges
        assert any("event=ws_connected" in r.message for r in caplog.records)
        assert any("event=ws_disconnected" in r.message for r in caplog.records)
    finally:
        server.shutdown()  # type: ignore[attr-defined]
        server.server_close()  # type: ignore[attr-defined]
        thread.join(timeout=3.0)
        repo.close()


class _SlowStreamingLlm:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.cancelled_seen = threading.Event()

    @property
    def model_name(self) -> str:
        return "slow-llm"

    def stream_completion(
        self,
        messages: tuple[ChatMessage, ...],
        tools: tuple[McpToolDefinition, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> ChatModelTurnResult:
        _ = (messages, tools)
        on_text_delta("part1")
        self.started.set()
        for _ in range(50):
            if is_cancelled():
                self.cancelled_seen.set()
                return ChatModelTurnResult(text="part1")
            if self.release.wait(timeout=0.02):
                break
        on_text_delta("part2")
        return ChatModelTurnResult(text="part1part2")


def test_ws_rejects_overlapping_turn_and_cancels_on_disconnect(tmp_path: object) -> None:
    slow_llm = _SlowStreamingLlm()
    port, repo, thread, server = _start_test_server(tmp_path, slow_llm)
    try:
        sock = _ws_connect(port)
        try:
            _ws_send_json(
                sock,
                {"schema_version": "1.0", "type": "chat", "message": "First", "turn_id": "t1"},
            )
            assert slow_llm.started.wait(timeout=3.0)
            ev1 = _ws_recv_event(sock)
            assert ev1["type"] == "delta"

            _ws_send_json(
                sock,
                {"schema_version": "1.0", "type": "chat", "message": "Second", "turn_id": "t2"},
            )
            busy = _ws_recv_event(sock)
            assert busy["type"] == "error"
            assert busy["error"]["code"] == "TURN_IN_PROGRESS"  # type: ignore[index]
        finally:
            sock.close()

        assert slow_llm.cancelled_seen.wait(timeout=3.0)
    finally:
        slow_llm.release.set()
        server.shutdown()  # type: ignore[attr-defined]
        server.server_close()  # type: ignore[attr-defined]
        thread.join(timeout=3.0)
        repo.close()


def test_end_to_end_wired_serve_with_external_mcp_and_skills(tmp_path: object) -> None:
    from pathlib import Path  # noqa: PLC0415

    from reality_check.api.cli import ServeRunOptions  # noqa: PLC0415
    from reality_check.wiring import create_graph_rag_server_session  # noqa: PLC0415

    base = Path(str(tmp_path))
    ext_dir = base / "ext"
    ext_dir.mkdir()
    ext_port, ext_repo, ext_thread, ext_server = _start_test_server(
        ext_dir,
        FakeAgentChatLlmProvider(),
    )
    try:
        db_file = str(base / "main.lbdb")
        writer = LadybugGraphRepository(db_path=db_file, read_only=False)
        try:
            writer.apply_ingestion_batch(
                ValidatedBatch(
                    nodes=(
                        DomainEntity(
                            node_id="domain_entity:Order",
                            entity_id="Order",
                            canonical_name="Order",
                            bounded_context="sales",
                            description="Customer order",
                        ),
                    ),
                    edges=(),
                )
            )
        finally:
            writer.close()

        skills_dir = base / "skills"
        (skills_dir / "order-guide").mkdir(parents=True)
        (skills_dir / "order-guide" / "SKILL.md").write_text(
            "---\nname: order-guide\n"
            "description: Guide for inspecting orders.\n"
            "---\nCheck Order.\n",
            encoding="utf-8",
        )
        mcp_cfg = base / "mcp.json"
        mcp_cfg.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "remote-kg": {"url": f"http://127.0.0.1:{ext_port}/mcp"},
                    }
                }
            ),
            encoding="utf-8",
        )

        llm = FakeAgentChatLlmProvider(
            turns=(
                (
                    (),
                    ChatModelTurnResult(
                        text="",
                        tool_calls=(
                            ChatToolCall(
                                call_id="c1",
                                tool_name="activate_skill",
                                arguments_json='{"name": "order-guide"}',
                            ),
                            ChatToolCall(
                                call_id="c2",
                                tool_name="knowledge_graph__kg_search_nodes",
                                arguments_json='{"query": "Order"}',
                            ),
                            ChatToolCall(
                                call_id="c3",
                                tool_name="remote-kg__kg_search_nodes",
                                arguments_json='{"query": "Cart"}',
                            ),
                        ),
                        finish_reason="tool_calls",
                    ),
                ),
                (("Combined result.",), ChatModelTurnResult(text="Combined result.")),
            )
        )
        opts = ServeRunOptions(
            db_path=db_file,
            host="127.0.0.1",
            port=0,
            skills_dir=str(skills_dir),
            mcp_config=str(mcp_cfg),
        )
        with create_graph_rag_server_session(
            opts,
            llm_provider=FakeAssessmentLlmProvider(),
            chat_provider=llm,
        ) as session:
            assert session.skills_loaded == 1
            assert session.mcp_servers == 2
            srv_thread = threading.Thread(target=session.serve_forever, daemon=True)
            srv_thread.start()
            try:
                sock = _ws_connect(session.bound_port)
                try:
                    _ws_send_json(
                        sock,
                        {
                            "schema_version": "1.0",
                            "type": "chat",
                            "message": "Check Order and remote Cart",
                            "turn_id": "t-e2e",
                        },
                    )
                    delta = _ws_recv_event(sock)
                    done = _ws_recv_event(sock)
                    assert delta["text"] == "Combined result."
                    assert done["activated_skills"] == ["order-guide"]
                    assert done["graph_evidence"] == {
                        "node_ids": ["domain_entity:Order"],
                        "edge_ids": [],
                    }
                    assert done["invoked_tools"] == [
                        "activate_skill",
                        "knowledge_graph__kg_search_nodes",
                        "remote-kg__kg_search_nodes",
                    ]
                finally:
                    sock.close()
            finally:
                session.shutdown()
                srv_thread.join(timeout=3.0)
    finally:
        ext_server.shutdown()  # type: ignore[attr-defined]
        ext_server.server_close()  # type: ignore[attr-defined]
        ext_thread.join(timeout=3.0)
        ext_repo.close()
