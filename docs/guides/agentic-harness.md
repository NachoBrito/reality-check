# Agentic Harness User Guide

This guide explains how to run the local agentic harness in `reality-check`. You will chat with the knowledge graph, inspect the graph through the Model Context Protocol (MCP), load Agent Skills, and connect external MCP servers.

## Overview

The `serve` command starts a single local Hypertext Transfer Protocol (HTTP) server over an existing LadybugDB database file (`.lbdb`). Alongside the existing Representational State Transfer (REST) endpoints, the server exposes these capabilities:

- **`GET /` and `GET /chat`:** Serve a basic Hypertext Markup Language (HTML) chat page with no external build tools.
- **`GET /api/ws/chat`:** Accepts WebSocket connections and streams assistant text chunks in real time.
- **`POST /mcp`:** Exposes the local knowledge graph as a read-only Streamable HTTP MCP server.
- **`--skills-dir`:** Overrides the built-in Agent Skills directory (`src/reality_check/skills/`). By default, the server loads project skills locally from `src/reality_check/skills/`.
- **`--mcp-config`:** Connects external Streamable HTTP MCP servers alongside the built-in knowledge graph server.

The server opens the local database in read-only mode. No chat turn, skill tool, or MCP call modifies nodes or edges in the database.

For REST requirement assessment details, see the [GraphRAG Requirement Assessment Harness User Guide](./graph-rag-harness.md).

## Prerequisites

Prepare these items before you start:

- Python 3.15 or later
- The `uv` package manager
- Project dependencies installed with `uv sync --dev`
- An existing `.lbdb` knowledge graph database populated with `reality-check ingest`
- A running OpenAI-compatible Large Language Model (LLM) server that supports streaming and tool calls

If you do not have a local database yet, create one with the [Knowledge Graph Ingestion User Guide](./knowledge-graph-ingestion.md).

## Project Agent Skills (`src/reality_check/skills/`)

Agent Skills package reusable instructions inside the repository under `src/reality_check/skills/`. Each immediate subdirectory under `src/reality_check/skills/` defines one skill that follows the open `agentskills` format. The HTTP server discovers and loads these skills locally at startup without extra CLI flags.

```text
src/reality_check/skills/
└── domain-explorer/
    ├── SKILL.md
    └── references/
        └── checklist.md
```

### `SKILL.md` Frontmatter Fields

Start each `SKILL.md` file with Yet Another Markup Language (YAML) frontmatter between `---` delimiters. Put the Markdown instructions after the closing delimiter.

| Field | Required | Validation Rule |
| :--- | :--- | :--- |
| `name` | Yes | 1 to 64 lowercase letters, digits, and single hyphens. Must match the parent directory name. |
| `description` | Yes | Non-empty string with 1 to 1,024 characters. |
| `license` | No | License name or reference string. |
| `compatibility` | No | Environment note with 500 characters or fewer. |
| `metadata` | No | Key-value mapping where all keys and values are strings. |
| `allowed-tools` | No | Space-separated tool list. Stored as informational metadata only. |

### Add a New Project Skill

> **CAUTION:** Do not place executable workflows in a `scripts/` directory. The server blocks all access to `scripts/` and rejects symbolic links that escape the skill directory.

1. Create a skill directory and optional `references` or `assets` subdirectory under `src/reality_check/skills/`:

```bash
mkdir -p src/reality_check/skills/requirement-reviewer/references
```

2. Write `src/reality_check/skills/requirement-reviewer/SKILL.md`:

```markdown
---
name: requirement-reviewer
description: Review software requirements against domain entities, rules, and endpoints.
license: MIT
metadata:
  author: reality-check
---

# Requirement Reviewer

1. Call `kg_resolve_alias` and `kg_search_nodes` to find matching entities.
2. Call `read_skill_resource` on `references/checklist.md` before you finalize the answer.
```

3. Write `src/reality_check/skills/requirement-reviewer/references/checklist.md`:

```markdown
- Flag deprecated endpoints clearly.
- Separate verified facts from inferred links.
```

The repository ships with a built-in `domain-explorer` skill in `src/reality_check/skills/domain-explorer/`. You can also pass `--skills-dir <path>` to load skills from an alternate directory.

### Progressive Disclosure Behavior

The agent uses read-only progressive disclosure for skills:

1. **Discovery:** At session start, the agent receives only the `name` and `description` of each valid skill.
2. **Activation:** When a skill applies, the agent calls `activate_skill` to load the full `SKILL.md` body and list files under `references/` and `assets/`.
3. **Resource Read:** The agent calls `read_skill_resource` to read Unicode Transformation Format 8-bit (UTF-8) text files under `references/` or `assets/` up to `65,536` bytes.

If one skill subdirectory is invalid, the server logs `event=skill_validation_warning` to `stderr`, skips that subdirectory, and loads all valid sibling skills.

## Configure External MCP Servers (Optional)

You can connect external Streamable HTTP MCP servers with a JavaScript Object Notation (JSON) configuration file.

> **CAUTION:** Do not add `stdio` or `command` server entries to the MCP configuration file. The server supports Streamable HTTP exclusively and exits with code `2` when an entry uses `stdio` or `command`.

1. Create `/tmp/rc-mcp.json` with one or more Streamable HTTP server entries:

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

2. Verify these validation rules for every entry in `mcpServers`:
   - Each server identifier matches `^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$`.
   - No entry uses the reserved identifier `knowledge_graph`.
   - Each `url` starts with `http://` or `https://` and includes a host.
   - Optional `transport` equals `streamable_http` or `http`.
   - Optional `headers` maps string keys to string values.
   - Optional `timeout_seconds` is a positive number. The default is `30.0`.

### Collision-Safe Naming and Fault Isolation

- If two MCP servers advertise the same tool name, the harness qualifies each colliding tool as `<server_id>__<tool_name>`.
- If an external MCP tool matches a reserved skill tool name (`activate_skill` or `read_skill_resource`), the harness qualifies the external tool as `<server_id>__<tool_name>`.
- If an external MCP server fails or times out, the harness logs `event=mcp_server_error` and returns an error tool result to the agent. The built-in knowledge graph tools stay operational.

## Start the Agentic Web Server

1. Start an OpenAI-compatible LLM server on port `8080`:

```bash
llama-server -m /path/to/chat-model.gguf --port 8080
```

> **CAUTION:** Verify that `--db`, `--skills-dir`, and `--mcp-config` point to valid paths before you start the server. If the database is missing, the server exits with code `3`. If the MCP configuration is invalid, the server exits with code `2`.

2. Start `reality-check serve` against your database (the server loads `src/reality_check/skills/` automatically):

```bash
uv run reality-check serve \
  --db /tmp/reality-check-demo.lbdb \
  --host 127.0.0.1 \
  --port 8000 \
  --mcp-config /tmp/rc-mcp.json \
  --provider-url http://localhost:8080 \
  --llm-model default
```

3. Check `stderr` for the `event=server_started` log line. Confirm that `skills_loaded` and `mcp_servers` show the expected counts.

## Use the Basic Streaming HTML Interface

The server hosts a self-contained HTML User Interface (UI) at `GET /` and `GET /chat`. The page requires no Node.js runtime, package manager, or external scripts.

1. Open `http://127.0.0.1:8000/` in a web browser.
2. Wait until the status badge changes from `Connecting` to `Connected`.
3. Type a question in the message box, for example: `Which endpoints modify Cart and are any deprecated?`
4. Click **Send** or press **Enter**.
5. Read the assistant reply as text streams incrementally into the transcript.
6. Inspect the provenance footer under the reply to see the count of consulted graph nodes and edges.
7. Send follow-up questions in the same browser session to continue the conversation.

The UI disables the **Send** button while a reply streams. Both user messages and assistant replies render Markdown into safe DOM elements without `innerHTML`, preventing Cross-Site Scripting (XSS) injection. If the WebSocket closes, click **Reconnect**.

## Chat via WebSocket (`/api/ws/chat`)

Clients can connect directly to `ws://127.0.0.1:8000/api/ws/chat` with a standard RFC 6455 WebSocket upgrade. A plain HTTP `GET` request without upgrade headers receives `426 Upgrade Required`.

### Client Message (`v1.0`)

Send a UTF-8 JSON text frame with `type` set to `"chat"`:

```json
{
  "schema_version": "1.0",
  "type": "chat",
  "message": "What is Cart and which endpoints modify it?",
  "turn_id": "turn-001"
}
```

- `schema_version` defaults to `"1.0"`.
- `message` must be non-empty and `8,000` characters or fewer.
- `turn_id` is optional (`128` characters or fewer). The server generates `turn-<uuid>` when you omit it.

### Server Events (`v1.0`)

The server emits three JSON event types on `/api/ws/chat`:

1. **`delta`:** Emits each streamed text chunk immediately as the LLM produces it:

```json
{
  "schema_version": "1.0",
  "type": "delta",
  "turn_id": "turn-001",
  "text": "The Cart entity is modified by "
}
```

2. **`done`:** Signals turn completion and includes sorted graph provenance:

```json
{
  "schema_version": "1.0",
  "type": "done",
  "turn_id": "turn-001",
  "graph_evidence": {
    "node_ids": [
      "entity:Cart",
      "endpoint:commerce-core:addCartItem"
    ],
    "edge_ids": [
      "edge:WRITES:endpoint:commerce-core:addCartItem->entity:Cart:"
    ]
  },
  "invoked_tools": [
    "kg_search_nodes",
    "kg_traverse_neighborhood"
  ],
  "activated_skills": [],
  "steps_used": 2
}
```

3. **`error`:** Reports validation failures, overlapping turns, limit breaches, or upstream errors without crashing the server:

```json
{
  "schema_version": "1.0",
  "type": "error",
  "turn_id": "turn-001",
  "error": {
    "code": "TURN_IN_PROGRESS",
    "message": "A response is already streaming; wait for completion before sending."
  }
}
```

### Session Concurrency and Cancellation

- Each WebSocket connection keeps bounded in-memory history across turns. Closing the socket clears that history.
- If a client sends a second `chat` message while a turn streams, the server emits `TURN_IN_PROGRESS`.
- If a client disconnects mid-stream, the server cancels the active turn cleanly.

## Query the Knowledge Graph MCP Server (`POST /mcp`)

External MCP clients can query the local knowledge graph over Streamable HTTP JSON Remote Procedure Call (JSON-RPC) 2.0 at `POST /mcp` (`protocolVersion` `2025-03-26`). `GET /mcp` returns `405 Method Not Allowed` with `Allow: POST`.

### 1. Initialize and List Tools

Run these commands to complete the MCP handshake and inspect the tool catalog:

```bash
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
      "protocolVersion": "2025-03-26",
      "capabilities": {},
      "clientInfo": {"name": "curl", "version": "1.0"}
    }
  }' | python3 -m json.tool

curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc": "2.0", "method": "notifications/initialized"}' -i

curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}' | python3 -m json.tool
```

The `notifications/initialized` notification returns HTTP `202 Accepted` with an empty body.

### 2. Invoke Knowledge Graph Tools

Run this command to search nodes in the knowledge graph:

```bash
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
      "name": "kg_search_nodes",
      "arguments": {"query": "Cart", "limit": 5}
    }
  }' | python3 -m json.tool
```

### Built-In Read-Only Knowledge Graph Tools

Every tool omits raw float embedding vectors, preserves `status: "deprecated"`, preserves edge `verified` and `confidence` values, and returns sorted `evidence` identifiers.

| Tool Name | Key Arguments | Purpose |
| :--- | :--- | :--- |
| `kg_get_overview` | None | Returns total nodes, total edges, type counts, plane counts, and cross-layer verification counts. |
| `kg_search_nodes` | `query` (required), `node_types`, `include_deprecated`, `limit` (`1`–`25`) | Searches domain and technical nodes with lexical matching and optional vector similarity. |
| `kg_resolve_alias` | `term` (required), `context` | Maps an informal business alias to its canonical `DomainEntity` nodes. |
| `kg_get_node` | `node_id` (required) | Returns full node properties plus bounded 1-hop incident edges (up to `40`) and neighbor nodes. |
| `kg_traverse_neighborhood` | `start_node_ids` (`1`–`8`), `edge_types`, `direction`, `max_hops` (`1`–`3`), `verified_only`, `include_deprecated` | Traverses a bounded multi-hop subgraph (up to `40` nodes and `80` edges) with provenance IDs. |

## Execution Bounds and Reference

### Agent Loop and Protocol Bounds

| Guardrail | Default Limit |
| :--- | :--- |
| Maximum reasoning steps per turn | `8` |
| Per-tool execution timeout | `30.0` seconds |
| Overall turn timeout | `--provider-timeout` (`120.0` seconds) |
| Maximum characters per tool result | `16,000` characters |
| Maximum retained history messages per session | `20` messages |
| Maximum incoming WebSocket message size | `65,536` bytes |
| Maximum user prompt length | `8,000` characters |
| Maximum skill resource file size | `65,536` bytes |

### Additional Command-Line Interface (CLI) Flags (`reality-check serve`)

These optional flags extend the `reality-check serve` flags documented in the [GraphRAG Requirement Assessment Harness User Guide](./graph-rag-harness.md):

| Flag | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `--skills-dir PATH` | No | `src/reality_check/skills/` | Path to a local directory that holds Agent Skills subdirectories. |
| `--mcp-config PATH` | No | `None` | Path to a JSON file that defines external Streamable HTTP MCP servers. |

### Error Code Reference

#### WebSocket Chat Error Codes (`/api/ws/chat`)

- **`INVALID_MESSAGE`:** Invalid JSON, invalid UTF-8, binary frame, unsupported `schema_version` or `type`, empty `message`, or oversized payload.
- **`TURN_IN_PROGRESS`:** Client sent a second `chat` message before the active turn completed.
- **`MAX_STEPS_EXCEEDED`:** The agent reached the step limit before it returned a final text answer.
- **`TURN_TIMEOUT`:** Turn exceeded the configured turn timeout.
- **`LLM_UNAVAILABLE`:** Configured LLM server did not respond or returned an HTTP error.
- **`LLM_TIMEOUT`:** LLM request exceeded `--provider-timeout`.
- **`LLM_INVALID_RESPONSE`:** LLM returned malformed Server-Sent Events (SSE) or JSON data.
- **`INTERNAL_ERROR`:** Unexpected server error during turn execution.

#### MCP JSON-RPC Error Codes (`POST /mcp`)

- **`-32700` (Parse error):** Request body is not valid UTF-8 JSON.
- **`-32600` (Invalid Request):** Missing `jsonrpc: "2.0"`, missing `method`, non-object payload, or body larger than `65,536` bytes.
- **`-32601` (Method not found):** Requested JSON-RPC method is not supported.
- **`-32602` (Invalid params):** Missing or unknown tool name or non-object `arguments` in `tools/call`.
- **Tool-level `isError: true`:** Valid `tools/call` envelope whose arguments failed tool validation or referenced a missing node ID.
