"""Thin stdlib HTTP server adapter for the GraphRAG requirement assessment REST API."""

import json
import logging
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import override

from reality_check.api.chat_ui import render_chat_html
from reality_check.api.http_serializers import (
    MAX_REQUEST_BODY_BYTES,
    HttpRequestError,
    assessment_to_dict,
    error_to_dict,
    parse_requirement_request,
    parse_use_rag_query,
    snapshot_to_dict,
)
from reality_check.api.mcp_http import handle_mcp_request
from reality_check.api.websocket import (
    WebSocketChatSession,
    WebSocketConnection,
    validate_websocket_upgrade,
)
from reality_check.application.agent_service import AgentChatService
from reality_check.application.assessment_service import (
    KnowledgeGraphSnapshotService,
    RequirementAssessmentService,
)
from reality_check.application.mcp_graph_service import KnowledgeGraphMcpService
from reality_check.application.ports import AssessmentProviderError, AssessmentProviderErrorCode

_LOGGER = logging.getLogger("reality_check")

ASSESSMENT_ROUTE = "/api/requirement-assessment"
KNOWLEDGE_GRAPH_ROUTE = "/api/knowledge-graph"
MCP_ROUTE = "/mcp"
WS_CHAT_ROUTE = "/api/ws/chat"
UI_ROUTES: frozenset[str] = frozenset({"/", "/chat"})

_PROVIDER_STATUS_MAP: dict[AssessmentProviderErrorCode, int] = {
    AssessmentProviderErrorCode.LLM_INVALID_RESPONSE: 502,
    AssessmentProviderErrorCode.LLM_UNAVAILABLE: 503,
    AssessmentProviderErrorCode.LLM_TIMEOUT: 504,
}


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Framework-agnostic serialized HTTP response."""

    status_code: int
    body: bytes
    headers: tuple[tuple[str, str], ...] = ()
    content_type: str = "application/json; charset=utf-8"


def _json_response(
    status_code: int,
    payload: dict[str, object],
    headers: tuple[tuple[str, str], ...] = (),
) -> HttpResponse:
    encoded = json.dumps(payload, sort_keys=False).encode("utf-8")
    return HttpResponse(status_code=status_code, body=encoded, headers=headers)


@dataclass(frozen=True, slots=True)
class AgenticHttpExtensions:
    """Cohesive optional MCP and WebSocket chat services mounted on the HTTP server."""

    mcp_service: KnowledgeGraphMcpService | None = None
    chat_service: AgentChatService | None = None


class GraphRagHttpApplication:
    """Thin request router delegating REST, MCP, and HTML UI calls to application services."""

    def __init__(
        self,
        snapshot_service: KnowledgeGraphSnapshotService,
        assessment_service: RequirementAssessmentService,
        max_body_bytes: int = MAX_REQUEST_BODY_BYTES,
        extensions: AgenticHttpExtensions | None = None,
    ) -> None:
        self._snapshot = snapshot_service
        self._assessment = assessment_service
        self._max_body_bytes = max_body_bytes
        self._extensions = extensions or AgenticHttpExtensions()

    @property
    def max_body_bytes(self) -> int:
        return self._max_body_bytes

    @property
    def chat_service(self) -> AgentChatService | None:
        return self._extensions.chat_service

    def _method_not_allowed(
        self,
        method: str,
        route: str,
        allowed: str,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        return (
            _json_response(
                405,
                error_to_dict(
                    "METHOD_NOT_ALLOWED",
                    f"Method '{method}' not allowed on {route}; use {allowed}.",
                    request_id,
                ),
                headers=(("Allow", allowed),),
            ),
            "n/a",
            0,
            0,
        )

    def _handle_assessment(
        self,
        method: str,
        query: str,
        body: bytes,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        if method != "POST":
            return self._method_not_allowed(method, ASSESSMENT_ROUTE, "POST", request_id)
        use_rag = parse_use_rag_query(query)
        requirement = parse_requirement_request(body, max_bytes=self._max_body_bytes)
        assessment = self._assessment.assess(requirement, use_rag=use_rag)
        return (
            _json_response(200, assessment_to_dict(assessment)),
            str(use_rag).lower(),
            len(assessment.graph_evidence.node_ids),
            len(assessment.graph_evidence.edge_ids),
        )

    def _handle_mcp(
        self,
        method: str,
        body: bytes,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        if method != "POST":
            return self._method_not_allowed(method, MCP_ROUTE, "POST", request_id)
        mcp_service = self._extensions.mcp_service
        assert mcp_service is not None  # noqa: S101 - checked by caller
        mcp_res = handle_mcp_request(body, mcp_service, self._max_body_bytes)
        return (
            HttpResponse(
                status_code=mcp_res.status_code,
                body=mcp_res.body,
                headers=mcp_res.headers,
            ),
            "n/a",
            0,
            0,
        )

    def _handle_ui(
        self, method: str, path: str, request_id: str
    ) -> tuple[HttpResponse, str, int, int]:
        if method != "GET":
            return self._method_not_allowed(method, path, "GET", request_id)
        return (
            HttpResponse(
                status_code=200,
                body=render_chat_html(),
                headers=(("Cache-Control", "no-store"),),
                content_type="text/html; charset=utf-8",
            ),
            "n/a",
            0,
            0,
        )

    def _handle_ws_non_upgrade(
        self,
        method: str,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        if method != "GET":
            return self._method_not_allowed(method, WS_CHAT_ROUTE, "GET", request_id)
        return (
            _json_response(
                426,
                error_to_dict(
                    "UPGRADE_REQUIRED",
                    f"{WS_CHAT_ROUTE} requires a WebSocket upgrade handshake.",
                    request_id,
                ),
                headers=(("Upgrade", "websocket"),),
            ),
            "n/a",
            0,
            0,
        )

    def _handle_knowledge_graph(
        self,
        method: str,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        if method != "GET":
            return self._method_not_allowed(method, KNOWLEDGE_GRAPH_ROUTE, "GET", request_id)
        snapshot = self._snapshot.get_snapshot()
        return _json_response(200, snapshot_to_dict(snapshot)), "n/a", 0, 0

    def _route(
        self,
        method: str,
        parsed: urllib.parse.SplitResult,
        body: bytes,
        request_id: str,
    ) -> tuple[HttpResponse, str, int, int]:
        path = parsed.path
        result: tuple[HttpResponse, str, int, int] | None = None
        if path in UI_ROUTES:
            result = self._handle_ui(method, path, request_id)
        elif path == KNOWLEDGE_GRAPH_ROUTE:
            result = self._handle_knowledge_graph(method, request_id)
        elif path == ASSESSMENT_ROUTE:
            result = self._handle_assessment(method, parsed.query, body, request_id)
        elif path == MCP_ROUTE and self._extensions.mcp_service is not None:
            result = self._handle_mcp(method, body, request_id)
        elif path == WS_CHAT_ROUTE and self._extensions.chat_service is not None:
            result = self._handle_ws_non_upgrade(method, request_id)
        if result is not None:
            return result
        return (
            _json_response(
                404,
                error_to_dict("NOT_FOUND", f"Unknown endpoint '{path}'.", request_id),
            ),
            "n/a",
            0,
            0,
        )

    def handle_request(self, method: str, raw_path: str, body: bytes) -> HttpResponse:
        started = time.perf_counter()
        request_id = f"req-{uuid.uuid4()}"
        parsed = urllib.parse.urlsplit(raw_path)
        path = parsed.path
        use_rag_log = "n/a"
        evidence_nodes = 0
        evidence_edges = 0

        try:
            resp, use_rag_log, evidence_nodes, evidence_edges = self._route(
                method, parsed, body, request_id
            )
        except HttpRequestError as exc:
            resp = _json_response(
                exc.status_code,
                error_to_dict(exc.code, exc.message, request_id),
            )
        except AssessmentProviderError as exc:
            status = _PROVIDER_STATUS_MAP[exc.code]
            resp = _json_response(status, error_to_dict(exc.code.value, str(exc), request_id))
        except Exception:
            _LOGGER.exception("event=http_internal_error request_id=%s path=%s", request_id, path)
            resp = _json_response(
                500,
                error_to_dict("INTERNAL_ERROR", "Internal server error.", request_id),
            )

        duration_ms = int((time.perf_counter() - started) * 1000)
        _LOGGER.info(
            "event=http_request request_id=%s method=%s path=%s use_rag=%s "
            "evidence_nodes=%d evidence_edges=%d status=%d duration_ms=%d",
            request_id,
            method,
            path,
            use_rag_log,
            evidence_nodes,
            evidence_edges,
            resp.status_code,
            duration_ms,
        )
        return resp


def _read_request_body(
    handler: BaseHTTPRequestHandler,
    max_body_bytes: int,
) -> tuple[bytes | None, HttpResponse | None]:
    raw_len = handler.headers.get("Content-Length")
    if raw_len is None:
        return b"", None
    try:
        length = int(raw_len)
    except ValueError:
        request_id = f"req-{uuid.uuid4()}"
        return None, _json_response(
            400,
            error_to_dict("INVALID_REQUEST", "Invalid Content-Length header.", request_id),
        )
    if length < 0:
        request_id = f"req-{uuid.uuid4()}"
        return None, _json_response(
            400,
            error_to_dict("INVALID_REQUEST", "Content-Length must be non-negative.", request_id),
        )
    if length > max_body_bytes:
        request_id = f"req-{uuid.uuid4()}"
        return None, _json_response(
            413,
            error_to_dict(
                "PAYLOAD_TOO_LARGE",
                f"Request body exceeds maximum size of {max_body_bytes} bytes.",
                request_id,
            ),
        )
    return handler.rfile.read(length), None


def _try_websocket_upgrade(
    handler: BaseHTTPRequestHandler,
    app: GraphRagHttpApplication,
) -> bool:
    parsed = urllib.parse.urlsplit(handler.path)
    chat_service = app.chat_service
    if parsed.path != WS_CHAT_ROUTE or chat_service is None:
        return False
    try:
        accept_key = validate_websocket_upgrade(dict(handler.headers.items()))
    except ValueError:
        return False
    handshake = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept_key}\r\n"
        "\r\n"
    ).encode("ascii")
    handler.connection.sendall(handshake)
    handler.close_connection = True
    ws_conn = WebSocketConnection(handler.connection, max_message_bytes=app.max_body_bytes)
    WebSocketChatSession(
        connection=ws_conn,
        chat_service=chat_service,
        max_message_bytes=app.max_body_bytes,
    ).serve()
    return True


def create_http_server(
    host: str,
    port: int,
    app: GraphRagHttpApplication,
) -> ThreadingHTTPServer:
    """Create a multi-threaded stdlib HTTP server bound to host:port."""

    class _Handler(BaseHTTPRequestHandler):
        def _dispatch(self, method: str) -> None:
            body, early_error = _read_request_body(self, app.max_body_bytes)
            response = (
                early_error
                if early_error is not None
                else app.handle_request(method, self.path, body or b"")
            )
            self.send_response(response.status_code)
            if response.body:
                self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(response.body)))
            for header_name, header_value in response.headers:
                self.send_header(header_name, header_value)
            self.end_headers()
            self.wfile.write(response.body)

        def do_GET(self) -> None:
            if _try_websocket_upgrade(self, app):
                return
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_DELETE(self) -> None:
            self._dispatch("DELETE")

        @override
        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    return ThreadingHTTPServer((host, port), _Handler)
