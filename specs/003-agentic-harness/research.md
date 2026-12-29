# Technical Research: Basic Agentic Harness

**Feature**: `003-agentic-harness` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

This document resolves every architectural, protocol, and dependency choice required to implement the Basic Agentic Harness under the `reality-check` Constitution (`v1.0.0`) with **zero new external dependencies**.

---

## R-01: WebSocket Server Implementation on Existing HTTP Server

- **Decision**: Implement RFC 6455 WebSocket upgrade and framing directly in `src/reality_check/api/websocket.py` using Python 3.15 standard library primitives (`hashlib`, `base64`, `struct`, `socket`, `threading`), integrated into the existing `ThreadingHTTPServer` in `src/reality_check/api/http_server.py`.
- **Rationale**:
  - Preserves **zero new dependencies** (`pyproject.toml` and protected `uv.lock` remain untouched, satisfying Constitution Principle 1 and `AGENTS.md` protected-path rules).
  - Keeps the entire server single-process and backward compatible with `GET /api/knowledge-graph` and `POST /api/requirement-assessment` on the exact same host and port (`reality-check serve --db <path>`).
  - `ThreadingHTTPServer` already assigns one thread per accepted socket; upgrading `GET /api/ws/chat` to `101 Switching Protocols` and reading/writing RFC 6455 frames on `self.connection` fits naturally without introducing an ASGI event loop or rewriting the existing synchronous LadybugDB/REST stack.
  - Separating pure frame encoding/decoding (`encode_frame`, `decode_frame`, `compute_accept_key`, fragmentation reassembly, masking validation, payload size bounds) from socket I/O makes RFC 6455 handling straightforward to unit- and integration-test offline on loopback `127.0.0.1:0`.
- **Alternatives Considered**:
  - *Adding `fastapi` + `uvicorn` + `websockets`*: Violates Principle 1 (adds transitive dependency tree and requires modifying protected `uv.lock`) and would force migrating existing `ThreadingHTTPServer` routes and integration tests.
  - *Server-Sent Events (SSE) instead of WebSocket*: Directly violates requirement #1 (`/api/ws/chat` WebSocket endpoint).

---

## R-02: `/api/ws/chat` Concurrency, Cancellation & Streaming Protocol

- **Decision**: Use a versioned JSON text-frame protocol (`schema_version = "1.0"`) over `/api/ws/chat` with client message type `chat` and server event types `delta`, `done`, and `error`. Each WebSocket connection runs a dedicated frame-reader loop paired with at most one active turn worker thread and a per-connection `threading.Lock` for outbound writes plus a `threading.Event` cancellation flag.
- **Rationale**:
  - **Incremental streaming**: The turn worker invokes `AgentChatService.run_turn(...)` passing a `on_delta(text)` callback that immediately writes a `{"schema_version": "1.0", "type": "delta", "turn_id": "...", "text": "..."}` WebSocket text frame as each chunk arrives from the LLM stream.
  - **No overlapping turns (FR-006)**: Because the frame-reader stays responsive while the worker streams, if the client sends a second `chat` frame while a turn is in flight, the reader immediately replies with a structured `error` event (`code = "TURN_IN_PROGRESS"`) without interleaving chunks or queueing unbounded work.
  - **Clean mid-stream cancellation (Edge Case)**: If the client sends a WebSocket Close frame or drops the TCP connection mid-stream, the reader immediately sets `cancel_event`, causing the worker and streaming LLM reader to abort cleanly on the next chunk/step check and release all per-connection memory.
  - **Keepalive & framing safety**: Control frames (`ping` -> `pong`, `close` -> echoing `close`) are handled cleanly; oversized frames (`> 64 KiB`), binary frames, unmasked client frames, invalid UTF-8, or malformed JSON produce deterministic errors or RFC 6455 close codes (`1002`, `1009`).
- **Alternatives Considered**:
  - *Blocking single-thread turn execution per connection*: Cannot detect overlapping client messages or abrupt close frames until the LLM finishes streaming, risking interleaved output or stalled sockets.
  - *Multi-turn queuing per connection*: Allows unbounded backlog growth and degrades UX when the user wants immediate feedback on concurrent sends.

---

## R-03: MCP Streamable HTTP Server (`/mcp`) & Single-Process Knowledge Graph Sharing

- **Decision**: Host the Knowledge Graph MCP server directly on the Reality Check web server at `POST /mcp` implementing MCP **Streamable HTTP** (`protocolVersion = "2025-03-26"`, JSON-RPC 2.0 over HTTP POST returning `application/json` for requests and `202 Accepted` for notifications; `GET /mcp` returns `405 Method Not Allowed` with `Allow: POST` per the Streamable HTTP spec when unsolicited server-initiated SSE streams are not offered). Wire the exact same `KnowledgeGraphMcpService` into both `POST /mcp` and the chat agent's built-in `InProcessMcpClient`.
- **Rationale**:
  - Satisfies user decision **Q1: B** (Streamable HTTP only, single-process) and Constitution Principle 3 (Do Not Distribute by Default).
  - Shares the single read-only `LadybugGraphRepository(read_only=True)` handle (protected by its existing `threading.Lock`), completely avoiding database lock contention or duplicate memory usage.
  - Routing internal chat turns through `InProcessMcpClient` backed by `KnowledgeGraphMcpService` guarantees 100% identical tool names, JSON Schemas, parameter validation, output formatting, and `GraphEvidence` extraction between internal agent turns and external HTTP MCP clients—while eliminating self-HTTP loopback deadlocks during shutdown or offline unit testing.
  - External MCP clients (IDEs, curl, or other agents) connect directly to `http://<host>:<port>/mcp` using standard MCP Streamable HTTP JSON-RPC 2.0 (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`).
- **Alternatives Considered**:
  - *Loopback self-HTTP call from chat agent to `POST /mcp`*: Adds unnecessary serialization/socket hops and risks thread-pool starvation or deadlocks if the server runs with constrained threads or during in-process `GraphRagHttpApplication` unit tests.
  - *Third-party `mcp` Python SDK*: Requires adding `mcp`, `httpx`, `starlette`, `uvicorn`, `anyio`, `pydantic` to `pyproject.toml` and editing protected `uv.lock`. Implementing the focused Streamable HTTP JSON-RPC 2.0 Tools subset directly in stdlib is ~200 lines, strictly typed, and 100% deterministic.

---

## R-04: Knowledge Graph MCP Tool Catalog & Deterministic Provenance

- **Decision**: Expose five focused, strictly read-only, deterministic MCP tools from `KnowledgeGraphMcpService` (reusing existing `domain/snapshot.py`, `domain/retrieval.py`, `application/ports.py:GraphReadRepository`):
  1. `kg_get_overview` — Returns the high-level `GraphSnapshotSummary` (`total_nodes`, `total_edges`, `nodes_by_type`, `edges_by_type`, `nodes_by_plane`, `cross_layer_edges`).
  2. `kg_search_nodes` — Searches nodes by free-text `query` using deterministic lexical/alias scoring (plus optional vector similarity when embeddings are enabled), with optional `node_types`, `include_deprecated` (default `true`), and `limit` (1–25, default `10`). Returns embedding-free `SnapshotNode` projections and `evidence` (`node_ids`).
  3. `kg_resolve_alias` — Resolves an informal business `term` (with optional `context`) via `GraphReadRepository.find_aliases(...)` to matching `TermAlias` -> canonical `DomainEntity` pairs with confidence and `evidence` (`node_ids`).
  4. `kg_get_node` — Fetches one node by `node_id` plus its immediate 1-hop incident edges and neighbor summaries (bounded, embedding-free, preserving `status`, `verified`, `confidence`) and `evidence` (`node_ids`, `edge_ids`).
  5. `kg_traverse_neighborhood` — Performs bounded multi-hop traversal from `start_node_ids` (`1..8` seeds, `max_hops` `1..3`, default `1`) with optional `edge_types`, `direction` (`outgoing`/`incoming`/`both`, default `both`), `verified_only` (default `false`), and `include_deprecated` (default `true`), capped via `bound_subgraph` (`max_nodes=40`, `max_edges=80`), returning embedding-free nodes, directed edges, `truncated` flag, and sorted `evidence` (`node_ids`, `edge_ids`).
- **Rationale**:
  - Covers every exploratory need an agent has to understand the underlying system: orient (`kg_get_overview`), discover (`kg_search_nodes`), disambiguate business jargon (`kg_resolve_alias`), inspect details (`kg_get_node`), and trace cross-layer domain-to-service-to-UI impact (`kg_traverse_neighborhood`).
  - Every tool returns structured `GraphEvidence` (`node_ids`, `edge_ids`) so `AgentChatService` can deterministically union and sort all consulted graph evidence across a multi-step chat turn without relying on the LLM to remember or echo node IDs.
  - Strictly read-only: requires only adding `find_aliases` to the existing read-only `GraphReadRepository` Protocol (already implemented on `LadybugGraphRepository`).
- **Alternatives Considered**:
  - *Raw Cypher query tool*: Violates safety and read-only guarantees (could expose mutation or DoS queries) and couples the agent to internal database dialect details.
  - *Single monolithic "get entire graph" tool*: Overflows LLM context windows on non-trivial graphs.

---

## R-05: External MCP Streamable HTTP Client & Tool Disambiguation

- **Decision**: Implement `StreamableHttpMcpClient` in `src/reality_check/infrastructure/mcp/http_client.py` using stdlib `urllib.request`, configured via an optional `--mcp-config <path>` JSON file parsed in `src/reality_check/infrastructure/mcp/config_loader.py`.
- **Rationale**:
  - Supports the standard MCP configuration structure:
    ```json
    {
      "mcpServers": {
        "docs": {
          "url": "http://localhost:9001/mcp",
          "headers": { "Authorization": "Bearer ..." },
          "timeout_seconds": 30
        }
      }
    }
    ```
  - Rejects `stdio` / `command` server entries at startup with a clear validation diagnostic per FR-010 (Streamable HTTP only).
  - Handles both `Content-Type: application/json` and `Content-Type: text/event-stream` (SSE) responses from Streamable HTTP MCP servers, tracks optional `Mcp-Session-Id` response headers across `initialize` -> `notifications/initialized` -> `tools/list` -> `tools/call`, and sends `MCP-Protocol-Version: 2025-03-26`.
  - **Collision-safe deterministic tool naming**: Keep raw tool names when unique across connected servers; whenever two or more servers expose the same raw tool name (or collide with a reserved built-in skill tool name), deterministically disambiguate every colliding tool as `<server_id>__<raw_name>` (sanitized to OpenAI function-name characters `[a-zA-Z0-9_-]{1,64}`) sorted by `(server_id, raw_name)`.
  - **Fault isolation (FR-013)**: If an external server is unreachable at startup or fails/times out during `tools/list` or `tools/call`, log structured diagnostics (`event=mcp_server_error`), skip/isolate the broken server or return `McpToolCallResult(is_error=True, ...)` to the agent, and never disrupt the built-in Knowledge Graph MCP tools or crash the web server.
  - Accepts an injectable HTTP transport callable for 100% offline integration testing.
- **Alternatives Considered**:
  - *Always prefixing every tool with `<server_id>__`*: Noisy for the built-in `kg_*` tools when no collision exists; deterministic collision-triggered disambiguation preserves clean names for `kg_*` while guaranteeing zero ambiguity when external servers collide.
  - *Failing server startup if an external MCP server is temporarily unreachable*: Violates FR-013 ("keeps the chat session and built-in Knowledge Graph MCP tools operational"). Only invalid *configuration syntax* or unsupported transports fail fast at startup; runtime network unavailability degrades gracefully with structured error logging.

---

## R-06: Agent Skills (`agentskills/agentskills`) Read-Only Progressive Disclosure

- **Decision**: Parse and validate skill directories in `src/reality_check/infrastructure/skills/filesystem_loader.py` using existing `pyyaml` (`yaml.safe_load`) + `pathlib.Path`, keeping pure validation rules and immutable value objects in `src/reality_check/domain/skills.py`. Expose two built-in read-only agent tools when at least one skill is loaded: `activate_skill(name)` and `read_skill_resource(skill_name, relative_path)`.
- **Rationale**:
  - Aligns 100% with the open `agentskills/agentskills` specification and user decision **Q2: A**:
    - Scans immediate child directories under `--skills-dir` for `SKILL.md`.
    - Extracts YAML frontmatter (`---` ... `---`) and validates `name` (`^[a-z0-9]+(?:-[a-z0-9]+)*$`, `1..64` chars, matching parent directory name), `description` (non-empty, `1..1024` chars), optional `license`, `compatibility` (`<= 500` chars), `metadata` (`dict[str, str]`), and `allowed-tools` (space-separated string).
    - Skips malformed skill folders with structured `logging.warning` diagnostics while preserving all valid skills (FR-015).
    - **Discovery**: Injects only a compact catalog of `name` + `description` entries into the agent's system prompt (zero full instructions preloaded).
    - **Activation**: `activate_skill(name)` returns the skill's full Markdown body plus a sorted list of readable relative paths discovered under `references/` and `assets/` (never listing or exposing `scripts/`).
    - **Bundled resources (read-only)**: `read_skill_resource(skill_name, relative_path)` validates that `relative_path` is a clean relative POSIX path starting strictly with `references/` or `assets/`, rejects `..`, absolute paths, `scripts/`, and symlinks whose `Path.resolve()` escapes the skill's resolved root directory, enforces `MAX_SKILL_RESOURCE_BYTES = 65_536`, and returns UTF-8 text content.
- **Alternatives Considered**:
  - *Exposing skills as an MCP server*: Over-complicates progressive disclosure (the agent needs skill metadata in its initial system prompt before any tool call) and mixes MCP external-server concerns with local skill loading.
  - *Preloading all `SKILL.md` bodies into the system prompt*: Violates progressive disclosure (FR-016) and wastes context tokens on unused skills.

---

## R-07: OpenAI-Compatible Streaming & Tool-Calling Chat Adapter + Bounded Agent Loop

- **Decision**: Implement `OpenAICompatibleChatAdapter` in `src/reality_check/infrastructure/local_llm/chat_adapter.py` supporting `POST /v1/chat/completions` with `stream: true` and `tools`, driven by a deterministic, strictly bounded orchestration loop in `src/reality_check/application/agent_service.py`.
- **Rationale**:
  - Reuses the exact same `--provider-url` / `--llm-url` / `--llm-model` / `--provider-timeout` configuration convention established in Feature 002.
  - Parses SSE `data: {...}` lines incrementally via `urllib.request.urlopen(...)`:
    - Every `choices[0].delta.content` string is forwarded immediately to `on_text_delta(chunk)` so `/api/ws/chat` streams tokens in real time with zero full-response buffering.
    - Incremental `choices[0].delta.tool_calls` fragments (keyed by `index`, assembling `id`, `function.name`, and `function.arguments` fragments) are accumulated deterministically and returned when `data: [DONE]` or `finish_reason == "tool_calls"` arrives.
    - If an OpenAI-compatible server responds with non-streaming `application/json`, gracefully extracts `choices[0].message.content` / `tool_calls` and emits the text as a chunk for maximum local-server compatibility.
  - **Bounded agentic loop (`AgentChatService`)**:
    - Enforces explicit `AgentTurnBounds`: `max_steps = 8`, `per_tool_timeout_seconds = 30.0`, `turn_timeout_seconds = 120.0` (derived from `--provider-timeout`), `max_tool_output_chars = 16_000`, `max_history_messages = 20`.
    - Tracks all consulted `GraphEvidence` (`node_ids`, `edge_ids`), `activated_skills`, and `invoked_tools` across every step of the turn, returning a deterministic `AgentTurnOutcome` and emitting a single structured `event=chat_turn_completed` log entry to `stderr`.
    - Checks `is_cancelled()` before every model step, every tool invocation, and every streamed text chunk.
- **Alternatives Considered**:
  - *Non-streaming completion followed by fake chunking*: Violates FR-003 ("stream assistant response text incrementally as chunks are produced by the language model rather than buffering the entire final answer before transmitting").
  - *Adding `openai` SDK*: Unnecessary external dependency violating Principle 1 and requiring protected `uv.lock` edits.

---

## R-08: Self-Contained Basic Streaming HTML Interface

- **Decision**: Serve a single self-contained HTML5 page (`src/reality_check/api/chat_ui.py`) on `GET /` and `GET /chat` with `Content-Type: text/html; charset=utf-8` and `Cache-Control: no-store`.
- **Rationale**:
  - Satisfies Requirement #5 ("Generate a basic HTML interface to interact with the agent. Start simple: send a message and get a response. Show the response as streaming text.") and Constitution Principle 8 (zero Node.js, npm, or SPA build toolchain).
  - Pure HTML + minimal inline CSS + vanilla ES2020 JavaScript:
    - Connects to `ws(s)://<window.location.host>/api/ws/chat`.
    - Renders user messages and incrementally streaming assistant messages strictly with `element.textContent` (never `innerHTML`) so arbitrary model/graph/error text cannot trigger XSS.
    - Tracks UI states cleanly (`connecting`, `connected`, `streaming`, `disconnected`) with send-button disable during streaming, reconnect button when disconnected, and non-destructive inline error display.
    - Displays subtle consulted evidence summary (`Nodes: N | Edges: M`) when `done` includes `graph_evidence`.
- **Alternatives Considered**:
  - *Separate static file directory on disk*: Risks packaging/path-resolution fragility in wheels vs. editable installs; keeping the compact self-contained HTML document in a Python module (or package resource) guarantees 100% reliability in both `uv run` and installed wheels.

---

## R-09: Quality Gates, Complexity Limits & Zero-Duplication Strategy

- **Decision**: Keep every new module focused (`< 250` lines), decompose helpers so every function stays within `C901 <= 10`, `max-args <= 5`, `max-branches <= 12`, and `max-statements <= 50`, and reuse existing helpers (`project_node`, `project_edge`, `rank_lexical_seeds`, `bound_subgraph`, `_validate_base_url`) rather than duplicating code (`pylint` R0801 `< 6` lines).
- **Rationale**:
  - Preserves 100% of existing quality gates (`ruff format`, `ruff check`, `mypy --strict`, `lint-imports`, `vulture`, `pylint` R0801, `pytest >= 80%` branch coverage, `mutmut >= 80%` kill score on `domain/` + `application/`, `uv audit`) without weakening any rule or touching any protected path.
  - All `domain/` dataclasses are `frozen=True, slots=True` using only `ALLOWED_DOMAIN_STDLIB_MODULES`, verified by untouched `tests/architecture/test_architecture.py`.
  - `reality-check ingest` continues to avoid importing HTTP, WebSocket, MCP, Skills, or LLM modules at startup (lazy imports inside `wiring.py:create_graph_rag_server_session`).
