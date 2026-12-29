# Programmatic Library & Internal Port Contracts

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28

---

## 1. Public Programmatic Facade (`src/reality_check/api/library.py` + `src/reality_check/wiring.py`)

Downstream multi-agent GraphRAG workflows (including a future MCP tool specified in a later feature) obtain a wired `KnowledgeGraphClient` via the top-level composition root (`reality_check.wiring.create_knowledge_graph_session(...)`) without coupling to LadybugDB, parsers, or local LLM internals.

### `KnowledgeGraphClient` Surface

```python
class KnowledgeGraphClient:
    def ingest(self, request: IngestionRequest) -> IngestionReport: ...
    def get_node(self, node_id: str) -> GraphNode | None: ...
    def resolve_term_alias(
        self, term: str, context: str | None = None
    ) -> tuple[AliasMatch, ...]: ...
    def traverse(self, query: TraversalQuery) -> TraversalResult: ...
    def vector_search(self, query: VectorSearchQuery) -> tuple[VectorMatch, ...]: ...
    def hybrid_retrieve(self, query: HybridQuery) -> HybridQueryResult: ...
```

### Query Contracts (`src/reality_check/domain/query.py`)
- **`TraversalQuery`**:
  - `start_node_ids: tuple[str, ...]`
  - `edge_types: tuple[EdgeType, ...]` (empty means all edge types)
  - `direction: TraversalDirection` (`outgoing` | `incoming` | `both`)
  - `max_hops: int` (bounded: `1 <= max_hops <= 5`)
  - `verified_only: bool = False` (when `True`, traverses only structural/domain edges and `verified=True` cross-layer edges)
  - `include_deprecated: bool = False`
- **`VectorSearchQuery`**:
  - `query_vector: tuple[float, ...]`
  - `node_types: tuple[NodeType, ...]` (subset of searchable types: `DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`)
  - `top_k: int` (bounded: `1 <= top_k <= 100`)
  - `min_score: float = -1.0`
- **`HybridQuery`**:
  - `query_vector: tuple[float, ...]`
  - `seed_node_types: tuple[NodeType, ...]`
  - `top_k: int` (`1 <= top_k <= 50`)
  - `max_hops: int` (`0 <= max_hops <= 4`)
  - `edge_types: tuple[EdgeType, ...]`
  - `verified_only: bool = False`
  - `include_deprecated: bool = False`
- **`HybridQueryResult`** (deterministic provenance per Constitution Principle 7):
  - `seed_matches: tuple[VectorMatch, ...]` (sorted by `(-score, node_id)`)
  - `nodes: tuple[GraphNode, ...]` (sorted by `node_id`)
  - `edges: tuple[GraphEdge, ...]` (sorted by `edge_id`, each carrying explicit `verified` and `confidence`)
  - `evidence_node_ids: tuple[str, ...]`
  - `evidence_edge_ids: tuple[str, ...]`

---

## 2. Application Layer `typing.Protocol` Ports (`src/reality_check/application/ports.py`)

Only protocols with active consumers in this feature are defined (Constitution Principle 4).

### `ArtifactParser`
```python
class ArtifactParser(Protocol):
    @property
    def artifact_kind(self) -> ArtifactKind: ...

    def parse(self, source: ArtifactSource) -> ParseOutcome: ...
```
- `ArtifactSource`: frozen dataclass (`kind: ArtifactKind`, `source_path: str`, `raw_text: str`).
- `ParseOutcome`: frozen dataclass (`nodes: tuple[GraphNode, ...]`, `edges: tuple[GraphEdge, ...]`, `service_endpoints: tuple[tuple[str, tuple[str, ...]], ...]`, `warnings: tuple[ValidationIssue, ...]`, `errors: tuple[ValidationIssue, ...]`).
- Keeps filesystem reading in `infrastructure/` (or injected source loader), enabling 100% filesystem-free unit tests in `tests/unit/`.

### `KnowledgeGraphRepository`
```python
class KnowledgeGraphRepository(Protocol):
    def load_reference_index(self) -> ReferenceIndex: ...
    def load_verified_cross_layer_keys(self) -> frozenset[CrossLayerKey]: ...
    def apply_ingestion_batch(self, batch: ValidatedBatch) -> PersistenceDelta: ...
    def apply_inferred_links(self, links: tuple[GraphEdge, ...]) -> EdgeMutationCounts: ...
    def list_unmapped_artifacts(self) -> UnmappedSummary: ...
    def load_unmapped_linking_context(self) -> LinkingContext: ...
    def get_node(self, node_id: str) -> GraphNode | None: ...
    def find_aliases(self, term: str, context: str | None) -> tuple[AliasMatch, ...]: ...
    def traverse(self, query: TraversalQuery) -> TraversalResult: ...
    def load_embeddings(
        self, node_types: tuple[NodeType, ...], include_deprecated: bool
    ) -> tuple[StoredEmbedding, ...]: ...
```
- `apply_ingestion_batch` executes atomically inside a single LadybugDB storage transaction (`BEGIN TRANSACTION` ... `COMMIT`, with `ROLLBACK` on error), including node upserts, deterministic edge upserts, embedding writes, and endpoint deprecation status updates.
- `vector_search` ranking (`cosine_similarity`, tie-breaking by `node_id`) runs purely inside `domain/` + `application/` over `StoredEmbedding` tuples returned by `load_embeddings`, guaranteeing deterministic offline unit testing and mutation testing coverage.

### `EmbeddingProvider` (Optional / Pluggable)
```python
class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def embed_texts(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]: ...
```
- Invariants verified by `IngestionService`: returned tuple length MUST equal `len(texts)`, every vector MUST be non-empty, uniform dimensionality, and contain only finite floats (`math.isfinite`).

### `LinkInferenceProvider` (Optional / Pluggable)
```python
class LinkInferenceProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def propose_links(self, context: LinkingContext) -> tuple[CandidateLink, ...]: ...
```
- Bounded inputs: `LinkingContext` caps items per inference call (default `max_items = 50`) so prompts stay bounded (Constitution Principle 7).
- Allowed candidate edge types: `IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`.
- Every accepted `CandidateLink` is converted into a `GraphEdge` with `verified=False` and validated `0.0 <= confidence <= 1.0`, after filtering out any link whose `(source_id, edge_type, target_id)` or covered source already has a `verified=True` edge.

---

## 3. Opt-In OpenAI-Compatible Local Server Endpoints (`src/reality_check/infrastructure/local_llm/`)

Compatible with `llama.cpp` (`llama-server`), Ollama, LM Studio, and vLLM:

- **Embeddings**: `POST <embedding_url>/v1/embeddings` with `{"model": <embedding_model>, "input": [...]}` → parses `{"data": [{"index": i, "embedding": [...]}]}` sorted by `index`.
- **Stage 2 Assisted Linking**: `POST <llm_url>/v1/chat/completions` with `{"model": <llm_model>, "temperature": 0.0, "response_format": {"type": "json_object"}, "messages": [...]}` → extracts `choices[0].message.content` JSON `{"candidates": [{"edge_type": ..., "source_id": ..., "target_id": ..., "confidence": ..., "operation": ..., "coverage": ...}]}` and discards invalid entries before returning `tuple[CandidateLink, ...]`.
- **Bounds**: Explicit `timeout_seconds` (default `120.0`), `max_items_per_batch` (default `50`), no infinite retries.
