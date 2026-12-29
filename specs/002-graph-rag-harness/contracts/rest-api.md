# REST API Contract: GraphRAG Requirement Assessment Harness

**Feature**: `002-graph-rag-harness` | **Schema Version**: `1.0` | **Spec**: [spec.md](../spec.md)

All responses use `Content-Type: application/json; charset=utf-8` and `Content-Length`.

---

## 1. `POST /api/requirement-assessment`

Evaluates the quality of a software requirement using the configured language model, optionally grounded by deterministic retrieval from the local knowledge graph.

### Query Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `use_rag` | boolean string | `true` | Case-insensitive `"true"`/`"1"` enables GraphRAG retrieval; `"false"`/`"0"` disables all knowledge graph lookups and evaluates with the LLM alone. Any other value or duplicate parameter returns `400 Bad Request`. |

### Request Body (`application/json`)

Maximum request body size: `65,536` bytes (`64 KiB`); larger payloads return `413 Content Too Large`.

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `description` | `string` (optional/nullable) | Conditional* | Plain-text description of the requirement. |
| `user_story` | `string` (optional/nullable) | Conditional* | User story statement (e.g., `"As a ..., I want ..., so that ..."`). |
| `acceptance_criteria` | `string[] \| string` (optional/nullable) | Conditional* | Either a list of individual criterion strings or a single free-text string (split into trimmed non-empty lines if multi-line, or kept as a single criterion). |

*\*At least one of `description`, `user_story`, or `acceptance_criteria` MUST contain non-whitespace content; otherwise returns `422 Unprocessable Entity`.*

**Example Request**:

```json
{
  "description": "Allow shoppers to remove an item from their basket before checkout.",
  "user_story": "As a buyer, I want to remove items from my basket so that I only pay for what I need.",
  "acceptance_criteria": [
    "Given a basket with at least one item, when the buyer removes an item, then the basket total updates immediately.",
    "Given the last item is removed, then the basket is displayed as empty."
  ]
}
```

### Success Response (`200 OK`)

```json
{
  "schema_version": "1.0",
  "rag_enabled": true,
  "graph_evidence": {
    "node_ids": [
      "alias:prd:basket",
      "alias:prd:buyer",
      "alias:prd:item",
      "entity:Cart",
      "entity:Customer",
      "entity:Product"
    ],
    "edge_ids": [
      "edge:REFERS_TO:alias:prd:basket->entity:Cart:",
      "edge:REFERS_TO:alias:prd:buyer->entity:Customer:",
      "edge:REFERS_TO:alias:prd:item->entity:Product:"
    ]
  },
  "ambiguity_score": 3.0,
  "completeness_score": 4.0,
  "consistency_score": 3.5,
  "correctness_score": 4.0,
  "relevance_score": 5.0,
  "traceability_score": 4.0,
  "feasibility_score": 4.5,
  "overall_score": 4.0,
  "rationale": "The requirement uses informal aliases ('basket', 'buyer', 'item') instead of canonical domain entities (Cart, Customer, Product)...",
  "suggested_user_story": "As a Customer, I want to remove a Product line item from my Cart so that my Cart total accurately reflects the items I intend to purchase.",
  "suggested_acceptance_criteria": [
    "Given a Customer has an active Cart containing at least one Product, when the Customer removes a Product via the CartDrawer component, then the Cart subtotal recalculates immediately.",
    "Given the Customer removes the final Product from the Cart, then the Cart displays an empty state."
  ]
}
```

**Response Field Guarantees**:
- `schema_version`: Always `"1.0"`.
- `rag_enabled`: `true` when RAG ran, `false` when disabled via `?use_rag=false`.
- `graph_evidence`: `{ "node_ids": string[], "edge_ids": string[] }`, deterministically sorted; always `{"node_ids": [], "edge_ids": []}` when `rag_enabled` is `false` or when zero graph nodes match.
- All 8 scores (`ambiguity_score`, `completeness_score`, `consistency_score`, `correctness_score`, `relevance_score`, `traceability_score`, `feasibility_score`, `overall_score`): Finite numbers in `[1.0, 5.0]`, where higher uniformly means better quality (`5` = clearest / highest quality, `1` = lowest quality).
- `rationale`: Non-empty string.
- `suggested_user_story`: Non-empty string.
- `suggested_acceptance_criteria`: Non-empty array of non-empty strings (even if input `acceptance_criteria` was a single string or omitted).

---

## 2. `GET /api/knowledge-graph`

Returns a complete, read-only, self-describing node-and-edge JSON snapshot of the local knowledge graph currently loaded by the server.

### Query Parameters

None.

### Success Response (`200 OK`)

```json
{
  "schema_version": "1.0",
  "summary": {
    "total_nodes": 3,
    "total_edges": 2,
    "nodes_by_type": {
      "DomainEntity": 1,
      "Endpoint": 1,
      "TermAlias": 1
    },
    "edges_by_type": {
      "READS": 1,
      "REFERS_TO": 1
    },
    "nodes_by_plane": {
      "domain": 2,
      "technical": 1
    },
    "cross_layer_edges": {
      "verified": 1,
      "unverified": 0
    }
  },
  "nodes": [
    {
      "id": "alias:prd:basket",
      "node_type": "TermAlias",
      "plane": "domain",
      "label": "basket",
      "has_embedding": false,
      "status": null,
      "properties": {
        "context": "prd",
        "source": "stakeholder",
        "term": "basket"
      }
    },
    {
      "id": "endpoint:orders-api:getCart",
      "node_type": "Endpoint",
      "plane": "technical",
      "label": "GET /carts/{id}",
      "has_embedding": true,
      "status": "active",
      "properties": {
        "description": "Retrieve active cart",
        "embedding_model": "nomic-embed-text",
        "method": "GET",
        "operation_id": "getCart",
        "path": "/carts/{id}",
        "service_name": "orders-api",
        "summary": "Get cart"
      }
    },
    {
      "id": "entity:Cart",
      "node_type": "DomainEntity",
      "plane": "domain",
      "label": "Cart",
      "has_embedding": false,
      "status": null,
      "properties": {
        "bounded_context": "checkout",
        "canonical_name": "Cart",
        "description": "Customer shopping cart",
        "entity_id": "cart"
      }
    }
  ],
  "edges": [
    {
      "id": "edge:READS:endpoint:orders-api:getCart->entity:Cart:read",
      "edge_type": "READS",
      "source": "endpoint:orders-api:getCart",
      "target": "entity:Cart",
      "verified": true,
      "confidence": null,
      "properties": {
        "operation": "read"
      }
    },
    {
      "id": "edge:REFERS_TO:alias:prd:basket->entity:Cart:",
      "edge_type": "REFERS_TO",
      "source": "alias:prd:basket",
      "target": "entity:Cart",
      "verified": null,
      "confidence": 0.95,
      "properties": {}
    }
  ]
}
```

**Empty Database Response (`200 OK`)**:

```json
{
  "schema_version": "1.0",
  "summary": {
    "total_nodes": 0,
    "total_edges": 0,
    "nodes_by_type": {},
    "edges_by_type": {},
    "nodes_by_plane": {
      "domain": 0,
      "technical": 0
    },
    "cross_layer_edges": {
      "verified": 0,
      "unverified": 0
    }
  },
  "nodes": [],
  "edges": []
}
```

**Response Field Guarantees**:
- `nodes` are deterministically sorted ascending by `id`; raw float embedding arrays are NEVER included (replaced by `has_embedding: bool`).
- `edges` are deterministically sorted ascending by `id`.
- Deprecated `Service` and `Endpoint` nodes are included with `"status": "deprecated"`.

---

## 3. Error Response Envelope

All `4xx` and `5xx` responses return a consistent JSON structure:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "At least one of description, user_story, or acceptance_criteria must be non-empty.",
    "request_id": "req-7c9e6679-7425-40de-944b-e07fc1f90ae7"
  }
}
```

### Status Code Mapping

| HTTP Status | Error `code` | Trigger |
| --- | --- | --- |
| `400 Bad Request` | `INVALID_REQUEST` | Malformed JSON, non-object JSON body, missing/invalid `Content-Length`, or invalid `?use_rag` query parameter. |
| `404 Not Found` | `NOT_FOUND` | Unknown HTTP path. |
| `405 Method Not Allowed` | `METHOD_NOT_ALLOWED` | Wrong HTTP verb on `/api/requirement-assessment` (only `POST`) or `/api/knowledge-graph` (only `GET`); includes `Allow` header. |
| `413 Content Too Large` | `PAYLOAD_TOO_LARGE` | Request body exceeds `65,536` bytes. |
| `422 Unprocessable Entity` | `VALIDATION_ERROR` | Valid JSON failing schema or domain constraints (wrong field types, empty requirement, exceeds `16,000` characters). |
| `502 Bad Gateway` | `LLM_INVALID_RESPONSE` | Language model returned unparseable JSON, missing required fields, or out-of-range scores outside `[1.0, 5.0]`. |
| `503 Service Unavailable` | `LLM_UNAVAILABLE` | Configured language model (or embedding) server unreachable or returned HTTP error. |
| `504 Gateway Timeout` | `LLM_TIMEOUT` | Language model (or embedding) request exceeded configured `--provider-timeout`. |
| `500 Internal Server Error` | `INTERNAL_ERROR` | Unexpected internal error (details logged to `stderr`, safe message returned). |
