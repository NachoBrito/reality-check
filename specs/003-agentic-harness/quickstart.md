# Quickstart Validation Guide: Basic Agentic Harness

**Feature**: `003-agentic-harness` | **Spec**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md)

This guide documents end-to-end validation scenarios proving that the Basic Agentic Harness works cleanly across `/api/ws/chat`, `POST /mcp`, Agent Skills, external Streamable HTTP MCP servers, the basic HTML chat interface, and existing REST endpoints.

---

## Prerequisites

1. Python 3.15+ managed via `uv` with dependencies synced (`uv sync`).
2. A populated local knowledge graph database (e.g., created with `reality-check ingest`):
   ```bash
   uv run reality-check ingest \
     --db /tmp/reality-check-demo.lbdb \
     --domain examples/sample_domain.yaml \
     --openapi examples/sample_openapi.yaml \
     --ui-catalog examples/sample_ui_catalog.json
   ```
3. *(For live manual chat testing)* An OpenAI-compatible model server supporting streaming and tool calling reachable at `http://localhost:8080` (e.g., `llama-server`). Automated verification runs 100% offline via `uv run pytest`.

---

## Scenario 1: Launch Server with Built-In Project Skills & Optional MCP Config

Project Agent Skills live directly in `src/reality_check/skills/` (for example, `src/reality_check/skills/domain-explorer/SKILL.md` and `references/checklist.md`) and are loaded automatically by `reality-check serve`. You can also pass `--skills-dir <path>` to override the directory.

Optional external Streamable HTTP MCP config (following [contracts/mcp-server.md](./contracts/mcp-server.md)):

```bash
cat <<'EOF' > /tmp/rc-mcp.json
{
  "mcpServers": {
    "docs": {
      "url": "http://127.0.0.1:9001/mcp",
      "timeout_seconds": 15
    }
  }
}
EOF
```

Start the server:

```bash
uv run reality-check serve \
  --db /tmp/reality-check-demo.lbdb \
  --host 127.0.0.1 \
  --port 8000 \
  --mcp-config /tmp/rc-mcp.json \
  --provider-url http://localhost:8080
```

**Expected**:
- Server logs `event=server_started` to `stderr` with `db_path`, `host`, `port`, `skills_loaded=1`, and `mcp_servers`.
- Invalid `--mcp-config` containing a `stdio` / `command` entry fails fast before binding a port with exit code `2`.
- If the external server at `127.0.0.1:9001` is offline, the server logs `event=mcp_server_error` and continues serving all Knowledge Graph MCP tools and `/api/ws/chat`.

---

## Scenario 2: Verify Knowledge Graph MCP Server (`POST /mcp`)

1. Initialize and list tools ([contracts/mcp-server.md](./contracts/mcp-server.md)):
   ```bash
   curl -s -X POST http://127.0.0.1:8000/mcp \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'

   curl -s -X POST http://127.0.0.1:8000/mcp \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
   ```
   **Expected**: Returns `200 OK` with `MCP-Protocol-Version: 2025-03-26` and all five read-only tools (`kg_get_overview`, `kg_search_nodes`, `kg_resolve_alias`, `kg_get_node`, `kg_traverse_neighborhood`).

2. Call tools deterministically:
   ```bash
   curl -s -X POST http://127.0.0.1:8000/mcp \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"kg_search_nodes","arguments":{"query":"Cart","limit":5}}}'
   ```
   **Expected**: Returns `isError: false`, matching embedding-free `SnapshotNode` hits, and sorted `evidence.node_ids`. Repeated calls produce identical output and perform 0 database writes.

3. Verify `GET /mcp` returns `405 Method Not Allowed` with `Allow: POST`.

---

## Scenario 3: Interact via Basic Streaming HTML Interface & `/api/ws/chat`

1. Open `http://127.0.0.1:8000/` (or `/chat`) in a browser.
2. Confirm the status indicator transitions to `Connected`.
3. Send a question such as `"What is Cart and which endpoints modify it?"`.
4. **Expected** ([contracts/websocket-chat.md](./contracts/websocket-chat.md)):
   - User message appears immediately in the transcript; send control disables while streaming.
   - Assistant text streams incrementally chunk-by-chunk as `delta` events arrive.
   - On `done`, the response finalizes with consulted `graph_evidence` counts/IDs and the send control re-enables.
5. Send a follow-up question (`"Are any of those endpoints deprecated?"`) on the same connection and confirm prior turn context is retained.

---

## Scenario 4: Verify Backward Compatibility of Existing REST Endpoints

```bash
curl -s http://127.0.0.1:8000/api/knowledge-graph | head -c 300
```

**Expected**: `GET /api/knowledge-graph` and `POST /api/requirement-assessment` continue returning `v1.0` JSON responses unchanged.

---

## Scenario 5: Offline Quality & Verification Gate

Run every required local/CI gate (all tests run 100% offline with zero live LLM or external network calls):

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run lint-imports
uv run vulture
uv run pylint --disable=all --enable=duplicate-code src
uv run pytest
uv audit --frozen --preview-features audit-command
uv run mutmut run
```

**Expected**: All gates pass with zero errors, `>= 80%` branch coverage across `src/reality_check/`, and `>= 80%` mutation kill score across `src/reality_check/domain` and `src/reality_check/application`.
