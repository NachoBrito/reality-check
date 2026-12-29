# Internal Architecture Ports & Service Contracts

**Feature**: `002-graph-rag-harness` | **Spec**: [spec.md](../spec.md)

All ports live in `src/reality_check/application/ports.py` and follow Clean Architecture boundaries (`domain/` <- `application/` <- `api/` and `infrastructure/`, wired exclusively in `src/reality_check/wiring.py`).

---

## 1. Read-Only Graph Repository Port (`application/ports.py`)

```python
class GraphReadRepository(Protocol):
    """Read-only subset of knowledge-graph storage used by GraphRAG web services."""

    def load_all_nodes_and_edges(
        self,
    ) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...]]: ...

    def get_node(self, node_id: str) -> GraphNode | None: ...

    def traverse(self, query: TraversalQuery) -> TraversalResult: ...

    def load_embeddings(
        self,
        node_types: tuple[NodeType, ...],
        include_deprecated: bool = False,
    ) -> tuple[StoredEmbedding, ...]: ...
```

- `LadybugGraphRepository` satisfies `GraphReadRepository` structurally with zero inheritance and supports `LadybugGraphRepository(db_path=..., read_only=True)`.
- `KnowledgeGraphSnapshotService` and `RequirementAssessmentService` accept ONLY `GraphReadRepository`, statically preventing any write calls.

---

## 2. Requirement Assessment LLM Port (`application/ports.py`)

```python
class AssessmentProviderErrorCode(StrEnum):
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_INVALID_RESPONSE = "LLM_INVALID_RESPONSE"


class AssessmentProviderError(RuntimeError):
    """Typed application-layer error raised by LLM/embedding boundary adapters."""

    def __init__(self, code: AssessmentProviderErrorCode, message: str) -> None: ...


class RequirementAssessmentLlmProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def assess_requirement(
        self,
        requirement: RequirementInput,
        graph_context: RetrievedGraphContext | None,
    ) -> LlmAssessmentDraft: ...
```

- When `use_rag=False`, `graph_context` is `None`.
- When `use_rag=True`, `graph_context` is a `RetrievedGraphContext` (possibly empty when no graph nodes match).
- `OpenAICompatibleAssessmentAdapter` (`infrastructure/local_llm/assessment_adapter.py`) implements `RequirementAssessmentLlmProvider`, translates `LocalLlmClientError` / timeout / JSON validation errors into `AssessmentProviderError`, and enforces strict `QualityScores` (`1.0`–`5.0`) validation.

---

## 3. Application Services (`application/assessment_service.py`)

### `KnowledgeGraphSnapshotService`

- `__init__(self, repository: GraphReadRepository) -> None`
- `get_snapshot(self) -> KnowledgeGraphSnapshot`: Loads all nodes and edges from `repository.load_all_nodes_and_edges()` and returns pure `build_knowledge_graph_snapshot(nodes, edges)`.

### `RequirementAssessmentService`

- `__init__(self, repository: GraphReadRepository, llm_provider: RequirementAssessmentLlmProvider, embedding_provider: EmbeddingProvider | None = None, config: AssessmentConfig = AssessmentConfig()) -> None`
- `assess(self, requirement: RequirementInput, *, use_rag: bool = True) -> RequirementAssessment`:
  - If `use_rag=False`: calls `llm_provider.assess_requirement(requirement, None)` directly with zero repository calls and returns `RequirementAssessment(rag_enabled=False, graph_evidence=GraphEvidence(), ...)`.
  - If `use_rag=True`: runs deterministic lexical/alias seed ranking + optional vector seed matching (only when `embedding_provider` is configured AND stored embeddings exist) + bounded `TraversalQuery(direction=BOTH, max_hops=config.max_hops, include_deprecated=True)` + `bound_subgraph(...)`, calls `llm_provider.assess_requirement(requirement, context)`, and returns `RequirementAssessment(rag_enabled=True, graph_evidence=context.evidence, ...)`.

---

## 4. Thin HTTP Application (`api/http_server.py`)

- `GraphRagHttpApplication`:
  - `__init__(self, snapshot_service: KnowledgeGraphSnapshotService, assessment_service: RequirementAssessmentService, max_body_bytes: int = 65_536) -> None`
  - `handle_request(self, method: str, raw_path: str, body: bytes) -> HttpResponse`: Pure synchronous dispatch mapping routes, query strings, JSON parsing/serialization, and `AssessmentProviderError` -> HTTP `502`/`503`/`504`.
- `create_http_server(host: str, port: int, app: GraphRagHttpApplication) -> ThreadingHTTPServer`: Thin `BaseHTTPRequestHandler` binding `GraphRagHttpApplication` to a stdlib `ThreadingHTTPServer`.
