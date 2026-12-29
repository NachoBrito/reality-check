# CLI & Ingestion Report Contract

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28

---

## 1. CLI Command Contract

### Invocation
```bash
uv run python -m reality_check.cli_app ingest [OPTIONS]
```
*(Optionally exposed as `reality-check ingest [OPTIONS]` via `[project.scripts]` if `pyproject.toml` update is approved.)*

### Arguments & Flags

| Flag | Required | Repeatable | Default | Description |
| --- | --- | --- | --- | --- |
| `--db PATH` | Yes | No | — | Path to local embedded LadybugDB knowledge graph file (e.g., `.lbdb`, created automatically if missing). |
| `--domain PATH` | No | Yes | `[]` | Path to a Domain Model YAML/JSON file. |
| `--openapi PATH` | No | Yes | `[]` | Path to an OpenAPI 3.0/3.1 YAML/JSON specification file. |
| `--ui-catalog PATH` | No | Yes | `[]` | Path to a UI Component Catalog JSON/YAML manifest file. |
| `--standard-vocab PATH` | No | Yes | `[]` | Path to a Standard Vocabulary JSON/JSON-LD file. |
| `--enable-embeddings` | No | No | `false` | Opt in to generating embeddings via an OpenAI-compatible local server (`llama.cpp`, Ollama, etc.). |
| `--enable-stage2` | No | No | `false` | Opt in to Stage 2 assisted cross-layer link inference via an OpenAI-compatible local server. |
| `--provider-url URL` | No | No | `http://localhost:8080` | Default base URL for the OpenAI-compatible local server (used when `--embedding-url`/`--llm-url` are omitted). |
| `--embedding-url URL` | No | No | `None` | Optional dedicated base URL for `/v1/embeddings` (useful for running a separate `llama-server --embedding` instance). |
| `--llm-url URL` | No | No | `None` | Optional dedicated base URL for `/v1/chat/completions` (useful for running a separate chat `llama-server` instance). |
| `--embedding-model NAME` | No | No | `default` | Embedding model identifier sent to `/v1/embeddings` (used only with `--enable-embeddings`). |
| `--llm-model NAME` | No | No | `default` | Chat model identifier sent to `/v1/chat/completions` (used only with `--enable-stage2`). |
| `--provider-timeout SECONDS` | No | No | `120.0` | Explicit timeout in seconds for local model server requests. |

*Validation*: At least one input artifact (`--domain`, `--openapi`, `--ui-catalog`, or `--standard-vocab`) MUST be provided; otherwise the CLI exits with code `2`.

### Startup Isolation Rule (Constitution Principle 6)
- When neither `--enable-embeddings` nor `--enable-stage2` is set, the CLI MUST NOT import any `local_llm`/HTTP/LLM modules and MUST run 100% offline.

### Stream & Exit Code Discipline
- **`stdout`**: Exclusively the machine-readable JSON `IngestionReport` (valid JSON object, UTF-8, single document).
- **`stderr`**: Exclusively structured stdlib `logging` events containing real run fields (`run_id`, `db_path`, `sources`, `status`, `nodes_created`, `nodes_updated`, `edges_created`, `edges_updated`, `duration_ms`, `error_count`).
- **Exit Codes**:
  - `0`: Ingestion succeeded with zero errors.
  - `2`: Input schema validation error, duplicate natural key conflict, or unresolved cross-artifact reference (zero graph mutations applied).
  - `3`: Filesystem I/O error, storage/database error, or opt-in local model provider failure/timeout (zero partial graph mutations committed).

---

## 2. Durable `IngestionReport` JSON Schema (`schema_version = "1.0"`)

Emitted to `stdout` on every run (both success and failure, so automation can always parse structured errors):

```json
{
  "schema_version": "1.0",
  "run_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "success",
  "duration_ms": 42,
  "sources": [
    { "kind": "domain_model", "path": "examples/ecommerce/domain_model.yaml" },
    { "kind": "openapi", "path": "examples/ecommerce/orders_catalog_api.yaml" },
    { "kind": "ui_catalog", "path": "examples/ecommerce/ui_catalog.json" },
    { "kind": "standard_vocab", "path": "examples/ecommerce/schema_org_ecommerce.jsonld" }
  ],
  "nodes": {
    "total_created": 24,
    "total_updated": 0,
    "total_unchanged": 0,
    "by_type": {
      "DomainEntity": { "created": 4, "updated": 0, "unchanged": 0 },
      "Attribute": { "created": 8, "updated": 0, "unchanged": 0 },
      "TermAlias": { "created": 3, "updated": 0, "unchanged": 0 },
      "BusinessRule": { "created": 1, "updated": 0, "unchanged": 0 },
      "StandardConcept": { "created": 4, "updated": 0, "unchanged": 0 },
      "Service": { "created": 1, "updated": 0, "unchanged": 0 },
      "Endpoint": { "created": 3, "updated": 0, "unchanged": 0 }
    }
  },
  "edges": {
    "total_created": 31,
    "total_updated": 0,
    "total_unchanged": 0,
    "verified_created": 8,
    "verified_updated": 0,
    "inferred_created": 0,
    "inferred_updated": 0,
    "by_type": {
      "HAS_ATTRIBUTE": { "created": 8, "updated": 0, "unchanged": 0 },
      "IMPLEMENTS": { "created": 2, "updated": 0, "unchanged": 0 }
    }
  },
  "embeddings": {
    "enabled": false,
    "generated": 0
  },
  "deprecated_endpoints": [
    {
      "node_id": "endpoint:Orders Service:cancelOrderLegacy",
      "service_name": "Orders Service",
      "operation_id": "cancelOrderLegacy"
    }
  ],
  "unmapped": {
    "domain_entities": ["entity:Payment"],
    "endpoints": ["endpoint:Orders Service:healthCheck"],
    "schema_dtos": ["dto:Orders Service:response:HealthResponse"],
    "schema_properties": [],
    "ui_components": ["ui:@acme/ui/Footer:FooterBar"]
  },
  "inferred_links_pending_review": [
    {
      "edge_id": "edge:...",
      "edge_type": "RENDERS",
      "source_id": "ui:@acme/ui/Footer:FooterBar",
      "target_id": "entity:Store",
      "confidence": 0.72,
      "verified": false
    }
  ],
  "warnings": [],
  "errors": [
    {
      "code": "UNRESOLVED_REFERENCE",
      "file": "examples/ecommerce/ui_catalog.json",
      "location": "components[0].renders[0]",
      "message": "Unknown DomainEntity 'NonExistentEntity' referenced by UI component 'ProductCard'."
    }
  ]
}
```

### Report Invariants
- `status` is `"success"` if and only if `errors` is empty; otherwise `"failed"`.
- On `"failed"`, `nodes.total_created == 0`, `nodes.total_updated == 0`, `edges.total_created == 0`, and `edges.total_updated == 0` (confirming zero mutations on fail-fast).
- All keys and lists are deterministically sorted (`node_id`, `edge_id`, `by_type` keys) for reproducible diffs and snapshot testing.
