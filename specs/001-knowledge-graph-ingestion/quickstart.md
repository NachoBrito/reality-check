# Quickstart Validation Guide: Local Knowledge Graph & Multi-Format Ingestion

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28
**Contracts**: [input-formats.md](./contracts/input-formats.md) | [cli-and-report.md](./contracts/cli-and-report.md) | [library-and-ports.md](./contracts/library-and-ports.md)
**Data Model**: [data-model.md](./data-model.md)

---

## Prerequisites

- Python `>=3.15` managed by `uv` (`uv sync --frozen --dev`).
- Local sample e-commerce artifacts under `examples/ecommerce/ingest/`:
  - `domain_model.yaml`
  - `orders_catalog_api.yaml`
  - `orders_catalog_api_v2.yaml` (updated spec with modified + removed endpoint)
  - `ui_catalog.json`
  - `schema_org_ecommerce.jsonld`
- *(Optional, only for Scenario 5)* Local OpenAI-compatible model server(s) such as `llama.cpp` `llama-server` (e.g., an embedding instance with `llama-server --embedding --port 8081` and/or a chat instance with `llama-server --port 8080`, or a single router/Ollama endpoint).

---

## Scenario 1: Full Deterministic Multi-Format Ingestion (Offline Default)

Run deterministic ingestion across all four artifact formats into a fresh local LadybugDB graph:

```bash
uv run python -m reality_check.cli_app ingest \
  --db /tmp/reality-check-demo.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

**Expected outcome**:
- Exit code `0`.
- `stdout` outputs a valid JSON `IngestionReport` (`schema_version: "1.0"`, `status: "success"`).
- All 10 node types (`DomainEntity`, `Attribute`, `TermAlias`, `BusinessRule`, `StandardConcept`, `Service`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, `UIComponent`) and all deterministic Stage 1 edges (`verified: true`) are created.
- `embeddings.enabled` is `false`; zero model/network calls occur.
- `stderr` contains structured run logs (`run_id`, counts, `duration_ms`).

---

## Scenario 2: Idempotent Re-Ingestion (Zero Duplicates)

Re-run the exact same command against `/tmp/reality-check-demo.lbdb`:

```bash
uv run python -m reality_check.cli_app ingest \
  --db /tmp/reality-check-demo.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

**Expected outcome**:
- Exit code `0`.
- `nodes.total_created == 0`, `nodes.total_updated == 0`, `edges.total_created == 0`, `edges.total_updated == 0`.
- `nodes.total_unchanged` and `edges.total_unchanged` equal the full counts from Scenario 1 (zero duplicates).

---

## Scenario 3: Incremental Service Update & Endpoint Deprecation

Re-ingest an updated OpenAPI specification that updates one endpoint and removes a legacy endpoint:

```bash
uv run python -m reality_check.cli_app ingest \
  --db /tmp/reality-check-demo.lbdb \
  --openapi examples/ecommerce/ingest/orders_catalog_api_v2.yaml
```

**Expected outcome**:
- Exit code `0`.
- Updated endpoint increments `nodes.by_type.Endpoint.updated`.
- Removed endpoint appears in `deprecated_endpoints` and its persisted `status` is `deprecated` (retained without duplicates).
- Existing `verified: true` cross-layer edges on unchanged artifacts remain intact.

---

## Scenario 4: Fail-Fast Pre-Write Validation & Referential Integrity

Attempt ingestion with a malformed file or an unresolved explicit mapping (e.g., `x-domain-entity: UnknownEntity`):

```bash
uv run python -m reality_check.cli_app ingest \
  --db /tmp/reality-check-demo.lbdb \
  --openapi tests/fixtures/ecommerce/invalid_unresolved_ref.yaml
```

**Expected outcome**:
- Exit code `2`.
- `stdout` JSON report shows `status: "failed"`, `nodes.total_created == 0`, `nodes.total_updated == 0`, `edges.total_created == 0`, and non-empty `errors` with `code: "UNRESOLVED_REFERENCE"`, offending file path, field location, and actionable message.
- Existing graph in `/tmp/reality-check-demo.lbdb` is completely unchanged.

---

## Scenario 5: Opt-In Local `llama.cpp` Embeddings & Stage 2 Assisted Linking

With local OpenAI-compatible `llama-server` instance(s) running (separate ports or a single router URL), run with opt-in flags:

```bash
uv run python -m reality_check.cli_app ingest \
  --db /tmp/reality-check-demo.lbdb \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json \
  --enable-embeddings \
  --enable-stage2 \
  --embedding-url http://localhost:8081 \
  --llm-url http://localhost:8080
```

**Expected outcome**:
- Exit code `0` (or `3` with zero partial mutations if the local server is unreachable/times out).
- `embeddings.enabled` is `true` and embeddings are stored for `DomainEntity`, `TermAlias`, `Endpoint`, and `UIComponent`.
- Candidate links for previously unmapped artifacts appear in `inferred_links_pending_review` with `verified: false` and `confidence` in `[0.0, 1.0]`.
- Existing `verified: true` edges are never overwritten or downgraded.

---

## Scenario 6: Programmatic Hybrid Retrieval & Quality Verification Gate

Verify programmatic graph traversal, alias resolution, vector similarity search, and hybrid retrieval via the offline test suite and full repository quality gates:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run lint-imports
uv run vulture
uv run pylint --disable=all --enable=duplicate-code src
uv run pytest
uv run mutmut run
```

**Expected outcome**:
- Every static check, architecture check, and offline test passes with `>= 80%` branch coverage and `>= 80%` `mutmut` kill score on `domain/` and `application/`.
