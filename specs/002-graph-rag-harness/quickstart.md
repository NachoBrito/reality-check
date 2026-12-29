# Quickstart Validation Guide: GraphRAG Requirement Assessment Harness

**Feature**: `002-graph-rag-harness` | **Spec**: [spec.md](./spec.md) | **Contracts**: [REST API](./contracts/rest-api.md), [CLI Serve](./contracts/cli-serve.md)

This guide defines runnable end-to-end validation scenarios proving all acceptance criteria for the GraphRAG harness.

---

## Prerequisites

1. Python 3.15+ environment installed with `uv sync`.
2. A local knowledge graph database populated via the existing Feature 001 sample bundle:

```bash
uv run reality-check ingest \
  --db /tmp/ecommerce.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

3. An OpenAI-compatible local language model server (e.g., `llama-server` or Ollama) running on `http://localhost:8080` (or another `--provider-url`), for live manual verification. *(Automated `pytest` suites run 100% offline using injected mock transports and fakes.)*

---

## Scenario 1: Fail-Fast Startup on Missing Database (US4 / FR-001)

```bash
uv run reality-check serve --db /tmp/nonexistent.lbdb
```

**Expected Outcome**:
- Exits immediately with non-zero exit code (`3`) before binding any port.
- Prints a structured error message to `stderr` identifying the missing/unreadable database path.

---

## Scenario 2: Start Web Server Against Local Database (US4 / FR-001, FR-003)

```bash
uv run reality-check serve \
  --db /tmp/ecommerce.lbdb \
  --host 127.0.0.1 \
  --port 8000 \
  --provider-url http://localhost:8080 \
  --llm-model default
```

**Expected Outcome**:
- Opens `/tmp/ecommerce.lbdb` in strictly read-only mode, verifies `KgMeta.schema_version == "1"`, logs `event=server_started` to `stderr`, and listens on `http://127.0.0.1:8000`.

---

## Scenario 3: Inspect the Local Knowledge Graph (US3 / FR-010, FR-011)

```bash
curl -s http://127.0.0.1:8000/api/knowledge-graph | python3 -m json.tool
```

**Expected Outcome**:
- Returns `200 OK` with `schema_version: "1.0"`, accurate `summary` counts (`total_nodes`, `total_edges`, `nodes_by_type`, `edges_by_type`, `nodes_by_plane`, `cross_layer_edges`), sorted `nodes` (with `plane`, `label`, `has_embedding`, `status`, `properties` and zero raw float arrays), and sorted directed `edges` (with `verified`, `confidence`, `properties`).
- Re-running against a freshly initialized empty database returns `200 OK` with `"nodes": []`, `"edges": []`, and zeroed summary counts.

---

## Scenario 4: Assess Requirement with GraphRAG Enabled (US1 / FR-004–FR-007)

```bash
curl -s -X POST http://127.0.0.1:8000/api/requirement-assessment \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Allow buyers to remove an item from their basket before checkout.",
    "user_story": "As a buyer, I want to remove items from my basket so that I only pay for what I want.",
    "acceptance_criteria": [
      "Given a basket with items, when the buyer removes an item, then the basket total updates."
    ]
  }' | python3 -m json.tool
```

**Expected Outcome**:
- Returns `200 OK` with `schema_version: "1.0"`, `rag_enabled: true`, non-empty sorted `graph_evidence.node_ids` and `graph_evidence.edge_ids` referencing resolved aliases (`basket` -> `Cart`, `item` -> `Product`, `buyer` -> `Customer`) and connected technical artifacts.
- All 8 scores (`ambiguity_score`, `completeness_score`, `consistency_score`, `correctness_score`, `relevance_score`, `traceability_score`, `feasibility_score`, `overall_score`) are finite numbers within `[1.0, 5.0]` (higher = better).
- `rationale` and `suggested_user_story` are non-empty strings; `suggested_acceptance_criteria` is a non-empty list of strings.
- Submitting `acceptance_criteria` as a single free-text string instead of a list also returns `200 OK` with `suggested_acceptance_criteria` as a list of strings.

---

## Scenario 5: Baseline Assessment with GraphRAG Disabled (US2 / FR-008)

```bash
curl -s -X POST "http://127.0.0.1:8000/api/requirement-assessment?use_rag=false" \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Allow buyers to remove an item from their basket before checkout.",
    "user_story": "As a buyer, I want to remove items from my basket so that I only pay for what I want.",
    "acceptance_criteria": "Basket total updates when an item is removed."
  }' | python3 -m json.tool
```

**Expected Outcome**:
- Executes zero knowledge graph queries.
- Returns `200 OK` conforming to the identical response schema with `rag_enabled: false` and `"graph_evidence": {"node_ids": [], "edge_ids": []}`.

---

## Scenario 6: Client Validation & Error Handling (FR-004, FR-008, FR-009)

```bash
# Invalid query parameter -> 400 Bad Request
curl -i -X POST "http://127.0.0.1:8000/api/requirement-assessment?use_rag=maybe" \
  -H "Content-Type: application/json" \
  -d '{"description": "Test"}'

# Completely empty requirement -> 422 Unprocessable Entity
curl -i -X POST http://127.0.0.1:8000/api/requirement-assessment \
  -H "Content-Type: application/json" \
  -d '{"description": "   ", "user_story": "", "acceptance_criteria": []}'
```

**Expected Outcome**:
- Both requests are rejected with structured JSON error envelopes (`{"error": {"code", "message", "request_id"}}`) without calling the language model.

---

## Automated Offline Verification Gate

All repository quality and offline test gates MUST pass:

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
