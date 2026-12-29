"""Fail-fast JSON loader for --mcp-config (Streamable HTTP servers only)."""

import json
from pathlib import Path

from reality_check.domain.mcp import McpServerConfig

_SUPPORTED_TRANSPORTS: frozenset[str] = frozenset({"streamable_http", "http"})


def _parse_headers(raw_headers: object, server_id: str) -> tuple[tuple[str, str], ...]:
    if raw_headers is None:
        return ()
    if not isinstance(raw_headers, dict):
        msg = f"MCP server '{server_id}' field 'headers' must be an object of strings."
        raise TypeError(msg)
    items: list[tuple[str, str]] = []
    for key, val in raw_headers.items():
        if not isinstance(key, str) or not isinstance(val, str):
            msg = f"MCP server '{server_id}' headers must map string keys to string values."
            raise TypeError(msg)
        items.append((key, val))
    items.sort(key=lambda pair: pair[0])
    return tuple(items)


def _parse_server_entry(server_id: str, raw_entry: object) -> McpServerConfig:
    if not isinstance(raw_entry, dict):
        msg = f"MCP server '{server_id}' entry must be a JSON object."
        raise TypeError(msg)
    if "command" in raw_entry or raw_entry.get("transport") == "stdio":
        msg = (
            f"MCP server '{server_id}' uses unsupported stdio transport; "
            "only Streamable HTTP ('url') is supported."
        )
        raise ValueError(msg)
    raw_transport = raw_entry.get("transport")
    if raw_transport is not None and (
        not isinstance(raw_transport, str) or raw_transport.casefold() not in _SUPPORTED_TRANSPORTS
    ):
        msg = (
            f"MCP server '{server_id}' specifies unsupported transport '{raw_transport}'; "
            "expected 'streamable_http' or 'http'."
        )
        raise ValueError(msg)

    raw_url = raw_entry.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        msg = f"MCP server '{server_id}' requires non-empty string 'url'."
        raise ValueError(msg)

    raw_timeout = raw_entry.get("timeout_seconds", 30.0)
    if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)):
        msg = f"MCP server '{server_id}' field 'timeout_seconds' must be a number."
        raise TypeError(msg)

    return McpServerConfig(
        server_id=server_id,
        url=raw_url.strip(),
        headers=_parse_headers(raw_entry.get("headers"), server_id),
        timeout_seconds=float(raw_timeout),
    )


def load_mcp_config(config_path: str) -> tuple[McpServerConfig, ...]:
    """Read and strictly validate a Streamable HTTP MCP server JSON config file."""
    path = Path(config_path)
    if not path.exists():
        msg = f"MCP config file '{config_path}' does not exist."
        raise FileNotFoundError(msg)
    if not path.is_file():
        msg = f"MCP config path '{config_path}' is not a regular file."
        raise ValueError(msg)

    raw_text = path.read_text(encoding="utf-8")
    try:
        decoded: object = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        msg = f"MCP config file '{config_path}' is not valid JSON: {exc}"
        raise ValueError(msg) from exc

    if not isinstance(decoded, dict):
        msg = "MCP config root must be a JSON object containing 'mcpServers'."
        raise TypeError(msg)
    servers_obj = decoded.get("mcpServers")
    if not isinstance(servers_obj, dict):
        msg = "MCP config must contain a 'mcpServers' object."
        raise TypeError(msg)

    configs: list[McpServerConfig] = []
    for raw_id, raw_entry in sorted(servers_obj.items(), key=lambda item: str(item[0])):
        configs.append(_parse_server_entry(str(raw_id), raw_entry))
    return tuple(configs)
