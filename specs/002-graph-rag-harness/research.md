# Phase 0 Research: GraphRAG Requirement Assessment Harness

**Feature**: `002-graph-rag-harness` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

## Research Decisions

### 1. HTTP Web Server Runtime

- **Decision**: Use Python 3.15 standard library `http.server.ThreadingHTTPServer` + `BaseHTTPRequestHandler`, delegating all request routing, parsing, and serialization to a framework-agnostic `GraphRagHttpApplication` class in `src/reality_check/api/http_server.py` and `src/reality_check/api/http_serializers.py`.
- **Rationale**:
  - Zero new runtime or dev dependencies: `pyproject.toml` and protected `uv.lock` remain untouched (Constitution Principle 1 & `AGENTS.md` protected-path rule).
  - Native Python 3.15 compatibility with zero third-party binary wheel risk (e.g., Rust extension packages lagging behind Python 3.15) and zero `uv audit` supply-chain additions.
  - Full `mypy --strict` compliance out of the box without third-party stub gaps.
  - Cleanly supports the exact two REST endpoints (`POST /api/requirement-assessment`, `GET /api/knowledge-graph`), explicit `Content-Length` body-size enforcement, concurrent read-only request handling (`ThreadingHTTPServer`), and instant offline integration testing (both direct in-memory dispatch via `GraphRagHttpApplication` and live loopback socket tests on `127.0.0.1:0`).
  - Preserves CLI loader fast startup (Constitution Principle 6): `reality-check ingest` never imports `http.server` or `local_llm`.
- **Alternatives considered**:
  - *FastAPI + Uvicorn + Pydantic*: Rejected because it requires adding ~15–20 transitive packages to `pyproject.toml` and protected `uv.lock`, risks Python 3.15 wheel build failures, duplicates boundary validation already done with pure frozen dataclasses in `domain/`, and violates Constitution Principle 1 for a 2-endpoint local harness.
  - *Single-threaded `http.server.HTTPServer`*: Rejected because a slow LLM call on `POST /api/requirement-assessment` would block concurrent `GET /api/knowledge-graph` inspection requests; `ThreadingHTTPServer` handles concurrent requests cleanly when paired with a thread-safe read-only graph repository.

---

### 2. Read-Only Local Database Access & Startup Validation

- **Decision**: Extend `LadybugGraphRepository.__init__` with an opt-in `read_only: bool = False` keyword argument (preserving 100% backward compatibility with Feature 001). In `read_only=True` mode, verify the database path exists on disk, open `ladybug.Database(db_path, read_only=True)`, verify the `KgMeta.schema_version` table matches `LADYBUG_SCHEMA_VERSION` without running any DDL/write statements, and guard query execution on the connection with a `threading.Lock`. Expose a read-only `GraphReadRepository` `Protocol` in `application/ports.py` for web services.
- **Rationale**:
  - Verified directly against installed `ladybug>=0.23.1`:
    - `lb.Database(path, read_only=True)` blocks all write operations at the storage engine level (`RuntimeError: Connection exception: Cannot execute write operations in a read-only database!`).
    - `lb.Database(missing_path, read_only=True)` fails fast immediately (`RuntimeError: Cannot create an empty database under READ ONLY mode.`).
    - Reading `MATCH (m:KgMeta {meta_key: 'schema_version'}) RETURN m.meta_value` confirms the file is a valid, initialized Reality Check database (even when it contains 0 nodes and 0 edges) before binding the HTTP listening port.
  - Combining a static read-only `GraphReadRepository` protocol (for `mypy --strict`) with LadybugDB's native `read_only=True` flag guarantees FR-002 and SC-006 at both compile time and runtime.
  - Serializing connection execution with a `threading.Lock` prevents concurrent HTTP handler threads from racing on the single `lb.Connection` while keeping read latency well under the `< 1s` SC-004 target.
- **Alternatives considered**:
  - *Opening the database read-write and relying only on code convention not to write*: Rejected because it could inadvertently create empty database files for mistyped `--db` paths (violating FR-001) and fails to enforce database-level read-only safety (FR-002).
  - *Opening a new `lb.Database` handle per HTTP request*: Rejected because repeated open/close per request adds unnecessary I/O latency and delays detection of corrupt databases until request time instead of failing fast at startup.

---

### 3. Knowledge Graph Representation for `GET /api/knowledge-graph`

- **Decision**: Return a self-describing, versioned JSON node-and-edge graph document (`schema_version = "1.0"`) with four top-level sections: `schema_version`, `summary`, `nodes`, and `edges`:
  - `summary`: `total_nodes`, `total_edges`, `nodes_by_type`, `edges_by_type`, `nodes_by_plane` (`domain`, `technical`), and `cross_layer_edges` (`verified`, `unverified`).
  - `nodes`: deterministically sorted by `id`; each node carries `id`, `node_type`, `plane` (`"domain"` or `"technical"`), `label` (human-readable display name), `has_embedding` (boolean, omitting raw float vectors), `status` (present for `Service` and `Endpoint`, `null` otherwise), and `properties` (typed domain/technical attributes).
  - `edges`: deterministically sorted by `id`; each directed edge carries `id`, `edge_type`, `source`, `target`, `verified` (`true`/`false`/`null`), `confidence` (`float`/`null`), and `properties` (relationship-specific attributes such as `relation_type`, `cardinality`, `status_code`, `coverage`, `operation`).
- **Rationale**:
  - Directly consumable by standard graph visualization tools (Cytoscape.js, D3 force graphs, React Flow, Sigma.js) and human/automated API consumers without transformation.
  - Explicitly surfaces Reality Check's two-plane architecture (`domain` vs. `technical`), lifecycle `status` (`active` vs. `deprecated`), and Stage 1 vs. Stage 2 provenance (`verified` + `confidence`).
  - Replaces raw high-dimensional float arrays with `has_embedding: bool` so payloads remain lightweight, fast (`< 1s` for 500 nodes / 2,000 edges per SC-004), and readable.
  - Deterministic sorting by `id` makes snapshot responses diffable and trivially testable.
- **Alternatives considered**:
  - *Adjacency list grouped by entity*: Rejected because cross-layer edges (`IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`, `CONSUMES`) and orphan/unmapped nodes are harder to represent cleanly and require extra client-side normalization for graph visualization.
  - *RDF / JSON-LD triple export*: Rejected because property-graph edge attributes (`verified`, `confidence`, `status_code`, `coverage`, `cardinality`) require verbose reification in RDF and degrade ergonomics for REST/UI consumers.

---

### 4. Deterministic GraphRAG Retrieval Strategy (With and Without Embeddings)

- **Decision**: Implement a deterministic, pure retrieval pipeline in `domain/retrieval.py` + `application/assessment_service.py`:
  1. **Lexical & Alias Seed Matching (always active when `use_rag=True`)**: Deterministically tokenize and normalize `RequirementInput` text (`description`, `user_story`, `acceptance_criteria`) and score all graph nodes against:
     - Exact normalized phrase match on `TermAlias.term` and `DomainEntity.canonical_name` (highest priority, immediately resolving informal PRD terms like `"basket"` -> `Cart` or `"item"` -> `Product`).
     - Exact/token match on `Attribute.name`, `UIComponent.component_name`, `Endpoint.operation_id`/`path`, `Service.name`, and `StandardConcept.type_name`.
     - Token overlap on `DomainEntity.description`, `BusinessRule.description`, `Endpoint.summary`/`description`, and `UIComponent.description`.
     - Deterministic ranking with tie-breaker `(-score, node_type_priority, node_id)`, capped at `max_seeds = 8`.
  2. **Optional Hybrid Vector Seed Matching**: Only when an `EmbeddingProvider` is configured AND the local database contains stored embeddings (`repository.load_embeddings((), include_deprecated=True)` is non-empty), embed the requirement text and rank stored embeddings via existing `domain.validation.rank_embeddings`, merging top semantic seeds with lexical seeds up to `max_seeds = 8`.
  3. **Bounded Multi-Hop Traversal**: Expand merged seeds with `TraversalQuery(start_node_ids=seeds, direction=TraversalDirection.BOTH, max_hops=2, include_deprecated=True)` so the neighborhood captures resolved `DomainEntity` nodes, their `Attribute`s, `BusinessRule`s, `StandardConcept`s, related `DomainEntity`s, and connected `Service`/`Endpoint` (including `deprecated` endpoints!), `SchemaDTO`, `SchemaProperty`, and `UIComponent` nodes with `verified`/`confidence` edge provenance.
  4. **Deterministic Subgraph Bounding**: Cap serialized context at `max_context_nodes = 40` and `max_context_edges = 80` (always preserving seed nodes first, then sorting remaining nodes/edges deterministically by `node_id`/`edge_id`) and emit sorted `GraphEvidence(node_ids, edge_ids)`.
- **Rationale**:
  - Feature 001 runs deterministic offline ingestion without embeddings by default; lexical+alias matching ensures GraphRAG works reliably out of the box on *every* Reality Check local database while seamlessly upgrading to hybrid lexical+vector retrieval whenever embeddings are available.
  - Passing `include_deprecated=True` ensures requirements depending on deprecated endpoints receive explicit feasibility/consistency warnings rather than blind spots.
  - Pure sorting, tie-breaking, and hard caps guarantee SC-002 (100% deterministic retrieval on identical inputs) and protect against hub-node context explosion (Constitution Principle 7).
- **Alternatives considered**:
  - *Vector-search-only retrieval*: Rejected because databases created with default offline ingestion have zero embeddings and would silently fall back to empty context.
  - *Agentic multi-turn LLM tool-calling loop*: Rejected as out of scope for the basic harness (spec Assumptions) and unnecessary complexity compared to a single bounded deterministic retrieval + evaluation pipeline.

---

### 5. Language Model Assessment Adapter & Strict Output Validation

- **Decision**: Reuse `infrastructure/local_llm/client.py` (`LocalLlmClient`) via a new `OpenAICompatibleAssessmentAdapter` (`infrastructure/local_llm/assessment_adapter.py`) implementing a typed `RequirementAssessmentLlmProvider` protocol. Extract shared `/v1/chat/completions` choice-extraction helper into `client.py` to avoid code duplication (`pylint` R0801). Distinguish timeout, connectivity/HTTP, and invalid-response errors cleanly via `AssessmentProviderError` (`LLM_TIMEOUT` -> `504`, `LLM_UNAVAILABLE` -> `503`, `LLM_INVALID_RESPONSE` -> `502`).
- **Rationale**:
  - Reuses the repository's existing stdlib `urllib.request` OpenAI-compatible client (supporting `llama.cpp` `llama-server`, Ollama, and any OpenAI-compatible HTTP endpoint) with zero new dependencies.
  - Strictly validates every model response into immutable `LlmAssessmentDraft` / `QualityScores` (`1.0 <= score <= 5.0`, finite numbers, non-bool, non-empty `rationale`, non-empty `suggested_user_story`, non-empty tuple of non-empty strings for `suggested_acceptance_criteria`), defensively stripping markdown JSON fences if present while rejecting any missing or out-of-range field with HTTP `502` (FR-009).
- **Alternatives considered**:
  - *Third-party OpenAI/LangChain SDK*: Rejected per Constitution Principle 1 & 5 (unnecessary dependencies and SDK object leakage risk).
  - *Clamping out-of-range LLM scores silently*: Rejected per FR-009 ("never leaking partial, unvalidated, or out-of-range responses"); strict rejection surfaces model/prompt failures honestly.

---

### 6. CLI Entrypoint & Configuration Conventions

- **Decision**: Extend the existing `reality-check` CLI (`src/reality_check/api/cli.py`, wired in `src/reality_check/cli_app.py` and `src/reality_check/wiring.py`) with a `serve` subcommand:
  - `reality-check serve --db <path> [--host 127.0.0.1] [--port 8000] [--provider-url http://localhost:8080] [--llm-url ...] [--embedding-url ...] [--llm-model default] [--embedding-model default] [--enable-embeddings] [--provider-timeout 120.0]`
  - Share provider CLI argument registration via a private helper in `api/cli.py` to prevent duplicate-code warnings (`pylint` R0801).
  - Keep `http_server` and `local_llm` imports lazy inside `wiring.py` server factory so `reality-check ingest` continues to import zero web or LLM modules at startup (Constitution Principle 6).
- **Rationale**:
  - Matches the existing `--db` and `--provider-*` flag conventions established in Feature 001.
  - Exposes a single cohesive `reality-check` executable without altering `pyproject.toml` `[project.scripts]` or `uv.lock`.
- **Alternatives considered**:
  - *Separate console script entrypoint in `pyproject.toml`*: Rejected because it would require editing `pyproject.toml` without delivering additional value over `reality-check serve --db <path>`.
