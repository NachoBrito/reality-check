---

description: "Actionable, dependency-ordered task list for GraphRAG Requirement Assessment Harness"
---

# Tasks: GraphRAG Requirement Assessment Harness

**Input**: Design documents from `specs/002-graph-rag-harness/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/rest-api.md](./contracts/rest-api.md), [contracts/cli-serve.md](./contracts/cli-serve.md), [contracts/internal-ports.md](./contracts/internal-ports.md), [quickstart.md](./quickstart.md)

**Tests**: Required by `.specify/memory/constitution.md` Principle 9 (offline unit tests under `tests/unit/` with `>= 80%` branch coverage and `>= 80%` `mutmut` kill score on `domain/` + `application/`, plus focused offline integration tests under `tests/integration/`).

**Organization**: Tasks are grouped by user story (`US1`–`US4`) in priority order so each increment is independently implementable and testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`, `[US4]`) — required on user-story phases only
- Exact file paths are included in every task description

## Path Conventions

- Single Python package under `src/reality_check/` (`domain/`, `application/`, `infrastructure/`, `api/`, plus top-level composition roots `wiring.py` and `cli_app.py`)
- Tests under `tests/unit/` and `tests/integration/` (protected `tests/architecture/`, `uv.lock`, `.github/workflows/`, and strictness/import-linter sections of `pyproject.toml` remain untouched)

---

## Phase 1: Setup (Shared Baseline Verification)

**Purpose**: Confirm clean repository baseline gates before starting implementation (zero new dependencies required per `plan.md`).

- [X] T001 Verify clean baseline repository gates (`ruff`, `mypy`, `lint-imports`, `vulture`, `pylint`, `pytest`) and confirm `pyproject.toml` and `uv.lock` require no modifications

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared read-only graph storage, shared LLM client helper, and read-only application port required by all user stories.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T002 [P] Add `GraphPlane` enum (`GraphPlane.DOMAIN`, `GraphPlane.TECHNICAL`) and `DOMAIN_PLANE_NODE_TYPES` per `specs/002-graph-rag-harness/data-model.md` in `src/reality_check/domain/enums.py`
- [X] T003 [P] Add `LocalLlmTimeoutError` and shared `extract_chat_choice_content` helper in `src/reality_check/infrastructure/local_llm/client.py`, and refactor `src/reality_check/infrastructure/local_llm/linking_adapter.py` to reuse it without duplicate code
- [X] T004 Add `read_only: bool = False` startup schema validation (`KgMeta.schema_version`), `threading.Lock` query guard, and `load_all_nodes_and_edges()` to `LadybugGraphRepository` in `src/reality_check/infrastructure/ladybug_graph.py`
- [X] T005 Add read-only `GraphReadRepository` protocol per `specs/002-graph-rag-harness/contracts/internal-ports.md` in `src/reality_check/application/ports.py` and implement `load_all_nodes_and_edges()` on `FakeKnowledgeGraphRepository` in `tests/unit/application/fakes.py`
- [X] T006 Add offline integration tests covering `read_only=True` write rejection, missing/uninitialized database fail-fast, and `load_all_nodes_and_edges()` ordering in `tests/integration/infrastructure/test_ladybug_graph.py` (depends on T004)

**Checkpoint**: Read-only LadybugDB access, `GraphReadRepository`, and shared LLM client utilities are verified — user story implementation can begin.

---

## Phase 3: User Story 1 - Assess Requirement Quality with Knowledge Graph Context (Priority: P1) 🎯 MVP

**Goal**: Expose `POST /api/requirement-assessment` backed by deterministic GraphRAG retrieval (lexical/alias matching + optional hybrid vector matching + bounded 2-hop traversal preserving deprecated status and edge provenance) and strict `1`–`5` LLM assessment validation.

**Independent Test**: Submit a requirement referencing informal aliases (e.g., `"basket"`, `"item"`, `"buyer"`) or existing/missing domain capabilities to `POST /api/requirement-assessment` against a populated local database (with a mocked OpenAI-compatible HTTP transport in offline tests) and verify `200 OK`, deterministic `graph_evidence`, all 8 scores in `[1.0, 5.0]`, non-empty `rationale`, `suggested_user_story`, list-typed `suggested_acceptance_criteria`, and structured client/upstream errors.

### Implementation for User Story 1

- [X] T007 [P] [US1] Create frozen requirement assessment value objects and invariants in `src/reality_check/domain/assessment.py`, implementing all constraints defined in `specs/002-graph-rag-harness/data-model.md` for `RequirementInput.description`, `RequirementInput.user_story`, `RequirementInput.acceptance_criteria`, `GraphEvidence.node_ids`, `GraphEvidence.edge_ids`, `RetrievedGraphContext.seed_node_ids`, `RetrievedGraphContext.nodes`, `RetrievedGraphContext.edges`, `RetrievedGraphContext.evidence`, `RetrievedGraphContext.truncated`, `QualityScores.ambiguity_score`, `QualityScores.completeness_score`, `QualityScores.consistency_score`, `QualityScores.correctness_score`, `QualityScores.relevance_score`, `QualityScores.traceability_score`, `QualityScores.feasibility_score`, `QualityScores.overall_score`, `LlmAssessmentDraft.scores`, `LlmAssessmentDraft.rationale`, `LlmAssessmentDraft.suggested_user_story`, `LlmAssessmentDraft.suggested_acceptance_criteria`, `RequirementAssessment.schema_version`, `RequirementAssessment.rag_enabled`, `RequirementAssessment.graph_evidence`, `RequirementAssessment.scores`, `RequirementAssessment.rationale`, `RequirementAssessment.suggested_user_story`, and `RequirementAssessment.suggested_acceptance_criteria`
- [X] T008 [US1] Implement pure deterministic lexical/alias seed ranking (`extract_search_tokens`, `rank_lexical_seeds`), `merge_seed_ids`, and `bound_subgraph` per `specs/002-graph-rag-harness/data-model.md` in `src/reality_check/domain/retrieval.py` (depends on T007)
- [X] T009 [US1] Add `AssessmentProviderErrorCode`, `AssessmentProviderError`, and `RequirementAssessmentLlmProvider` protocol per `specs/002-graph-rag-harness/contracts/internal-ports.md` in `src/reality_check/application/ports.py` (depends on T007)
- [X] T010 [US1] Implement `AssessmentConfig` and RAG-enabled `RequirementAssessmentService` (deterministic lexical/alias retrieval, optional vector search when embeddings exist, bounded 2-hop traversal with `include_deprecated=True`, subgraph bounding, and structured `stderr` logging) in `src/reality_check/application/assessment_service.py` (depends on T005, T008, T009)
- [X] T011 [P] [US1] Implement `OpenAICompatibleAssessmentAdapter` (1–5 rubric prompt, deterministic context serialization, markdown JSON fence extraction, strict `LlmAssessmentDraft` validation, and `AssessmentProviderError` mapping) in `src/reality_check/infrastructure/local_llm/assessment_adapter.py` (depends on T003, T009)
- [X] T012 [P] [US1] Implement strict JSON request parsing (`parse_requirement_request` with list-or-string `acceptance_criteria` normalization and `65,536`-byte cap) and v1.0 response/error serialization (`assessment_to_dict`, `error_to_dict`) per `specs/002-graph-rag-harness/contracts/rest-api.md` in `src/reality_check/api/http_serializers.py` (depends on T007)
- [X] T013 [US1] Implement thin `GraphRagHttpApplication` (routing `POST /api/requirement-assessment`, mapping `400`/`404`/`405`/`413`/`422`/`502`/`503`/`504` errors, and emitting structured per-request `stderr` logs) and stdlib `create_http_server` (`ThreadingHTTPServer`) in `src/reality_check/api/http_server.py` (depends on T010, T012)

### Tests for User Story 1

- [X] T014 [P] [US1] Write offline unit tests for all value-object invariants, `1`–`5` score boundaries, lexical/alias ranking, deterministic tie-breaking, and hub subgraph bounding in `tests/unit/domain/test_assessment.py` and `tests/unit/domain/test_retrieval.py` (depends on T007, T008)
- [X] T015 [P] [US1] Add `FakeAssessmentLlmProvider` in `tests/unit/application/fakes.py` and write offline unit tests for RAG-enabled `RequirementAssessmentService` (alias expansion, deprecated endpoints retained, empty-graph fallback, optional vector hybrid retrieval, and identical repeat-run determinism) in `tests/unit/application/test_assessment_service.py` (depends on T010)
- [X] T016 [P] [US1] Write offline integration tests for `OpenAICompatibleAssessmentAdapter` using injected mock HTTP transport (valid JSON, fenced JSON, out-of-range/missing scores -> `LLM_INVALID_RESPONSE`, timeout -> `LLM_TIMEOUT`, transport error -> `LLM_UNAVAILABLE`) in `tests/integration/infrastructure/test_assessment_adapter.py` (depends on T011)
- [X] T017 [US1] Write offline integration tests for `POST /api/requirement-assessment` (direct `GraphRagHttpApplication` and live loopback `127.0.0.1:0` `ThreadingHTTPServer`, list vs. string `acceptance_criteria`, all error status codes, zero graph mutations, and structured `stderr` log assertions for `request_id`, `use_rag`, `evidence_nodes`, `evidence_edges`, `status`, and `duration_ms`) in `tests/integration/api/test_http_server.py` (depends on T013)

**Checkpoint**: User Story 1 (MVP) delivers grounded GraphRAG requirement assessment via `POST /api/requirement-assessment` and passes all unit and integration tests independently.

---

## Phase 4: User Story 2 - Baseline Requirement Assessment Without Graph RAG (Priority: P1)

**Goal**: Support optional `?use_rag=false` query parameter on `POST /api/requirement-assessment` to execute zero graph queries and return the identical v1.0 assessment schema (`rag_enabled: false`, empty `graph_evidence`).

**Independent Test**: Send the same requirement payload to `POST /api/requirement-assessment?use_rag=false`, verify 0 repository queries occur, `rag_enabled` is `false`, `graph_evidence` has empty `node_ids` and `edge_ids`, and invalid values like `?use_rag=maybe` fail with `400` without calling the LLM.

### Implementation for User Story 2

- [X] T018 [P] [US2] Implement `parse_use_rag_query` (default `True`, case-insensitive `"true"`/`"1"`/`"false"`/`"0"`, rejecting duplicate or invalid values with `INVALID_REQUEST`) per `specs/002-graph-rag-harness/contracts/rest-api.md` in `src/reality_check/api/http_serializers.py`
- [X] T019 [US2] Add `use_rag: bool = True` bypass path in `RequirementAssessmentService.assess` guaranteeing zero repository calls, `graph_context=None`, `rag_enabled=False`, and empty `GraphEvidence()` in `src/reality_check/application/assessment_service.py` (depends on T010)
- [X] T020 [US2] Wire `?use_rag` query parsing and `use_rag` log field into `POST /api/requirement-assessment` handling in `src/reality_check/api/http_server.py` (depends on T018, T019)

### Tests for User Story 2

- [X] T021 [P] [US2] Add unit tests confirming zero repository calls and identical assessment schema when `use_rag=False` in `tests/unit/application/test_assessment_service.py` (depends on T019)
- [X] T022 [P] [US2] Add integration tests for `?use_rag=false`, `?use_rag=true`, omitted `use_rag`, and invalid `?use_rag=invalid` (`400` before LLM call) in `tests/integration/api/test_http_server.py` (depends on T020)

**Checkpoint**: Both RAG-enabled and RAG-disabled modes of `POST /api/requirement-assessment` work cleanly and are independently verified.

---

## Phase 5: User Story 3 - Inspect the Local Knowledge Graph Snapshot (Priority: P2)

**Goal**: Expose `GET /api/knowledge-graph` returning a deterministic, versioned (`1.0`) node-and-edge JSON snapshot with summary counts, plane classification, human-readable labels, `has_embedding` (omitting raw embedding vectors), lifecycle status, and edge provenance.

**Independent Test**: Issue `GET /api/knowledge-graph` against a populated local database (with embeddings and deprecated endpoints) and against an empty initialized database, verifying deterministic ID ordering, zero raw embedding arrays, accurate summary totals, and valid empty output (`nodes: []`, `edges: []`).

### Implementation for User Story 3

- [X] T023 [P] [US3] Create frozen snapshot value objects and pure `build_knowledge_graph_snapshot` builder in `src/reality_check/domain/snapshot.py`, implementing all constraints defined in `specs/002-graph-rag-harness/data-model.md` for `SnapshotNode.id`, `SnapshotNode.node_type`, `SnapshotNode.plane`, `SnapshotNode.label`, `SnapshotNode.has_embedding`, `SnapshotNode.status`, `SnapshotNode.properties`, `SnapshotEdge.id`, `SnapshotEdge.edge_type`, `SnapshotEdge.source`, `SnapshotEdge.target`, `SnapshotEdge.verified`, `SnapshotEdge.confidence`, `SnapshotEdge.properties`, `PlaneNodeSummary.domain`, `PlaneNodeSummary.technical`, `CrossLayerEdgeSummary.verified`, `CrossLayerEdgeSummary.unverified`, `GraphSnapshotSummary.total_nodes`, `GraphSnapshotSummary.total_edges`, `GraphSnapshotSummary.nodes_by_type`, `GraphSnapshotSummary.edges_by_type`, `GraphSnapshotSummary.nodes_by_plane`, `GraphSnapshotSummary.cross_layer_edges`, `KnowledgeGraphSnapshot.schema_version`, `KnowledgeGraphSnapshot.summary`, `KnowledgeGraphSnapshot.nodes`, and `KnowledgeGraphSnapshot.edges`
- [X] T024 [US3] Implement `KnowledgeGraphSnapshotService` over `GraphReadRepository.load_all_nodes_and_edges()` in `src/reality_check/application/assessment_service.py` (depends on T005, T023)
- [X] T025 [P] [US3] Implement `snapshot_to_dict` v1.0 serializer per `specs/002-graph-rag-harness/contracts/rest-api.md` in `src/reality_check/api/http_serializers.py` (depends on T023)
- [X] T026 [US3] Register `GET /api/knowledge-graph` route (and `405` for non-GET methods) in `GraphRagHttpApplication` in `src/reality_check/api/http_server.py` (depends on T024, T025)

### Tests for User Story 3

- [X] T027 [P] [US3] Write offline unit tests for `build_knowledge_graph_snapshot` (all 10 node types, derived labels, plane/cross-layer counts, embedding omission, deprecated status, deterministic ID sorting, and empty graph) in `tests/unit/domain/test_snapshot.py` (depends on T023)
- [X] T028 [P] [US3] Add unit tests for `KnowledgeGraphSnapshotService` in `tests/unit/application/test_assessment_service.py` and integration tests for `GET /api/knowledge-graph` (populated graph, deprecated endpoints, `has_embedding` without raw vectors, empty initialized database) in `tests/integration/api/test_http_server.py` (depends on T026)

**Checkpoint**: Both REST endpoints (`POST /api/requirement-assessment` and `GET /api/knowledge-graph`) are complete and verified.

---

## Phase 6: User Story 4 - Launch Web Server with Local Database Input Parameter (Priority: P2)

**Goal**: Provide `reality-check serve --db <path>` CLI entrypoint with fail-fast read-only database startup validation, lazy top-level server/LLM wiring, and clean shutdown while keeping `reality-check ingest` free of web/LLM imports at startup.

**Independent Test**: Launch `reality-check serve --db <path>` sequentially against two different local `.lbdb` files (on ephemeral `--port 0`) to confirm distinct `GET /api/knowledge-graph` snapshots, verify nonexistent/corrupt `--db` exits immediately with non-zero code (`3`) and `stderr` diagnostics before binding, and verify `reality-check ingest` does not import `http_server` or `local_llm`.

### Implementation for User Story 4

- [X] T029 [US4] Extend `src/reality_check/api/cli.py` with `ServeRunOptions`, `serve` subcommand (`--db`, `--host`, `--port`, `--enable-embeddings`, and shared provider argument helper per `specs/002-graph-rag-harness/contracts/cli-serve.md`), and command dispatch without importing `http_server` or `local_llm`, preserving backward compatibility for existing `ingest` signatures (`CliRunOptions`, `parse_cli_args`, `run_cli`)
- [X] T030 [US4] Add lazy `WiredGraphRagServerSession` and `create_graph_rag_server_session` composition root (opening `LadybugGraphRepository(..., read_only=True)` before binding `ThreadingHTTPServer`, wiring `OpenAICompatibleAssessmentAdapter` and optional `OpenAICompatibleEmbeddingAdapter`, and closing cleanly) in `src/reality_check/wiring.py` (depends on T011, T013, T026, T029)
- [X] T031 [US4] Update `src/reality_check/cli_app.py` to dispatch `ingest` and `serve`, emit structured `server_started`/`server_error` `stderr` logs, handle graceful shutdown, and return deterministic exit codes (`0`, `2`, `3`) per `specs/002-graph-rag-harness/contracts/cli-serve.md` (depends on T029, T030)

### Tests for User Story 4

- [X] T032 [US4] Write offline integration tests for `reality-check serve --db <path>` (distinct `.lbdb` snapshots, missing/unreadable/corrupt DB fail-fast exit `3` before bind, invalid CLI args exit `2`, `reality-check ingest` startup import isolation, and structured `stderr` log assertions for `server_started` and `server_error`) in `tests/integration/api/test_cli_serve.py` (depends on T031)

**Checkpoint**: All 4 user stories are wired end-to-end through `reality-check serve --db <path>` and independently verified.

---

## Phase 7: Polish & Cross-Cutting Verification

**Purpose**: End-to-end quickstart verification and mandatory repository quality gates across all layers.

- [X] T033 Validate end-to-end scenarios against the `examples/ecommerce/` sample bundle per `specs/002-graph-rag-harness/quickstart.md` (populated DB, empty DB, RAG on/off, `< 1s` snapshot performance, and zero DB mutations)
- [X] T034 Run all mandatory verification gates (`uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run lint-imports`, `uv run vulture`, `uv run pylint --disable=all --enable=duplicate-code src`, `uv run pytest`, `uv audit --frozen --preview-features audit-command`, and `uv run mutmut run`) and resolve any findings to maintain `>= 80%` branch coverage and `>= 80%` mutation kill score on `src/reality_check/domain/` and `src/reality_check/application/`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — starts immediately.
- **Phase 2 (Foundational)**: Depends on Phase 1 — BLOCKS all user stories (`US1`–`US4`).
- **Phase 3 (`US1`, P1 — MVP)**: Depends on Phase 2.
- **Phase 4 (`US2`, P1)**: Depends on Phase 3 (`T010`, `T013`).
- **Phase 5 (`US3`, P2)**: Depends on Phase 2 (`T002`, `T005`) for domain/service/serializer (`T023`–`T025`); HTTP route registration (`T026`) integrates with `src/reality_check/api/http_server.py` from `T013`.
- **Phase 6 (`US4`, P2)**: Depends on `US1` (`T011`, `T013`) and `US3` (`T026`) so the CLI `serve` composition root wires both REST endpoints.
- **Phase 7 (Polish)**: Depends on Phases 3–6 completion.

### Parallel Opportunities

- **Phase 2**: `T002` (`domain/enums.py`) and `T003` (`infrastructure/local_llm/client.py` + `linking_adapter.py`) can run in parallel with `T004` (`infrastructure/ladybug_graph.py`).
- **Phase 3 (US1)**: Once `T007` completes, `T011` (`assessment_adapter.py`), `T012` (`http_serializers.py`), and `T014` (`test_assessment.py` / `test_retrieval.py`) can run in parallel; once `T010` and `T011` complete, `T015` and `T016` can run in parallel.
- **Phase 4 (US2)**: `T018` (`http_serializers.py`) and `T019` (`assessment_service.py`) can run in parallel; `T021` and `T022` can run in parallel.
- **Phase 5 (US3)**: `T023` (`domain/snapshot.py`) can start right after Phase 2 in parallel with `US1`/`US2`; `T025` (`http_serializers.py`) and `T027` (`test_snapshot.py`) can run in parallel once `T023` completes. *(Note: `T012`, `T018`, and `T025` all edit `src/reality_check/api/http_serializers.py`, so serialize them in order if working across stories concurrently.)*

### Parallel Example: User Story 1

```bash
# After T007 and T009 complete, run adapter, serializer, and domain unit tests in parallel:
Task: "T011 [P] [US1] Implement OpenAICompatibleAssessmentAdapter in src/reality_check/infrastructure/local_llm/assessment_adapter.py"
Task: "T012 [P] [US1] Implement request/response serializers in src/reality_check/api/http_serializers.py"
Task: "T014 [P] [US1] Write domain unit tests in tests/unit/domain/test_assessment.py and tests/unit/domain/test_retrieval.py"
```

### Parallel Example: User Story 3

```bash
# After T023 completes, run serializer and domain unit tests in parallel:
Task: "T025 [P] [US3] Implement snapshot_to_dict in src/reality_check/api/http_serializers.py"
Task: "T027 [P] [US3] Write unit tests in tests/unit/domain/test_snapshot.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 + User Story 2)

1. Complete Phase 1 (Setup) + Phase 2 (Foundational read-only storage & shared LLM helper).
2. Complete Phase 3 (`US1` — GraphRAG `POST /api/requirement-assessment`) and validate independently via unit + integration tests.
3. Complete Phase 4 (`US2` — `?use_rag=false` LLM-only baseline) to unlock side-by-side RAG vs. baseline evaluation.

### Full Harness Delivery

4. Complete Phase 5 (`US3` — `GET /api/knowledge-graph` snapshot endpoint).
5. Complete Phase 6 (`US4` — `reality-check serve --db <path>` CLI entrypoint and lazy composition root).
6. Complete Phase 7 (Quickstart validation + full `ruff` / `mypy` / `lint-imports` / `vulture` / `pylint` / `pytest` / `uv audit` / `mutmut` gate).

---

## Notes

- Zero protected paths (`uv.lock`, `.github/workflows/`, `[tool.importlinter]`/`[tool.mypy]` in `pyproject.toml`, `tests/architecture/`) are touched by any task.
- Keep functions within Ruff limits (`C901 <= 10`, `max-args <= 5`, `max-branches <= 12`, `max-statements <= 50`) and avoid 6+ duplicated lines (`pylint` R0801).
- All automated tests run 100% offline with zero live network or external LLM server calls.
