# GraphRAG Requirement Assessment Harness User Guide

This guide explains how to run the local GraphRAG web server and send example requests in `reality-check`.

## Overview

The `serve` command starts a local Hypertext Transfer Protocol (HTTP) web server over an existing embedded LadybugDB database file (`.lbdb`). The server exposes two Representational State Transfer (REST) endpoints:

- **`POST /api/requirement-assessment`:** Evaluates a software requirement and returns quality scores, rationale, and rewrite suggestions in JavaScript Object Notation (JSON).
- **`GET /api/knowledge-graph`:** Returns a read-only node-and-edge JSON snapshot of the local knowledge graph.

When Retrieval-Augmented Generation (RAG) is active, the server retrieves relevant domain entities, term aliases, business rules, service endpoints, schemas, and User Interface (UI) components from the local database. The server passes that bounded context to a configured Large Language Model (LLM) server to ground the assessment.

You can pass `?use_rag=false` to skip all knowledge graph queries and evaluate the requirement with the LLM alone.

The server opens the local database in read-only mode. No HTTP request can modify nodes or edges in the database.

## Prerequisites

Prepare these items before you start:

- Python 3.15 or later
- The `uv` package manager
- Project dependencies installed with `uv sync --dev`
- An existing `.lbdb` knowledge graph database populated with `reality-check ingest`
- A running OpenAI-compatible LLM server, such as `llama-server` (`llama.cpp`), Ollama, LM Studio, or vLLM

## Prepare the Sample Knowledge Graph

If you do not have a local database yet, create one from the e-commerce sample files in [`examples/ecommerce/ingest/`](../../examples/ecommerce/ingest/).

1. Open a terminal in the repository root.
2. Run the `ingest` command to populate `/tmp/reality-check-demo.lbdb`:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --standard-vocab examples/ecommerce/ingest/schema_org_ecommerce.jsonld \
  --domain examples/ecommerce/ingest/domain_model.yaml \
  --openapi examples/ecommerce/ingest/orders_catalog_api.yaml \
  --ui-catalog examples/ecommerce/ingest/ui_catalog.json
```

3. Optional: Ingest the v2 OpenAPI specification to mark `cancelOrderLegacy` as `deprecated`:

```bash
uv run reality-check ingest \
  --db /tmp/reality-check-demo.lbdb \
  --openapi examples/ecommerce/ingest/orders_catalog_api_v2.yaml
```

For full ingestion options, see the [Knowledge Graph Ingestion User Guide](./knowledge-graph-ingestion.md).

## Start the Local Web Server

1. Start an OpenAI-compatible chat server, such as `llama-server`, on port `8080`:

```bash
llama-server -m /path/to/chat-model.gguf --port 8080
```

> **CAUTION:** Do not point `--db` to a missing or uninitialized file. If the database file is missing or invalid, the server exits immediately with code `3` before it binds a port.

2. Start the `reality-check` web server against your local database:

```bash
uv run reality-check serve \
  --db /tmp/reality-check-demo.lbdb \
  --host 127.0.0.1 \
  --port 8000 \
  --provider-url http://localhost:8080 \
  --llm-model default
```

3. Confirm that `stderr` logs an `event=server_started` message with your database path and listening port.

### Enable Optional Hybrid Vector Search

By default, GraphRAG retrieval uses deterministic lexical and alias matching plus bounded multi-hop graph traversal. This mode works on every local database, including databases ingested without vector embeddings.

If your database contains stored embeddings and you run an embedding server on port `8081`, enable hybrid vector search at startup:

```bash
uv run reality-check serve \
  --db /tmp/reality-check-demo.lbdb \
  --host 127.0.0.1 \
  --port 8000 \
  --llm-url http://localhost:8080 \
  --embedding-url http://localhost:8081 \
  --enable-embeddings
```

## Example HTTP Request Files

Ready-to-run `.http` files are available in [`examples/ecommerce/http/`](../../examples/ecommerce/http/) for VS Code REST Client, JetBrains HTTP Client, and compatible tools:

- [`examples/ecommerce/http/knowledge-graph.http`](../../examples/ecommerce/http/knowledge-graph.http) — Inspects the loaded knowledge graph snapshot and verifies `405` method handling.
- [`examples/ecommerce/http/requirement-assessment.http`](../../examples/ecommerce/http/requirement-assessment.http) — Runs GraphRAG assessments, business-rule conflict checks, single-string acceptance criteria, incomplete requirements, `?use_rag=false` baselines, and client validation errors.

## Example Requests with `curl`

### 1. Inspect the Knowledge Graph (`GET /api/knowledge-graph`)

Run this command to retrieve the full node-and-edge snapshot:

```bash
curl -s http://127.0.0.1:8000/api/knowledge-graph | python3 -m json.tool
```

Example response excerpt (`200 OK`):

```json
{
  "schema_version": "1.0",
  "summary": {
    "total_nodes": 49,
    "total_edges": 65,
    "nodes_by_type": {
      "Attribute": 10,
      "BusinessRule": 2,
      "DomainEntity": 5,
      "Endpoint": 4,
      "SchemaDTO": 4,
      "SchemaProperty": 8,
      "Service": 1,
      "StandardConcept": 7,
      "TermAlias": 4,
      "UIComponent": 4
    },
    "edges_by_type": {
      "ACCEPTS": 1,
      "APPLIES_TO": 2,
      "CONSUMES": 2,
      "EXPOSES": 4,
      "HAS_ATTRIBUTE": 10,
      "HAS_PROPERTY": 8,
      "IMPLEMENTS": 3,
      "MAPPED_TO_STANDARD": 4,
      "MAPS_TO": 6,
      "READS": 1,
      "REFERS_TO": 4,
      "RELATES_TO": 4,
      "RENDERS": 4,
      "RETURNS": 4,
      "SUBCLASS_OF": 6,
      "WRITES": 2
    },
    "nodes_by_plane": {
      "domain": 28,
      "technical": 21
    },
    "cross_layer_edges": {
      "verified": 18,
      "unverified": 0
    }
  },
  "nodes": [
    {
      "id": "alias:PRD:basket",
      "node_type": "TermAlias",
      "plane": "domain",
      "label": "basket",
      "has_embedding": false,
      "status": null,
      "properties": {
        "context": "PRD",
        "source": "ecommerce-glossary-v1",
        "term": "basket"
      }
    }
  ],
  "edges": [
    {
      "id": "edge:REFERS_TO:alias:PRD:basket->entity:Cart:",
      "edge_type": "REFERS_TO",
      "source": "alias:PRD:basket",
      "target": "entity:Cart",
      "verified": null,
      "confidence": 0.95,
      "properties": {}
    }
  ]
}
```

The endpoint omits raw float embedding arrays and exposes `has_embedding` instead. Deprecated endpoints remain visible with `"status": "deprecated"`.

### 2. Assess a Requirement with GraphRAG (`POST /api/requirement-assessment`)

Run this command to evaluate a requirement that uses informal aliases (`buyer`, `item`, `basket`, and `SKU`):

```bash
curl -s -X POST http://127.0.0.1:8000/api/requirement-assessment \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Allow buyers to view an item SKU and remove the item from their basket before checkout.",
    "user_story": "As a buyer, I want to remove an item from my basket so that the basket subtotal reflects only the products I intend to purchase.",
    "acceptance_criteria": [
      "Given a basket containing at least one item, when the buyer removes an item in CartDrawer, then the basket subtotal updates immediately.",
      "Given the buyer removes the final item, then the basket displays an empty state with a zero subtotal."
    ]
  }' | python3 -m json.tool
```

Example response (`200 OK`):

```json
{
  "schema_version": "1.0",
  "rag_enabled": true,
  "graph_evidence": {
    "node_ids": [
      "alias:PRD:basket",
      "alias:PRD:buyer",
      "alias:PRD:item",
      "alias:PRD:sku",
      "entity:Cart",
      "entity:Customer",
      "entity:Product",
      "ui:@acme/ui/cart/CartDrawer:CartDrawer"
    ],
    "edge_ids": [
      "edge:REFERS_TO:alias:PRD:basket->entity:Cart:",
      "edge:REFERS_TO:alias:PRD:buyer->entity:Customer:",
      "edge:REFERS_TO:alias:PRD:item->entity:Product:",
      "edge:RENDERS:ui:@acme/ui/cart/CartDrawer:CartDrawer->entity:Cart:"
    ]
  },
  "ambiguity_score": 3.0,
  "completeness_score": 4.0,
  "consistency_score": 4.0,
  "correctness_score": 4.0,
  "relevance_score": 5.0,
  "traceability_score": 4.0,
  "feasibility_score": 3.5,
  "overall_score": 3.9,
  "rationale": "The requirement uses informal aliases ('buyer', 'item', 'basket') instead of canonical entities (Customer, Product, Cart). Commerce Core API exposes no delete-cart-item endpoint, which introduces a technical feasibility gap.",
  "suggested_user_story": "As a Customer, I want to remove a Product by SKU from my Cart in CartDrawer so that Cart.subtotal_cents stays accurate before checkout.",
  "suggested_acceptance_criteria": [
    "Given a Customer has an active Cart containing at least one Product, when the Customer removes a Product in CartDrawer, then Cart.subtotal_cents recalculates immediately and remains non-negative (BR-CART-001).",
    "Given the Customer removes the final Product from the Cart, then CartDrawer displays an empty state with subtotal_cents equal to 0."
  ]
}
```

### 3. Assess a Requirement Without GraphRAG (`?use_rag=false`)

Pass `?use_rag=false` to disable all knowledge graph lookups and run a baseline LLM-only assessment:

```bash
curl -s -X POST "http://127.0.0.1:8000/api/requirement-assessment?use_rag=false" \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Allow buyers to view an item SKU and remove the item from their basket before checkout.",
    "user_story": "As a buyer, I want to remove an item from my basket so that the basket subtotal reflects only the products I intend to purchase.",
    "acceptance_criteria": "Basket subtotal updates when an item is removed."
  }' | python3 -m json.tool
```

The response follows the exact same schema, with `"rag_enabled": false` and `"graph_evidence": {"node_ids": [], "edge_ids": []}`.

### 4. Submit Single-String Acceptance Criteria

You can send `acceptance_criteria` as a JSON array of strings or as a single free-text string. The server always returns `suggested_acceptance_criteria` as a JSON array of strings.

```bash
curl -s -X POST http://127.0.0.1:8000/api/requirement-assessment \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Display unit price and SKU on ProductCard.",
    "acceptance_criteria": "- Show sku and price_cents.\n- Hide missing subtitle cleanly."
  }' | python3 -m json.tool
```

## Scoring Scale and Response Reference

All eight quality scores use a numeric scale from `1` to `5`. Higher values always indicate better quality across every dimension:

| Field | Range | Meaning |
| :--- | :--- | :--- |
| `ambiguity_score` | `1`–`5` | `5` means clear and unambiguous. `1` means severely ambiguous. |
| `completeness_score` | `1`–`5` | Measures whether actor, goal, constraints, and edge cases are present. |
| `consistency_score` | `1`–`5` | Measures alignment with domain entities, rules, and terminology. |
| `correctness_score` | `1`–`5` | Measures factual accuracy against domain semantics and contracts. |
| `relevance_score` | `1`–`5` | Measures fit with the product domain and business goals. |
| `traceability_score` | `1`–`5` | Measures how clearly the requirement maps to entities, endpoints, and UI components. |
| `feasibility_score` | `1`–`5` | Measures technical readiness against active services, schemas, and components. |
| `overall_score` | `1`–`5` | Aggregate requirement quality score. |

For full JSON schemas and error envelopes, see [`contracts/rest-api.md`](../../specs/002-graph-rag-harness/contracts/rest-api.md).

## Command-Line Interface (CLI) Reference (`reality-check serve`)

| Flag | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `--db PATH` | Yes | — | Path to an existing local `.lbdb` knowledge graph database. |
| `--host HOST` | No | `127.0.0.1` | Bind host address for the HTTP server. |
| `--port PORT` | No | `8000` | Bind Transmission Control Protocol (TCP) port (`0`–`65535`). |
| `--provider-url URL` | No | `http://localhost:8080` | Default base Uniform Resource Locator (URL) for OpenAI-compatible model endpoints. |
| `--llm-url URL` | No | `None` | Dedicated base URL for `POST /v1/chat/completions`. |
| `--embedding-url URL` | No | `None` | Dedicated base URL for `POST /v1/embeddings`. |
| `--llm-model NAME` | No | `default` | Model identifier sent to `/v1/chat/completions`. |
| `--embedding-model NAME` | No | `default` | Model identifier sent to `/v1/embeddings`. |
| `--enable-embeddings` | No | `false` | Enable optional hybrid vector search alongside lexical and alias retrieval. |
| `--provider-timeout SECONDS` | No | `120.0` | Timeout in seconds for language model and embedding requests. |

## Exit Codes and HTTP Error Reference

### CLI Exit Codes

- **`0` (Success):** The server started and shut down cleanly.
- **`2` (Validation Error):** One or more CLI flags failed validation, such as a missing `--db` flag, invalid port, or invalid provider URL.
- **`3` (Runtime Error):** The `--db` file does not exist, is unreadable, is corrupt, lacks an initialized schema, or the server could not bind the port.

### HTTP Error Codes

Every `4xx` and `5xx` response returns a structured JSON error envelope: `{"error": {"code": "...", "message": "...", "request_id": "..."}}`.

- **`400 INVALID_REQUEST`:** Malformed JSON body, non-object JSON payload, or invalid `?use_rag` query value.
- **`404 NOT_FOUND`:** Request path does not match a supported endpoint.
- **`405 METHOD_NOT_ALLOWED`:** Unsupported HTTP method. Inspect the `Allow` response header.
- **`413 PAYLOAD_TOO_LARGE`:** Request body exceeds the `65,536`-byte limit.
- **`422 VALIDATION_ERROR`:** Invalid field type, empty requirement payload, or text longer than `16,000` characters.
- **`502 LLM_INVALID_RESPONSE`:** The LLM returned invalid JSON, missing fields, or scores outside `1`–`5`.
- **`503 LLM_UNAVAILABLE`:** The configured LLM or embedding server did not respond.
- **`504 LLM_TIMEOUT`:** The LLM or embedding request exceeded `--provider-timeout`.
