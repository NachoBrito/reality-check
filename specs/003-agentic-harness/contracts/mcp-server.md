# Contract: Knowledge Graph MCP Server & External MCP Configuration

**Feature**: `003-agentic-harness` | **MCP Protocol Version**: `2025-03-26` | **Transport**: Streamable HTTP Only

This contract specifies:
1. The Knowledge Graph MCP Streamable HTTP endpoint (`POST /mcp`) hosted on the Reality Check web server.
2. The five strictly read-only Knowledge Graph MCP tools.
3. The external Streamable HTTP MCP server configuration file (`--mcp-config`).

---

## 1. Streamable HTTP MCP Endpoint (`POST /mcp`)

- **Path**: `/mcp`
- **Allowed Method**: `POST`
  - `GET /mcp` returns `405 Method Not Allowed` with `Allow: POST` (server does not offer unsolicited server-initiated SSE streams).
  - Other HTTP methods return `405 Method Not Allowed` with `Allow: POST`.
- **Request Content-Type**: `application/json` (UTF-8 JSON-RPC 2.0 request or notification; max body `64 KiB`).
- **Response Content-Type**:
  - `application/json; charset=utf-8` (`200 OK`) for JSON-RPC requests (`id` present).
  - `202 Accepted` (empty body) for JSON-RPC notifications (`id` omitted, e.g., `notifications/initialized`).
- **Headers**: Response includes `MCP-Protocol-Version: 2025-03-26`.

### Supported JSON-RPC 2.0 Methods

| Method | Kind | Response `result` |
| --- | --- | --- |
| `initialize` | Request | `{"protocolVersion": "2025-03-26", "capabilities": {"tools": {"listChanged": false}}, "serverInfo": {"name": "reality-check-knowledge-graph", "version": "0.1.0"}}` |
| `notifications/initialized` | Notification | HTTP `202 Accepted` (empty body) |
| `ping` | Request | `{}` |
| `tools/list` | Request | `{"tools": [ ...5 tool descriptors with name, description, inputSchema... ]}` |
| `tools/call` | Request | `{"content": [{"type": "text", "text": "<json>"}], "structuredContent": {...}, "isError": false}` |

### JSON-RPC Error Codes

- `-32700` Parse error (invalid JSON body)
- `-32600` Invalid Request (missing `jsonrpc: "2.0"` or invalid envelope)
- `-32601` Method not found (unsupported JSON-RPC method)
- `-32602` Invalid params (missing `name` in `tools/call`, unknown tool name, or non-object `arguments`)
- Tool-level validation errors (e.g., out-of-range `max_hops`, unknown `node_id`, empty `query`) return a valid `tools/call` response with `isError: true` and an actionable text explanation so the LLM can self-correct without breaking JSON-RPC transport.

---

## 2. Read-Only Knowledge Graph MCP Tools

All five tools operate strictly in read-only mode, omit raw embedding float arrays, preserve node `status` (including `deprecated`) and cross-layer edge provenance (`verified`, `confidence`), and return deterministic sorted output including `evidence: {"node_ids": [...], "edge_ids": [...]}`.

### Tool 1: `kg_get_overview`
- **Description**: Return high-level summary counts of the knowledge graph (total nodes/edges, counts by node type, edge type, semantic plane, and verified vs. unverified cross-layer edges).
- **Input Schema**: `{"type": "object", "properties": {}, "additionalProperties": false}`
- **Structured Result**:
  ```json
  {
    "summary": {
      "total_nodes": 12,
      "total_edges": 18,
      "nodes_by_type": {"DomainEntity": 3, "Endpoint": 4},
      "edges_by_type": {"MODIFIES": 4},
      "nodes_by_plane": {"domain": 5, "technical": 7},
      "cross_layer_edges": {"verified": 5, "unverified": 1}
    },
    "evidence": {"node_ids": [], "edge_ids": []}
  }
  ```

### Tool 2: `kg_search_nodes`
- **Description**: Search knowledge graph nodes across domain and technical planes using deterministic lexical/alias matching (and vector similarity when embeddings are configured).
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "query": {"type": "string", "minLength": 1, "maxLength": 500},
      "node_types": {
        "type": "array",
        "items": {"type": "string"}
      },
      "include_deprecated": {"type": "boolean", "default": true},
      "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10}
    },
    "required": ["query"],
    "additionalProperties": false
  }
  ```
- **Structured Result**: `{"hits": [{"node": <SnapshotNode>, "score": 10.0, "match_source": "lexical"}], "total_candidates": 4, "evidence": {"node_ids": [...], "edge_ids": []}}`

### Tool 3: `kg_resolve_alias`
- **Description**: Resolve an informal business term or alias to canonical DomainEntity definitions.
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "term": {"type": "string", "minLength": 1, "maxLength": 200},
      "context": {"type": "string"}
    },
    "required": ["term"],
    "additionalProperties": false
  }
  ```
- **Structured Result**: `{"matches": [{"alias": <SnapshotNode>, "entity": <SnapshotNode>, "confidence": 1.0}], "evidence": {"node_ids": [...], "edge_ids": []}}`

### Tool 4: `kg_get_node`
- **Description**: Retrieve full embedding-free properties of a specific node by ID, along with its bounded immediate 1-hop incident edges and neighbor summaries.
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "node_id": {"type": "string", "minLength": 1}
    },
    "required": ["node_id"],
    "additionalProperties": false
  }
  ```
- **Structured Result**: `{"node": <SnapshotNode>, "incident_edges": [<SnapshotEdge>...], "neighbor_nodes": [<SnapshotNode>...], "truncated": false, "evidence": {"node_ids": [...], "edge_ids": [...]}}`
- Returns `isError: true` with `"Node '<node_id>' not found."` if the node does not exist.

### Tool 5: `kg_traverse_neighborhood`
- **Description**: Perform bounded multi-hop graph traversal from one or more seed node IDs, returning nodes, directed edges (with `verified` and `confidence` provenance), truncation flag, and sorted evidence IDs.
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "start_node_ids": {
        "type": "array",
        "items": {"type": "string", "minLength": 1},
        "minItems": 1,
        "maxItems": 8
      },
      "edge_types": {"type": "array", "items": {"type": "string"}},
      "direction": {"type": "string", "enum": ["outgoing", "incoming", "both"], "default": "both"},
      "max_hops": {"type": "integer", "minimum": 1, "maximum": 3, "default": 1},
      "verified_only": {"type": "boolean", "default": false},
      "include_deprecated": {"type": "boolean", "default": true}
    },
    "required": ["start_node_ids"],
    "additionalProperties": false
  }
  ```
- **Structured Result**: `{"seed_node_ids": [...], "nodes": [<SnapshotNode>...], "edges": [<SnapshotEdge>...], "truncated": false, "evidence": {"node_ids": [...], "edge_ids": [...]}}`

---

## 3. External MCP Server Configuration File (`--mcp-config <path>`)

JSON file declaring zero or more external Streamable HTTP MCP servers:

```json
{
  "mcpServers": {
    "architecture-docs": {
      "url": "http://127.0.0.1:9001/mcp",
      "headers": {
        "Authorization": "Bearer local-dev-token"
      },
      "timeout_seconds": 30
    }
  }
}
```

### Validation Rules (Fail-Fast at Startup)

- Root must be a JSON object containing `"mcpServers"` as an object mapping `server_id -> config`.
- Each `server_id` must match `^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$` and MUST NOT equal `"knowledge_graph"` (reserved for the built-in server).
- If an entry specifies `"command"` or `"transport": "stdio"`, startup MUST fail fast with an actionable validation error stating that only Streamable HTTP MCP servers (`"url"`) are supported (FR-010).
- Optional `"transport"` if provided must equal `"streamable_http"` or `"http"`.
- `"url"` is required and must have scheme `http` or `https` and a non-empty host.
- Optional `"headers"` must be a `dict[str, str]`; optional `"timeout_seconds"` must be a positive finite number (`default = 30.0`).
- **Runtime Fault Isolation (FR-013)**: If a configured external server is unreachable during initial tool discovery or fails/times out during a chat turn, the harness logs `event=mcp_server_error server_id=<id>`, degrades gracefully without crashing, and keeps the built-in Knowledge Graph MCP tools fully available.
