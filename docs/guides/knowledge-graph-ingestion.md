# Knowledge Graph Ingestion User Guide

This guide explains how to populate and update the local knowledge graph in `reality-check`.

## Overview

The ingestion utility parses heterogeneous source files and stores a unified property graph in an embedded LadybugDB database file (`.lbdb`). The utility runs locally on your workstation and requires no external database server.

The knowledge graph organizes data across two logical planes:

- **Domain and Semantic Plane:** Stores canonical `DomainEntity`, `Attribute`, `TermAlias`, optional `BusinessRule`, and `StandardConcept` nodes.
- **Technical Implementation Plane:** Stores `Service`, `Endpoint`, `SchemaDTO` (Data Transfer Object), `SchemaProperty`, and `UIComponent` (User Interface component) nodes.

The utility links technical artifacts to canonical domain entities in two stages:

- **Stage 1 (Deterministic):** Reads explicit mappings from input manifests and OpenAPI vendor extensions. The utility marks each Stage 1 link with `verified: true`.
- **Stage 2 (Assisted):** Calls an opt-in OpenAI-compatible Large Language Model (LLM) server to propose links for unmapped artifacts. The utility marks each Stage 2 link with `verified: false` and a numeric `confidence` score. Stage 2 never overwrites a `verified: true` link.

## Prerequisites

Prepare these tools before you start:

- Python 3.15 or later
- The `uv` package manager
- Project dependencies installed with `uv sync --dev`
- Optional: Local `llama-server` (`llama.cpp`) instances for embeddings or Stage 2 linking

## Supported Input Formats

The ingestion Command-Line Interface (CLI) accepts four artifact categories. You can repeat each input flag to load multiple files in one atomic batch.

### 1. Standard Vocabulary (JSON or JSON-LD)

Pass standard vocabulary files with `--standard-vocab`. The parser reads Schema.org JSON for Linked Data (JSON-LD) files with `@graph` entries and simplified JavaScript Object Notation (JSON) manifests with `concepts` entries. The parser creates `StandardConcept` nodes and `SUBCLASS_OF` edges.

Sample file: [`examples/ecommerce/ingest/schema_org_ecommerce.jsonld`](../../examples/ecommerce/ingest/schema_org_ecommerce.jsonld).

### 2. Domain Model (YAML or JSON)

Pass domain model files with `--domain`. Each file defines canonical `entities`, nested `attributes`, inter-entity `relationships`, informal `aliases`, optional `standard_concepts` links, and optional `business_rules`. Each `DomainEntity` requires a unique `canonical_name`.

Sample file: [`examples/ecommerce/ingest/domain_model.yaml`](../../examples/ecommerce/ingest/domain_model.yaml).

### 3. Service Catalog (OpenAPI 3.0 or OpenAPI 3.1)

Pass OpenAPI 3.0 or OpenAPI 3.1 files (YAML or JSON) with `--openapi`. The parser extracts `Service`, `Endpoint`, `SchemaDTO`, and `SchemaProperty` nodes with structural `EXPOSES`, `ACCEPTS`, `RETURNS`, and `HAS_PROPERTY` edges.

Add these vendor extensions to create verified Stage 1 edges across layers:

- `x-domain-entity` and optional `x-domain-coverage` (`full` or `partial`) on a schema object to create an `IMPLEMENTS` edge.
- `x-domain-attribute` (`Entity.attribute` or `attribute`) on a schema property to create a `MAPS_TO` edge.
- `x-domain-reads`, `x-domain-writes`, or `x-domain-entity` with optional `x-domain-operation` on an operation to create `READS` or `WRITES` edges.

Sample files: [`examples/ecommerce/ingest/orders_catalog_api.yaml`](../../examples/ecommerce/ingest/orders_catalog_api.yaml) and [`examples/ecommerce/ingest/orders_catalog_api_v2.yaml`](../../examples/ecommerce/ingest/orders_catalog_api_v2.yaml).

### 4. UI Component Catalog (JSON or YAML)

Pass UI catalog files with `--ui-catalog`. The parser accepts canonical manifests with a `components` list and Storybook metadata exports with `entries` or `stories`. Add `renders` with entity names and `consumes` with endpoint references to create verified `RENDERS` and `CONSUMES` edges.

Sample file: [`examples/ecommerce/ingest/ui_catalog.json`](../../examples/ecommerce/ingest/ui_catalog.json).

For the complete schema reference, see [`contracts/input-formats.md`](../../specs/001-knowledge-graph-ingestion/contracts/input-formats.md).

## Run Offline Deterministic Ingestion

By default, the ingestion CLI runs completely offline and loads no LLM modules.

> **CAUTION:** Do not run the ingestion CLI while another process holds the `.lbdb` database file open. LadybugDB enforces an exclusive write lock and stops the command with a file-lock error.

1. Open a terminal in the repository root.
2. Run the `ingest` command with the sample bundle to create a local database file:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

You can also invoke the module directly with `uv run python -m reality_check.cli_app ingest`.

3. Check the command output.
   - `stdout` prints one machine-readable JSON report (`schema_version: "1.0"`).
   - `stderr` prints structured run logs with `run_id`, mutation counts, and `duration_ms`.
4. Confirm that `"status"` equals `"success"` and that the exit code equals `0`.

## Run Incremental Updates and Deprecation Checks

The ingestion pipeline enforces idempotency across repeated runs and tracks removed service endpoints cleanly.

### Verify Idempotency

1. Run the exact same `ingest` command a second time against `/tmp/reality-check-demo.lbdb`.
2. Inspect the JSON report on `stdout`.
3. Confirm that `nodes.total_created`, `nodes.total_updated`, `edges.total_created`, and `edges.total_updated` all equal `0`.
4. Confirm that `nodes.total_unchanged` and `edges.total_unchanged` match the counts from the first run.

### Update a Service Contract and Flag Deprecated Endpoints

1. Run the `ingest` command with the updated OpenAPI specification:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --openapi examples/ecommerce/ingest/orders_catalog_api_v2.yaml
```

2. Inspect `deprecated_endpoints` in the JSON report.
3. Confirm that `cancelOrderLegacy` appears in `deprecated_endpoints`.

The utility retains the removed endpoint node with `status: "deprecated"` and preserves existing `verified: true` edges on unchanged artifacts. If a later specification restores that endpoint, the utility sets its `status` back to `"active"`.

## Enable Embeddings and Stage 2 Linking with `llama.cpp`

The opt-in provider uses standard OpenAI-compatible HTTP endpoints (`POST /v1/embeddings` and `POST /v1/chat/completions`). It works with `llama.cpp` (`llama-server`), Ollama, LM Studio, and vLLM.

`llama-server` usually serves one model per process. Start one server for embeddings and one server for chat completions, or point `--provider-url` to a single router endpoint.

1. Start a local embedding server on port `8081`:

```bash
llama-server -m /path/to/embedding-model.gguf --embedding --port 8081
```

2. Start a local chat server on port `8080`:

```bash
llama-server -m /path/to/chat-model.gguf --port 8080
```

> **CAUTION:** Do not run the ingestion CLI while another process holds the `.lbdb` database file open. LadybugDB enforces an exclusive write lock and stops the command with a file-lock error.

3. Run the `ingest` command with `--enable-embeddings` and `--enable-stage2`:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json \
  --enable-embeddings \
  --enable-stage2 \
  --embedding-url http://localhost:8081 \
  --llm-url http://localhost:8080
```

4. Check the JSON report on `stdout`.
   - `embeddings.enabled` equals `true`, and `embeddings.generated` shows the count of embedded searchable nodes (`DomainEntity`, `TermAlias`, `Endpoint`, and `UIComponent`).
   - `inferred_links_pending_review` lists each Stage 2 proposal with `verified: false` and a `confidence` score.

If you run a single OpenAI-compatible server for both tasks, pass `--provider-url` instead of `--embedding-url` and `--llm-url`. Pass `--embedding-model` and `--llm-model` when your server requires explicit model names.

## Programmatic Usage

Downstream Python workflows can ingest files and run hybrid retrieval through `create_knowledge_graph_session` in [`src/reality_check/wiring.py`](../../src/reality_check/wiring.py):

```python
from reality_check.api.library import ArtifactFileSpec, IngestionRequest
from reality_check.domain.enums import ArtifactKind, EdgeType, TraversalDirection
from reality_check.domain.query import TraversalQuery
from reality_check.wiring import create_knowledge_graph_session

with create_knowledge_graph_session("/tmp/reality-check-demo.lbdb") as session:
    report = session.client.ingest(
        IngestionRequest(
            files=(
                ArtifactFileSpec(
                    ArtifactKind.STANDARD_VOCAB,
                    "examples/ecommerce/ingest/schema_org_ecommerce.jsonld",
                ),
                ArtifactFileSpec(
                    ArtifactKind.DOMAIN_MODEL,
                    "examples/ecommerce/ingest/domain_model.yaml",
                ),
            )
        )
    )
    aliases = session.client.resolve_term_alias("basket", context="PRD")
    subgraph = session.client.traverse(
        TraversalQuery(
            start_node_ids=("entity:Product",),
            edge_types=(EdgeType.HAS_ATTRIBUTE,),
            direction=TraversalDirection.OUTGOING,
            max_hops=1,
            verified_only=True,
        )
    )
```

Always use the context manager (`with ... as session`) to close the LadybugDB connection and release the file lock cleanly.

## CLI Reference

| Flag | Required | Repeatable | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `--db PATH` | Yes | No | — | Path to the local `.lbdb` database file. |
| `--standard-vocab PATH` | No | Yes | `[]` | Path to a Standard Vocabulary JSON or JSON-LD file. |
| `--domain PATH` | No | Yes | `[]` | Path to a Domain Model YAML or JSON file. |
| `--openapi PATH` | No | Yes | `[]` | Path to an OpenAPI 3.0 or OpenAPI 3.1 YAML or JSON file. |
| `--ui-catalog PATH` | No | Yes | `[]` | Path to a UI Component Catalog JSON or YAML file. |
| `--enable-embeddings` | No | No | `false` | Enable embedding generation for searchable nodes. |
| `--enable-stage2` | No | No | `false` | Enable Stage 2 assisted cross-layer link inference. |
| `--provider-url URL` | No | No | `http://localhost:8080` | Default base URL for the local OpenAI-compatible server. |
| `--embedding-url URL` | No | No | `None` | Dedicated base URL for `POST /v1/embeddings`. |
| `--llm-url URL` | No | No | `None` | Dedicated base URL for `POST /v1/chat/completions`. |
| `--embedding-model NAME` | No | No | `default` | Model name sent to `/v1/embeddings`. |
| `--llm-model NAME` | No | No | `default` | Model name sent to `/v1/chat/completions`. |
| `--provider-timeout SECONDS` | No | No | `120.0` | Request timeout in seconds for local model calls. |

## Exit Codes and Troubleshooting

The CLI returns deterministic exit codes and always emits a JSON report to `stdout`:

- **`0` (Success):** Validation passed and the graph transaction committed.
- **`2` (Validation Error):** Input syntax, schema, duplicate-key, or cross-artifact reference validation failed. Zero changes occurred in the database.
- **`3` (Runtime Error):** File access, storage, or calls to the local model server failed or timed out. Zero partial mutations occurred in the database.

### Common Error Codes

- **`SCHEMA_VALIDATION_ERROR`:** Inspect `errors[].file` and `errors[].location` in the JSON report to fix syntax or missing fields.
- **`DUPLICATE_KEY`:** Remove duplicate `canonical_name`, `operationId`, or `(library_path, component_name)` entries from the source files.
- **`UNRESOLVED_REFERENCE`:** Explicit cross-artifact mappings require strict referential integrity. Ingest prerequisite files first, or pass all dependent files in one command.
- **`IO_ERROR`:** Confirm that each input file path exists and is readable.
- **`PROVIDER_ERROR`:**
  - Confirm that `llama-server` responds at `--embedding-url` or `--llm-url`.
  - Increase `--provider-timeout` if requests time out.
  - Confirm that the embedding server uses the `--embedding` flag.
