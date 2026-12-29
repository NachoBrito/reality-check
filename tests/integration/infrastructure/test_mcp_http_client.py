"""Offline integration tests for --mcp-config loader and StreamableHttpMcpClient."""

import json
import logging
from pathlib import Path

import pytest

from reality_check.domain.mcp import MCP_PROTOCOL_VERSION, McpServerConfig
from reality_check.infrastructure.mcp.config_loader import load_mcp_config
from reality_check.infrastructure.mcp.http_client import McpClientError, StreamableHttpMcpClient


def test_load_mcp_config_validates_streamable_http_and_rejects_stdio(tmp_path: Path) -> None:
    valid_path = tmp_path / "mcp.json"
    valid_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "docs": {
                        "url": "http://127.0.0.1:9001/mcp",
                        "headers": {"X-Token": "abc"},
                        "timeout_seconds": 12,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    configs = load_mcp_config(str(valid_path))
    assert len(configs) == 1
    assert configs[0].server_id == "docs"
    assert configs[0].headers == (("X-Token", "abc"),)
    assert configs[0].timeout_seconds == 12.0

    stdio_path = tmp_path / "stdio.json"
    stdio_path.write_text(
        json.dumps({"mcpServers": {"local": {"command": "npx", "args": ["server"]}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unsupported stdio transport"):
        load_mcp_config(str(stdio_path))

    reserved_path = tmp_path / "reserved.json"
    reserved_path.write_text(
        json.dumps({"mcpServers": {"knowledge_graph": {"url": "http://127.0.0.1:9001/mcp"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="reserved"):
        load_mcp_config(str(reserved_path))

    with pytest.raises(FileNotFoundError):
        load_mcp_config(str(tmp_path / "missing.json"))


def test_streamable_http_mcp_client_json_sse_session_and_fault_isolation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="reality_check")
    seen_headers: list[dict[str, str]] = []

    def _mock_transport(
        _url: str,
        headers: dict[str, str],
        body: bytes,
        _timeout: float,
    ) -> tuple[int, dict[str, str], bytes]:
        seen_headers.append(dict(headers))
        req = json.loads(body.decode("utf-8"))
        method = req["method"]
        if method == "initialize":
            return (
                200,
                {"content-type": "application/json", "mcp-session-id": "sess-42"},
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req["id"],
                        "result": {"protocolVersion": MCP_PROTOCOL_VERSION},
                    }
                ).encode("utf-8"),
            )
        if method == "notifications/initialized":
            return 202, {}, b""
        if method == "tools/list":
            sse_payload = (
                "event: message\n"
                "data: "
                + json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req["id"],
                        "result": {
                            "tools": [
                                {
                                    "name": "search_docs",
                                    "description": "Search docs",
                                    "inputSchema": {"type": "object"},
                                }
                            ]
                        },
                    }
                )
                + "\n\n"
            )
            return 200, {"content-type": "text/event-stream"}, sse_payload.encode("utf-8")
        return (
            200,
            {"content-type": "application/json"},
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": req["id"],
                    "result": {
                        "content": [{"type": "text", "text": "Found architecture doc."}],
                        "isError": False,
                    },
                }
            ).encode("utf-8"),
        )

    cfg = McpServerConfig(server_id="docs", url="http://127.0.0.1:9001/mcp")
    client = StreamableHttpMcpClient(cfg, transport=_mock_transport)
    tools = client.list_tools()
    assert len(tools) == 1
    assert tools[0].raw_name == "search_docs"
    assert seen_headers[-1].get("Mcp-Session-Id") == "sess-42"

    res = client.call_tool("search_docs", '{"q": "cart"}', call_id="c1", timeout_seconds=5.0)
    assert not res.is_error
    assert res.content_text == "Found architecture doc."

    def _failing_transport(
        _url: str,
        _headers: dict[str, str],
        _body: bytes,
        _timeout: float,
    ) -> tuple[int, dict[str, str], bytes]:
        msg = "connection refused"
        raise McpClientError(msg)

    broken = StreamableHttpMcpClient(cfg, transport=_failing_transport)
    assert broken.list_tools() == ()
    err_res = broken.call_tool("search_docs", "{}", call_id="c2", timeout_seconds=5.0)
    assert err_res.is_error
    assert any("event=mcp_server_error server_id=docs" in r.message for r in caplog.records)
