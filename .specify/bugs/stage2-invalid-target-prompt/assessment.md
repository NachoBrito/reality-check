# Bug Assessment: Stage 2 Prompt Missing Edge-Type Constraints & Tight Default Timeout

- **Slug**: stage2-invalid-target-prompt
- **Created**: 2026-12-29
- **Source**: pasted text
- **Verdict**: valid
- **Severity**: medium

## Report (verbatim or summarized)

1. Running Stage 2 assisted linking against a local `llama.cpp` server (`http://localhost:8080/v1/chat/completions`) timed out under the default 30-second timeout:
   > `"Stage 2 link inference failed: Local model server request to 'http://localhost:8080/v1/chat/completions' failed: timed out"`
2. After increasing `--provider-timeout`, ingestion succeeded (`duration_ms: 22214`, `embeddings.generated: 17`), but Stage 2 emitted a `STAGE2_INVALID_TARGET` warning and produced `0` accepted inferred links:
   ```json
   {
     "code": "STAGE2_INVALID_TARGET",
     "file": "stage2",
     "location": "MAPS_TO:prop:Commerce Core API:shared:ProductResponse:subtitle->entity:Product",
     "message": "Skipped Stage 2 candidate referencing unknown or mismatched node type."
   }
   ```

## Symptom

When running Stage 2 assisted cross-layer linking against a local `llama-server` instance, requests frequently time out under the default `30.0`s timeout, and when inference completes, the LLM proposes cross-layer edges with mismatched target node types (for example, `MAPS_TO` targeting a `DomainEntity` `entity:...` instead of an `Attribute` `attr:...`), causing `filter_stage2_candidates` to discard the proposals with `STAGE2_INVALID_TARGET`. Expected behavior is a realistic default local-model timeout and a Stage 2 system prompt that explicitly instructs the model on the exact allowed `(source -> target)` node types and ID prefixes for every `edge_type`.

## Reproduction

1. Start local `llama-server` instances for embeddings (`--embedding --port 8081`) and chat completions (`--port 8080`).
2. Run `uv run reality-check ingest --db /tmp/reality-check-demo.lbdb --standard-vocab examples/ecommerce/schema_org_ecommerce.jsonld --domain examples/ecommerce/domain_model.yaml --openapi examples/ecommerce/orders_catalog_api.yaml --ui-catalog examples/ecommerce/ui_catalog.json --enable-embeddings --enable-stage2 --embedding-url http://localhost:8081 --llm-url http://localhost:8080` without `--provider-timeout`.
3. Observe a `PROVIDER_ERROR` timeout when local inference exceeds `30.0` seconds.
4. Re-run with `--provider-timeout 180` and inspect `warnings` in the JSON report: observe `STAGE2_INVALID_TARGET` for `MAPS_TO:prop:...->entity:Product`.

## Suspected Code Paths

- `src/reality_check/infrastructure/local_llm/linking_adapter.py:11-17` — `SYSTEM_PROMPT` lists the five allowed `edge_type` names (`IMPLEMENTS|MAPS_TO|READS|WRITES|RENDERS`) and output JSON shape, but omits the mandatory `(source_type -> target_type)` schema rules and ID prefixes (`dto:` → `entity:`, `prop:` → `attr:`, `endpoint:` → `entity:`, `ui:` → `entity:`), leaving local models to guess invalid target types.
- `src/reality_check/domain/edges.py:24-28` — `EDGE_ENDPOINTS` defines the canonical source/target `NodeType` pairs enforced downstream (`MAPS_TO: (SCHEMA_PROPERTY, ATTRIBUTE)`, `IMPLEMENTS: (SCHEMA_DTO, DOMAIN_ENTITY)`, `READS/WRITES: (ENDPOINT, DOMAIN_ENTITY)`, `RENDERS: (UI_COMPONENT, DOMAIN_ENTITY)`).
- `src/reality_check/domain/validation.py:134-156` — `filter_stage2_candidates` correctly rejects mismatched targets with `STAGE2_INVALID_TARGET` (defensive guard works as designed; the bug is upstream in `SYSTEM_PROMPT`).
- `src/reality_check/api/cli.py:30` and `src/reality_check/api/cli.py:67` — `ProviderSettings.provider_timeout` and `--provider-timeout` default to `30.0` seconds, which is too tight for local CPU/hybrid `llama-server` chat inference over JSON context payloads.
- `src/reality_check/infrastructure/local_llm/client.py:60` — `LocalLlmClient.__init__` also defaults `timeout_seconds` to `30.0`.

## Root Cause Hypothesis

**Confidence: high.** Two coupled defects degrade out-of-the-box Stage 2 usability with local `llama.cpp` models: (1) `SYSTEM_PROMPT` in `linking_adapter.py:11-17` tells the model to link "technical artifacts and canonical e-commerce domain entities/attributes" without binding each `edge_type` to its exact allowed source list and target list (`unmapped_properties` + `MAPS_TO` → `attributes` `attr:...`, whereas `IMPLEMENTS`/`READS`/`WRITES`/`RENDERS` → `domain_entities` `entity:...`), causing smaller local LLMs to target `entity:...` from `MAPS_TO`; and (2) the default `30.0`s HTTP timeout in `cli.py` and `client.py` leaves insufficient headroom for cold-start or CPU-bound local `llama-server` completions.

## Proposed Remediation

**Preferred**:
1. Tighten `SYSTEM_PROMPT` in `src/reality_check/infrastructure/local_llm/linking_adapter.py` to explicitly specify the exact `(source -> target)` contract for all five Stage 2 edge types, instructing the model to copy exact `node_id` values only from the matching context lists and to omit weak/unrelated artifacts (returning an empty `candidates` array when no valid match exists):
   - `IMPLEMENTS`: `source_id` from `unmapped_dtos` (`dto:...`) → `target_id` from `domain_entities` (`entity:...`), requires `coverage` (`full` or `partial`).
   - `MAPS_TO`: `source_id` from `unmapped_properties` (`prop:...`) → `target_id` from `attributes` (`attr:...`) ONLY (never `entity:...`).
   - `READS` / `WRITES`: `source_id` from `unmapped_endpoints` (`endpoint:...`) → `target_id` from `domain_entities` (`entity:...`), requires `operation`.
   - `RENDERS`: `source_id` from `unmapped_ui_components` (`ui:...`) → `target_id` from `domain_entities` (`entity:...`).
2. Raise the default local provider timeout from `30.0` seconds to `120.0` seconds in `ProviderSettings.provider_timeout`, `--provider-timeout` (`src/reality_check/api/cli.py`), and `LocalLlmClient.__init__` (`src/reality_check/infrastructure/local_llm/client.py`), and sync the documented default across `docs/guides/knowledge-graph-ingestion.md`, `specs/001-knowledge-graph-ingestion/contracts/cli-and-report.md`, `specs/001-knowledge-graph-ingestion/contracts/library-and-ports.md`, and `specs/001-knowledge-graph-ingestion/research.md`.

**Alternatives**:
- Keep a `30.0`s default for embeddings and introduce a separate `--llm-timeout` flag for Stage 2 chat completions. *Trade-off*: adds an extra CLI flag (more surface area than needed under Constitution Principle 1) when a single `120.0`s default safely covers both embeddings and chat inference while remaining explicitly bounded and overridable via `--provider-timeout`.
- Auto-coerce invalid `MAPS_TO` targets in `linking_adapter.py`. *Trade-off*: unsafe because guessing an attribute from an entity name would fabricate ungrounded links; keeping strict rejection in `filter_stage2_candidates` while fixing `SYSTEM_PROMPT` preserves schema integrity.

**Files likely to change**:
- `src/reality_check/infrastructure/local_llm/linking_adapter.py`
- `src/reality_check/infrastructure/local_llm/client.py`
- `src/reality_check/api/cli.py`
- `tests/integration/infrastructure/test_local_llm_adapters.py`
- `tests/integration/api/test_cli_and_library.py`
- `docs/guides/knowledge-graph-ingestion.md`
- `specs/001-knowledge-graph-ingestion/contracts/cli-and-report.md`
- `specs/001-knowledge-graph-ingestion/contracts/library-and-ports.md`
- `specs/001-knowledge-graph-ingestion/research.md`

**Tests to add or update**:
- Regression test in `tests/integration/infrastructure/test_local_llm_adapters.py` asserting that the system prompt sent to `/v1/chat/completions` explicitly documents every Stage 2 `edge_type` paired with its exact source/target node lists (`unmapped_properties`/`attributes` for `MAPS_TO`, `unmapped_dtos`/`domain_entities` for `IMPLEMENTS`, `unmapped_endpoints`/`domain_entities` for `READS`/`WRITES`, `unmapped_ui_components`/`domain_entities` for `RENDERS`), and asserting `LocalLlmClient()` default timeout equals `120.0`.
- Regression test in `tests/integration/api/test_cli_and_library.py` asserting `parse_cli_args` defaults `provider.provider_timeout` to `120.0` while preserving explicit `--provider-timeout` overrides.

## Risks & Considerations

- **Execution bounds (Constitution Principle 7)**: Timeout remains strictly bounded (`120.0`s default, validated `> 0`) and overridable via `--provider-timeout`; no unbounded waits or retries are introduced.
- **Prompt size**: Expanding `SYSTEM_PROMPT` adds ~70 tokens per Stage 2 request—negligible relative to local model context windows and well worth eliminating invalid candidate churn.
- **No schema or API breakage**: CLI flag names and `IngestionReport` JSON schema (`1.0`) remain backward-compatible; only the default timeout value and prompt instructions improve.

## Open Questions

- None — default timeout target (`120.0`s) can be adjusted during `/speckit-bug-fix` if a higher default (such as `180.0`s) is preferred for slower CPU-only models.
