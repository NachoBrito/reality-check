---

description: "Actionable, dependency-ordered task list for Basic Agentic Harness"
---

# Tasks: Basic Agentic Harness

**Input**: Design documents from `specs/003-agentic-harness/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/websocket-chat.md](./contracts/websocket-chat.md), [contracts/mcp-server.md](./contracts/mcp-server.md), [contracts/agent-skills.md](./contracts/agent-skills.md), [contracts/cli-and-ports.md](./contracts/cli-and-ports.md), [quickstart.md](./quickstart.md)

**Tests**: Required by `.specify/memory/constitution.md` Principle 9 (offline deterministic unit tests under `tests/unit/` with `>= 80%` branch coverage and `>= 80%` `mutmut` kill score on `domain/` and `application/`, plus focused offline integration tests under `tests/integration/`).

**Organization**: Tasks are grouped by user story in priority order (`US2` P1 -> `US1` P1 -> `US3` P1 -> `US4` P2 -> `US5` P2) so each increment builds strictly forward on completed prerequisites and is independently testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`, `[US4]`, `[US5]`) — present on user-story phases only
- Exact file paths are included in every task description

## Path Conventions

- Single Python package under `src/reality_check/` (`domain/`, `application/`, `infrastructure/`, `api/`, plus top-level composition roots `wiring.py` and `cli_app.py`)
- Tests under `tests/unit/` and `tests/integration/` (protected `uv.lock`, `.github/workflows/`, `[tool.importlinter]` and `[tool.mypy]` sections of `pyproject.toml`, and `tests/architecture/` remain untouched)

---

## Phase 1: Setup (Shared Baseline Verification)

**Purpose**: Verify clean repository quality gates before beginning implementation (zero new dependencies required per `specs/003-agentic-harness/plan.md`).

- [X] T001 Verify clean baseline repository gates (`ruff format --check`, `ruff check`, `mypy src tests`, `lint-imports`, `vulture`, `pylint`, `pytest`) and confirm `pyproject.toml` and `uv.lock` remain unchanged

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared domain projections, lexical query helper, MCP value objects, SSE HTTP client helper, and read-only MCP/graph ports required before user stories begin.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T002 [P] Expose public `project_node` and `project_edge` helpers in `src/reality_check/domain/snapshot.py` and pure `rank_lexical_query` helper in `src/reality_check/domain/retrieval.py` for reuse across REST snapshots, GraphRAG assessment, and Knowledge Graph MCP search without code duplication
- [X] T003 [P] Create frozen MCP value objects and pure `resolve_qualified_tool_names` disambiguation helper in `src/reality_check/domain/mcp.py`, implementing all constraints defined in `specs/003-agentic-harness/data-model.md` for `McpServerConfig.server_id`, `McpServerConfig.url`, `McpServerConfig.headers`, `McpServerConfig.timeout_seconds`, `McpToolDefinition.server_id`, `McpToolDefinition.raw_name`, `McpToolDefinition.qualified_name`, `McpToolDefinition.description`, `McpToolDefinition.input_schema_json`, `McpToolCallResult.call_id`, `McpToolCallResult.tool_name`, `McpToolCallResult.content_text`, `McpToolCallResult.is_error`, `McpToolCallResult.evidence`, `McpToolCallResult.truncated`, `GraphSearchRequest.query`, `GraphSearchRequest.node_types`, `GraphSearchRequest.include_deprecated`, `GraphSearchRequest.limit`, `GraphSearchHit.node`, `GraphSearchHit.score`, `GraphSearchHit.match_source`, `GraphSearchResult.hits`, `GraphSearchResult.evidence`, `GraphSearchResult.total_candidates`, `AliasResolveRequest.term`, `AliasResolveRequest.context`, `AliasResolveResult.matches`, `AliasResolveResult.evidence`, `NodeDetailRequest.node_id`, `NodeDetailResult.node`, `NodeDetailResult.incident_edges`, `NodeDetailResult.neighbor_nodes`, `NodeDetailResult.evidence`, `NodeDetailResult.truncated`, `NeighborhoodRequest.start_node_ids`, `NeighborhoodRequest.edge_types`, `NeighborhoodRequest.direction`, `NeighborhoodRequest.max_hops`, `NeighborhoodRequest.verified_only`, `NeighborhoodRequest.include_deprecated`, `NeighborhoodResult.seed_node_ids`, `NeighborhoodResult.nodes`, `NeighborhoodResult.edges`, `NeighborhoodResult.evidence`, and `NeighborhoodResult.truncated`
- [X] T004 [P] Add bounded `post_sse_lines` streaming helper (reusing `_validate_base_url` and timeout/error mapping) in `src/reality_check/infrastructure/local_llm/client.py`
- [X] T005 Extend `GraphReadRepository` with `find_aliases` and add `McpServerClient` protocol per `specs/003-agentic-harness/contracts/cli-and-ports.md` in `src/reality_check/application/ports.py`, and add `FakeMcpServerClient` plus `find_aliases` support in `tests/unit/application/fakes.py` (depends on T003)
- [X] T006 [P] Write offline unit tests covering `domain/mcp.py` invariants, bounds, and deterministic tool-name collision disambiguation in `tests/unit/domain/test_mcp.py` (depends on T003)

**Checkpoint**: Shared projections, MCP domain models, read-only ports, and SSE client helper are verified — user story implementation can begin.

---

## Phase 3: User Story 2 - Expose the Knowledge Graph as an MCP Server (Priority: P1)

**Goal**: Expose the local knowledge graph as a strictly read-only MCP Streamable HTTP (`2025-03-26`) JSON-RPC 2.0 server at `POST /mcp` offering five deterministic system-understanding tools (`kg_get_overview`, `kg_search_nodes`, `kg_resolve_alias`, `kg_get_node`, `kg_traverse_neighborhood`) shared in-process with the chat agent.

**Independent Test**: Send MCP Streamable HTTP JSON-RPC 2.0 requests (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`) to `POST /mcp` against a populated local database and verify all five read-only tools return deterministic, embedding-free results preserving `status: "deprecated"`, edge `verified`/`confidence`, and sorted `evidence`, with `GET /mcp` returning `405` and zero database mutations.

### Implementation for User Story 2

- [X] T007 [US2] Implement `KnowledgeGraphMcpService` (all 5 read-only deterministic tools: `kg_get_overview`, `kg_search_nodes`, `kg_resolve_alias`, `kg_get_node`, `kg_traverse_neighborhood`, JSON Schema descriptors, and deterministic `GraphEvidence` extraction) and `InProcessKnowledgeGraphMcpClient` per `specs/003-agentic-harness/contracts/mcp-server.md` in `src/reality_check/application/mcp_graph_service.py` (depends on T002, T005)
- [X] T008 [US2] Implement thin Streamable HTTP JSON-RPC 2.0 handler (`initialize`, `notifications/initialized` -> `202`, `ping`, `tools/list`, `tools/call`, `MCP-Protocol-Version: 2025-03-26`, error codes `-32700`/`-32600`/`-32601`/`-32602`, and structured `event=mcp_tool_call` logging) per `specs/003-agentic-harness/contracts/mcp-server.md` in `src/reality_check/api/mcp_http.py` (depends on T007)
- [X] T009 [US2] Support custom `content_type` and empty `202` bodies in `HttpResponse` and register `POST /mcp` (returning `405 Allow: POST` on `GET /mcp` and other methods) in `src/reality_check/api/http_server.py` and lazily wire `KnowledgeGraphMcpService` in `src/reality_check/wiring.py` (depends on T008)

### Tests for User Story 2

- [X] T010 [P] [US2] Write offline unit tests for all 5 `KnowledgeGraphMcpService` tools and `InProcessKnowledgeGraphMcpClient` (overview counts, lexical + optional vector search, alias resolution, node detail 1-hop bounds & missing node `isError`, bounded multi-hop traversal preserving deprecated/unverified flags, deterministic repeatability, and zero graph mutations) in `tests/unit/application/test_mcp_graph_service.py` (depends on T007)
- [X] T011 [P] [US2] Write offline integration tests for `POST /mcp` lifecycle (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call` across all 5 tools, invalid params/method/JSON error codes, `GET /mcp` `405`, structured `event=mcp_tool_call` `stderr` log assertions, and read-only LadybugDB verification) in `tests/integration/api/test_mcp_http.py` (depends on T009)

**Checkpoint**: User Story 2 is complete and independently verified — external Streamable HTTP MCP clients and internal services can inspect the local knowledge graph read-only through standardized MCP tools.

---

## Phase 4: User Story 1 - Chat with the Knowledge Graph via WebSocket (Priority: P1) 🎯 Core Chat MVP

**Goal**: Add `GET /api/ws/chat` WebSocket endpoint backed by a bounded multi-turn streaming ReAct agent loop (`AgentChatService`) and OpenAI-compatible SSE streaming + tool-calling LLM adapter, streaming `delta` chunks incrementally and emitting `done` with deterministic `graph_evidence` (`node_ids`, `edge_ids`).

**Independent Test**: Connect a real RFC 6455 WebSocket client to `/api/ws/chat` on loopback `127.0.0.1:0` against a populated local database (with mocked SSE LLM transport), send a question and contextual follow-up, and verify ordered incremental `delta` frames, `done` with sorted `graph_evidence`, multi-turn history retention, `TURN_IN_PROGRESS` rejection on overlapping messages, clean mid-stream disconnect cancellation, and `INVALID_MESSAGE` handling without crashing the session.

### Implementation for User Story 1

- [X] T012 [P] [US1] Create frozen chat domain models (`ChatRole`, `ChatErrorCode`, `ChatToolCall`, `ChatMessage`, `UserChatPrompt`, `AgentTurnBounds`, `AgentTurnOutcome`) and pure helpers (`trim_conversation_history`, `merge_graph_evidence`, `truncate_tool_output`) in `src/reality_check/domain/chat.py`, implementing all constraints defined in `specs/003-agentic-harness/data-model.md` for `ChatToolCall.call_id`, `ChatToolCall.tool_name`, `ChatToolCall.arguments_json`, `ChatMessage.role`, `ChatMessage.content`, `ChatMessage.tool_calls`, `ChatMessage.tool_call_id`, `ChatMessage.tool_name`, `UserChatPrompt.message`, `UserChatPrompt.turn_id`, `AgentTurnBounds.max_steps`, `AgentTurnBounds.per_tool_timeout_seconds`, `AgentTurnBounds.turn_timeout_seconds`, `AgentTurnBounds.max_tool_output_chars`, `AgentTurnBounds.max_history_messages`, `AgentTurnOutcome.turn_id`, `AgentTurnOutcome.response_text`, `AgentTurnOutcome.graph_evidence`, `AgentTurnOutcome.invoked_tools`, `AgentTurnOutcome.activated_skills`, `AgentTurnOutcome.steps_used`, and `AgentTurnOutcome.updated_history`
- [X] T013 [US1] Add `ChatModelTurnResult`, `AgentChatError`, and `AgentChatLlmProvider` protocol per `specs/003-agentic-harness/contracts/cli-and-ports.md` in `src/reality_check/application/ports.py` and add `FakeAgentChatLlmProvider` in `tests/unit/application/fakes.py` (depends on T012)
- [X] T014 [US1] Implement bounded streaming ReAct `AgentChatService` (unified MCP tool registry, incremental `on_text_delta` streaming, multi-turn bounded history trimming, explicit `max_steps` / `per_tool_timeout_seconds` / `turn_timeout_seconds` / `max_tool_output_chars` / `is_cancelled` guards, deterministic `graph_evidence` union, and structured `event=chat_turn_completed` `stderr` logging) in `src/reality_check/application/agent_service.py` (depends on T007, T013)
- [X] T015 [P] [US1] Implement `OpenAICompatibleChatAdapter` (`POST /v1/chat/completions` with `stream: true` and `tools`, incremental SSE `delta.content` forwarding, fragmented `delta.tool_calls` accumulation by `index`, non-streaming JSON fallback, cancellation checks, and error/timeout mapping) in `src/reality_check/infrastructure/local_llm/chat_adapter.py` (depends on T004, T013)
- [X] T016 [P] [US1] Implement strict `/api/ws/chat` v1.0 JSON message parsing (`parse_chat_client_message`) and event serialization (`delta_event_to_json`, `done_event_to_json`, `error_event_to_json`) per `specs/003-agentic-harness/contracts/websocket-chat.md` in `src/reality_check/api/chat_serializers.py` (depends on T012)
- [X] T017 [US1] Implement RFC 6455 handshake (`compute_accept_key`, header validation), frame encode/decode (`WebSocketConnection` with masking enforcement, fragmentation reassembly, `65,536`-byte cap, `ping`/`pong`/`close` handling), and per-connection `WebSocketChatSession` (reader loop + single active turn worker + `TURN_IN_PROGRESS` guard + `cancel_event` on disconnect + `event=ws_connected`/`ws_disconnected` logging) per `specs/003-agentic-harness/contracts/websocket-chat.md` in `src/reality_check/api/websocket.py` (depends on T014, T016)
- [X] T018 [US1] Wire WebSocket upgrade dispatch for `GET /api/ws/chat` (`101 Switching Protocols`, `426 Upgrade Required` on plain HTTP GET, `405` on non-GET) in `src/reality_check/api/http_server.py` and lazily wire `OpenAICompatibleChatAdapter`, `InProcessKnowledgeGraphMcpClient`, and `AgentChatService` in `src/reality_check/wiring.py` (depends on T009, T015, T017)

### Tests for User Story 1

- [X] T019 [P] [US1] Write offline unit tests for `domain/chat.py` invariants, orphan-safe conversation history trimming, deterministic `merge_graph_evidence`, and `truncate_tool_output` in `tests/unit/domain/test_chat.py` (depends on T012)
- [X] T020 [P] [US1] Write offline unit tests for `AgentChatService` (streaming delta order, tool-call ReAct loop with Knowledge Graph MCP tools, multi-turn history persistence & trimming, `MAX_STEPS_EXCEEDED`, `TURN_TIMEOUT`, cancellation, tool output truncation, deterministic `graph_evidence`, and structured `event=chat_turn_completed` `stderr` log assertions) in `tests/unit/application/test_agent_service.py` (depends on T014)
- [X] T021 [P] [US1] Write offline integration tests for `OpenAICompatibleChatAdapter` with injected mock SSE & JSON transports (incremental text deltas, multi-chunk fragmented tool-call assembly, non-streaming JSON fallback, mid-stream cancellation, timeout -> `LLM_TIMEOUT`, transport error -> `LLM_UNAVAILABLE`, malformed payload -> `LLM_INVALID_RESPONSE`) in `tests/integration/infrastructure/test_chat_adapter.py` (depends on T015)
- [X] T022 [US1] Write offline integration tests for RFC 6455 codec and live loopback `127.0.0.1:0` `/api/ws/chat` sessions (handshake `101` & `426`, incremental streaming deltas, multi-turn follow-up, overlapping `TURN_IN_PROGRESS`, mid-stream client disconnect cancellation, invalid JSON/empty/oversized/binary frames, `ping`/`pong`, structured `event=ws_connected`/`ws_disconnected` `stderr` log assertions, and zero graph mutations) in `tests/integration/api/test_websocket_chat.py` (depends on T018)

**Checkpoint**: User Story 1 & User Story 2 together deliver the complete streaming Knowledge Graph chat harness over `/api/ws/chat` and `POST /mcp`.

---

## Phase 5: User Story 3 - Interact Through a Basic Streaming HTML Interface (Priority: P1)

**Goal**: Serve a clean, self-contained HTML5 chat interface at `GET /` and `GET /chat` allowing users to send messages and watch responses stream incrementally as text over `/api/ws/chat` with zero external frontend dependencies or build tooling.

**Independent Test**: Request `GET /` and `GET /chat` from the running server and verify `200 OK`, `text/html; charset=utf-8`, `Cache-Control: no-store`, zero external `<script src>`/`<link href>` CDN references, presence of `/api/ws/chat` connection logic, XSS-safe `textContent` rendering, streaming disable/enable controls, reconnect/error UI states, and `405` on non-GET methods.

### Implementation for User Story 3

- [X] T023 [P] [US3] Create self-contained basic HTML5 + inline CSS + vanilla JS streaming chat UI document (`render_chat_html`) per `specs/003-agentic-harness/contracts/websocket-chat.md` in `src/reality_check/api/chat_ui.py` (using `textContent` only, `/api/ws/chat` client, connection/streaming/error status states, duplicate-send disable, and reconnect button)
- [X] T024 [US3] Register `GET /` and `GET /chat` routes (`Content-Type: text/html; charset=utf-8`, `Cache-Control: no-store`, `405 Allow: GET` for non-GET) in `GraphRagHttpApplication` in `src/reality_check/api/http_server.py` (depends on T009, T023)

### Tests for User Story 3

- [X] T025 [US3] Add integration tests for `GET /` and `GET /chat` (`200 OK`, HTML headers, self-contained no-CDN guarantee, `/api/ws/chat` wiring, `textContent`-based streaming & error/reconnect controls, and `405` on `POST /`) in `tests/integration/api/test_websocket_chat.py` (depends on T024)

**Checkpoint**: All P1 user stories (`US1`, `US2`, `US3`) are complete — users can open the browser UI, chat with the knowledge graph over streaming WebSockets, and connect external MCP clients to `POST /mcp`.

---

## Phase 6: User Story 4 - Discover and Use Agent Skills (`agentskills` Format) (Priority: P2)

**Goal**: Support discovering, validating, and progressively disclosing Agent Skills (`<skill-name>/SKILL.md` + read-only `references/` and `assets/`, blocking `scripts/` and path escapes) configured via `--skills-dir <path>`.

**Independent Test**: Place two valid Agent Skills (one with `references/checklist.md` and a `scripts/run.sh`) plus one malformed skill directory in a temporary `--skills-dir`, start the harness, verify valid skills appear as lightweight metadata in the agent's initial context while the malformed skill logs a warning without breaking valid skills, verify `activate_skill` loads full `SKILL.md` instructions and lists only `references/`/`assets/`, verify `read_skill_resource` serves `references/checklist.md` and rejects `scripts/run.sh`, `../`, and escaping symlinks.

### Implementation for User Story 4

- [X] T026 [P] [US4] Create frozen Agent Skills domain models (`AgentSkillMetadata`, `AgentSkillDocument`, `SkillResourceContent`, `SkillDiscoveryWarning`) and pure validators (`validate_skill_name`, `validate_skill_resource_path`, `format_skills_catalog_prompt`) in `src/reality_check/domain/skills.py`, implementing all constraints defined in `specs/003-agentic-harness/data-model.md` for `AgentSkillMetadata.name`, `AgentSkillMetadata.description`, `AgentSkillMetadata.license`, `AgentSkillMetadata.compatibility`, `AgentSkillMetadata.metadata`, `AgentSkillMetadata.allowed_tools`, `AgentSkillDocument.metadata`, `AgentSkillDocument.instructions`, `AgentSkillDocument.available_resources`, `SkillResourceContent.skill_name`, `SkillResourceContent.relative_path`, `SkillResourceContent.content`, `SkillDiscoveryWarning.skill_dir`, and `SkillDiscoveryWarning.reason`
- [X] T027 [US4] Add `SkillRepository` protocol per `specs/003-agentic-harness/contracts/cli-and-ports.md` in `src/reality_check/application/ports.py` and add `FakeSkillRepository` in `tests/unit/application/fakes.py` (depends on T026)
- [X] T028 [P] [US4] Implement `FilesystemSkillRepository` (scanning `--skills-dir`, parsing YAML frontmatter via `yaml.safe_load`, logging `event=skill_validation_warning` and skipping malformed/duplicate skills, loading full `SKILL.md` body and enumerating only `references/` and `assets/`, and enforcing resolved-root symlink containment + `65,536`-byte UTF-8 cap while blocking `scripts/`) per `specs/003-agentic-harness/contracts/agent-skills.md` in `src/reality_check/infrastructure/skills/__init__.py` and `src/reality_check/infrastructure/skills/filesystem_loader.py` (depends on T027)
- [X] T029 [US4] Integrate read-only skill progressive disclosure into `AgentChatService` (injecting lightweight `format_skills_catalog_prompt` into system prompt, registering reserved `activate_skill` and `read_skill_resource` tools when skills exist, tracking `activated_skills` on `AgentTurnOutcome`) in `src/reality_check/application/agent_service.py` (depends on T014, T027)
- [X] T030 [US4] Add optional `--skills-dir` argument to `serve` (`ServeRunOptions.skills_dir`) in `src/reality_check/api/cli.py`, wire `FilesystemSkillRepository` into `AgentChatService` in `src/reality_check/wiring.py`, and include `skills_loaded` in startup log in `src/reality_check/cli_app.py` (depends on T028, T029)

### Tests for User Story 4

- [X] T031 [P] [US4] Write offline unit tests for `domain/skills.py` (valid/invalid skill names, directory mismatch, description/compatibility bounds, `references/`/`assets/` acceptance, `scripts/` & `..` & backslash & absolute-path rejection, catalog formatting) in `tests/unit/domain/test_skills.py` (depends on T026)
- [X] T032 [P] [US4] Add offline unit tests for skill discovery prompt injection, `activate_skill`, `read_skill_resource`, and `activated_skills` tracking in `tests/unit/application/test_agent_service.py` (depends on T029)
- [X] T033 [P] [US4] Write offline integration tests for `FilesystemSkillRepository` (valid skills with optional frontmatter, malformed/missing `SKILL.md` skipped with warning, `references/`/`assets/` reading, `scripts/` rejection, escaping symlink rejection, oversized file rejection, and missing `--skills-dir` fail-fast) in `tests/integration/infrastructure/test_skills_loader.py` (depends on T028)

**Checkpoint**: User Story 4 is complete — Agent Skills following `agentskills/agentskills` work end-to-end with strict read-only progressive disclosure and filesystem containment.

---

## Phase 7: User Story 5 - Connect External MCP Servers (`modelcontextprotocol` Format) (Priority: P2)

**Goal**: Allow configuring external Streamable HTTP MCP servers via `--mcp-config <path>`, discovering their tools alongside Knowledge Graph MCP tools with deterministic collision disambiguation, and isolating external server failures without disrupting chat or built-in Knowledge Graph tools.

**Independent Test**: Start a local mock Streamable HTTP MCP server on loopback `127.0.0.1:0` exposing a custom tool (and one colliding tool name), configure both that server and an unreachable server in `--mcp-config`, verify startup config validation rejects `stdio`/`command` entries, verify tool discovery & collision-safe namespacing across built-in + external servers, verify a `/api/ws/chat` turn invokes both a Knowledge Graph tool and the external MCP tool, and verify the unreachable external server degrades gracefully with structured diagnostics.

### Implementation for User Story 5

- [X] T034 [P] [US5] Implement `load_mcp_config` validating `--mcp-config` JSON (`mcpServers`, `http`/`https` `url`, optional `headers` & `timeout_seconds`, rejecting reserved `knowledge_graph` server ID and rejecting `stdio`/`command` entries fail-fast per FR-010) per `specs/003-agentic-harness/contracts/mcp-server.md` in `src/reality_check/infrastructure/mcp/__init__.py` and `src/reality_check/infrastructure/mcp/config_loader.py` (depends on T003)
- [X] T035 [US5] Implement `StreamableHttpMcpClient` (`initialize` -> `notifications/initialized` -> `tools/list` -> `tools/call` over Streamable HTTP with both `application/json` and `text/event-stream` SSE response parsing, `MCP-Protocol-Version` & `Mcp-Session-Id` header handling, per-call timeouts, injectable transport, and graceful `event=mcp_server_error` fault isolation) in `src/reality_check/infrastructure/mcp/http_client.py` (depends on T005, T034)
- [X] T036 [US5] Add optional `--mcp-config` argument to `serve` (`ServeRunOptions.mcp_config`) in `src/reality_check/api/cli.py`, wire validated `StreamableHttpMcpClient` instances alongside `InProcessKnowledgeGraphMcpClient` in `src/reality_check/wiring.py`, and include `mcp_servers` count in startup log in `src/reality_check/cli_app.py` (depends on T030, T035)

### Tests for User Story 5

- [X] T037 [P] [US5] Write offline integration tests for `load_mcp_config` (valid configs, rejecting `stdio`/`command`, rejecting reserved `knowledge_graph` ID, invalid URLs/JSON) and `StreamableHttpMcpClient` (JSON & SSE responses, `Mcp-Session-Id` tracking, timeouts, unreachable server fault isolation, and structured `event=mcp_server_error` `stderr` log assertions) in `tests/integration/infrastructure/test_mcp_http_client.py` (depends on T035)
- [X] T038 [P] [US5] Add offline unit tests in `tests/unit/application/test_agent_service.py` (multi-server tool discovery, collision-safe `<server_id>__<tool_name>` routing, external tool timeout/failure isolation keeping KG tools operational) and end-to-end loopback tests (real mock external HTTP MCP server + `/api/ws/chat` + CLI `--mcp-config`/`--skills-dir` startup validation) in `tests/integration/api/test_cli_serve.py` and `tests/integration/api/test_websocket_chat.py` (depends on T036)

**Checkpoint**: All 5 user stories (`US1`–`US5`) are complete, wired through `reality-check serve`, and independently verified.

---

## Phase 8: Polish & Cross-Cutting Verification

**Purpose**: Final hardening, backward-compatibility verification, lazy-import isolation, and full local/CI quality gates.

- [X] T039 [P] Verify `reality-check ingest` does not import HTTP, WebSocket, MCP, Skills, or LLM modules at startup and verify backward compatibility of `GET /api/knowledge-graph` and `POST /api/requirement-assessment` alongside `/api/ws/chat`, `POST /mcp`, and `GET /` in `tests/integration/api/test_cli_serve.py` and `tests/integration/api/test_http_server.py`
- [X] T040 Run all quality, architecture, coverage, security audit, and mutation-testing verification gates (`uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run lint-imports`, `uv run vulture`, `uv run pylint --disable=all --enable=duplicate-code src`, `uv run pytest`, `uv audit --frozen --preview-features audit-command`, `uv run mutmut run`) and validate scenarios from `specs/003-agentic-harness/quickstart.md`, fixing any issues without modifying protected paths

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — starts immediately.
- **Phase 2 (Foundational)**: Depends on Phase 1 — BLOCKS all user stories (`T002`–`T006`).
- **Phase 3 (US2 — Knowledge Graph MCP Server, P1)**: Depends on Phase 2 — exposes `POST /mcp` and `InProcessKnowledgeGraphMcpClient` needed by US1.
- **Phase 4 (US1 — WebSocket Chat `/api/ws/chat`, P1)**: Depends on Phase 3 (`KnowledgeGraphMcpService` & `InProcessKnowledgeGraphMcpClient`) — delivers the core streaming chat MVP.
- **Phase 5 (US3 — Basic Streaming HTML Interface, P1)**: Depends on Phase 3 (`http_server.py` `content_type` support) and integrates with Phase 4 (`/api/ws/chat`).
- **Phase 6 (US4 — Agent Skills, P2)**: Depends on Phase 4 (`AgentChatService`) — adds optional read-only progressive disclosure skills.
- **Phase 7 (US5 — External MCP Servers, P2)**: Depends on Phase 2 (`domain/mcp.py`, `McpServerClient`) and Phase 6 (`cli.py`/`wiring.py` serve option updates).
- **Phase 8 (Polish & Verification)**: Depends on all desired user stories being complete.

### User Story Independence & Testability

- **US2 (P1)**: Independently testable immediately after Phase 3 via `POST /mcp` JSON-RPC 2.0 requests against a local database.
- **US1 (P1)**: Independently testable after Phase 4 via loopback RFC 6455 WebSocket client on `/api/ws/chat`.
- **US3 (P1)**: Independently testable after Phase 5 via `GET /` and `GET /chat` + live `/api/ws/chat` interaction.
- **US4 (P2)**: Independently testable after Phase 6 via temporary `--skills-dir` fixtures and `activate_skill` / `read_skill_resource`.
- **US5 (P2)**: Independently testable after Phase 7 via `--mcp-config` pointing at a local mock Streamable HTTP MCP server.

### Parallel Opportunities

- **Phase 2**: `T002`, `T003`, and `T004` modify disjoint files and can execute in parallel; `T006` can run alongside `T005`.
- **Phase 3 (US2)**: `T010` and `T011` test suites can be written and run in parallel once `T007`/`T009` finish.
- **Phase 4 (US1)**: `T015` (`chat_adapter.py`) and `T016` (`chat_serializers.py`) can run in parallel after `T012`/`T013`; `T019`, `T020`, `T021` test suites can run in parallel.
- **Phase 6 (US4)**: `T028` (`filesystem_loader.py`) and `T031` (`test_skills.py`) can run in parallel after `T026`/`T027`; `T031`, `T032`, `T033` test suites are parallelizable.
- **Phase 7 (US5)**: `T034` (`config_loader.py`) is independent of US4; `T037` and `T038` test suites can run in parallel after `T036`.

---

## Parallel Example: User Story 1 (Phase 4)

```bash
# After T012 & T013 complete, implement adapter and serializers in parallel:
Task T015: "Implement OpenAICompatibleChatAdapter in src/reality_check/infrastructure/local_llm/chat_adapter.py"
Task T016: "Implement /api/ws/chat v1.0 serializers in src/reality_check/api/chat_serializers.py"

# Run unit and adapter test suites in parallel:
Task T019: "Write offline unit tests in tests/unit/domain/test_chat.py"
Task T020: "Write offline unit tests in tests/unit/application/test_agent_service.py"
Task T021: "Write offline integration tests in tests/integration/infrastructure/test_chat_adapter.py"
```

---

## Implementation Strategy

### MVP First (P1 Core: Phases 1–5)

1. Complete **Phase 1 (Setup)** + **Phase 2 (Foundational)** -> shared projections, MCP domain models, read-only ports, and SSE client helper ready.
2. Complete **Phase 3 (US2)** -> verify `POST /mcp` read-only Knowledge Graph MCP server independently.
3. Complete **Phase 4 (US1)** -> verify `/api/ws/chat` streaming multi-turn agentic chat with `graph_evidence` independently.
4. Complete **Phase 5 (US3)** -> verify basic streaming HTML interface at `GET /` and `GET /chat`.
5. **STOP and VALIDATE**: Full P1 end-to-end streaming chat + Knowledge Graph MCP + HTML UI works cleanly.

### Incremental P2 Extensions (Phases 6–8)

6. Complete **Phase 6 (US4)** -> add `agentskills` read-only progressive disclosure (`--skills-dir`).
7. Complete **Phase 7 (US5)** -> add external Streamable HTTP MCP server support (`--mcp-config`).
8. Complete **Phase 8 (Polish)** -> run full offline quality, coverage, audit, and mutation-testing verification gate.

---

## Notes

- Zero new external dependencies (`pyproject.toml` and `uv.lock` remain untouched).
- Protected paths (`uv.lock`, `.github/workflows/`, `[tool.importlinter]`/`[tool.mypy]` in `pyproject.toml`, `tests/architecture/`) MUST NOT be edited.
- Keep all functions within Ruff limits (`C901 <= 10`, `max-args <= 5`, `max-branches <= 12`, `max-statements <= 50`) and zero duplicated blocks (`pylint` R0801 `< 6` lines).
- Every task follows the exact `- [ ] TXXX [P?] [USN?] Description with file path` format and explicitly cites constrained `Entity.field` definitions from `specs/003-agentic-harness/data-model.md`.
