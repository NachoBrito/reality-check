# Phase 0 Research: Local Knowledge Graph Schema & Multi-Format Ingestion

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28

## 1. Local Embedded Graph & Vector Storage Engine

- **Decision**: Use **LadybugDB** (`ladybug>=0.23.1`, the active community fork/successor of KuzuDB at `github.com/LadybugDB/ladybug`) behind a decoupled `KnowledgeGraphRepository` (`typing.Protocol`) port. Store all 10 node types as typed Cypher `NODE TABLE` definitions, all 16 relationships as typed `REL TABLE` definitions, and embeddings as variable-length `FLOAT[]` properties on the 4 searchable node tables (`DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`) with deterministic cosine similarity ranking in `domain/` + `application/`.
- **Rationale**:
  - **Native Property Graph & Cypher**: Directly enforces the two-plane property-graph schema at the storage layer (`CREATE NODE TABLE`, `CREATE REL TABLE` with typed endpoints and properties) and gives downstream multi-agent GraphRAG flows (to be exposed via a future MCP tool, out of scope here) expressive native Cypher multi-hop traversals without emulating graphs via recursive SQL CTEs.
  - **Local-First & Embedded**: Single-file `.lbdb` persistence plus `:memory:` in-memory mode for fast integration tests—no external server or daemon (satisfies FR-001 and Constitution Principle 3).
  - **Python 3.15 Support**: LadybugDB added official Python 3.15 support starting with `v0.23.1` (`pip install ladybug` / `uv add ladybug`, migrated from archived `real-ladybug`).
  - **ACID Transactions**: Explicit `BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK` around each ingestion batch enforces atomic fail-fast persistence with zero partial corruption (FR-008, FR-009, SC-002).
  - **Single-Writer Operational Fit**: Although LadybugDB enforces a single-process `READ_WRITE` file lock, the user confirmed that the ingestion CLI will not run concurrently with any serving process and that future agentic access will go through a separate MCP tool (not direct REST pipeline writes).
  - **Offline, Model-Agnostic Vector Storage (`FLOAT[]`)**: Storing embeddings in variable-length `FLOAT[]` properties (with `embedding_model` metadata) avoids both the network download required by `INSTALL vector;` (preserving 100% offline `pytest` and air-gapped desktop usage per Constitution Principle 9) and fixed-dimension DDL lock-in (`FLOAT[384]` vs `FLOAT[768]` vs `FLOAT[1024]`) across pluggable embedding providers. At desktop e-commerce catalog scale (tens to thousands of searchable nodes), exact cosine similarity over fetched `FLOAT[]` vectors runs in milliseconds and remains 100% deterministic. If catalog scale later demands ANN indexing, LadybugDB's native disk-based HNSW vector extension can be added behind `KnowledgeGraphRepository` without changing `domain/` or `application/`.
  - **Decoupled Storage Layer (FR-005)**: `domain/` and `application/` depend strictly on `KnowledgeGraphRepository` (`typing.Protocol`), keeping the storage engine swappable.
  - **Protected-Path Governance Note**: Adding `ladybug>=0.23.1` to `[project].dependencies` in `pyproject.toml` will update protected `uv.lock`; explicit user approval will be requested before modifying `uv.lock` at implementation time.
- **Alternatives Considered**:
  - **SQLite (`sqlite3` stdlib)**: Built into CPython 3.15 (zero external wheel or `uv.lock` change) and supports concurrent `WAL` readers/writers, but requires emulating typed property graphs and multi-hop traversals over generic relational tables and recursive CTEs—less ergonomic for downstream Cypher-oriented GraphRAG workflows once the user confirmed no concurrent CLI+REST write access is needed.
  - **Original KuzuDB (`kuzu`)**: Superseded by the active `LadybugDB/ladybug` fork, which provides Python 3.15 support (`>=0.23.1`).
  - **NetworkX + JSON/Pickle file**: In-memory only; lacks ACID transactions and atomic rollback guarantees on crash/error; requires rewriting the entire graph file on every update.
  - **Neo4j / Qdrant**: Requires external server process(es), violating local-first embedded execution and Constitution Principle 3 (*Do Not Distribute by Default*).

## 2. YAML, JSON, and JSON-LD Parsing Strategy

- **Decision**: Use Python stdlib `json` for JSON/JSON-LD payloads and `pyyaml` (`yaml.safe_load`) for YAML payloads, isolated strictly inside `src/reality_check/infrastructure/parsers/loader.py`.
- **Rationale**:
  - `pyyaml` (`6.0.5`) already ships with cp315 wheels and is already present in `uv.lock` (as a transitive dev dependency of `pre-commit` and `libcst`).
  - `yaml.safe_load` avoids arbitrary code execution and handles YAML 1.1/1.2 domain models, OpenAPI 3.0/3.1 YAML specs, and YAML UI catalogs reliably.
  - Promoting `pyyaml>=6.0` into `[project].dependencies` in `pyproject.toml` (alongside `ladybug>=0.23.1`, plus optionally `types-PyYAML` in `[dependency-groups].dev` for `mypy --strict`) will be bundled into a single explicit user approval checkpoint before modifying `uv.lock`.
- **Alternatives Considered**:
  - **Hand-rolled YAML parser**: Error-prone for OpenAPI 3.x YAML features (anchors, multiline block scalars, nested mappings, quoted numbers/booleans).
  - **`ruamel.yaml`**: Extra unrequested dependency; round-trip formatting preservation is not needed for read-only ingestion.
  - **`pyld` for JSON-LD**: Heavy dependency unnecessary for ingesting a Schema.org JSON-LD subset (`@context`, `@graph`, `@id`, `@type`, `rdfs:label`, `rdfs:comment`, `rdfs:subClassOf`), which normalizes cleanly and deterministically with stdlib `json`.

## 3. CLI Interface & Fast Startup Discipline

- **Decision**: Implement the CLI in `src/reality_check/api/cli.py` using Python stdlib `argparse`, wired from top-level composition root `src/reality_check/cli_app.py` (runnable via `uv run python -m reality_check.cli_app`, and optionally via `[project.scripts]` if approved).
- **Rationale**:
  - Zero extra CLI runtime dependencies (Constitution Principle 1).
  - Fast startup and guaranteed isolation from web/LLM stacks (Constitution Principle 6): `cli.py` imports ONLY `reality_check.application` and `reality_check.domain`; `cli_app.py` lazily imports `reality_check.infrastructure.local_llm` ONLY when the user explicitly opts into embeddings or Stage 2 assisted linking.
  - Strict stream separation: machine-readable JSON `IngestionReport` goes exclusively to `stdout`; structured stdlib `logging` diagnostics (`run_id`, sources, record counts, `duration_ms`) and error summaries go exclusively to `stderr` (never `print()`, satisfying Ruff `T20`).
  - Deterministic exit codes: `0` (success), `2` (validation or cross-artifact referential integrity failure), `3` (I/O, storage, or model provider runtime error).
- **Alternatives Considered**:
  - **Click / Typer**: `click` is currently only a transitive dev dependency (`mutmut`/`textual`) and not a declared runtime dependency; `argparse` keeps runtime dependencies minimal with full `mypy --strict` compliance.

## 4. Opt-In Local Model Provider (OpenAI-Compatible: `llama.cpp`, Ollama, etc.)

- **Decision**: Implement optional `OpenAICompatibleEmbeddingAdapter` (`EmbeddingProvider`) and `OpenAICompatibleLinkInferenceAdapter` (`LinkInferenceProvider`) in `src/reality_check/infrastructure/local_llm/` using Python stdlib `urllib.request` targeting standard OpenAI-compatible REST endpoints (`POST /v1/embeddings` and `POST /v1/chat/completions` with `response_format: {"type": "json_object"}` and `temperature: 0.0`), with explicit timeouts, bounded batch/item limits, and separate `--embedding-url` / `--llm-url` overrides (defaulting to `--provider-url`, `http://localhost:8080`).
- **Rationale**:
  - Satisfies Q3 (`FR-017`) and works natively with **`llama.cpp` (`llama-server`)**—including split-port setups where a dedicated `llama-server --embedding` instance runs alongside a chat `llama-server` instance—while remaining compatible with Ollama, LM Studio, and vLLM (all of which expose `/v1/embeddings` and `/v1/chat/completions`).
  - Deterministic ingestion runs completely offline and model-free by default; users opt in via explicit CLI flags (`--enable-embeddings`, `--enable-stage2`, `--provider-url`, `--embedding-url`, `--llm-url`, `--embedding-model`, `--llm-model`) or programmatic configuration.
  - Zero external HTTP or LLM SDK dependencies (`httpx`, `openai`, `ollama`, `requests` not required).
  - Satisfies Constitution Principle 7: all stochastic model calls are isolated in `infrastructure/`, bounded by explicit timeout (default `120s`), max items per batch (`50`), and strict output validation before constructing immutable `domain/` objects (`CandidateLink`).
  - Offline testability (Constitution Principle 9): `tests/unit/` uses pure in-memory fake providers; `tests/integration/` tests the `local_llm` adapters against an injected callable transport / mock response object with zero live network calls.
- **Alternatives Considered**:
  - **Ollama-proprietary endpoints (`/api/embed`, `/api/chat`)**: Incompatible with `llama.cpp` (`llama-server`), which exposes OpenAI-compatible `/v1/*` endpoints.
  - **`openai` / `ollama` Python SDK or `httpx`**: Adds unrequested external runtime dependencies for two simple local JSON HTTP endpoints.

## 5. OpenAPI 3.0 & 3.1 Normalization and Deterministic Linking Extensions

- **Decision**: Support both OpenAPI 3.0.x and 3.1.x YAML/JSON documents through a dedicated deterministic parser (`openapi_parser.py`) that normalizes version differences and extracts explicit Stage 1 mappings from OpenAPI vendor extensions.
- **Rationale**:
  - **Version differences normalized**:
    - OpenAPI 3.0 `nullable: true` and OpenAPI 3.1 `type: ["string", "null"]` both normalize to canonical `type` (e.g., `"string|null"`) while preserving the raw canonical JSON schema on `SchemaDTO.json_schema`.
    - OpenAPI 3.0 `servers[0].url` / missing `servers` handled safely (`base_url` defaults to `""` if omitted, or first server URL).
    - Missing `operationId` falls back deterministically to `f"{method.lower()}_{normalized_path}"` (e.g., `get_v1_products_id`) so re-ingestion stays idempotent.
    - Component `$ref` schemas (`#/components/schemas/<Name>`) resolve deterministically to `shared` `SchemaDTO` nodes, and inline anonymous schemas receive deterministic synthetic names (`f"{operation_id}_request"` / `f"{operation_id}_response_{status_code}"`).
  - **Stage 1 deterministic vendor extensions** (all persisted with `verified: true`):
    - On `SchemaDTO` (or component schema): `x-domain-entity: "<CanonicalName>"`, optional `x-domain-coverage: "full" | "partial"` (defaults to `"partial"`).
    - On `SchemaProperty`: `x-domain-attribute: "<EntityName>.<attribute_name>"` (or `"<attribute_name>"` when parent `SchemaDTO` declares `x-domain-entity`).
    - On `Endpoint` operation:
      - `x-domain-reads` / `x-domain-writes` lists of `{"entity": "...", "operation": "..."}`, or `x-domain-entity` + optional `x-domain-operation` (where HTTP method maps `GET`/`HEAD` → `READS` and `POST`/`PUT`/`PATCH`/`DELETE` → `WRITES`).
- **Alternatives Considered**:
  - **Third-party OpenAPI validators (`openapi-spec-validator`, `prance`)**: Heavy dependency trees with JSON Schema runtime dependencies; focused boundary validation for the required OpenAPI 3.0/3.1 subset is simpler, faster, strictly typed, and gives tailored actionable field-level diagnostics.

## 6. UI Component Catalog & Standard Vocabulary Normalization

- **Decision**:
  - **UI Component Catalog (`ui_catalog_parser.py`)**: Accept both canonical manifest YAML/JSON (`components: [...]`) and Storybook-style metadata exports (`entries` / `stories` with `argTypes` or `props_schema`). Extract `UIComponent` nodes (`component_name`, `library_path`, `description`, canonical JSON `props_schema`) plus Stage 1 deterministic `renders` (`DomainEntity` names) and `consumes` (`Service:operation_id` or unique `operation_id` references) marked `verified: true`.
  - **Standard Vocabulary (`standard_vocab_parser.py`)**: Accept both Schema.org-style JSON-LD (`@context`, `@graph` entries with `@id`, `@type`, `rdfs:label`, `rdfs:comment`, `rdfs:subClassOf`) and simplified JSON concept manifests (`vocabulary`, `version`, `concepts: [...]`). Normalize into `StandardConcept` nodes and `SUBCLASS_OF` inter-concept relationships.
- **Rationale**: Covers all input formats required by FR-007 and SC-001 with strict boundary validation and actionable error reporting.
- **Alternatives Considered**:
  - Requiring a single rigid proprietary JSON shape for UI catalogs or standard vocabularies: Rejected because the spec explicitly calls for Storybook-style UI metadata exports and JSON-LD (Schema.org) standard vocabularies.

## 7. Cross-Layer Referential Integrity, Idempotency, and Stage 2 Protection

- **Decision**:
  1. **Strict Two-Phase Pre-Write Validation (Q2: B)**: Parse all files in the batch first; collect all schema/format errors and duplicate-key conflicts; resolve every explicit cross-artifact reference (`REFERS_TO`, `RELATES_TO`, `MAPPED_TO_STANDARD`, `IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`, `CONSUMES`, `APPLIES_TO`, `SUBCLASS_OF`) against `existing_graph_index ∪ current_batch_index`. If ANY validation or reference error exists, abort with zero writes and return exit code `2` plus the JSON report containing all errors.
  2. **Deterministic Upsert & Endpoint Deprecation**: Within a single LadybugDB `BEGIN TRANSACTION` ... `COMMIT` block (with automatic `ROLLBACK` on any exception), upsert all nodes and deterministic edges by deterministic natural keys (`node_id` / `edge_id`), comparing existing properties to accurately record `created` vs `updated` vs `unchanged`. For every `Service` present in the batch, any previously `active` `Endpoint` exposed by that service that is NOT in the new service spec is flagged `status = 'deprecated'`; any previously `deprecated` `Endpoint` that reappears is restored to `status = 'active'`.
  3. **Stage 2 Reconciliation & Verified-Link Immutability**: When Stage 2 assisted linking is enabled, collect unmapped technical artifacts (`SchemaDTO` without `IMPLEMENTS`, `SchemaProperty` without `MAPS_TO`, `Endpoint` without `READS`/`WRITES`, `UIComponent` without `RENDERS`), invoke `LinkInferenceProvider`, validate all returned `CandidateLink` targets exist and `0.0 <= confidence <= 1.0`, reject any proposal that would overwrite or downgrade an existing `verified: true` edge, and idempotently upsert `verified: false` edges (updating `confidence` in place on re-run without duplicates).
- **Rationale**: Fully satisfies FR-008, FR-009, FR-010, FR-011, FR-014, FR-015, and SC-001 through SC-005 while keeping pure validation and reconciliation logic in `domain/` and `application/` for `>= 80%` branch coverage and mutation kill score.
- **Alternatives Considered**:
  - Best-effort per-file commits: Rejected per Q2:B (strict atomic batch validation with zero partial writes).

## 8. Hybrid Retrieval & Provenance Assembly

- **Decision**: Expose programmatic query capabilities via `QueryService` (`application/query_service.py`) and `KnowledgeGraphClient` (`api/library.py`)—providing the exact clean core that a future MCP tool will wrap—supporting:
  - Deterministic multi-hop Cypher-backed graph traversal (`traverse`) filtered by node types, edge types, direction, lifecycle status, and verification provenance (`verified_only` / all).
  - Exact vector similarity search (`vector_search`) over stored `FLOAT[]` embeddings for `DomainEntity`, `TermAlias`, `Endpoint`, and `UIComponent` with deterministic tie-breaking by `node_id`.
  - Hybrid retrieval (`hybrid_retrieve`) combining vector similarity seed nodes with bounded `k`-hop graph expansion (`max_hops`, `top_k`) and explicit evidence provenance (node IDs, edge IDs, `verified` flags, similarity scores).
- **Rationale**: Directly fulfills FR-005, FR-006 (Q1:A), and Constitution Principle 7 (deterministic retrieval ranking and explicit provenance/evidence IDs inside `domain/` and `application/`), while deferring MCP tool exposure to its own future specification as instructed.
- **Alternatives Considered**:
  - Exposing raw LadybugDB Cypher connections directly to downstream agents: Violates Clean Architecture (Principle 4) and storage decoupling (FR-005).
