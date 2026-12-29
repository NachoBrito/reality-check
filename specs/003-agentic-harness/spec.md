# Feature Specification: Basic Agentic Harness

**Feature Branch**: `003-agentic-harness`

**Created**: 2026-12-29

**Status**: Draft

**Input**: User description: "Build the basic agentic harness for the Reality Check project. Scope and requirements: 1. Add a new websocket endpoint /api/ws/chat that allows users to chat with the knowledge graph. 2. Add support for skills following the https://github.com/agentskills/agentskills format. 3. Add support for MCP servers following the https://github.com/modelcontextprotocol/modelcontextprotocol format. 4. Expose the knowledge graph as an MCP server, with tools the agent can use to understand the underlying system. 5. Generate a basic HTML interface to interact with the agent. Start simple: send a message and get a response. Show the response as streaming text."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Chat with the Knowledge Graph via WebSocket (Priority: P1)

A product manager, analyst, or engineer connects to the `/api/ws/chat` WebSocket endpoint to ask natural-language questions about the organization's system (such as domain entities, informal terminology aliases, business rules, services, API endpoints, data schemas, UI components, and cross-layer relationships). For each user message, the agent autonomously invokes knowledge graph tools (and any relevant skills or connected external tools) within explicit execution bounds, streams the assistant's text response incrementally as chunks arrive, and concludes the turn with structured provenance listing the graph nodes and edges consulted. Within a single WebSocket connection, the user can ask follow-up questions that build on earlier turns in the conversation.

**Why this priority**: Real-time conversational exploration over the knowledge graph is the primary capability of the agentic harness, turning static graph snapshots into an interactive assistant grounded in the organization's real domain and technical architecture.

**Independent Test**: Can be fully tested by starting the server against a populated local knowledge graph, opening a WebSocket connection to `/api/ws/chat`, sending an initial question about a domain term or service followed by a contextual follow-up question, and verifying that incremental text stream events arrive in order, end with a completion event containing graph provenance IDs, and accurately reflect the loaded knowledge graph.

**Acceptance Scenarios**:

1. **Given** a running server pointed at a populated local knowledge graph, **When** a client connects to `/api/ws/chat` and sends a valid user chat message asking about a domain concept, endpoint, or business rule, **Then** the agent queries the knowledge graph through its MCP tools, streams assistant response text incrementally across one or more chunk events, and emits a final turn-complete event containing the consulted `graph_evidence` (`node_ids` and `edge_ids`).
2. **Given** an active `/api/ws/chat` session where the user has already received an answer about a domain entity (e.g., `Cart`), **When** the user sends a follow-up message referencing the prior answer (e.g., "Which endpoints modify it and are any deprecated?"), **Then** the agent retains bounded in-memory conversation context for that connection, retrieves the relevant connected endpoints, and streams a grounded answer identifying active and deprecated endpoints.
3. **Given** an active `/api/ws/chat` session, **When** a client sends an empty message, malformed JSON, or an unsupported message payload, **Then** the server emits a structured error event identifying the validation problem without terminating the server or calling the language model, leaving the session ready for valid messages.

---

### User Story 2 - Expose the Knowledge Graph as an MCP Server (Priority: P1)

The Reality Check agent—and external Model Context Protocol (MCP) clients—can connect to a Knowledge Graph MCP server that exposes read-only tools for understanding the underlying system stored in the local knowledge graph. Through standard MCP tool discovery and invocation, an agent can inspect the high-level catalog summary, search for nodes across both domain and technical planes, resolve informal term aliases to canonical domain entities, inspect full properties of a specific node, and traverse bounded multi-hop neighborhoods around seed nodes while preserving deprecation status and cross-layer verification provenance.

**Why this priority**: Exposing the knowledge graph through the standard MCP tool interface decouples the agent harness from storage internals, ensures the chat agent inspects the graph through verifiable structured tools, and makes the knowledge graph directly reusable by external MCP-compatible clients.

**Independent Test**: Can be fully tested by connecting an MCP test client to the Knowledge Graph MCP server pointed at a populated local database, calling standard MCP tool discovery (`tools/list`) to verify typed input schemas and descriptions, invoking each read-only graph tool (`tools/call`), and verifying deterministic, provenance-preserving results with zero mutations to the database.

**Acceptance Scenarios**:

1. **Given** a Knowledge Graph MCP server pointed at a populated local database, **When** an MCP client completes initialization and requests the tool catalog, **Then** the server advertises read-only system-understanding tools with clear names, descriptions, and typed input parameter schemas covering graph overview, node search, alias resolution, node inspection, and bounded neighborhood traversal.
2. **Given** a populated knowledge graph containing domain entities, term aliases, business rules, services, active and deprecated endpoints, schemas, and verified/unverified cross-layer edges, **When** an MCP client invokes search, alias resolution, node inspection, or bounded neighborhood traversal tools, **Then** each tool returns deterministic structured results preserving node `status` (including `deprecated`), omitting raw embedding vectors, and distinguishing verified (`verified: true`) from inferred (`verified: false`, `confidence`) cross-layer edges.
3. **Given** a Knowledge Graph MCP server pointed at a valid database, **When** an MCP client passes invalid tool arguments (e.g., unknown node ID format, out-of-range hop depth, or missing required parameters), **Then** the server returns a structured MCP error response without crashing or modifying graph data.

---

### User Story 3 - Interact Through a Basic Streaming HTML Interface (Priority: P1)

A user opens the Reality Check web server in a standard web browser and sees a clean, minimal HTML chat page. The user types a question into a message input, submits it, and watches the agent's response appear progressively in real time as streaming text over `/api/ws/chat`. The page clearly displays the conversation history for the current browser session, indicates connection and streaming status, and surfaces readable error messages if the connection drops or a turn fails.

**Why this priority**: The basic HTML interface provides immediate, zero-setup human usability for testing and demonstrating the streaming agentic chat experience without requiring external clients or frontend build tooling.

**Independent Test**: Can be fully tested by opening the served HTML page in a browser (or verifying the served HTML/client behavior against a live `/api/ws/chat` server), submitting a message, and confirming that the sent message appears in the transcript, the agent's reply renders incrementally as streaming text arrives, and the input re-enables upon completion.

**Acceptance Scenarios**:

1. **Given** a running server, **When** a user requests the chat interface URL in a browser, **Then** the server returns a self-contained HTML page with a message transcript area, a text input field, a send control, and connection status indicator—requiring no external frontend build step or third-party CDN assets to function.
2. **Given** an open chat interface connected to `/api/ws/chat`, **When** the user enters a message and submits it, **Then** the user message is appended to the conversation view, the interface disables duplicate concurrent submissions while streaming, and assistant text chunks are appended incrementally to the current response bubble as they arrive until the turn completes.
3. **Given** an open chat interface where the WebSocket connection fails, disconnects, or receives an error event from the server, **When** the error occurs, **Then** the interface displays a clear, non-destructive error status in the UI and allows the user to reconnect or send another message once connected.

---

### User Story 4 - Discover and Use Agent Skills (`agentskills` Format) (Priority: P2)

A team packages reusable domain workflows or analytical instructions as skill directories following the open Agent Skills specification (`https://github.com/agentskills/agentskills`), each containing a `SKILL.md` file with required YAML frontmatter (`name` and `description`) and Markdown procedural instructions, plus optional read-only `references/` and `assets/` files. When the server starts with a configured skills directory, the harness discovers and validates available skills, exposes only lightweight skill catalog metadata (`name` and `description`) in the agent's initial context, and lets the agent activate a skill on demand to load its full instructions and read bundled reference or asset files when relevant to a user's question (without executing any bundled scripts).

**Why this priority**: Standards-compliant skill support makes the agent extensible for domain-specific Reality Check workflows (such as requirement review checklists or architecture impact analysis) without hardcoding instructions into core code or bloating every prompt with unused text.

**Independent Test**: Can be fully tested by placing two valid Agent Skills directories (one including a file under `references/`, plus one malformed skill directory) in a configured skills path, starting the harness, verifying that valid skills are indexed with their `name` and `description` while the malformed skill emits a structured warning without failing valid skills, and confirming that asking a matching question causes the agent to activate the skill, read its bundled reference file on demand, and follow its loaded instructions.

**Acceptance Scenarios**:

1. **Given** a configured skills directory containing one or more valid Agent Skills folders (`<skill-name>/SKILL.md` with compliant `name`, `description`, and optional `license`, `compatibility`, `metadata`, and `allowed-tools` frontmatter), **When** the agent harness initializes a chat session, **Then** the agent's initial system context includes the lightweight catalog of discovered skill names and descriptions without preloading every skill's full Markdown body or bundled resources.
2. **Given** a chat request that matches a discovered skill's description, **When** the agent activates that skill and requests a bundled file under `references/` or `assets/`, **Then** the harness loads the full `SKILL.md` instructions and serves the requested read-only bundled file within that skill's root directory while blocking any attempt to execute bundled `scripts/` or access files outside the skill root.
3. **Given** a configured skills directory containing an invalid skill (e.g., missing `SKILL.md`, invalid YAML frontmatter, `name` violating lowercase alphanumeric/hyphen rules or not matching the parent directory name, or missing/oversized `description`), **When** the harness scans skills, **Then** it logs a structured validation diagnostic identifying the offending skill path and reason, skips the invalid skill, and continues loading all valid skills.

---

### User Story 5 - Connect External MCP Servers (`modelcontextprotocol` Format) (Priority: P2)

An operator configures one or more external Model Context Protocol servers alongside the built-in Knowledge Graph MCP server using a standard MCP server configuration file. At runtime, the agent harness connects to the configured MCP servers, discovers their advertised tools, exposes them alongside the knowledge graph tools with collision-safe naming, and routes agent tool calls to the appropriate server with bounded timeouts and fault isolation.

**Why this priority**: Supporting arbitrary standard MCP servers turns the Reality Check harness into a genuine extensible agent platform capable of integrating external enterprise tools alongside the local knowledge graph.

**Independent Test**: Can be fully tested by configuring a local mock external MCP server exposing a custom tool, starting the harness with that MCP configuration, sending a chat message over `/api/ws/chat` that requires calling both a knowledge graph tool and the external MCP tool, and verifying that both tool calls execute and inform the streamed response.

**Acceptance Scenarios**:

1. **Given** an MCP configuration file defining one or more external MCP servers, **When** the harness starts, **Then** it validates the configuration, connects to each configured server, discovers its tools, and makes those tools available to the chat agent alongside the built-in Knowledge Graph MCP tools.
2. **Given** two connected MCP servers that advertise tools with the same raw tool name, **When** the harness builds the agent's tool registry, **Then** tool names are deterministically namespaced or disambiguated by server identifier so tool invocations always route unambiguously to the intended server.
3. **Given** a configured external MCP server that is unreachable, fails during startup, times out, or returns an execution error during a chat turn, **When** a user chats with the agent, **Then** the harness logs structured diagnostics, returns a bounded tool-error result to the agent, and keeps the chat session and built-in Knowledge Graph MCP tools operational.

---

### Edge Cases

- **Client disconnects mid-stream**: What happens when a browser or WebSocket client closes the connection while the agent is executing tools or streaming tokens? The server MUST stop streaming cleanly, cancel or abandon the in-flight turn without crashing, and release per-connection resources without affecting other connections or existing REST endpoints.
- **Concurrent messages on the same WebSocket connection**: What happens if a client sends a second chat message on `/api/ws/chat` while the previous turn is still streaming? The server MUST reject the overlapping message with a structured busy/conflict error event (or prevent interleaved output) so streamed chunks from different turns never corrupt each other.
- **Runaway agentic tool loop or hung external dependency**: What happens when the language model repeatedly requests tools or an external MCP server or LLM hangs? The harness MUST enforce explicit upper bounds on maximum tool-calling steps per turn, per-tool execution timeout, overall turn timeout, and conversation history length, ending the turn with a clear error/limit event rather than running indefinitely.
- **Empty knowledge graph or ungrounded questions**: What happens when a user asks about a concept that does not exist in the local knowledge graph (or when the graph is empty)? Knowledge Graph MCP tools MUST return valid empty results, and the agent MUST report the absence of matching graph evidence rather than fabricating entities, endpoints, or rules.
- **Path traversal or out-of-scope file access in skills**: What happens if a skill activation or resource request attempts to reference paths outside the skill's directory (e.g., `../` or symlinks escaping the skill root)? The harness MUST reject any path outside the skill's resolved root directory with a structured validation error.
- **Oversized tool outputs or large graph neighborhoods**: What happens when a knowledge graph traversal or external MCP tool returns a very large payload? Both the Knowledge Graph MCP tools and the agent harness MUST enforce explicit result size bounds (maximum nodes, edges, and serialized tool output size) with truncation flags so the language model context window cannot overflow.
- **Backward compatibility with existing REST endpoints**: What happens to `GET /api/knowledge-graph` and `POST /api/requirement-assessment` when the server is upgraded to host `/api/ws/chat` and the basic HTML interface? Both existing REST endpoints MUST continue functioning identically with zero breaking contract changes.

## Requirements *(mandatory)*

### Functional Requirements

#### WebSocket Chat Endpoint (`/api/ws/chat`)

- **FR-001**: System MUST expose a WebSocket endpoint at `/api/ws/chat` on the Reality Check web server (coexisting cleanly with existing `GET /api/knowledge-graph` and `POST /api/requirement-assessment` endpoints) that accepts interactive chat messages and streams agent responses grounded in the local knowledge graph.
- **FR-002**: `/api/ws/chat` MUST enforce an explicit, typed, schema-versioned JSON message protocol for both client-to-server messages (e.g., sending a user chat message) and server-to-client events covering incremental assistant text chunks (`delta`), turn completion (`done`, including deterministically sorted `graph_evidence` `node_ids` and `edge_ids`), and structured errors (`error` with error code and diagnostic message).
- **FR-003**: `/api/ws/chat` MUST stream assistant response text incrementally as chunks are produced by the language model rather than buffering the entire final answer before transmitting.
- **FR-004**: `/api/ws/chat` MUST maintain bounded, in-memory multi-turn conversation history for the lifetime of each WebSocket connection so follow-up questions preserve prior conversational context without unbounded memory or prompt-context growth.
- **FR-005**: `/api/ws/chat` MUST validate all incoming client frames (valid JSON, required fields, non-empty message content, maximum message size) before invoking the agent loop, returning a structured error event on invalid input without terminating the server.
- **FR-006**: `/api/ws/chat` MUST prevent overlapping concurrent turns on the same WebSocket connection and handle abrupt client disconnects cleanly without resource leaks or unhandled server errors.

#### Knowledge Graph MCP Server

- **FR-007**: System MUST expose the local knowledge graph as a standards-compliant Model Context Protocol (MCP) server following `https://github.com/modelcontextprotocol/modelcontextprotocol` (JSON-RPC 2.0 lifecycle initialization, `tools/list`, and `tools/call`).
- **FR-008**: The Knowledge Graph MCP server MUST expose strictly read-only, deterministic tools enabling an agent to understand the underlying system, including at minimum:
  - **Graph overview / summary**: returns aggregate counts by node type, edge type, semantic plane (`domain` vs. `technical`), and cross-layer verification status so the agent can orient itself in an unfamiliar graph.
  - **Search nodes**: searches nodes across domain and technical planes by text query (combining deterministic lexical/alias matching with optional vector similarity when embeddings are configured), with optional node-type and deprecation filters and a bounded result limit.
  - **Resolve term alias**: resolves an informal business term (with optional context) to its canonical `DomainEntity` and alias metadata.
  - **Get node details**: retrieves a single node's full typed properties, plane, label, deprecation `status`, and immediate relationship summary by node ID (omitting raw embedding vectors).
  - **Traverse neighborhood**: performs bounded multi-hop graph traversal from one or more seed node IDs with optional edge-type, traversal-direction, verified-only, and include-deprecated filters, returning bounded nodes, edges (preserving `verified` and `confidence`), and sorted provenance IDs.
- **FR-009**: Every Knowledge Graph MCP tool MUST open and query the local database in read-only mode, enforce explicit upper bounds on traversal depth and result counts, return deterministic ordering for identical inputs, and never mutate graph state.
- **FR-010**: System MUST use the MCP **Streamable HTTP** transport exclusively for both server exposure and external MCP client connections:
  - Expose the Knowledge Graph MCP server as a Streamable HTTP endpoint hosted on the Reality Check web server (e.g., `/mcp`), sharing the server's single-process read-only knowledge graph handle so both internal chat turns and external HTTP MCP clients can discover and invoke knowledge graph tools without spawning child subprocesses.
  - Connect to configured external MCP servers exclusively over Streamable HTTP (rejecting unsupported transport configurations such as `stdio` subprocess entries with clear startup validation diagnostics).

#### External MCP Server Support

- **FR-011**: System MUST allow configuring zero or more external MCP servers following the Model Context Protocol specification (e.g., via an optional server configuration file parameter at startup) in addition to the automatically available Knowledge Graph MCP server.
- **FR-012**: System MUST validate external MCP server configuration at startup, discover advertised tools from each connected server, disambiguate duplicate tool names across servers deterministically, and expose discovered tools to the chat agent.
- **FR-013**: System MUST isolate external MCP server failures with explicit connection and tool-call timeouts so an unavailable, slow, or failing external MCP server degrades gracefully (logging structured diagnostics and returning a bounded tool error to the agent) without crashing the server or disabling the Knowledge Graph MCP tools.

#### Agent Skills Support (`agentskills` Format)

- **FR-014**: System MUST support discovering and loading Agent Skills formatted according to `https://github.com/agentskills/agentskills`, configured via an optional skills directory parameter (defaulting cleanly to no skills loaded when unconfigured or empty).
- **FR-015**: System MUST parse and validate each skill directory's `SKILL.md` YAML frontmatter against the Agent Skills specification:
  - Required `name`: 1–64 characters, lowercase alphanumeric (`a-z`, `0-9`) and single hyphens (`-`), no leading/trailing/consecutive hyphens, matching the parent skill directory name.
  - Required `description`: non-empty, 1–1024 characters.
  - Optional metadata fields: `license`, `compatibility` (up to 500 characters), `metadata` (string-to-string mapping), and `allowed-tools`.
  Malformed or non-compliant skills MUST be skipped with structured validation warnings rather than crashing valid skills.
- **FR-016**: System MUST implement **read-only progressive disclosure** for discovered skills:
  - **Discovery**: Inject only validated skill `name` and `description` summaries into the agent's initial context.
  - **Activation**: Provide an agent capability to load a skill's full `SKILL.md` Markdown instructions on demand when relevant to the user's request.
  - **Bundled resources (read-only)**: Provide a bounded, read-only agent capability to read text/reference files bundled under a skill's `references/` and `assets/` subdirectories when referenced by an activated skill; executing bundled `scripts/` MUST NOT be supported or permitted.
- **FR-017**: System MUST confine all skill file access strictly within each skill's resolved directory boundary, blocking path traversal (`..`) and symlinks escaping the skill root.

#### Basic Streaming HTML Interface

- **FR-018**: System MUST serve a basic, self-contained HTML chat interface directly from the Reality Check web server (e.g., at `/` or `/chat`) with zero external frontend runtime, package manager, or build toolchain required.
- **FR-019**: The HTML interface MUST allow a user to compose and send a message over `/api/ws/chat`, display the ongoing conversation transcript (distinguishing user and assistant messages), and render each assistant response incrementally as streaming text arrives.
- **FR-020**: The HTML interface MUST display clear connection, streaming-in-progress, and error states, prevent overlapping message submissions while a turn is streaming, and escape untrusted text safely to prevent HTML/script injection.

#### Safety Bounds & Observability

- **FR-021**: The agentic chat loop MUST enforce explicit, configurable upper bounds on maximum reasoning/tool-calling steps per turn, per-tool timeout, overall turn timeout, maximum tool output size, and maximum conversation history retained in context.
- **FR-022**: All knowledge graph access across `/api/ws/chat`, the Knowledge Graph MCP server, and existing REST endpoints MUST remain strictly read-only.
- **FR-023**: System MUST emit structured diagnostic logs to standard error covering server startup (configured database path, skills count, connected MCP servers), WebSocket session lifecycle, per-turn agent execution (`request_id`, session ID, activated skills, invoked MCP tools, retrieved graph evidence IDs, step count, latency, and error codes), and MCP server tool invocations.

### Key Entities *(include if feature involves data)*

- **ChatSession**: An active WebSocket conversation state holding a unique session identifier, bounded ordered list of prior conversation turns, and active turn status (idle vs. streaming).
- **ChatEvent**: A schema-versioned message exchanged over `/api/ws/chat` representing either a user prompt submission or a server-emitted stream event (text delta, completion with graph evidence, or structured error).
- **AgentSkill**: A validated Agent Skills definition discovered from a skill directory, consisting of immutable metadata (`name`, `description`, optional `license`, `compatibility`, `metadata`, `allowed_tools`, resolved root location) and on-demand Markdown instruction content.
- **McpServerConfig**: A typed configuration record describing an external Streamable HTTP MCP server identifier, endpoint URL, optional HTTP headers, and bounded timeout settings.
- **McpToolDefinition & McpToolCallResult**: Typed representations of an advertised MCP tool (server ID, canonical/namespaced tool name, description, input schema) and the bounded, structured outcome of invoking it (content payload, error flag, and any extracted graph evidence IDs).
- **AgentTurnOutcome**: The completed result of a single chat turn, capturing the accumulated response text, tools invoked, skills activated, deterministically sorted `graph_evidence` (`node_ids` and `edge_ids`), step count, and completion or limit-reached status.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Users can open the basic HTML chat interface, send a question about the loaded knowledge graph, and see the first streamed text chunk appear as soon as the model begins generating, with 100% of streamed chunks concatenated in order matching the final assistant response.
- **SC-002**: 100% of valid chat turns that consult the local knowledge graph return deterministically sorted graph evidence identifiers (`node_ids` and `edge_ids`) matching the exact nodes and edges retrieved via Knowledge Graph MCP tools, with 0 mutations to the local knowledge graph.
- **SC-003**: External MCP clients can connect to the Knowledge Graph MCP server, discover 100% of the advertised read-only system-understanding tools, and execute identical tool queries with 100% deterministic, repeatable results on an unchanged database.
- **SC-004**: 100% of compliant Agent Skills placed in the configured skills directory are discovered with lightweight metadata at startup and load full instructions only when activated, while 100% of malformed skills or path-traversal attempts are rejected with structured diagnostics without breaking valid skills.
- **SC-005**: When an external MCP server is configured alongside the built-in Knowledge Graph MCP server, the agent discovers and invokes tools from both servers within a single chat session; when an external MCP server is unreachable or fails, 100% of Knowledge Graph-only chat queries continue succeeding without server crashes.
- **SC-006**: 100% of runaway tool loops, oversized payloads, invalid WebSocket frames, or timed-out model/tool calls terminate cleanly within configured bounds and emit structured error events without crashing the server or degrading existing `GET /api/knowledge-graph` and `POST /api/requirement-assessment` endpoints.

## Assumptions

- **Single-User Local Execution**: Consistent with the existing Reality Check harness, this basic agentic harness targets local workstation usage with no authentication, user accounts, multi-tenant isolation, or persistent cross-restart chat history database.
- **MCP Transport & Primitives Scope**: Both the built-in Knowledge Graph MCP server and external MCP server integrations use MCP **Streamable HTTP** exclusively (no `stdio` subprocess spawning), keeping execution single-process and local-first. Support focuses on MCP **Tools** (`tools/list`, `tools/call`) and required lifecycle initialization; MCP Resources and Prompts are out of scope for this basic harness.
- **Agent Skills Execution Policy**: Skills follow read-only progressive disclosure (metadata discovery, on-demand `SKILL.md` activation, and read-only access to bundled `references/` and `assets/` files with bounded file sizes). Execution of bundled `scripts/` is explicitly out of scope to preserve local safety and sandboxing.
- **Language Model Compatibility**: The agent harness reuses the project's configurable OpenAI-compatible local/remote language model endpoint settings, requiring a model endpoint that supports streaming responses and tool calling.
- **HTML Interface Minimalism**: The basic HTML interface intentionally starts simple (send a message, receive streaming text, view conversation history and basic status/errors) served directly by the Reality Check web server without introducing Node.js, npm, or a frontend build pipeline.
- **Read-Only Knowledge Graph**: All Knowledge Graph MCP tools are read-only by default; mutating or authoring the knowledge graph via chat or MCP is out of scope.
- **No Pre-Bundled Domain Skills Required**: The harness provides full support for loading user-supplied Agent Skills from a configured directory; shipping opinionated production skill packs is out of scope for the basic harness (only minimal test/example fixtures for verification).
