"""Fault-isolated Streamable HTTP MCP client supporting JSON and SSE responses."""

import http.client
import json
import logging
import threading
import urllib.parse
from collections.abc import Callable

from reality_check.domain.mcp import (
    MCP_PROTOCOL_VERSION,
    McpServerConfig,
    McpToolCallResult,
    McpToolDefinition,
)

_LOGGER = logging.getLogger("reality_check")

type McpHttpTransport = Callable[
    [str, dict[str, str], bytes, float],
    tuple[int, dict[str, str], bytes],
]


class McpClientError(RuntimeError):
    """Internal transport/protocol error isolated within StreamableHttpMcpClient."""


def _default_mcp_transport(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout_seconds: float,
) -> tuple[int, dict[str, str], bytes]:
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    conn: http.client.HTTPConnection = (
        http.client.HTTPSConnection(host, parsed.port, timeout=timeout_seconds)
        if parsed.scheme == "https"
        else http.client.HTTPConnection(host, parsed.port, timeout=timeout_seconds)
    )
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        raw_body = resp.read()
        resp_headers = {key.casefold(): val for key, val in resp.getheaders()}
    except (TimeoutError, OSError, http.client.HTTPException) as exc:
        msg = f"HTTP request to '{url}' failed: {exc}"
        raise McpClientError(msg) from exc
    else:
        return resp.status, resp_headers, raw_body
    finally:
        conn.close()


def _parse_jsonrpc_body(
    content_type: str,
    raw_body: bytes,
    expected_id: int,
) -> dict[str, object]:
    text = raw_body.decode("utf-8", errors="replace")
    if "text/event-stream" in content_type.casefold():
        return _extract_sse_jsonrpc(text, expected_id)
    try:
        decoded: object = json.loads(text)
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON-RPC response: {exc}"
        raise McpClientError(msg) from exc
    if not isinstance(decoded, dict):
        msg = "JSON-RPC response must be an object."
        raise McpClientError(msg)
    return {str(k): v for k, v in decoded.items()}


def _extract_sse_jsonrpc(raw_sse: str, expected_id: int) -> dict[str, object]:
    last_obj: dict[str, object] | None = None
    for line in raw_sse.splitlines():
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        payload_text = stripped[5:].strip()
        if not payload_text or payload_text == "[DONE]":
            continue
        try:
            decoded: object = json.loads(payload_text)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, dict):
            obj = {str(k): v for k, v in decoded.items()}
            if obj.get("id") == expected_id:
                return obj
            last_obj = obj
    if last_obj is not None:
        return last_obj
    msg = "SSE response contained no JSON-RPC payload."
    raise McpClientError(msg)


def _extract_tool_result_text(result_obj: dict[str, object]) -> str:
    content = result_obj.get("content")
    if isinstance(content, list):
        parts = [
            item["text"]
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        if parts:
            return "\n".join(parts)
    structured = result_obj.get("structuredContent")
    if structured is not None:
        return json.dumps(structured, sort_keys=False)
    return json.dumps(result_obj, sort_keys=False)


class StreamableHttpMcpClient:
    """External MCP Streamable HTTP client implementing McpServerClient with fault isolation."""

    def __init__(
        self,
        config: McpServerConfig,
        transport: McpHttpTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport or _default_mcp_transport
        self._lock = threading.Lock()
        self._initialized = False
        self._session_id: str | None = None
        self._next_id = 1

    @property
    def server_id(self) -> str:
        return self._config.server_id

    def _build_headers(self) -> dict[str, str]:
        headers = dict(self._config.headers)
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json, text/event-stream"
        headers["MCP-Protocol-Version"] = MCP_PROTOCOL_VERSION
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _send_rpc(
        self,
        method: str,
        params: dict[str, object],
        *,
        timeout_seconds: float,
        is_notification: bool = False,
    ) -> dict[str, object]:
        with self._lock:
            req_id = self._next_id
            if not is_notification:
                self._next_id += 1
        envelope: dict[str, object] = {"jsonrpc": "2.0", "method": method, "params": params}
        if not is_notification:
            envelope["id"] = req_id

        status, resp_headers, raw_body = self._transport(
            self._config.url,
            self._build_headers(),
            json.dumps(envelope).encode("utf-8"),
            timeout_seconds,
        )
        session_hdr = resp_headers.get("mcp-session-id")
        if session_hdr:
            self._session_id = session_hdr

        if is_notification:
            if status >= 400:  # noqa: PLR2004 - HTTP 4xx/5xx threshold
                msg = f"MCP notification '{method}' failed with HTTP {status}."
                raise McpClientError(msg)
            return {}

        if status >= 400:  # noqa: PLR2004 - HTTP 4xx/5xx threshold
            msg = f"MCP method '{method}' failed with HTTP {status}."
            raise McpClientError(msg)

        parsed = _parse_jsonrpc_body(resp_headers.get("content-type", ""), raw_body, req_id)
        if "error" in parsed:
            err = parsed["error"]
            msg = f"MCP JSON-RPC error on '{method}': {err}"
            raise McpClientError(msg)
        result = parsed.get("result")
        if not isinstance(result, dict):
            msg = f"MCP method '{method}' missing object 'result'."
            raise McpClientError(msg)
        return {str(k): v for k, v in result.items()}

    def _ensure_initialized(self, timeout_seconds: float) -> None:
        if self._initialized:
            return
        self._send_rpc(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "reality-check-agent", "version": "0.1.0"},
            },
            timeout_seconds=timeout_seconds,
        )
        self._send_rpc(
            "notifications/initialized",
            {},
            timeout_seconds=timeout_seconds,
            is_notification=True,
        )
        self._initialized = True

    def list_tools(self) -> tuple[McpToolDefinition, ...]:
        try:
            self._ensure_initialized(self._config.timeout_seconds)
            result = self._send_rpc("tools/list", {}, timeout_seconds=self._config.timeout_seconds)
        except McpClientError as exc:
            _LOGGER.warning(
                "event=mcp_server_error server_id=%s stage=list_tools error=%s",
                self.server_id,
                exc,
            )
            return ()

        raw_tools = result.get("tools")
        if not isinstance(raw_tools, list):
            return ()
        tools: list[McpToolDefinition] = []
        for entry in raw_tools:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            desc = str(entry.get("description") or f"MCP tool {name}")
            schema = entry.get("inputSchema")
            schema_obj = schema if isinstance(schema, dict) else {"type": "object"}
            tools.append(
                McpToolDefinition(
                    server_id=self.server_id,
                    raw_name=name.strip(),
                    qualified_name=name.strip(),
                    description=desc,
                    input_schema_json=json.dumps(schema_obj, sort_keys=True),
                )
            )
        return tuple(tools)

    @staticmethod
    def _parse_tool_args(arguments_json: str) -> dict[str, object]:
        decoded: object = json.loads(arguments_json) if arguments_json.strip() else {}
        if not isinstance(decoded, dict):
            msg = "Tool arguments must be a JSON object."
            raise McpClientError(msg)
        return {str(k): v for k, v in decoded.items()}

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult:
        effective_timeout = min(timeout_seconds, self._config.timeout_seconds)
        try:
            decoded_args = self._parse_tool_args(arguments_json)
            self._ensure_initialized(effective_timeout)
            result = self._send_rpc(
                "tools/call",
                {"name": tool_name, "arguments": decoded_args},
                timeout_seconds=effective_timeout,
            )
        except (McpClientError, json.JSONDecodeError) as exc:
            _LOGGER.warning(
                "event=mcp_server_error server_id=%s stage=call_tool tool=%s error=%s",
                self.server_id,
                tool_name,
                exc,
            )
            return McpToolCallResult(
                call_id=call_id,
                tool_name=tool_name,
                content_text=f"External MCP server '{self.server_id}' failed: {exc}",
                is_error=True,
            )

        return McpToolCallResult(
            call_id=call_id,
            tool_name=tool_name,
            content_text=_extract_tool_result_text(result),
            is_error=bool(result.get("isError", False)),
        )
