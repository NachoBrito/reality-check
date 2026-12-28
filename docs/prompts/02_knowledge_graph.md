/speckit-specify 

Build the local Knowledge Graph schema and multi-format ingestion utilities for an e-commerce SaaS PRD analysis tool. The system must persist a unified, queryable graph linking the global domain model, existing service contracts (OpenAPI), UI component catalog, and a standard domain vocabulary (e.g., Schema.org e-commerce concepts), enabling downstream multi-agent GraphRAG workflows to validate requirement quality, resolve terminology ambiguity, and assess technical feasibility.

### Core Goals
1. Define and enforce a local embedded Knowledge Graph schema supporting hybrid (graph traversal + vector similarity) retrieval.
2. Provide modular, deterministic ingestion utilities to parse heterogeneous source artifacts and populate the graph idempotently.
3. Support a two-stage linking workflow that connects technical artifacts (OpenAPI schemas/endpoints, UI components) to canonical domain entities, flagging inferred links for human verification.

### Knowledge Graph Schema Requirements
Model the following node types and relationships across two logical planes:

**Domain & Semantic Plane**
- `DomainEntity`: `id`, `canonical_name` (unique), `description`, `bounded_context` (e.g., `Catalog`, `Cart`, `Orders`, `Payments`), `embedding`.
- `Attribute`: `id`, `name`, `data_type`, `required`, `description`.
- `TermAlias`: `term`, `context`, `source`, `embedding` (maps informal/non-canonical PRD terms to canonical entities, e.g., `"item"` / `"SKU"` → `Product`, `"basket"` → `Cart`, `"buyer"` → `Customer`).
- `BusinessRule` (optional): `id`, `description`, `severity` (e.g., *"An order cannot be cancelled once shipped"*).
- `StandardConcept`: `concept_id`, `vocabulary` (e.g., `Schema.org`), `type_name` (e.g., `Product`, `Offer`, `Order`, `Invoice`), `version`, `description`.

**Technical Implementation Plane**
- `Service`: `name`, `version`, `base_url`, `owner_team`, `status` (`active` | `deprecated`).
- `Endpoint`: `operation_id`, `method`, `path`, `summary`, `description`, `embedding`.
- `SchemaDTO`: `name`, `schema_type` (`request` | `response` | `shared`), `json_schema`.
- `SchemaProperty`: `name`, `type`, `required`, `enum_values`.
- `UIComponent`: `component_name`, `library_path`, `description`, `props_schema`, `embedding`.

**Required Relationships**
- `TermAlias -[:REFERS_TO {confidence}]-> DomainEntity`
- `DomainEntity -[:RELATES_TO {relation_type, cardinality}]-> DomainEntity`
- `DomainEntity -[:HAS_ATTRIBUTE]-> Attribute`
- `DomainEntity -[:MAPPED_TO_STANDARD]-> StandardConcept`
- `Service -[:EXPOSES]-> Endpoint`
- `Endpoint -[:ACCEPTS | :RETURNS {status_code}]-> SchemaDTO`
- `SchemaDTO -[:HAS_PROPERTY]-> SchemaProperty`
- `SchemaDTO -[:IMPLEMENTS {coverage, verified}]-> DomainEntity`
- `SchemaProperty -[:MAPS_TO {verified}]-> Attribute`
- `Endpoint -[:READS | :WRITES {operation, verified}]-> DomainEntity`
- `UIComponent -[:RENDERS {verified}]-> DomainEntity`
- `UIComponent -[:CONSUMES {verified}]-> Endpoint`

### Ingestion Utilities Requirements
Provide a unified CLI/library interface with pluggable parsers for the following input formats:
1. **Domain Model (Semantic Object Model):** YAML/JSON definition files (entities, attributes, relationships, aliases, and business rules) for the e-commerce domain.
2. **Service Catalog (OpenAPI 3.0/3.1):** YAML or JSON OpenAPI specifications, deterministically extracting `Service`, `Endpoint`, `SchemaDTO`, and `SchemaProperty` nodes and structural edges.
3. **UI Component Catalog:** JSON/YAML manifest files (or Storybook-style metadata exports) describing available UI components (e.g., `ProductCard`, `CartDrawer`, `CheckoutForm`), props schemas, and optional entity/endpoint annotations.
4. **Standard Vocabulary Definitions:** JSON/JSON-LD subset of e-commerce standard definitions (e.g., Schema.org types like `Product`, `Order`, `Customer`, `PaymentMethod`), creating `StandardConcept` nodes and preserving relevant relationships.
5. **Embedding Generation:** Pluggable embedding hook to generate and store vector representations for searchable nodes (`DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`) during ingestion.
6. **Cross-Layer Bridge Linking (Two-Stage):**
   - Stage 1 (Deterministic): Ingest explicit mappings declared in input manifests or OpenAPI vendor extensions (e.g., `x-domain-entity`). Mark these edges as `verified: true`.
   - Stage 2 (Assisted/Inferred): Provide an interface/hook where an LLM adapter (e.g., local Ollama) can propose candidate `IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`, and `RENDERS` links for unmapped artifacts. Store proposed links with `verified: false` and a `confidence` score.

### Non-Functional & Quality Requirements
- **Local-First & Embedded:** Runs entirely locally without requiring an external cloud database server (suitable for a desktop application).
- **Idempotency & Incremental Updates:** Re-ingesting an updated OpenAPI spec or domain model updates existing nodes/edges without creating duplicates and cleanly flags deprecated/removed endpoints.
- **Validation & Diagnostics:** Validate input files against expected schemas before writing to the graph; output a structured ingestion report summarizing nodes created/updated, edges linked, warnings, and unmapped items requiring review.
- **Decoupled Storage Layer:** Keep schema definitions and ingestion logic decoupled from the underlying graph/vector store driver so the storage engine can be swapped if needed.

### Acceptance Criteria
- Given valid e-commerce sample files (1 domain model YAML, 1 OpenAPI 3.x YAML, 1 UI catalog JSON, 1 standard vocabulary JSON-LD/JSON), running the ingestion pipeline populates all expected node types and deterministic relationships with zero duplicates upon re-run.
- Malformed or incomplete input files fail fast with actionable error messages without leaving the graph in a partially corrupted state.
- Every cross-layer link explicitly distinguishes between deterministic (`verified: true`) and inferred (`verified: false`) provenance.
- Ingestion emits a machine-readable summary report (JSON) detailing counts of nodes, edges, unmapped entities/endpoints, and errors.