# Data Model: Basic Agentic Harness

**Feature**: `003-agentic-harness` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

All domain types below reside under `src/reality_check/domain/`, use `@dataclass(frozen=True, slots=True)`, import exclusively from `reality_check.domain` and the pure stdlib allowlist (`tests/architecture/test_architecture.py`), and contain zero `dict[str, Any]` or external SDK types.

---

## 1. Agentic Chat & Streaming Domain (`src/reality_check/domain/chat.py`)

### Constants & Bounds

| Constant | Default | Purpose |
| --- | --- | --- |
| `CHAT_PROTOCOL_SCHEMA_VERSION` | `"1.0"` | Durable schema version for `/api/ws/chat` JSON messages |
| `MAX_WS_MESSAGE_BYTES` | `65_536` | Max incoming WebSocket text frame size (64 KiB) |
| `MAX_USER_MESSAGE_CHARS` | `8_000` | Max validated user chat prompt length |
| `MAX_TURN_ID_CHARS` | `128` | Max validated client-supplied `turn_id` length |
| `DEFAULT_MAX_AGENT_STEPS` | `8` | Max LLM/tool reasoning iterations per chat turn |
| `MAX_AGENT_STEPS_CEILING` | `20` | Hard upper cap on configurable steps |
| `DEFAULT_PER_TOOL_TIMEOUT_SECONDS` | `30.0` | Default per-tool execution timeout |
| `DEFAULT_TURN_TIMEOUT_SECONDS` | `120.0` | Default overall turn timeout |
| `DEFAULT_MAX_TOOL_OUTPUT_CHARS` | `16_000` | Max serialized characters returned from a single tool call |
| `DEFAULT_MAX_HISTORY_MESSAGES` | `20` | Max prior conversation messages retained per WebSocket session |

### Enums

- **`ChatRole(StrEnum)`**: `"system"`, `"user"`, `"assistant"`, `"tool"`
- **`ChatErrorCode(StrEnum)`**:
  - `"INVALID_MESSAGE"` — Malformed JSON, unknown message type, empty content, or oversized message
  - `"TURN_IN_PROGRESS"` — Client sent a second `chat` message while a turn is currently streaming
  - `"MAX_STEPS_EXCEEDED"` — Agent loop reached `max_steps` without producing a final text answer
  - `"TURN_TIMEOUT"` — Overall turn timeout exceeded
  - `"LLM_UNAVAILABLE"` — Language model endpoint unreachable or returned HTTP/network error
  - `"LLM_TIMEOUT"` — Language model request timed out
  - `"LLM_INVALID_RESPONSE"` — Language model returned malformed SSE/JSON payload
  - `"INTERNAL_ERROR"` — Unexpected internal server failure

### Immutable Value Objects

#### `ChatToolCall`
Represents a single tool invocation requested by the language model during an agent step.
- `call_id: str` — Non-empty identifier matching tool response back to model call
- `tool_name: str` — Non-empty qualified tool name (MCP tool or built-in skill tool)
- `arguments_json: str` — Validated JSON object string (default `"{}"`)
- **Invariants**: `call_id.strip()` and `tool_name.strip()` must be non-empty.

#### `ChatMessage`
Represents one entry in a bounded conversation transcript.
- `role: ChatRole`
- `content: str` — Text content (may be empty only when `role == ASSISTANT` and `tool_calls` is non-empty)
- `tool_calls: tuple[ChatToolCall, ...] = ()` — Allowed only when `role == ASSISTANT`
- `tool_call_id: str | None = None` — Required non-empty when `role == TOOL`; `None` otherwise
- `tool_name: str | None = None` — Optional tool name annotation when `role == TOOL`
- **Invariants**:
  - `USER` and `SYSTEM` messages require non-empty `content.strip()` and empty `tool_calls` and `tool_call_id is None`.
  - `TOOL` messages require non-empty `tool_call_id` and empty `tool_calls`.
  - `ASSISTANT` messages require either non-empty `content.strip()` or non-empty `tool_calls`.

#### `UserChatPrompt`
Validated user turn input parsed at the `/api/ws/chat` boundary.
- `message: str` — Trimmed non-empty string, `len <= MAX_USER_MESSAGE_CHARS`
- `turn_id: str` — Non-empty unique turn identifier, `len <= MAX_TURN_ID_CHARS` (client-supplied or server-generated)

#### `AgentTurnBounds`
Explicit execution guardrails for the agentic chat loop (Constitution Principle 7 & FR-021).
- `max_steps: int = DEFAULT_MAX_AGENT_STEPS` — Must satisfy `1 <= max_steps <= MAX_AGENT_STEPS_CEILING`
- `per_tool_timeout_seconds: float = DEFAULT_PER_TOOL_TIMEOUT_SECONDS` — Finite, `> 0`
- `turn_timeout_seconds: float = DEFAULT_TURN_TIMEOUT_SECONDS` — Finite, `> 0`
- `max_tool_output_chars: int = DEFAULT_MAX_TOOL_OUTPUT_CHARS` — `>= 256`
- `max_history_messages: int = DEFAULT_MAX_HISTORY_MESSAGES` — `>= 2`

#### `AgentTurnOutcome`
Completed result of one `/api/ws/chat` turn.
- `turn_id: str` — Non-empty turn identifier
- `response_text: str` — Complete concatenated assistant text streamed during the turn
- `graph_evidence: GraphEvidence = GraphEvidence()` — Deterministically sorted union of all `node_ids` and `edge_ids` retrieved via Knowledge Graph MCP tools during the turn
- `invoked_tools: tuple[str, ...] = ()` — Ordered list of tool names executed during the turn
- `activated_skills: tuple[str, ...] = ()` — Deterministically sorted unique skill names activated during the turn
- `steps_used: int = 1` — `>= 0`
- `updated_history: tuple[ChatMessage, ...] = ()` — Bounded conversation history (`len <= max_history_messages`) ready for the next turn in the same WebSocket session

### Pure Domain Helpers (`domain/chat.py`)

- `trim_conversation_history(messages: tuple[ChatMessage, ...], max_messages: int) -> tuple[ChatMessage, ...]`: Keeps the most recent messages up to `max_messages` without stranding orphaned `TOOL` messages whose preceding `ASSISTANT` tool-call message was dropped.
- `merge_graph_evidence(items: tuple[GraphEvidence, ...]) -> GraphEvidence`: Computes deterministic sorted union of `node_ids` and `edge_ids`.
- `truncate_tool_output(text: str, max_chars: int) -> tuple[str, bool]`: Deterministically caps tool output length, appending `"\n...[truncated]"` and returning `(bounded_text, was_truncated)`.

### WebSocket Session State Transitions

```text
CONNECTING ──(valid RFC 6455 handshake on /api/ws/chat)──▶ IDLE
IDLE       ──(valid `chat` frame)────────────────────────▶ STREAMING
STREAMING  ──(text chunks emitted as `delta` frames)─────▶ STREAMING
STREAMING  ──(another `chat` frame received)─────────────▶ STREAMING (emits `error: TURN_IN_PROGRESS`)
STREAMING  ──(turn succeeds)─────────────────────────────▶ IDLE (emits `done` with `graph_evidence`, updates history)
STREAMING  ──(turn fails / limit / timeout)──────────────▶ IDLE (emits `error`, preserves pre-turn history)
IDLE | STREAMING ──(close frame / EOF / socket error)────▶ CLOSED (sets cancel_event, releases session state)
```

---

## 2. Model Context Protocol Domain (`src/reality_check/domain/mcp.py`)

### Constants & Bounds

| Constant | Default | Purpose |
| --- | --- | --- |
| `MCP_PROTOCOL_VERSION` | `"2025-03-26"` | MCP Streamable HTTP protocol version |
| `BUILTIN_KG_SERVER_ID` | `"knowledge_graph"` | Canonical server ID for built-in Knowledge Graph MCP server |
| `MAX_MCP_SEARCH_LIMIT` | `25` | Upper bound for `kg_search_nodes` results |
| `DEFAULT_MCP_SEARCH_LIMIT` | `10` | Default `kg_search_nodes` result count |
| `MAX_MCP_TRAVERSAL_SEEDS` | `8` | Max seed node IDs for `kg_traverse_neighborhood` |
| `MAX_MCP_TRAVERSAL_HOPS` | `3` | Max traversal depth for `kg_traverse_neighborhood` |
| `MAX_MCP_NODE_NEIGHBORS` | `40` | Max immediate incident edges returned by `kg_get_node` |

### Immutable Value Objects

#### `McpServerConfig`
Typed configuration for one external Streamable HTTP MCP server (FR-010, FR-011).
- `server_id: str` — Non-empty identifier (`^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$`), must not equal `BUILTIN_KG_SERVER_ID`
- `url: str` — Validated `http://` or `https://` URL
- `headers: tuple[tuple[str, str], ...] = ()` — Optional static HTTP headers (sorted by header name)
- `timeout_seconds: float = 30.0` — Finite, `> 0`

#### `McpToolDefinition`
Typed descriptor for any MCP tool (built-in Knowledge Graph or external Streamable HTTP server).
- `server_id: str` — Originating server identifier
- `raw_name: str` — Original tool name advertised by the MCP server
- `qualified_name: str` — Collision-free name exposed to the LLM (`^[a-zA-Z0-9_-]{1,64}$`)
- `description: str` — Human-readable tool description
- `input_schema_json: str` — Canonical JSON Schema object string for tool parameters

#### `McpToolCallResult`
Bounded, structured outcome of invoking an MCP tool or built-in skill tool.
- `call_id: str` — Correlating tool call ID
- `tool_name: str` — Invoked qualified tool name
- `content_text: str` — Serialized text payload passed back to the model
- `is_error: bool = False` — Whether execution failed
- `evidence: GraphEvidence = GraphEvidence()` — Graph provenance extracted deterministically from Knowledge Graph tools
- `truncated: bool = False` — Whether `content_text` was truncated to `max_tool_output_chars`

#### Knowledge Graph Tool Request & Response Value Objects
- **`GraphSearchRequest`**: `query: str` (non-empty, `<= 500` chars), `node_types: tuple[NodeType, ...] = ()`, `include_deprecated: bool = True`, `limit: int = DEFAULT_MCP_SEARCH_LIMIT` (`1..25`).
- **`GraphSearchHit`**: `node: SnapshotNode`, `score: float`, `match_source: str` (`"lexical"`, `"vector"`, or `"hybrid"`).
- **`GraphSearchResult`**: `hits: tuple[GraphSearchHit, ...]`, `evidence: GraphEvidence`, `total_candidates: int`.
- **`AliasResolveRequest`**: `term: str` (non-empty, `<= 200` chars), `context: str | None = None`.
- **`AliasResolveResult`**: `matches: tuple[AliasMatch, ...]`, `evidence: GraphEvidence`.
- **`NodeDetailRequest`**: `node_id: str` (non-empty).
- **`NodeDetailResult`**: `node: SnapshotNode`, `incident_edges: tuple[SnapshotEdge, ...]`, `neighbor_nodes: tuple[SnapshotNode, ...]`, `evidence: GraphEvidence`, `truncated: bool = False`.
- **`NeighborhoodRequest`**: `start_node_ids: tuple[str, ...]` (`1..8` non-empty IDs), `edge_types: tuple[EdgeType, ...] = ()`, `direction: TraversalDirection = TraversalDirection.BOTH`, `max_hops: int = 1` (`1..3`), `verified_only: bool = False`, `include_deprecated: bool = True`.
- **`NeighborhoodResult`**: `seed_node_ids: tuple[str, ...]`, `nodes: tuple[SnapshotNode, ...]`, `edges: tuple[SnapshotEdge, ...]`, `evidence: GraphEvidence`, `truncated: bool = False`.

### Pure Domain Helpers (`domain/mcp.py`)

- `resolve_qualified_tool_names(tools: tuple[McpToolDefinition, ...], reserved_names: frozenset[str] = frozenset()) -> tuple[McpToolDefinition, ...]`: Deterministically assigns unique LLM-safe `qualified_name` values (preserving `raw_name` when unambiguous and not reserved; disambiguating colliding tools as `<server_id>__<raw_name>`).

---

## 3. Agent Skills Domain (`src/reality_check/domain/skills.py`)

### Constants & Bounds

| Constant | Default | Purpose |
| --- | --- | --- |
| `SKILL_NAME_PATTERN` | `^[a-z0-9]+(?:-[a-z0-9]+)*$` | Agent Skills spec naming rule (lowercase alphanumeric + single hyphens) |
| `MAX_SKILL_NAME_LEN` | `64` | Agent Skills spec max `name` length |
| `MAX_SKILL_DESCRIPTION_LEN` | `1024` | Agent Skills spec max `description` length |
| `MAX_SKILL_COMPATIBILITY_LEN` | `500` | Agent Skills spec max `compatibility` length |
| `ALLOWED_SKILL_RESOURCE_DIRS` | `frozenset({"references", "assets"})` | Strictly read-only resource subdirectories (`scripts/` excluded) |
| `MAX_SKILL_RESOURCE_BYTES` | `65_536` | Max readable bundled resource file size (64 KiB) |

### Immutable Value Objects

#### `AgentSkillMetadata`
Lightweight discovery metadata injected into the agent's initial context (FR-015, FR-016).
- `name: str` — Validated against `SKILL_NAME_PATTERN`, `1..64` chars, must match parent directory name
- `description: str` — Non-empty, `1..1024` chars
- `license: str | None = None`
- `compatibility: str | None = None` — If present, `<= 500` chars
- `metadata: tuple[tuple[str, str], ...] = ()` — Sorted string-to-string key/value pairs
- `allowed_tools: tuple[str, ...] = ()` — Parsed space-delimited tool identifiers

#### `AgentSkillDocument`
Full activated skill returned on demand via `activate_skill(name)`.
- `metadata: AgentSkillMetadata`
- `instructions: str` — Markdown body from `SKILL.md` (stripped of frontmatter)
- `available_resources: tuple[str, ...] = ()` — Sorted relative POSIX paths under `references/` and `assets/` only (never `scripts/`)

#### `SkillResourceContent`
Read-only bundled file returned on demand via `read_skill_resource(skill_name, relative_path)`.
- `skill_name: str`
- `relative_path: str` — Normalized POSIX relative path validated under `references/` or `assets/`
- `content: str` — UTF-8 text content (`<= MAX_SKILL_RESOURCE_BYTES`)

#### `SkillDiscoveryWarning`
Structured validation diagnostic emitted when a skill directory is malformed (FR-015).
- `skill_dir: str`
- `reason: str`

### Pure Domain Helpers (`domain/skills.py`)

- `validate_skill_name(name: str, directory_name: str) -> None`: Enforces `SKILL_NAME_PATTERN`, `1..64` length, and exact match with `directory_name`.
- `validate_skill_resource_path(relative_path: str) -> str`: Rejects empty paths, leading `/`, Windows backslashes, `.` or `..` segments, null bytes, `scripts/...`, or any top-level folder outside `ALLOWED_SKILL_RESOURCE_DIRS` (`references`, `assets`); returns normalized POSIX relative path.
- `format_skills_catalog_prompt(skills: tuple[AgentSkillMetadata, ...]) -> str`: Deterministic compact catalog section listing only `name` and `description` for progressive disclosure.
