"""Thin Streamable HTTP JSON-RPC 2.0 adapter for POST /mcp."""

import json
import logging
import time
from dataclasses import dataclass

from reality_check.application.mcp_graph_service import (
    KNOWN_KG_TOOL_NAMES,
    KnowledgeGraphMcpService,
)
from reality_check.domain.mcp import MCP_PROTOCOL_VERSION

_LOGGER = logging.getLogger("reality_check")

MCP_SERVER_NAME = "reality-check-knowledge-graph"
MCP_SERVER_VERSION = "0.1.0"
_MCP_HEADERS: tuple[tuple[str, str], ...] = (("MCP-Protocol-Version", MCP_PROTOCOL_VERSION),)


@dataclass(frozen=True, slots=True)
class McpHttpResult:
    """Serialized Streamable HTTP MCP response payload and metadata."""

    status_code: int
    body: bytes
    headers: tuple[tuple[str, str], ...] = _MCP_HEADERS


def _jsonrpc_result(req_id: object, result: dict[str, object]) -> McpHttpResult:
    payload: dict[str, object] = {"jsonrpc": "2.0", "id": req_id, "result": result}
    return McpHttpResult(
        status_code=200,
        body=json.dumps(payload, sort_keys=False).encode("utf-8"),
    )


def _jsonrpc_error(
    req_id: object,
    code: int,
    message: str,
    *,
    status_code: int = 200,
) -> McpHttpResult:
    payload: dict[str, object] = {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }
    return McpHttpResult(
        status_code=status_code,
        body=json.dumps(payload, sort_keys=False).encode("utf-8"),
    )


def _handle_tools_call(
    req_id: object,
    params: object,
    service: KnowledgeGraphMcpService,
) -> McpHttpResult:
    if not isinstance(params, dict):
        return _jsonrpc_error(req_id, -32602, "tools/call params must be a JSON object.")
    raw_name = params.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return _jsonrpc_error(req_id, -32602, "tools/call requires non-empty string 'name'.")
    tool_name = raw_name.strip()
    if tool_name not in KNOWN_KG_TOOL_NAMES:
        return _jsonrpc_error(req_id, -32602, f"Unknown tool '{tool_name}'.")
    raw_args = params.get("arguments", {})
    if raw_args is None:
        raw_args = {}
    if not isinstance(raw_args, dict):
        return _jsonrpc_error(req_id, -32602, "tools/call 'arguments' must be a JSON object.")

    started = time.perf_counter()
    outcome = service.call_tool(
        tool_name,
        json.dumps(raw_args, sort_keys=True),
        call_id=f"mcp-{req_id}",
    )
    duration_ms = int((time.perf_counter() - started) * 1000)
    _LOGGER.info(
        "event=mcp_tool_call tool=%s is_error=%s evidence_nodes=%d "
        "evidence_edges=%d duration_ms=%d",
        tool_name,
        outcome.is_error,
        len(outcome.evidence.node_ids),
        len(outcome.evidence.edge_ids),
        duration_ms,
    )
    result_body: dict[str, object] = {
        "content": [{"type": "text", "text": outcome.content_text}],
        "isError": outcome.is_error,
    }
    if not outcome.is_error:
        result_body["structuredContent"] = json.loads(outcome.content_text)
    return _jsonrpc_result(req_id, result_body)


def _dispatch_rpc_method(
    method: str,
    req_id: object,
    params: object,
    service: KnowledgeGraphMcpService,
) -> McpHttpResult:
    if method == "initialize":
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": MCP_SERVER_NAME, "version": MCP_SERVER_VERSION},
            },
        )
    if method == "ping":
        return _jsonrpc_result(req_id, {})
    if method == "tools/list":
        tools = [
            {
                "name": tool.raw_name,
                "description": tool.description,
                "inputSchema": json.loads(tool.input_schema_json),
            }
            for tool in service.list_tools()
        ]
        return _jsonrpc_result(req_id, {"tools": tools})
    if method == "tools/call":
        return _handle_tools_call(req_id, params, service)
    return _jsonrpc_error(req_id, -32601, f"Method '{method}' not found.")


def handle_mcp_request(
    raw_body: bytes,
    service: KnowledgeGraphMcpService,
    max_body_bytes: int,
) -> McpHttpResult:
    """Process one MCP Streamable HTTP JSON-RPC 2.0 POST request."""
    if len(raw_body) > max_body_bytes:
        return _jsonrpc_error(None, -32600, "Request body exceeds maximum size.", status_code=413)
    try:
        decoded: object = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _jsonrpc_error(None, -32700, f"Parse error: {exc}", status_code=400)

    if not isinstance(decoded, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object.")

    req_id = decoded.get("id")
    has_id = "id" in decoded
    method = decoded.get("method")
    if decoded.get("jsonrpc") != "2.0" or not isinstance(method, str) or not method.strip():
        return _jsonrpc_error(req_id, -32600, "Invalid Request: require jsonrpc='2.0' and method.")

    if not has_id:
        return McpHttpResult(status_code=202, body=b"")
    return _dispatch_rpc_method(method, req_id, decoded.get("params"), service)
