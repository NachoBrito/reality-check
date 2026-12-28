# Input Format Contracts

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28

Every input artifact is parsed and validated at the `infrastructure/parsers/` boundary before being mapped into immutable `domain/` objects. Malformed syntax, missing required fields, duplicate natural keys, or unresolved explicit cross-artifact references fail fast before any graph write occurs.

---

## 1. Domain Model (Semantic Object Model) — YAML or JSON

Required top-level key: `entities` (non-empty list). Optional top-level keys: `relationships`, `aliases`, `business_rules`.

```yaml
schema_version: "1.0"
entities:
  - id: "ent_product"                   # optional; defaults to entity:<canonical_name>
    canonical_name: "Product"           # required, unique, non-empty
    bounded_context: "Catalog"          # required, non-empty
    description: "Sellable catalog item"
    standard_concepts:                  # optional explicit MAPPED_TO_STANDARD targets
      - vocabulary: "Schema.org"
        concept_id: "schema:Product"
    attributes:
      - id: "attr_product_sku"          # optional; defaults to attr:<entity>:<name>
        name: "sku"                     # required, unique within entity
        data_type: "string"             # required
        required: true                  # required boolean
        description: "Stock keeping unit identifier"

relationships:                          # optional list of RELATES_TO edges
  - source: "Order"                     # DomainEntity.canonical_name
    target: "Product"                   # DomainEntity.canonical_name
    relation_type: "CONTAINS"           # required non-empty
    cardinality: "many-to-many"         # required non-empty (e.g. 1:N, N:M)

aliases:                                # optional list of TermAlias + REFERS_TO
  - term: "SKU"                         # required
    context: "PRD"                      # optional; defaults to "default"
    source: "glossary-v1"               # optional; defaults to input file path
    refers_to: "Product"                # required DomainEntity.canonical_name
    confidence: 0.95                    # optional float [0.0, 1.0]; defaults to 1.0

business_rules:                         # optional list of BusinessRule (+ optional APPLIES_TO)
  - id: "BR-ORDER-001"                  # required, unique
    description: "An order cannot be cancelled once shipped."
    severity: "error"                   # error | warning | info
    applies_to: ["Order"]               # optional list of DomainEntity.canonical_name
```

### Validation Rules
- Duplicate `canonical_name` within `entities` → validation error.
- Duplicate `attribute.name` within an entity → validation error.
- Duplicate `(term, context)` in `aliases` → validation error.
- `confidence` outside `[0.0, 1.0]` → validation error.
- Any `relationships[].source/target`, `aliases[].refers_to`, `business_rules[].applies_to`, or `entities[].standard_concepts` referencing a missing node (in `existing_graph ∪ current_batch`) → strict referential integrity error before write.

---

## 2. Service Catalog (OpenAPI 3.0 / 3.1) — YAML or JSON

Accepts valid OpenAPI `3.0.x` or `3.1.x` specifications.

### Required OpenAPI Fields
- `openapi`: string matching `^3\.(0|1)\.\d+`
- `info.title`: non-empty string (used as `Service.name` unless overridden by `info.x-service-name`)
- `info.version`: non-empty string (`Service.version`)
- `paths`: mapping of path strings (starting with `/`) to path item objects

### Optional Service Metadata Extensions
- `servers[0].url` → `Service.base_url` (defaults to `""`)
- `info.x-owner-team` → `Service.owner_team` (defaults to `""`)
- `info.x-service-status` → `Service.status` (`active` | `deprecated`, defaults to `active`)

### Extraction & Normalization Rules
- Each HTTP method (`get`, `post`, `put`, `patch`, `delete`, `head`, `options`) produces an `Endpoint` node and `Service -[:EXPOSES]-> Endpoint`.
- Missing `operationId` deterministically derives `<method_lower>_<sanitized_path>`.
- OpenAPI 3.0 `nullable: true` and OpenAPI 3.1 `type: ["string", "null"]` both normalize to `"string|null"`.
- `components.schemas.<Name>` produces `SchemaDTO(schema_type="shared", name=<Name>)`; inline request/response bodies produce `SchemaDTO(schema_type="request"|"response", name=<derived>)`.
- `requestBody` schemas link via `Endpoint -[:ACCEPTS]-> SchemaDTO`.
- `responses.<status_code>` schemas link via `Endpoint -[:RETURNS {status_code}]-> SchemaDTO`.
- Each `properties.<prop>` on a `SchemaDTO` produces a `SchemaProperty` node and `SchemaDTO -[:HAS_PROPERTY]-> SchemaProperty` (preserving `required` and `enum_values`).

### Stage 1 Deterministic Vendor Extensions (all persisted with `verified: true`)
- **On a Schema object** (`SchemaDTO`):
  - `x-domain-entity: "Order"` → `SchemaDTO -[:IMPLEMENTS {coverage, verified: true}]-> DomainEntity("Order")`
  - `x-domain-coverage: "full" | "partial"` (optional; defaults to `"partial"`)
- **On a Schema Property**:
  - `x-domain-attribute: "Order.order_id"` or `"order_id"` (when parent schema declares `x-domain-entity`) → `SchemaProperty -[:MAPS_TO {verified: true}]-> Attribute`
- **On an Operation (`Endpoint`)**:
  - `x-domain-entity: "Order"` with optional `x-domain-operation: "create"` → `READS` for `GET`/`HEAD`, `WRITES` for `POST`/`PUT`/`PATCH`/`DELETE`, `verified: true`
  - Or explicit arrays:
    ```yaml
    x-domain-reads:
      - entity: "Product"
        operation: "list"
    x-domain-writes:
      - entity: "Order"
        operation: "create"
    ```

### Validation Rules
- Unsupported OpenAPI version (e.g., Swagger 2.0 or missing `openapi`) → validation error.
- Duplicate `operationId` within the same service spec → validation error.
- Broken `$ref` within the spec → validation error.
- Unresolved `x-domain-entity`, `x-domain-attribute`, `x-domain-reads`, or `x-domain-writes` target → strict referential integrity error before write.

---

## 3. UI Component Catalog — JSON or YAML

Accepts either the canonical manifest format or Storybook-style metadata exports (`stories` / `entries` / `components` with `argTypes` or `props_schema`).

```json
{
  "schema_version": "1.0",
  "components": [
    {
      "component_name": "ProductCard",
      "library_path": "@acme/ui/catalog/ProductCard",
      "description": "Displays product summary, image, and price",
      "props_schema": {
        "type": "object",
        "required": ["productId", "title"],
        "properties": {
          "productId": { "type": "string" },
          "title": { "type": "string" }
        }
      },
      "renders": ["Product"],
      "consumes": [
        { "service": "Catalog Service", "operation_id": "getProductById" }
      ]
    }
  ]
}
```

### Storybook-Style Fallback Support
- Top-level `entries` or `stories` mapping (Storybook `index.json` / component metadata export) is also accepted when each entry supplies `title`/`component_name`, `importPath`/`library_path`, optional `description`, and `argTypes` or `props_schema`, plus optional `parameters.domain` (`renders`, `consumes`).
- `consumes` entries may be either `{ "service": "<Service.name>", "operation_id": "<op_id>" }` or a shorthand string `"<Service.name>:<operation_id>"` (or `"<operation_id>"` when globally unique).

### Validation Rules
- Missing `component_name` or `library_path` → validation error.
- Duplicate `(library_path, component_name)` within the file → validation error.
- Unresolved `renders` (`DomainEntity`) or `consumes` (`Endpoint`) reference → strict referential integrity error before write.

---

## 4. Standard Vocabulary Definitions — JSON-LD or JSON

Accepts Schema.org-style JSON-LD (`@context` + `@graph`) or simplified JSON concept definitions.

### JSON-LD Subset Example (Schema.org)
```json
{
  "@context": {
    "schema": "https://schema.org/",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#"
  },
  "vocabulary": "Schema.org",
  "version": "28.1",
  "@graph": [
    {
      "@id": "schema:Thing",
      "@type": "rdfs:Class",
      "rdfs:label": "Thing",
      "rdfs:comment": "The most generic type of item."
    },
    {
      "@id": "schema:Product",
      "@type": "rdfs:Class",
      "rdfs:label": "Product",
      "rdfs:comment": "Any offered product or service.",
      "rdfs:subClassOf": { "@id": "schema:Thing" }
    }
  ]
}
```

### Simplified JSON Concept Manifest Example
```json
{
  "vocabulary": "Schema.org",
  "version": "28.1",
  "concepts": [
    {
      "concept_id": "schema:Product",
      "type_name": "Product",
      "description": "Any offered product or service.",
      "subclass_of": ["schema:Thing"]
    }
  ]
}
```

### Validation Rules
- Missing `vocabulary` (if not inferable from `@context` / manifest) or missing `concept_id` / `type_name` → validation error.
- Duplicate `(vocabulary, concept_id)` within the file → validation error.
- Unresolved `rdfs:subClassOf` / `subclass_of` parent concept not in `existing_graph ∪ current_batch` → strict referential integrity error before write.
