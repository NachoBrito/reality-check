# Contract: CLI Serve Extensions & Application Ports

**Feature**: `003-agentic-harness`

---

## 1. CLI `serve` Extensions (`src/reality_check/api/cli.py`)

Extends the existing `reality-check serve` subcommand with only the two optional parameters requested by the specification (zero speculative extra flags):

```bash
reality-check serve \
  --db <path-to-db.lbdb> \
  [--host 127.0.0.1] \
  [--port 8000] \
  [--skills-dir <path-to-skills-dir>] \
  [--mcp-config <path-to-mcp-config.json>] \
  [--enable-embeddings] \
  [--provider-url http://localhost:8080] \
  [--embedding-url <url>] \
  [--llm-url <url>] \
  [--embedding-model default] \
  [--llm-model default] \
  [--provider-timeout 120.0]
```

### Startup Validation & Exit Codes

- `0` (`EXIT_SUCCESS`): Clean shutdown (e.g., `KeyboardInterrupt`).
- `2` (`EXIT_VALIDATION_ERROR`): Invalid CLI arguments, invalid `--mcp-config` JSON/schema (including unsupported `stdio` / `command` entries), or non-directory `--skills-dir`.
- `3` (`EXIT_RUNTIME_ERROR`): Missing/unreadable/corrupt `--db`, unreadable `--mcp-config` or `--skills-dir`, or port bind failure.
- **Lazy Import Discipline (Constitution Principle 6)**: `reality-check ingest` MUST continue to avoid importing HTTP, WebSocket, MCP, Skills, or LLM modules at startup.

### Structured Startup Log (`stderr`)

```text
INFO reality_check event=server_started db_path=... host=127.0.0.1 port=8000 llm_model=default embeddings_enabled=False skills_loaded=2 mcp_servers=1
```

---

## 2. Application Layer Protocols (`src/reality_check/application/ports.py`)

All new Protocols are defined strictly for active consumers in `application/` and pass only typed `domain/` value objects (zero `dict[str, Any]` or external SDK types).

### Extended `GraphReadRepository`

Add existing read-only method (already implemented on `LadybugGraphRepository`) so `KnowledgeGraphMcpService` stays strictly read-only:

```python
class GraphReadRepository(Protocol):
    def load_all_nodes_and_edges(
        self,
    ) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...]]: ...
    def get_node(self, node_id: str) -> GraphNode | None: ...
    def find_aliases(self, term: str, context: str | None = None) -> tuple[AliasMatch, ...]: ...
    def traverse(self, query: TraversalQuery) -> TraversalResult: ...
    def load_embeddings(
        self,
        node_types: tuple[NodeType, ...],
        include_deprecated: bool = False,
    ) -> tuple[StoredEmbedding, ...]: ...
```

### `AgentChatLlmProvider`

Streaming + tool-calling language model port implemented by `infrastructure/local_llm/chat_adapter.py`:

```python
@dataclass(frozen=True, slots=True)
class ChatModelTurnResult:
    """One streamed LLM step outcome: accumulated text plus any requested tool calls."""

    text: str
    tool_calls: tuple[ChatToolCall, ...] = ()
    finish_reason: str = "stop"


class AgentChatError(RuntimeError):
    """Typed application-layer error raised by chat LLM adapters or bounded agent loop guards."""

    def __init__(self, code: ChatErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


class AgentChatLlmProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def stream_completion(
        self,
        messages: tuple[ChatMessage, ...],
        tools: tuple[McpToolDefinition, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> ChatModelTurnResult: ...
```

### `McpServerClient`

Uniform MCP server port implemented by both:
- `InProcessKnowledgeGraphMcpClient` (backed by `KnowledgeGraphMcpService` — built-in `knowledge_graph` server)
- `StreamableHttpMcpClient` (`infrastructure/mcp/http_client.py` — external Streamable HTTP servers)

```python
class McpServerClient(Protocol):
    @property
    def server_id(self) -> str: ...

    def list_tools(self) -> tuple[McpToolDefinition, ...]: ...

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult: ...
```

### `SkillRepository`

Read-only Agent Skills port implemented by `infrastructure/skills/filesystem_loader.py`:

```python
class SkillRepository(Protocol):
    def list_skills(self) -> tuple[AgentSkillMetadata, ...]: ...

    def load_skill(self, name: str) -> AgentSkillDocument | None: ...

    def read_resource(self, skill_name: str, relative_path: str) -> SkillResourceContent: ...
```

---

## 3. Application Services (`src/reality_check/application/`)

1. **`KnowledgeGraphMcpService`** (`application/mcp_graph_service.py`):
   - Depends on `GraphReadRepository` and optional `EmbeddingProvider`.
   - Implements the 5 deterministic read-only Knowledge Graph tools (`get_overview`, `search_nodes`, `resolve_alias`, `get_node`, `traverse_neighborhood`), returns typed domain responses and `GraphEvidence`, and exposes tool catalog descriptors + JSON-argument dispatch used identically by `POST /mcp` and `InProcessKnowledgeGraphMcpClient`.
2. **`AgentChatService`** (`application/agent_service.py`):
   - Depends on `AgentChatLlmProvider`, `tuple[McpServerClient, ...]`, optional `SkillRepository`, and `AgentTurnBounds`.
   - Builds the unified collision-safe tool registry (Knowledge Graph MCP tools + external MCP tools + `activate_skill`/`read_skill_resource` when skills exist).
   - Executes `run_turn(prompt, history, on_text_delta, is_cancelled) -> AgentTurnOutcome`, enforcing `max_steps`, `per_tool_timeout_seconds`, `turn_timeout_seconds`, `max_tool_output_chars`, and `max_history_messages`, collecting deterministic `GraphEvidence` across all Knowledge Graph tool calls, and logging structured run diagnostics to `stderr`.
