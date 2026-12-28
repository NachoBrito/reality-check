# Feature Specification: Local Knowledge Graph Schema & Multi-Format Ingestion

**Feature Branch**: `001-knowledge-graph-ingestion`

**Created**: 2026-12-28

**Status**: Draft

**Input**: User description: "Build the local Knowledge Graph schema and multi-format ingestion utilities for an e-commerce SaaS PRD analysis tool. The system must persist a unified, queryable graph linking the global domain model, existing service contracts (OpenAPI), UI component catalog, and a standard domain vocabulary (e.g., Schema.org e-commerce concepts), enabling downstream multi-agent GraphRAG workflows to validate requirement quality, resolve terminology ambiguity, and assess technical feasibility."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ingest Domain Model & Standard Vocabulary (Priority: P1)

A product architect or platform engineer ingests the organization's canonical e-commerce domain model (entities, attributes, inter-entity relationships, informal term aliases, and optional business rules) together with a standard e-commerce vocabulary (such as Schema.org definitions) into a local embedded knowledge graph. This establishes a single authoritative semantic foundation that resolves ambiguous PRD terminology (for example, mapping "item" or "SKU" to `Product`, "basket" to `Cart`, and "buyer" to `Customer`) and aligns internal concepts with recognized industry standards.

**Why this priority**: The Domain & Semantic Plane is the canonical anchor for every downstream workflow. Without canonical domain entities, attributes, aliases, and standard concepts persisted locally, technical artifacts cannot be meaningfully linked and terminology ambiguity cannot be resolved.

**Independent Test**: Can be fully tested by running ingestion with a valid e-commerce domain model definition file and a standard vocabulary definition file, then inspecting the persisted graph and JSON ingestion report to confirm all expected domain entities, attributes, aliases, optional business rules, standard concepts, and semantic relationships exist with zero duplicates on a second run.

**Acceptance Scenarios**:

1. **Given** an empty local knowledge graph and valid domain model (YAML or JSON) plus standard vocabulary (JSON or JSON-LD) input files, **When** the user runs ingestion, **Then** all `DomainEntity`, `Attribute`, `TermAlias`, optional `BusinessRule`, and `StandardConcept` nodes are persisted along with `HAS_ATTRIBUTE`, `RELATES_TO`, `REFERS_TO` (with confidence), `MAPPED_TO_STANDARD`, and standard vocabulary relationships.
2. **Given** a domain model defining informal aliases (`"item"` and `"SKU"` mapped to `Product`, `"basket"` mapped to `Cart`), **When** the graph is queried for alias resolution, **Then** each `TermAlias` links via `REFERS_TO` with its confidence score to the unique canonical `DomainEntity`.
3. **Given** a domain model containing two `DomainEntity` records with the same `canonical_name`, **When** the user runs ingestion, **Then** validation fails fast before any graph write occurs and reports an actionable uniqueness violation error.

---

### User Story 2 - Ingest Service Contracts & UI Component Catalog with Deterministic Linking (Priority: P1)

An engineering lead ingests existing service specifications (OpenAPI 3.0 or 3.1 in YAML or JSON) and UI component catalog manifests (JSON or YAML, including Storybook-style metadata exports) into the local knowledge graph. The system deterministically extracts services, endpoints, request/response/shared data schemas, schema properties, and UI components, and automatically creates verified cross-layer links (`verified: true`) wherever explicit domain or endpoint mappings are declared (such as OpenAPI vendor extensions like `x-domain-entity` or UI manifest annotations).

**Why this priority**: Connecting the Technical Implementation Plane to the Domain & Semantic Plane is essential for technical feasibility checks and impact analysis in PRD reviews. Together with Story 1, this delivers the complete end-to-end deterministic knowledge graph MVP.

**Independent Test**: Can be fully tested by ingesting a sample OpenAPI 3.x specification and a UI component catalog manifest against an already-populated (or co-ingested) domain model, then verifying that all `Service`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, and `UIComponent` nodes, structural relationships, and deterministic `verified: true` cross-layer edges are created and summarized in the JSON ingestion report.

**Acceptance Scenarios**:

1. **Given** a valid OpenAPI 3.0 or 3.1 specification (YAML or JSON) with explicit domain mapping annotations (e.g., `x-domain-entity`), **When** the user runs ingestion, **Then** the system persists `Service`, `Endpoint`, `SchemaDTO` (`request`, `response`, or `shared`), and `SchemaProperty` nodes, structural edges (`EXPOSES`, `ACCEPTS`, `RETURNS` with `status_code`, `HAS_PROPERTY`), and deterministic cross-layer edges (`IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`) marked `verified: true`.
2. **Given** a valid UI component catalog manifest (JSON or YAML) describing components (e.g., `ProductCard`, `CartDrawer`, `CheckoutForm`), their props schemas, and explicit entity/endpoint annotations, **When** the user runs ingestion, **Then** the system persists `UIComponent` nodes and deterministic `RENDERS` and `CONSUMES` edges marked `verified: true`.
3. **Given** technical artifacts that lack explicit domain mapping annotations, **When** deterministic ingestion completes, **Then** those nodes and their intra-layer structural edges are still persisted, and the unmapped entities, endpoints, schemas, and components are itemized in the ingestion report as requiring review or Stage 2 linking.

---

### User Story 3 - Idempotent Incremental Updates, Deprecation Tracking & Fail-Fast Diagnostics (Priority: P2)

A platform maintainer routinely re-runs ingestion as domain models, OpenAPI specs, and UI catalogs change over time. Re-ingesting identical files makes zero duplicate nodes or edges; re-ingesting an updated service specification updates changed properties and cleanly flags endpoints removed from the specification as deprecated; and submitting any malformed or incomplete file fails fast with actionable diagnostics without leaving the graph in a partially mutated or corrupted state.

**Why this priority**: Knowledge graphs lose trust quickly if repeated loads produce duplicates, leave stale endpoints indistinguishable from active ones, or partially apply broken files. Reliability and clear reporting are critical for ongoing operational use.

**Independent Test**: Can be fully tested by (a) running ingestion twice on the same valid dataset and confirming zero duplicates, (b) modifying a service spec to update one endpoint and remove another, re-running ingestion, and verifying the update plus deprecated status flag, and (c) submitting a malformed file and verifying non-zero exit status, actionable error report, and unchanged prior graph state.

**Acceptance Scenarios**:

1. **Given** a previously ingested set of valid sample files (domain model, OpenAPI 3.x, UI catalog, standard vocabulary), **When** the exact same files are ingested a second time, **Then** node and edge counts remain identical with zero duplicates, and the JSON summary report reflects zero newly created records.
2. **Given** an already-ingested service specification where an endpoint is subsequently updated and another endpoint is removed in a new version of the file, **When** the updated file is re-ingested, **Then** the updated endpoint reflects its new metadata, the removed endpoint is retained and cleanly flagged as deprecated, and existing `verified: true` cross-layer links on unchanged artifacts remain intact.
3. **Given** a pre-populated knowledge graph and an ingestion run containing either a malformed/schema-invalid input file (e.g., missing required fields or invalid syntax) or an explicit cross-artifact mapping pointing to a non-existent domain entity, attribute, or endpoint, **When** ingestion executes, **Then** validation fails before writing to the graph, the existing graph state remains completely unchanged, and the system emits actionable error details naming the offending file, field, or unresolved reference.

---

### User Story 4 - Semantic Embeddings & Stage 2 Assisted Cross-Layer Linking (Priority: P3)

A platform engineer configures an embedding provider and/or an assisted linking provider so that searchable nodes (`DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`) receive vector embeddings during ingestion and unmapped technical artifacts receive candidate cross-layer link proposals (`IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`, `RENDERS`). Every inferred link is persisted with `verified: false` and a `confidence` score, clearly separated from deterministic `verified: true` mappings so human reviewers can verify them before treating them as authoritative.

**Why this priority**: Hybrid retrieval (combining graph traversal with vector similarity) and assisted link discovery accelerate onboarding of large undocumented service and UI catalogs, while keeping deterministic ingestion independently usable without requiring external or local model runtimes by default.

**Independent Test**: Can be fully tested by executing ingestion with a pluggable embedding hook and a pluggable candidate-linking hook over a dataset containing unmapped endpoints, schemas, and UI components, then verifying that embeddings are attached to all four searchable node types, inferred links carry `verified: false` plus confidence scores, and existing `verified: true` links are never downgraded or overwritten.

**Acceptance Scenarios**:

1. **Given** an ingestion run with an embedding provider enabled, **When** valid artifacts are ingested, **Then** vector embeddings are generated and stored on every `DomainEntity`, `TermAlias`, `Endpoint`, and `UIComponent` node, supporting vector similarity lookup alongside graph traversal.
2. **Given** unmapped `SchemaDTO`, `SchemaProperty`, `Endpoint`, and `UIComponent` nodes and an enabled Stage 2 assisted linking provider, **When** Stage 2 linking executes, **Then** candidate `IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`, and `RENDERS` edges are stored with `verified: false` and a numeric `confidence` score in `[0.0, 1.0]`, and are reported separately from verified links in the JSON summary report.
3. **Given** a technical artifact that already has a deterministic or human-approved `verified: true` link to a domain entity, **When** Stage 2 assisted linking runs, **Then** the existing `verified: true` link is preserved and is never overwritten or downgraded to `verified: false`.

---

### Edge Cases

- **Unresolved cross-artifact references**: What happens when an explicit deterministic mapping in an OpenAPI spec (e.g., `x-domain-entity: UnknownEntity`) or UI manifest references a `DomainEntity`, `Attribute`, or `Endpoint` that does not exist in the current batch or existing graph? (System MUST fail fast across the entire ingestion batch before any graph mutation, report the exact file and unresolved target reference, and leave the graph unchanged; artifacts that omit optional mapping annotations altogether are valid and are instead recorded as unmapped items in the report.)
- **Duplicate canonical names or conflicting identifiers**: How does the system handle duplicate `canonical_name` values within a domain model, duplicate `operation_id` values within an OpenAPI service spec, or duplicate `(library_path, component_name)` entries in a UI catalog? (System MUST fail fast during pre-write validation with an error identifying the conflicting identifier and source file.)
- **OpenAPI 3.0 vs 3.1 differences**: How does the system handle structural variations between OpenAPI 3.0 and 3.1 (such as `nullable: true` vs type arrays like `["string", "null"]`, missing optional `operationId`, inline anonymous request/response schemas vs `$ref` component schemas, or multiple status codes per endpoint)? (System MUST normalize type representations, deterministically derive stable identifiers when `operationId` or inline schema names are absent, and preserve each distinct `status_code` on `RETURNS` edges.)
- **Empty or minimal optional sections**: What happens when a domain model omits optional `BusinessRule` entries, or a UI catalog has components with no explicit entity/endpoint annotations, or a `SchemaProperty` has no `enum_values`? (System MUST ingest successfully without error and report unmapped technical items in the summary report.)
- **Re-activating a previously deprecated endpoint**: What happens if an endpoint previously flagged as deprecated reappears in a later version of the same service specification? (System MUST restore its active status and update its metadata without creating a duplicate node.)
- **Embedding or assisted-linker provider failure**: What happens if an optional embedding or Stage 2 linking provider fails or times out partway through an ingestion run? (System MUST avoid leaving partially corrupted graph state and emit structured error diagnostics indicating the stage and artifact that failed.)
- **Repeated Stage 2 inference runs**: What happens if Stage 2 linking runs multiple times over the same unmapped artifact? (System MUST update the candidate edge's confidence score idempotently without creating duplicate unverified edges.)

## Requirements *(mandatory)*

### Functional Requirements

#### Knowledge Graph Schema & Storage Semantics

- **FR-001**: System MUST enforce a local, embedded knowledge graph schema organized into two logical planes—the Domain & Semantic Plane and the Technical Implementation Plane—without requiring an external or cloud-hosted database server.
- **FR-002**: System MUST support all required Domain & Semantic Plane node types and fields:
  - `DomainEntity`: `id`, unique `canonical_name`, `description`, `bounded_context`, optional `embedding`.
  - `Attribute`: `id`, `name`, `data_type`, `required`, `description`.
  - `TermAlias`: `term`, `context`, `source`, optional `embedding`.
  - `BusinessRule` (optional): `id`, `description`, `severity`.
  - `StandardConcept`: `concept_id`, `vocabulary`, `type_name`, `version`, `description`.
- **FR-003**: System MUST support all required Technical Implementation Plane node types and fields:
  - `Service`: `name`, `version`, `base_url`, `owner_team`, `status` (`active` or `deprecated`).
  - `Endpoint`: `operation_id`, `method`, `path`, `summary`, `description`, `status` (`active` or `deprecated`), optional `embedding`.
  - `SchemaDTO`: `name`, `schema_type` (`request`, `response`, or `shared`), `json_schema`.
  - `SchemaProperty`: `name`, `type`, `required`, optional `enum_values`.
  - `UIComponent`: `component_name`, `library_path`, `description`, `props_schema`, optional `embedding`.
- **FR-004**: System MUST enforce all required typed relationships and edge properties:
  - `TermAlias -[:REFERS_TO {confidence}]-> DomainEntity`
  - `DomainEntity -[:RELATES_TO {relation_type, cardinality}]-> DomainEntity`
  - `DomainEntity -[:HAS_ATTRIBUTE]-> Attribute`
  - `DomainEntity -[:MAPPED_TO_STANDARD]-> StandardConcept`
  - `Service -[:EXPOSES]-> Endpoint`
  - `Endpoint -[:ACCEPTS]-> SchemaDTO` and `Endpoint -[:RETURNS {status_code}]-> SchemaDTO`
  - `SchemaDTO -[:HAS_PROPERTY]-> SchemaProperty`
  - `SchemaDTO -[:IMPLEMENTS {coverage, verified, confidence?}]-> DomainEntity`
  - `SchemaProperty -[:MAPS_TO {verified, confidence?}]-> Attribute`
  - `Endpoint -[:READS {operation, verified, confidence?}]-> DomainEntity` and `Endpoint -[:WRITES {operation, verified, confidence?}]-> DomainEntity`
  - `UIComponent -[:RENDERS {verified, confidence?}]-> DomainEntity`
  - `UIComponent -[:CONSUMES {verified, confidence?}]-> Endpoint`
- **FR-005**: System MUST support hybrid retrieval capabilities—both deterministic graph traversal (by node type, identifier, and relationship type/properties) and vector similarity search over stored embeddings on `DomainEntity`, `TermAlias`, `Endpoint`, and `UIComponent`—with a storage boundary decoupled from schema definitions and ingestion logic so the underlying storage engine can be replaced without altering domain or ingestion rules.
- **FR-006**: System MUST expose a programmatic query and retrieval interface supporting both deterministic graph traversal and vector similarity search for downstream workflows; user-facing CLI search commands and interactive link-approval workflows are explicitly out of scope for this feature.

#### Multi-Format Deterministic Ingestion & Validation

- **FR-007**: System MUST provide a unified command-line and programmatic ingestion interface accepting pluggable parsers for four heterogeneous input artifact categories:
  1. **Domain Model (Semantic Object Model)** in YAML or JSON (entities, attributes, relationships, term aliases, standard concept mappings, and optional business rules).
  2. **Service Catalog** in OpenAPI 3.0 or 3.1 (YAML or JSON), deterministically extracting `Service`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, and structural edges.
  3. **UI Component Catalog** in JSON or YAML (including Storybook-style metadata exports), extracting `UIComponent` nodes, props schemas, and optional entity/endpoint annotations.
  4. **Standard Vocabulary Definitions** in JSON or JSON-LD (e.g., Schema.org e-commerce concepts), creating `StandardConcept` nodes and preserving relevant inter-concept relationships (such as subtype hierarchy).
- **FR-008**: System MUST validate every input artifact against its expected schema before mutating graph state and MUST fail fast with actionable error messages (identifying file, location/field, and violation) without leaving the graph in a partially corrupted state.
- **FR-009**: System MUST execute multi-file ingestion batches atomically with strict cross-artifact referential integrity: before mutating graph state, the system MUST resolve all explicit deterministic mappings (such as OpenAPI `x-domain-entity` annotations or UI entity/endpoint references) against the union of the existing graph and the validated current batch; if any explicit reference is unresolved, the entire batch MUST fail fast with actionable diagnostics and zero graph mutations. Artifacts that omit optional mapping annotations remain valid and are recorded as unmapped items in the report.
- **FR-010**: System MUST perform idempotent upserts on re-ingestion so that loading unchanged artifacts produces zero duplicate nodes and zero duplicate edges, while loading updated artifacts updates modified attributes and relationships in place.
- **FR-011**: System MUST detect endpoints previously exposed by a service that are absent from an updated version of that service's specification and cleanly flag them as `deprecated` rather than leaving stale active endpoints or creating duplicates.
- **FR-012**: System MUST emit a machine-readable JSON ingestion summary report for every run detailing: counts of nodes created and updated (by type), counts of edges created and updated (by relationship type and verification status), deprecated/flagged items, warnings, unmapped domain entities/endpoints/schemas/components requiring review, and validation or processing errors.

#### Two-Stage Cross-Layer Linking & Semantic Embeddings

- **FR-013**: System MUST implement Stage 1 deterministic linking by extracting explicit cross-layer mappings declared in input manifests or OpenAPI vendor extensions (e.g., `x-domain-entity`, property-to-attribute mappings, endpoint read/write operation mappings, and UI component entity/endpoint annotations) and persisting every resulting cross-layer edge with `verified: true`.
- **FR-014**: System MUST provide a pluggable Stage 2 assisted linking hook that accepts unmapped technical artifacts (`SchemaDTO`, `SchemaProperty`, `Endpoint`, `UIComponent`) alongside canonical domain context and persists proposed `IMPLEMENTS`, `MAPS_TO`, `READS`/`WRITES`, and `RENDERS` links with `verified: false` and a `confidence` score (`0.0` to `1.0`).
- **FR-015**: System MUST guarantee that every cross-layer link explicitly carries provenance distinguishing deterministic/verified (`verified: true`) from inferred/unverified (`verified: false`) links, and that Stage 2 assisted linking NEVER overwrites or downgrades an existing `verified: true` link.
- **FR-016**: System MUST provide a pluggable embedding generation hook that computes and stores vector embeddings on searchable nodes (`DomainEntity`, `TermAlias`, `Endpoint`, `UIComponent`) during ingestion.
- **FR-017**: System MUST run deterministic ingestion offline and model-free by default without requiring or loading a model runtime, while also providing an opt-in OpenAI-compatible local model provider integration (supporting local runtimes such as `llama.cpp` `llama-server`, as well as Ollama and other OpenAI-compatible servers) behind the pluggable embedding and Stage 2 assisted-linking contracts so users can generate embeddings and propose `verified: false` candidate links on demand.

### Key Entities *(include if feature involves data)*

- **DomainEntity**: Canonical business concept within an e-commerce bounded context (e.g., `Product`, `Cart`, `Order`, `Customer`, `Payment`); uniquely identified by `canonical_name` and searchable via embedding.
- **Attribute**: Named, typed data property belonging to a `DomainEntity`, indicating whether it is required and its semantic description.
- **TermAlias**: Informal, legacy, or stakeholder-specific term (e.g., `"item"`, `"SKU"`, `"basket"`, `"buyer"`) linked via `REFERS_TO` with a confidence score to its canonical `DomainEntity`, searchable via embedding.
- **BusinessRule** *(optional)*: Domain invariant or policy statement (e.g., *"An order cannot be cancelled once shipped"*) carrying an identifier, description, and severity, associated with the relevant domain entity or context.
- **StandardConcept**: External vocabulary concept (e.g., Schema.org `Product`, `Offer`, `Order`, `Invoice`, `PaymentMethod`) with vocabulary name, type name, version, description, and inter-concept relationships.
- **Service**: Software service exposing API endpoints, with name, version, base URL, owning team, and lifecycle status (`active` or `deprecated`).
- **Endpoint**: Individual service operation identified within a service by `operation_id`, HTTP method, and path, with summary, description, lifecycle status (`active` or `deprecated`), and searchable embedding.
- **SchemaDTO**: Request, response, or shared data transfer schema exchanged by endpoints, storing its structured schema definition.
- **SchemaProperty**: Individual field within a `SchemaDTO`, capturing name, data type, required flag, and optional enumerated values.
- **UIComponent**: Reusable user interface element from the component catalog (e.g., `ProductCard`, `CartDrawer`, `CheckoutForm`), capturing component name, library path, description, props schema, and searchable embedding.
- **IngestionReport**: Machine-readable structured summary emitted per ingestion run recording node/edge mutations, verification breakdown, deprecated items, warnings, unmapped artifacts requiring review, and errors.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Ingesting a complete representative e-commerce sample bundle (1 domain model YAML, 1 OpenAPI 3.x YAML, 1 UI component catalog JSON, and 1 standard vocabulary JSON/JSON-LD) populates 100% of expected node types and deterministic relationships in a single run, with 0 duplicate nodes and 0 duplicate edges after re-running the identical bundle.
- **SC-002**: 100% of malformed or schema-incomplete input files are rejected before any graph mutation occurs, leaving prior graph contents completely unchanged and returning actionable error messages naming the failing file and validation issue.
- **SC-003**: 100% of cross-layer links persisted in the knowledge graph explicitly record verification provenance (`verified: true` for deterministic mappings; `verified: false` with a numeric `confidence` score for inferred proposals), and 0 `verified: true` links are ever overwritten or downgraded by assisted linking.
- **SC-004**: 100% of ingestion runs produce a valid, machine-readable JSON summary report accurately matching the persisted graph's counts of created/updated nodes, linked edges, deprecated endpoints, unmapped artifacts, and errors.
- **SC-005**: Re-ingesting an updated service specification that removes one or more previously active endpoints flags 100% of removed endpoints as `deprecated` while keeping active endpoints updated and duplicate-free.
- **SC-006**: The entire ingestion and local graph retrieval workflow runs 100% locally without requiring any external or cloud-hosted database server, completing ingestion of a standard sample e-commerce catalog (up to 50 entities, 200 endpoints, and 100 UI components) in under 5 seconds during deterministic ingestion.

## Assumptions

- **Target Users & Workflow**: Primary users are product architects, engineering leads, and platform engineers maintaining an organization's local e-commerce knowledge base that feeds downstream PRD analysis workflows.
- **Single-User Local Desktop Execution**: The knowledge graph operates locally on the user's workstation in single-process mode without requiring external database servers, background daemons, or distributed queues.
- **Optional BusinessRule Association**: When `BusinessRule` entries are supplied in a domain model, they may optionally reference one or more `DomainEntity` records via a governing relationship (e.g., `APPLIES_TO`), or stand as bounded-context rules if no specific entity is referenced.
- **Standard Vocabulary Relationships**: Standard vocabulary ingestion preserves hierarchical/semantic links present in the input subset (such as `SUBCLASS_OF` / subtype relationships between `StandardConcept` nodes) in addition to `DomainEntity -[:MAPPED_TO_STANDARD]-> StandardConcept`.
- **Deterministic Identity Keys**: Stable natural keys are used for idempotent upserts across runs: `DomainEntity` by `canonical_name`; `Attribute` by `(domain_entity, name)`; `TermAlias` by `(term, context)`; `BusinessRule` by `id`; `StandardConcept` by `(vocabulary, concept_id)`; `Service` by `name`; `Endpoint` by `(service, operation_id)` (with deterministic fallback from `(service, method, path)` if `operationId` is omitted in OpenAPI); `SchemaDTO` by `(service, name, schema_type)`; `SchemaProperty` by `(schema_dto, name)`; and `UIComponent` by `(library_path, component_name)`.
- **Deprecation Policy for Other Artifacts**: Endpoints removed from an updated service specification are flagged `deprecated`; entities, attributes, or UI components omitted from subsequent partial updates are retained unless explicitly marked deprecated, preventing accidental data loss during single-file incremental updates.
- **Sample E-Commerce Fixtures**: A realistic set of valid sample files (1 domain model YAML, 1 OpenAPI 3.x YAML, 1 UI component catalog JSON, 1 standard vocabulary JSON-LD/JSON) will be provided alongside the ingestion pipeline to verify all acceptance criteria end-to-end.
- **Scope Boundaries**:
  - User-facing CLI hybrid search commands and interactive human approval/rejection workflows for `verified: false` links are deferred to subsequent features; this feature delivers the schema, ingestion utilities, JSON summary report, and programmatic hybrid query/retrieval interface.
  - Because explicit cross-artifact references are validated strictly before write, users either bundle interdependent artifacts in a single batch or ingest prerequisite layers (domain model and standard vocabulary, then services, then UI catalogs referencing those entities/endpoints) in dependency order.
  - Deterministic ingestion requires zero running model services by default; enabling the opt-in local model provider assumes the user has a compatible local model runtime available on their machine.
