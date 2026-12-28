---

description: "Actionable, dependency-ordered implementation tasks for Local Knowledge Graph Schema & Multi-Format Ingestion"
---

# Tasks: Local Knowledge Graph Schema & Multi-Format Ingestion

**Input**: Design documents from `specs/001-knowledge-graph-ingestion/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/input-formats.md](./contracts/input-formats.md), [contracts/cli-and-report.md](./contracts/cli-and-report.md), [contracts/library-and-ports.md](./contracts/library-and-ports.md), [quickstart.md](./quickstart.md)

**Tests**: Included per Constitution Principle 9 (offline deterministic unit tests in `tests/unit/` with `>= 80%` branch coverage and `>= 80%` `mutmut` kill score on `domain/` and `application/`, plus offline integration tests in `tests/integration/`).

**Organization**: Tasks are grouped by user story (`US1`–`US4`) so each story can be implemented, tested, and verified independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`, `[US4]`) — required for user story phases only
- Every task cites exact repository file paths; constrained fields reference their canonical definitions in `specs/001-knowledge-graph-ingestion/data-model.md` (`Entity.field`).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm dependency lockfile approval and scaffold package and fixture directories per `plan.md`.

- [X] T001 Request explicit user approval for protected `uv.lock` update, then declare `ladybug>=0.23.1` and `pyyaml>=6.0` in `[project].dependencies` and `types-PyYAML` in `[dependency-groups].dev` (for `mypy --strict` compliance without type ignores) in `pyproject.toml`, sync `uv.lock`, and verify `ladybug` imports cleanly on Python 3.15
- [X] T002 [P] Create package initializers `src/reality_check/infrastructure/parsers/__init__.py` and `src/reality_check/infrastructure/local_llm/__init__.py`
- [X] T003 [P] Create sample and test fixture directories `examples/ecommerce/` and `tests/fixtures/ecommerce/`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Pure domain schema, validation primitives, application `Protocol` ports, boundary YAML/JSON loader, and LadybugDB schema initialization required by all user stories.

**⚠️ CRITICAL**: No user story implementation can begin until this phase is complete. All `domain/` dataclasses MUST be `frozen=True` and import ONLY `reality_check.domain` and the stdlib allowlist enforced by `tests/architecture/test_architecture.py`.

- [X] T004 [P] Define domain enums (`NodeType`, `EdgeType`, `LifecycleStatus`, `SchemaKind`, `RuleSeverity`, `ArtifactKind`, `TraversalDirection`) in `src/reality_check/domain/enums.py`
- [X] T005 [P] Implement frozen Domain & Semantic Plane and Technical Implementation Plane node dataclasses plus deterministic ID builders in `src/reality_check/domain/nodes.py`, enforcing canonical constraints from `data-model.md` on `DomainEntity.node_id`, `DomainEntity.entity_id`, `DomainEntity.canonical_name`, `DomainEntity.bounded_context`, `DomainEntity.embedding`, `Attribute.node_id`, `Attribute.attribute_id`, `Attribute.entity_canonical_name`, `Attribute.name`, `Attribute.data_type`, `Attribute.required`, `TermAlias.node_id`, `TermAlias.term`, `TermAlias.context`, `TermAlias.source`, `TermAlias.embedding`, `BusinessRule.node_id`, `BusinessRule.rule_id`, `BusinessRule.description`, `BusinessRule.severity`, `StandardConcept.node_id`, `StandardConcept.concept_id`, `StandardConcept.vocabulary`, `StandardConcept.type_name`, `Service.node_id`, `Service.name`, `Service.version`, `Service.status`, `Endpoint.node_id`, `Endpoint.service_name`, `Endpoint.operation_id`, `Endpoint.method`, `Endpoint.path`, `Endpoint.status`, `Endpoint.embedding`, `SchemaDTO.node_id`, `SchemaDTO.service_name`, `SchemaDTO.name`, `SchemaDTO.schema_type`, `SchemaDTO.json_schema`, `SchemaProperty.node_id`, `SchemaProperty.schema_dto_id`, `SchemaProperty.name`, `SchemaProperty.prop_type`, `SchemaProperty.required`, `SchemaProperty.enum_values`, `UIComponent.node_id`, `UIComponent.component_name`, `UIComponent.library_path`, `UIComponent.props_schema`, and `UIComponent.embedding`
- [X] T006 [P] Implement frozen edge and Stage 2 candidate dataclasses (`GraphEdge`, `CandidateLink`, `CrossLayerKey`) plus deterministic `edge_id` builders in `src/reality_check/domain/edges.py`, enforcing canonical constraints from `data-model.md` on `GraphEdge.edge_id`, `REFERS_TO.confidence`, `RELATES_TO.relation_type`, `RELATES_TO.cardinality`, `RETURNS.status_code`, `IMPLEMENTS.coverage`, `IMPLEMENTS.verified`, `IMPLEMENTS.confidence`, `MAPS_TO.verified`, `MAPS_TO.confidence`, `READS.operation`, `READS.verified`, `READS.confidence`, `WRITES.operation`, `WRITES.verified`, `WRITES.confidence`, `RENDERS.verified`, `RENDERS.confidence`, `CONSUMES.verified`, and `CONSUMES.confidence`
- [X] T007 [P] Implement frozen report and query value objects (`ValidationIssue`, `MutationCounts`, `EdgeReportSummary` with `verified_created`/`verified_updated`/`inferred_created`/`inferred_updated`, `UnmappedSummary`, `InferredLinkSummary`, `DeprecatedEndpointSummary`, `IngestionReport` with `schema_version = "1.0"`, `TraversalQuery`, `TraversalResult`, `VectorSearchQuery`, `VectorMatch`, `HybridQuery`, `HybridQueryResult`, `AliasMatch`, `StoredEmbedding`) in `src/reality_check/domain/report.py` and `src/reality_check/domain/query.py` per `contracts/cli-and-report.md` and `contracts/library-and-ports.md`
- [X] T008 Implement pure batch validation, duplicate natural-key detection, strict cross-artifact referential integrity verification (`existing_graph ∪ current_batch`), and pure `cosine_similarity` math in `src/reality_check/domain/validation.py` (depends on T004, T005, T006, T007)
- [X] T009 Define `typing.Protocol` ports (`ArtifactParser`, `KnowledgeGraphRepository`, `EmbeddingProvider`, `LinkInferenceProvider`) and typed transfer containers (`ArtifactSource`, `ParseOutcome`, `ReferenceIndex`, `ValidatedBatch`, `PersistenceDelta`, `LinkingContext`) in `src/reality_check/application/ports.py` per `contracts/library-and-ports.md` (depends on T005, T006, T007)
- [X] T010 [P] Implement safe YAML/JSON loading (`yaml.safe_load` / `json.loads`) and typed boundary field-extraction helpers returning structured `ValidationIssue` diagnostics in `src/reality_check/infrastructure/parsers/loader.py` (depends on T007)
- [X] T011 Implement LadybugDB schema initialization enforcing canonical table fields from `data-model.md` (`KgMeta.meta_key`, `KgMeta.meta_value` storing `schema_version = '1'`, `GraphEdge.edge_id` across all 16 `REL TABLE`s, `DomainEntity.embedding_model`, `TermAlias.embedding_model`, `Endpoint.embedding_model`, `UIComponent.embedding_model`, and all 10 `NODE TABLE`s) plus connection/transaction lifecycle (`BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK`) in `src/reality_check/infrastructure/ladybug_graph.py` (depends on T005, T006, T009)
- [X] T012 [P] Implement pure in-memory fakes (`InMemoryKnowledgeGraphRepository`, `FakeArtifactParser`, `FakeEmbeddingProvider`, `FakeLinkInferenceProvider`) in `tests/unit/application/fakes.py` for zero-I/O unit testing (depends on T009)

**Checkpoint**: Foundation ready — domain schema, validation primitives, ports, LadybugDB DDL, and test fakes are in place; user story slices can now proceed.

---

## Phase 3: User Story 1 - Ingest Domain Model & Standard Vocabulary (Priority: P1) 🎯 MVP

**Goal**: Ingest canonical e-commerce domain models (entities, attributes, relationships, term aliases, standard mappings, optional business rules) and standard vocabularies (JSON/JSON-LD such as Schema.org) into the local embedded LadybugDB graph with strict validation, structured JSON reporting, and programmatic alias/graph lookup.

**Independent Test**: Run ingestion with `examples/ecommerce/domain_model.yaml` and `examples/ecommerce/schema_org_ecommerce.jsonld` against a fresh `.lbdb` file (and `:memory:` in integration tests) and verify all Domain & Semantic Plane nodes and edges (`HAS_ATTRIBUTE`, `RELATES_TO`, `REFERS_TO`, `MAPPED_TO_STANDARD`, `APPLIES_TO`, `SUBCLASS_OF`) persist with accurate JSON report counts, alias resolution, and fail-fast duplicate `DomainEntity.canonical_name` rejection.

### Tests for User Story 1

- [X] T013 [P] [US1] Write offline unit tests for Domain & Semantic Plane node/edge invariants, deterministic IDs, and duplicate `canonical_name` rejection in `tests/unit/domain/test_nodes_and_edges.py`
- [X] T014 [P] [US1] Write offline unit tests for Domain Model and Standard Vocabulary ingestion orchestration, referential checks, and `IngestionReport` assembly in `tests/unit/application/test_ingestion_service.py`
- [X] T015 [P] [US1] Write offline integration tests for `DomainModelParser` and `StandardVocabParser` (YAML, JSON, JSON-LD, invalid payloads) in `tests/integration/infrastructure/test_parsers.py`
- [X] T016 [P] [US1] Write offline integration tests for LadybugDB `:memory:` persistence, alias lookup, and Cypher traversal of Domain & Semantic Plane nodes/edges in `tests/integration/infrastructure/test_ladybug_graph.py`

### Implementation for User Story 1

- [X] T017 [P] [US1] Implement `DomainModelParser` (YAML/JSON entities, attributes, relationships, aliases, standard mappings, optional business rules) in `src/reality_check/infrastructure/parsers/domain_model_parser.py` per `contracts/input-formats.md`, mapping to canonical constraints in `data-model.md` (`DomainEntity.canonical_name`, `DomainEntity.bounded_context`, `Attribute.name`, `Attribute.data_type`, `Attribute.required`, `TermAlias.term`, `TermAlias.context`, `BusinessRule.rule_id`, `BusinessRule.severity`, `REFERS_TO.confidence`, `RELATES_TO.relation_type`, `RELATES_TO.cardinality`)
- [X] T018 [P] [US1] Implement `StandardVocabParser` (Schema.org JSON-LD `@graph` + simplified JSON concept manifests, preserving `SUBCLASS_OF`) in `src/reality_check/infrastructure/parsers/standard_vocab_parser.py` per `contracts/input-formats.md`, mapping to canonical constraints in `data-model.md` (`StandardConcept.concept_id`, `StandardConcept.vocabulary`, `StandardConcept.type_name`)
- [X] T019 [US1] Implement Domain & Semantic Plane node/edge upsert, reference index loading, alias lookup (`find_aliases`), and Cypher multi-hop `traverse` (honoring `TraversalQuery.direction`, `max_hops`, `verified_only`, and `include_deprecated`) in `src/reality_check/infrastructure/ladybug_graph.py` (depends on T011)
- [X] T020 [US1] Implement `IngestionService` (source parsing, pre-write validation, strict cross-artifact reference resolution, atomic batch commit, `IngestionReport` generation, and stdlib structured logging to `stderr`) in `src/reality_check/application/ingestion_service.py` (depends on T008, T009)
- [X] T021 [US1] Implement `QueryService` (`get_node`, `resolve_term_alias`, `traverse`) in `src/reality_check/application/query_service.py` (depends on T007, T009)
- [X] T022 [US1] Implement thin `KnowledgeGraphClient` facade in `src/reality_check/api/library.py` and thin `argparse` CLI (`ingest --db --domain --standard-vocab`, JSON `stdout`, structured `stderr`, exit codes `0`/`2`/`3`) in `src/reality_check/api/cli.py` per `contracts/cli-and-report.md` and `contracts/library-and-ports.md` (depends on T020, T021)
- [X] T023 [US1] Implement top-level composition root `src/reality_check/wiring.py` and CLI entrypoint `src/reality_check/cli_app.py` wiring LadybugDB repository and US1 parsers into `IngestionService`, `QueryService`, `KnowledgeGraphClient`, and `run_cli` without importing any web or LLM modules (depends on T017, T018, T019, T022)
- [X] T024 [P] [US1] Create valid e-commerce sample fixtures `examples/ecommerce/domain_model.yaml` (entities `Product`, `Cart`, `Order`, `Customer`, `Payment`, attributes, relationships, aliases `"item"`/`"SKU"`/`"basket"`/`"buyer"`, business rules, Schema.org mappings) and `examples/ecommerce/schema_org_ecommerce.jsonld`

**Checkpoint**: User Story 1 MVP is runnable end-to-end through `uv run python -m reality_check.cli_app ingest --db ... --standard-vocab ... --domain ...` and independently testable.

---

## Phase 4: User Story 2 - Ingest Service Contracts & UI Component Catalog with Deterministic Linking (Priority: P1)

**Goal**: Deterministically ingest OpenAPI 3.0/3.1 specifications and UI component catalog manifests (including Storybook-style metadata exports), extracting all Technical Implementation Plane nodes and structural edges, persisting Stage 1 explicit cross-layer links (`verified: true`), and listing unmapped technical artifacts in the JSON report.

**Independent Test**: Ingest `examples/ecommerce/orders_catalog_api.yaml` and `examples/ecommerce/ui_catalog.json` alongside (or after) US1 fixtures and verify all `Service`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, and `UIComponent` nodes, structural edges (`EXPOSES`, `ACCEPTS`, `RETURNS {status_code}`, `HAS_PROPERTY`), deterministic `verified: true` cross-layer edges (`IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`, `RENDERS`, `CONSUMES`), and unmapped artifact counts appear accurately in the graph and JSON report.

### Tests for User Story 2

- [X] T025 [P] [US2] Extend `tests/integration/infrastructure/test_parsers.py` with tests for `OpenAPIParser` (OpenAPI 3.0 `nullable: true` vs 3.1 type arrays, `$ref` vs inline schemas, missing `operationId` deterministic fallback, multiple status codes, `x-domain-*` extensions) and `UICatalogParser` (canonical manifest + Storybook-style metadata exports, `renders`/`consumes`)
- [X] T026 [P] [US2] Extend `tests/unit/application/test_ingestion_service.py` with unit tests for Stage 1 `verified: true` cross-layer link ingestion, `Service`/`Endpoint`/`SchemaDTO`/`SchemaProperty`/`UIComponent` batch validation, and unmapped artifact reporting
- [X] T027 [P] [US2] Extend `tests/integration/infrastructure/test_ladybug_graph.py` with tests for Technical Plane node/edge persistence, cross-layer `verified=True` edges, and `list_unmapped_artifacts` queries

### Implementation for User Story 2

- [X] T028 [P] [US2] Implement `OpenAPIParser` (OpenAPI 3.0/3.1 YAML/JSON normalization, `$ref` resolution, inline schema naming, `operationId` fallback, and Stage 1 `x-domain-entity` / `x-domain-coverage` / `x-domain-attribute` / `x-domain-operation` / `x-domain-reads` / `x-domain-writes` extraction with `verified=True`) in `src/reality_check/infrastructure/parsers/openapi_parser.py` per `contracts/input-formats.md`, mapping to canonical constraints in `data-model.md` (`Service.name`, `Service.version`, `Service.status`, `Endpoint.service_name`, `Endpoint.operation_id`, `Endpoint.method`, `Endpoint.path`, `Endpoint.status`, `SchemaDTO.service_name`, `SchemaDTO.name`, `SchemaDTO.schema_type`, `SchemaDTO.json_schema`, `SchemaProperty.name`, `SchemaProperty.prop_type`, `SchemaProperty.required`, `SchemaProperty.enum_values`, `RETURNS.status_code`, `IMPLEMENTS.coverage`, `IMPLEMENTS.verified`, `MAPS_TO.verified`, `READS.operation`, `READS.verified`, `WRITES.operation`, `WRITES.verified`)
- [X] T029 [P] [US2] Implement `UICatalogParser` (canonical JSON/YAML manifest and Storybook-style metadata exports, plus Stage 1 `renders`/`consumes` extraction with `verified=True`) in `src/reality_check/infrastructure/parsers/ui_catalog_parser.py` per `contracts/input-formats.md`, mapping to canonical constraints in `data-model.md` (`UIComponent.component_name`, `UIComponent.library_path`, `UIComponent.props_schema`, `RENDERS.verified`, `CONSUMES.verified`)
- [X] T030 [US2] Extend `src/reality_check/infrastructure/ladybug_graph.py` to persist Technical Plane nodes, structural edges, Stage 1 cross-layer edges (`verified=True`), enforce `verified_only`/`include_deprecated` filtering over technical nodes/cross-layer edges in `traverse`, and implement `list_unmapped_artifacts` for `DomainEntity`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, and `UIComponent` (depends on T019, T028, T029)
- [X] T031 [US2] Extend `src/reality_check/application/ingestion_service.py`, `src/reality_check/api/cli.py`, and `src/reality_check/wiring.py` to register `OpenAPIParser` and `UICatalogParser`, accept repeatable `--openapi` and `--ui-catalog` flags, and populate `unmapped` counts in `IngestionReport` (depends on T020, T022, T023, T028, T029, T030)
- [X] T032 [P] [US2] Create valid e-commerce sample fixtures `examples/ecommerce/orders_catalog_api.yaml` (OpenAPI 3.1 with `x-domain-*` mappings plus an intentionally unmapped endpoint/schema for Stage 2 and unmapped-report verification) and `examples/ecommerce/ui_catalog.json` (`ProductCard`, `CartDrawer`, `CheckoutForm`, plus an intentionally unmapped component)

**Checkpoint**: User Stories 1 and 2 together deliver the complete deterministic 4-format Knowledge Graph ingestion pipeline with verified Stage 1 cross-layer links.

---

## Phase 5: User Story 3 - Idempotent Incremental Updates, Deprecation Tracking & Fail-Fast Diagnostics (Priority: P2)

**Goal**: Guarantee zero duplicate nodes or edges on repeated runs, cleanly flag endpoints removed from updated service specifications as `deprecated` (and re-activate if restored), and fail fast atomically with exit code `2` and actionable JSON error diagnostics on any malformed input, duplicate natural key, or unresolved explicit cross-artifact reference—leaving prior graph state completely untouched.

**Independent Test**: Run ingestion twice on the full 4-file sample bundle (confirming `0` created/updated and `0` duplicates on run 2), re-ingest `examples/ecommerce/orders_catalog_api_v2.yaml` (confirming endpoint update + removed endpoint flagged `deprecated` + existing `verified: true` edges preserved), and submit malformed/duplicate/unresolved-reference fixtures against the populated `.lbdb` (confirming exit code `2`, zero mutations, and actionable error JSON).

### Tests for User Story 3

- [X] T033 [P] [US3] Write comprehensive unit tests for duplicate natural-key conflicts, cross-artifact unresolved references, and strict pre-write batch validation in `tests/unit/domain/test_validation.py`
- [X] T034 [P] [US3] Write tests for CLI argument validation, deterministic exit codes (`0`/`2`/`3`), `stdout`/`stderr` separation, and `KnowledgeGraphClient` error handling in `tests/integration/api/test_cli_and_library.py`
- [X] T035 [P] [US3] Write end-to-end CLI integration tests covering full 4-file bundle ingestion, idempotent re-run (`0` duplicates), v2 OpenAPI endpoint deprecation & re-activation, and atomic fail-fast rejection of malformed/unresolved-ref files with unchanged prior graph state in `tests/integration/api/test_end_to_end_cli.py`

### Implementation for User Story 3

- [X] T036 [US3] Refine diff-aware idempotent upsert (`created` vs `updated` vs `unchanged`), removed-endpoint deprecation (`active` → `deprecated`), endpoint re-activation (`deprecated` → `active`), and transactional `ROLLBACK` handling in `src/reality_check/infrastructure/ladybug_graph.py` (depends on T030)
- [X] T037 [US3] Enforce multi-file atomic validation, service endpoint deprecation calculation, `deprecated_endpoints` report section, and structured error/warning reporting (`UNRESOLVED_REFERENCE`, `DUPLICATE_KEY`, `SCHEMA_VALIDATION_ERROR`, `IO_ERROR`) in `src/reality_check/application/ingestion_service.py` and `src/reality_check/api/cli.py` (depends on T031, T036)
- [X] T038 [P] [US3] Create updated OpenAPI fixture `examples/ecommerce/orders_catalog_api_v2.yaml` (updating an existing endpoint and removing one active endpoint) and negative test fixtures under `tests/fixtures/ecommerce/` (`malformed_syntax.yaml`, `duplicate_entity.yaml`, `invalid_unresolved_ref.yaml`, `invalid_ui_missing_fields.json`)

**Checkpoint**: User Story 3 guarantees operational idempotency, deprecation lifecycle tracking, and strict fail-fast atomic safety across all 4 input formats.

---

## Phase 6: User Story 4 - Semantic Embeddings & Stage 2 Assisted Cross-Layer Linking (Priority: P3)

**Goal**: Attach vector embeddings to searchable nodes (`DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`) via a pluggable `EmbeddingProvider`, propose candidate `IMPLEMENTS`/`MAPS_TO`/`READS`/`WRITES`/`RENDERS` links for unmapped technical artifacts via a pluggable `LinkInferenceProvider` (`verified: false` + `confidence` in `[0.0, 1.0]`, never overwriting `verified: true` links), expose deterministic hybrid retrieval (`vector_search` + `hybrid_retrieve` with provenance IDs) on `QueryService` and `KnowledgeGraphClient`, and ship opt-in OpenAI-compatible local server adapters (`llama.cpp`, Ollama, etc.) lazily imported only when enabled.

**Independent Test**: Run unit and offline integration tests (using fake providers and mocked HTTP transport for `local_llm` adapters) verifying embeddings persist on all 4 searchable node types, `vector_search` and `hybrid_retrieve` return deterministic ranked results with explicit provenance IDs, Stage 2 persists `verified: false` links with `confidence` idempotently without ever downgrading `verified: true` links, provider failure leaves zero partial mutations, and default CLI ingestion imports zero `local_llm`/HTTP modules.

### Tests for User Story 4

- [X] T039 [P] [US4] Write offline unit tests for cosine similarity edge cases (zero vectors, mismatched dimensions, non-finite values, deterministic tie-breaking) in `tests/unit/domain/test_query_math.py`
- [X] T040 [P] [US4] Write offline unit tests for `QueryService` (`vector_search`, `hybrid_retrieve`, `verified_only` and `include_deprecated` filtering, deterministic provenance IDs) in `tests/unit/application/test_query_service.py`
- [X] T041 [P] [US4] Extend `tests/unit/application/test_ingestion_service.py` with unit tests for embedding generation validation, Stage 2 candidate linking (`verified=False`, `confidence` validation, idempotent re-run confidence updates, strict `verified=True` immutability guard), and provider timeout/failure rollback
- [X] T042 [P] [US4] Write offline integration tests for `LocalLlmClient`, `OpenAICompatibleEmbeddingAdapter`, and `OpenAICompatibleLinkInferenceAdapter` using an injected mock HTTP transport (testing `/v1/embeddings`, `/v1/chat/completions`, invalid JSON rejection, timeout handling, and batch bounds) plus LadybugDB `FLOAT[]` embedding persistence in `tests/integration/infrastructure/test_local_llm_adapters.py` and `tests/integration/infrastructure/test_ladybug_graph.py`

### Implementation for User Story 4

- [X] T043 [US4] Extend `src/reality_check/infrastructure/ladybug_graph.py` to persist and read `FLOAT[]` embeddings plus `DomainEntity.embedding_model`, `TermAlias.embedding_model`, `Endpoint.embedding_model`, and `UIComponent.embedding_model` per `data-model.md` (`load_embeddings`), query `load_verified_cross_layer_keys`, `load_unmapped_linking_context`, and idempotently upsert Stage 2 `verified=False` edges (`apply_inferred_links`) enforcing `IMPLEMENTS.confidence`, `MAPS_TO.confidence`, `READS.confidence`, `WRITES.confidence`, and `RENDERS.confidence` per `data-model.md` (depends on T036)
- [X] T044 [US4] Extend `src/reality_check/application/ingestion_service.py` to execute optional `EmbeddingProvider` (validating count, dimensionality, and finite floats before commit) and optional Stage 2 `LinkInferenceProvider` (enforcing `verified=True` immutability guard, validating allowed edge types and `confidence` bounds `[0.0, 1.0]`, and populating `embeddings`, `edges.inferred_created`/`inferred_updated`, and `inferred_links_pending_review` in `IngestionReport`) (depends on T037, T043)
- [X] T045 [US4] Implement deterministic `vector_search` and `hybrid_retrieve` (bounded `top_k`, `max_hops`, `verified_only`, explicit `evidence_node_ids` and `evidence_edge_ids`) in `src/reality_check/application/query_service.py` and expose them on `KnowledgeGraphClient` in `src/reality_check/api/library.py` per `contracts/library-and-ports.md` (depends on T021, T022, T043)
- [X] T046 [P] [US4] Implement bounded stdlib `urllib.request` JSON HTTP client with explicit timeout and error classification in `src/reality_check/infrastructure/local_llm/client.py`
- [X] T047 [P] [US4] Implement `OpenAICompatibleEmbeddingAdapter` (`/v1/embeddings`) in `src/reality_check/infrastructure/local_llm/embedding_adapter.py` and `OpenAICompatibleLinkInferenceAdapter` (`/v1/chat/completions` JSON mode, bounded `max_items_per_batch = 50`, strict candidate schema validation) in `src/reality_check/infrastructure/local_llm/linking_adapter.py` per `contracts/library-and-ports.md` (depends on T046)
- [X] T048 [US4] Wire opt-in `--enable-embeddings`, `--enable-stage2`, `--provider-url`, `--embedding-url`, `--llm-url`, `--embedding-model`, `--llm-model`, and `--provider-timeout` flags in `src/reality_check/api/cli.py` and lazily import `reality_check.infrastructure.local_llm` inside `src/reality_check/wiring.py` ONLY when opted in (preserving zero LLM/HTTP imports during default offline CLI runs) (depends on T044, T045, T047)

**Checkpoint**: All 4 user stories are complete—deterministic ingestion, idempotent updates/deprecation, fail-fast atomic diagnostics, semantic embeddings, Stage 2 assisted linking, opt-in OpenAI-compatible local server adapters (`llama.cpp`, Ollama, etc.), and programmatic hybrid retrieval all work cleanly.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Verify full quality bar, startup isolation, performance target, and `quickstart.md` scenarios across all user stories.

- [X] T049 [P] Add CLI startup-isolation regression test in `tests/integration/api/test_end_to_end_cli.py` verifying that importing `reality_check.cli_app` and running offline ingestion does not load `reality_check.infrastructure.local_llm` or any web/LLM module, and add performance assertion verifying representative sample bundle ingestion completes well under 5 seconds (SC-006)
- [X] T050 Execute end-to-end validation scenarios 1–4 from `specs/001-knowledge-graph-ingestion/quickstart.md` against `examples/ecommerce/` and verify JSON report schema compliance (`contracts/cli-and-report.md`)
- [X] T051 Run the full repository verification gate (`uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run lint-imports`, `uv run vulture`, `uv run pylint --disable=all --enable=duplicate-code src`, `uv run pytest`, `uv audit --frozen --preview-features audit-command`, and `uv run mutmut run`) and resolve any formatting, typing, complexity, duplicate-code, dead-code, coverage (`>= 80%` branch), or mutation-score (`>= 80%` on `domain/` and `application/`) issues

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — starts immediately (`T001` gates `ladybug`/`pyyaml` dependency lockfile approval before integration tests run; `T002`–`T003` run in parallel).
- **Phase 2 (Foundational)**: Depends on Phase 1 (`T001`–`T003`) — **BLOCKS** all user stories.
- **Phase 3 (US1 — Domain & Standard Vocab, P1 🎯 MVP)**: Depends on Phase 2. Independently runnable & testable MVP.
- **Phase 4 (US2 — OpenAPI & UI Catalog + Stage 1 Linking, P1)**: Depends on Phase 2 and builds on US1's `IngestionService`/`wiring.py`/`cli.py` (`T020`–`T023`); parsers (`T028`–`T029`) and fixtures (`T032`) can run in parallel as soon as Phase 2 completes.
- **Phase 5 (US3 — Idempotency, Deprecation & Fail-Fast Diagnostics, P2)**: Depends on US1 & US2 (`T030`–`T031`) so full 4-format batch atomicity, re-run zero-duplicates, and OpenAPI endpoint deprecation are verified end-to-end.
- **Phase 6 (US4 — Embeddings, Stage 2 Linking, Hybrid Retrieval & Opt-In Local Server)**: Depends on Phase 2 and US3 (`T036`–`T037`); `local_llm` adapters (`T046`–`T047`) and query math tests (`T039`) can run in parallel with earlier phases once `ports.py` (`T009`) exists.
- **Phase 7 (Polish & Quality Gate)**: Depends on Phases 3–6 completion.

### Parallel Opportunities

- **Within Phase 2**: `T004`, `T005`, `T006`, `T007` (independent `domain/` modules) run in parallel; `T010`, `T011`, `T012` run in parallel after `T009`.
- **Within US1**: `T013`–`T016` (tests) and `T017`, `T018`, `T024` (parsers & fixtures) run in parallel.
- **Within US2**: `T025`–`T027` (tests) and `T028`, `T029`, `T032` (OpenAPI parser, UI parser, fixtures) run in parallel.
- **Within US3**: `T033`–`T035` (tests) and `T038` (v2 & negative fixtures) run in parallel.
- **Within US4**: `T039`–`T042` (tests) and `T046`–`T047` (OpenAI-compatible `local_llm` client & adapters) run in parallel with `T043`–`T045`.

---

## Parallel Example: User Story 2

```bash
# Run independent parsers and sample fixtures in parallel after Phase 2:
Task: "T028 [P] [US2] Implement OpenAPIParser in src/reality_check/infrastructure/parsers/openapi_parser.py"
Task: "T029 [P] [US2] Implement UICatalogParser in src/reality_check/infrastructure/parsers/ui_catalog_parser.py"
Task: "T032 [P] [US2] Create sample fixtures examples/ecommerce/orders_catalog_api.yaml and examples/ecommerce/ui_catalog.json"

# Run independent test authoring in parallel:
Task: "T025 [P] [US2] Extend parser integration tests in tests/integration/infrastructure/test_parsers.py"
Task: "T026 [P] [US2] Extend ingestion service unit tests in tests/unit/application/test_ingestion_service.py"
Task: "T027 [P] [US2] Extend LadybugDB integration tests in tests/integration/infrastructure/test_ladybug_graph.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2)

1. Complete **Phase 1: Setup** (including explicit approval for `pyproject.toml`/`uv.lock` with `ladybug>=0.23.1` and `pyyaml>=6.0`).
2. Complete **Phase 2: Foundational** (pure domain model, validation, ports, LadybugDB DDL, test fakes).
3. Complete **Phase 3: User Story 1 (MVP slice 1)** → validate Domain Model + Standard Vocabulary CLI ingestion and alias resolution independently.
4. Complete **Phase 4: User Story 2 (MVP slice 2)** → validate full 4-format deterministic ingestion with Stage 1 `verified: true` cross-layer links.

### Incremental Delivery

5. Complete **Phase 5: User Story 3** → lock in idempotency, OpenAPI endpoint deprecation, and fail-fast atomic batch diagnostics.
6. Complete **Phase 6: User Story 4** → add embeddings, Stage 2 `verified: false` linking with `verified: true` protection, programmatic hybrid retrieval (`KnowledgeGraphClient`), and opt-in lazy-imported OpenAI-compatible `local_llm` adapters (`llama.cpp`, Ollama, etc.).
7. Complete **Phase 7: Polish & Quality Gate** → verify all CI checks (`ruff`, `mypy --strict`, `import-linter`, `vulture`, `pylint` R0801, `pytest >= 80%` branch, `uv audit`, `mutmut >= 80%`).
