# Feature Specification: GraphRAG Requirement Assessment Harness

**Feature Branch**: `002-graph-rag-harness`

**Created**: 2026-12-29

**Status**: Draft

**Input**: User description: "Build the basic \"graph RAG\" (knowledge graph + LLM) harness for the Reality Check project. Scope and requirements: 1. Create a web server that exposes following REST endpoints: POST /api/requirement-assessment -> will receive a JSON payload describing a req (fields: description, user story, acceptance criteria) and produce an assesment on the quality of the requirement (fields: ambiguity_score, completeness_score, consistency_score, correctness_score, relevance_score, traceability_score, overall_score, feasibility_score, rationale, suggested_user_story, suggested_acceptance_criteria); GET /api/knowledge-graph -> will return a representation of the knowledge graph currently available in the local database (select a representation of the graph that makes the most sense, for example, but not limited to, edges and nodes). 2. The requirement-assessment endpoint will use the graph database to find relevant information to help it produce a better assessment of the requirement quality. 3. The requirement-assessment endpoint will have an optional query parameter to disable the graph database RAG, and just use the LLM to produce an assessment of the requirement quality. 4. Add support for an input parameter pointing to the local database."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Assess Requirement Quality with Knowledge Graph Context (Priority: P1)

A product manager, requirements analyst, or engineering lead submits a candidate software requirement (consisting of a description, user story, and acceptance criteria) to `POST /api/requirement-assessment`. The service queries the local knowledge graph to retrieve relevant domain entities, attributes, term aliases, business rules, standard concepts, service endpoints, data schemas, and UI components, then uses that grounded context alongside a language model to evaluate the requirement. The response provides quantitative scores across eight quality dimensions (`ambiguity_score`, `completeness_score`, `consistency_score`, `correctness_score`, `relevance_score`, `traceability_score`, `feasibility_score`, and `overall_score`), a clear `rationale` explaining strengths and gaps, and actionable rewrites (`suggested_user_story` and `suggested_acceptance_criteria`).

**Why this priority**: Grounded requirement assessment is the core purpose of Reality Check. Combining the organization's local knowledge graph with language model evaluation turns generic feedback into concrete, reality-checked findings about ambiguous terminology, missing attributes, policy conflicts, and technical feasibility.

**Independent Test**: Can be fully tested by starting the web server against a populated sample local knowledge graph, submitting a requirement that uses informal aliases or references existing/missing capabilities to `POST /api/requirement-assessment`, and verifying that all eight quality scores, grounded rationale, and concrete rewrite suggestions are returned in a valid JSON response.

**Acceptance Scenarios**:

1. **Given** a running web server pointed at a populated local knowledge graph, **When** a client sends a valid requirement payload (`description`, `user_story`, `acceptance_criteria`) to `POST /api/requirement-assessment` without disabling RAG, **Then** the system retrieves relevant nodes and relationships from the local knowledge graph, passes that bounded context to the language model, and returns a `200 OK` JSON response containing `schema_version`, `rag_enabled: true`, `graph_evidence` (`node_ids` and `edge_ids`), all eight quality scores on the `1`–`5` scale (higher = better), `rationale`, `suggested_user_story`, and `suggested_acceptance_criteria` as a list of strings.
2. **Given** a requirement that uses an informal term alias defined in the knowledge graph (e.g., `"basket"` referring to canonical `Cart` or `"item"` referring to `Product`) or references a deprecated endpoint or unsupported attribute, **When** the requirement is assessed with RAG enabled, **Then** the retrieved graph neighborhood includes the resolved canonical entity, related attributes/rules, and relevant technical artifacts so the assessment rationale, `graph_evidence`, and suggestions reflect the organization's real domain and system constraints.
3. **Given** a requirement payload that provides `acceptance_criteria` as either a single free-text string or a list of strings—or omits optional fields (such as an empty `acceptance_criteria` or `user_story`) while still providing a non-empty `description`, **When** the client submits it to `POST /api/requirement-assessment`, **Then** the system accepts the payload, evaluates the requirement, and returns a valid assessment with `suggested_acceptance_criteria` formatted as a list of strings rather than rejecting it as malformed.

---

### User Story 2 - Baseline Requirement Assessment Without Graph RAG (Priority: P1)

A product analyst or quality evaluator submits a requirement to `POST /api/requirement-assessment` with an optional query parameter disabling knowledge graph retrieval (e.g., `?use_rag=false`). The service skips all knowledge graph lookups and evaluates the requirement using only the language model, returning the exact same assessment response contract. This lets teams run controlled A/B evaluations to measure how much value the knowledge graph adds over a standalone language model.

**Why this priority**: Comparing GraphRAG-grounded assessments against LLM-only baselines on identical inputs is a primary requirement of the harness and essential for verifying assessment quality improvements.

**Independent Test**: Can be fully tested by submitting the same requirement to `POST /api/requirement-assessment?use_rag=false`, verifying that no graph database queries are executed during the request, and confirming that the returned JSON satisfies the identical response schema as the RAG-enabled mode.

**Acceptance Scenarios**:

1. **Given** a running web server pointed at a populated local knowledge graph, **When** a client sends a valid requirement payload to `POST /api/requirement-assessment?use_rag=false`, **Then** the system bypasses graph retrieval completely, calls the language model with only the submitted requirement, and returns a `200 OK` JSON response conforming to the same assessment schema with `rag_enabled: false` and empty `graph_evidence` (`node_ids: []`, `edge_ids: []`).
2. **Given** a running web server, **When** a client omits the RAG query parameter or explicitly sets `?use_rag=true`, **Then** GraphRAG retrieval is enabled by default.
3. **Given** a running web server, **When** a client supplies an unrecognized value for the RAG query parameter (e.g., `?use_rag=invalid`), **Then** the system rejects the request with a `400`/`422` client validation error identifying the invalid query parameter without invoking the language model.

---

### User Story 3 - Inspect the Local Knowledge Graph Snapshot (Priority: P2)

A product architect, developer, or downstream UI client calls `GET /api/knowledge-graph` to inspect the knowledge graph currently stored in the local database. The server returns a self-describing, node-and-edge JSON representation including summary statistics (counts by node type, edge type, logical plane, and verification status), all nodes with their semantic plane, human-readable label, embedding availability flag, and domain/technical properties, and all directed edges with their relationship type, endpoints, verification provenance, and confidence scores.

**Why this priority**: Visibility into the loaded knowledge graph lets users understand what domain concepts, service contracts, and UI components inform requirement assessments and prepares a clean contract for future visualization tools.

**Independent Test**: Can be fully tested by issuing `GET /api/knowledge-graph` against a populated local database (and separately against an empty initialized database) and verifying that the response accurately enumerates all nodes, directed edges, provenance flags, and summary counts in deterministic order.

**Acceptance Scenarios**:

1. **Given** a running web server pointed at a populated local knowledge graph, **When** a client requests `GET /api/knowledge-graph`, **Then** the server returns `200 OK` with a JSON object containing `schema_version`, `summary` counts, `nodes` (each with `id`, `node_type`, `plane`, `label`, `has_embedding`, `status`, and `properties`), and `edges` (each with `id`, `edge_type`, `source`, `target`, and relationship properties including `verified` and `confidence` where present).
2. **Given** a populated local knowledge graph containing nodes with stored vector embeddings and endpoints marked `deprecated`, **When** a client requests `GET /api/knowledge-graph`, **Then** raw numeric embedding vectors are omitted from node payloads (replaced by `has_embedding: true/false`) to keep the response lightweight and inspectable, while `status: "deprecated"` is faithfully included on deprecated nodes.
3. **Given** a running web server pointed at an empty initialized local knowledge graph, **When** a client requests `GET /api/knowledge-graph`, **Then** the server returns `200 OK` with `nodes: []`, `edges: []`, and zeroed summary counts.

---

### User Story 4 - Launch Web Server with Local Database Input Parameter (Priority: P2)

A user launches the Reality Check web server and provides an input parameter specifying the path to the local knowledge graph database to serve. The server validates that the specified database exists and is readable at startup before accepting HTTP traffic, allowing teams to switch cleanly between different project knowledge bases or evaluation fixtures without modifying code.

**Why this priority**: Parameterizing the local database path is required for running the harness against arbitrary project databases and automated test fixtures.

**Independent Test**: Can be fully tested by starting the web server sequentially against two distinct local database files and verifying `GET /api/knowledge-graph` reflects each database's contents, and by attempting startup with a nonexistent or invalid database path and confirming immediate fail-fast exit with a clear error diagnostic.

**Acceptance Scenarios**:

1. **Given** a valid populated local knowledge graph database at a chosen filesystem path, **When** the user starts the web server passing that path via the database input parameter, **Then** the server starts cleanly and serves both `GET /api/knowledge-graph` and `POST /api/requirement-assessment` against that database.
2. **Given** a nonexistent, unreadable, or corrupted local database path (or an omitted required database input parameter), **When** the user attempts to start the web server, **Then** startup fails fast with a non-zero exit code and an actionable error message naming the problem before binding or accepting requests.

---

### Edge Cases

- **Empty knowledge graph or zero relevant matches during RAG**: What happens when `POST /api/requirement-assessment` is called with RAG enabled, but the local knowledge graph is empty or contains no nodes relevant to the submitted requirement? The system MUST still produce a valid assessment using the language model with empty graph context, note the absence of matching graph evidence, and never fail with a server error.
- **Knowledge graph without stored embeddings**: What happens when the target local database was built via deterministic ingestion without vector embeddings (or no embedding service is configured)? The system MUST still perform deterministic graph retrieval (matching requirement terms against canonical entity names, term aliases, attributes, business rules, endpoints, and UI components, followed by bounded multi-hop graph traversal) rather than failing or skipping RAG.
- **Malformed JSON, invalid field types, or completely empty requirement payload**: What happens when a client sends invalid JSON, wrong field types, or empty/whitespace-only values for all requirement fields (`description`, `user_story`, `acceptance_criteria`)? The system MUST reject the request with a `400`/`422` structured validation error identifying the offending field(s) before querying the graph or calling the language model.
- **Language model service unavailable, timed out, or returning invalid structure**: What happens when the configured language model service cannot be reached, exceeds its configured request timeout, or returns output missing required assessment fields or containing out-of-range scores? The system MUST enforce bounded timeouts, strictly validate model output against the assessment schema, and return a `502`/`503`/`504` structured error diagnostic—never leaking partial, unvalidated, or out-of-range responses.
- **Highly connected graph hubs or very large requirement payloads**: What happens when a requirement matches a central entity connected to dozens of endpoints and schemas, or a caller submits an oversized requirement payload? The system MUST enforce explicit upper bounds on retrieved seed count, traversal hop depth, serialized graph context size, and maximum request payload size so latency and model context stay predictable.
- **Read-only guarantee under repeated or concurrent requests**: What happens when multiple `POST /api/requirement-assessment` and `GET /api/knowledge-graph` requests run back-to-back or concurrently? Both endpoints MUST access the local knowledge graph strictly in read-only mode, leaving node and edge counts and contents completely unchanged.
- **Unverified (`verified: false`) cross-layer links in retrieved context**: How should inferred/unverified links appear when retrieved for requirement assessment? Retrieved graph context MUST distinguish deterministic (`verified: true`) from inferred (`verified: false` with `confidence`) links so the assessment treats inferred relationships with appropriate caution rather than asserting them as confirmed facts.

## Requirements *(mandatory)*

### Functional Requirements

#### Web Server & Configuration

- **FR-001**: System MUST provide a locally runnable HTTP web server that accepts an explicit input parameter pointing to the local knowledge graph database path, validates that the database path exists and is readable at startup, and fails fast with an actionable diagnostic message and non-zero exit code when the path is missing, unreadable, or invalid.
- **FR-002**: System MUST open and query the local knowledge graph strictly in read-only mode during all HTTP request handling; no web endpoint in this feature may create, modify, or delete graph nodes or edges.
- **FR-003**: System MUST expose configurable runtime settings for server bind host/port and language model (and optional embedding) service connection parameters (endpoint URL, model identifier, and bounded timeout) with sensible local defaults.

#### Requirement Assessment Endpoint (`POST /api/requirement-assessment`)

- **FR-004**: System MUST expose `POST /api/requirement-assessment` accepting a JSON request payload describing a requirement with the fields:
  - `description`: text describing the requirement.
  - `user_story`: user story statement describing actor, goal, and value.
  - `acceptance_criteria`: either a list of individual criterion strings (e.g., `["Given..., When..., Then..."]`) or a single free-text string.
  The system MUST require at least one non-empty requirement field, validate field types strictly, enforce a bounded maximum payload size, and return a structured `400`/`422` validation error on malformed or completely empty payloads before performing graph retrieval or calling the language model.
- **FR-005**: `POST /api/requirement-assessment` MUST return a strictly validated JSON response containing the following requirement quality assessment fields:
  - Eight numeric quality dimension scores: `ambiguity_score`, `completeness_score`, `consistency_score`, `correctness_score`, `relevance_score`, `traceability_score`, `feasibility_score`, and `overall_score`, each validated on a `1`–`5` numeric scale (`1` lowest quality, `5` highest quality) where higher values uniformly indicate better quality across all eight dimensions (including `ambiguity_score`, where `5` represents clear/unambiguous and `1` represents severely ambiguous).
  - `rationale`: explanation justifying the scores and identifying concrete issues, terminology ambiguities, missing details, or feasibility/consistency gaps.
  - `suggested_user_story`: improved rewrite of the user story addressing identified gaps.
  - `suggested_acceptance_criteria`: improved acceptance criteria always returned as a list of individual criterion strings addressing identified gaps.
- **FR-006**: `POST /api/requirement-assessment` MUST include structured contract and graph provenance metadata alongside the 11 named assessment fields:
  - `schema_version`: explicit contract version identifier (e.g., `"1.0"`).
  - `rag_enabled`: boolean indicating whether knowledge graph retrieval was active for the assessment.
  - `graph_evidence`: object containing deterministically sorted `node_ids` and `edge_ids` retrieved from the local knowledge graph to ground the assessment (both empty lists `[]` when RAG is disabled or when zero graph nodes match the requirement).
- **FR-007**: When GraphRAG is enabled (the default behavior), `POST /api/requirement-assessment` MUST deterministically retrieve relevant context from the local knowledge graph to ground the assessment:
  - Resolve matching domain concepts via deterministic lexical/alias matching against `DomainEntity` names/descriptions, `TermAlias` terms, `Attribute` names, `BusinessRule` descriptions, `Endpoint` paths/summaries, and `UIComponent` names.
  - When vector embeddings are present in the graph and an embedding service is configured, combine semantic similarity matches with deterministic lexical/alias matches.
  - Expand matched seed nodes via bounded multi-hop graph traversal across both the Domain & Semantic Plane and the Technical Implementation Plane, preserving node `status` (including `deprecated`) and cross-layer edge provenance (`verified`, `confidence`).
  - Assemble a deterministic, size-bounded context bundle for the language model prompt so identical requirement inputs against an unchanged graph always produce the exact same retrieved context and evidence IDs.
- **FR-008**: `POST /api/requirement-assessment` MUST support an optional boolean query parameter (`use_rag`, defaulting to `true`) that, when set to `false`, disables all knowledge graph retrieval and evaluates the requirement using only the language model while returning the identical response schema; invalid boolean query parameter values MUST fail with a `400`/`422` validation error.
- **FR-009**: System MUST isolate language model evaluation behind a typed boundary with explicit timeout and response-validation guarantees; if the language model service is unreachable, times out, or returns output that violates the assessment schema (missing fields, invalid types, or out-of-range scores), the endpoint MUST return a structured error response (`502`/`503`/`504`) rather than unvalidated data.

#### Knowledge Graph Inspection Endpoint (`GET /api/knowledge-graph`)

- **FR-010**: System MUST expose `GET /api/knowledge-graph` returning a self-describing node-and-edge JSON snapshot of all nodes and edges currently stored in the local knowledge graph:
  - `schema_version`: explicit contract version identifier (e.g., `"1.0"`).
  - `summary`: aggregate counts including `total_nodes`, `total_edges`, `nodes_by_type`, `edges_by_type`, `nodes_by_plane` (`domain` vs. `technical`), and `cross_layer_edges` (`verified` vs. `unverified`).
  - `nodes`: deterministically ordered list (sorted by `id`) of all persisted nodes, each containing `id`, `node_type`, `plane` (`domain` or `technical`), `label` (human-readable display name derived from the node's natural name), `has_embedding` (boolean indicating whether a vector embedding is stored, omitting raw embedding arrays), `status` (`"active"`, `"deprecated"`, or `null` where not applicable), and `properties` (the node's typed domain or technical attributes).
  - `edges`: deterministically ordered list (sorted by `id`) of all persisted directed relationships, each containing `id`, `edge_type`, `source` (source node ID), `target` (target node ID), `verified` (boolean where applicable), `confidence` (numeric score where applicable), and `properties` (relationship-specific attributes such as `cardinality`, `status_code`, `operation`, or `coverage`).
- **FR-011**: `GET /api/knowledge-graph` MUST return a valid empty representation (`nodes: []`, `edges: []`, and zeroed summary counts) when the local database contains zero nodes and edges.

#### Observability

- **FR-012**: System MUST emit structured diagnostic log events to standard error for server startup (configured database path and bind address) and each API request (request ID, endpoint, `use_rag` mode, retrieved graph node/edge IDs when applicable, duration, and status/error code) without polluting response bodies.

### Key Entities *(include if feature involves data)*

- **RequirementInput**: The candidate software requirement submitted for evaluation, comprising `description`, `user_story`, and `acceptance_criteria` (accepted as a list of strings or a single free-text string).
- **RequirementAssessment**: The structured quality evaluation produced for a `RequirementInput`, comprising `schema_version`, `rag_enabled`, `graph_evidence` (`node_ids` and `edge_ids`), the eight `1`–`5` quality dimension scores (`ambiguity_score`, `completeness_score`, `consistency_score`, `correctness_score`, `relevance_score`, `traceability_score`, `feasibility_score`, `overall_score`), `rationale`, `suggested_user_story`, and `suggested_acceptance_criteria` (always a list of strings).
- **RetrievedGraphContext**: The deterministic, bounded subgraph extracted from the local knowledge graph for a specific requirement—containing matched seed nodes, expanded neighbor nodes, directed edges (with verification provenance and deprecated flags), and sorted evidence node/edge identifiers.
- **KnowledgeGraphSnapshot**: The complete, read-only node-and-edge representation of the local knowledge graph exposed via `GET /api/knowledge-graph`, combining `schema_version`, aggregate `summary` metrics, typed `nodes`, and typed directed `edges`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of valid requirement submissions to `POST /api/requirement-assessment` (in both RAG-enabled and RAG-disabled modes, whether `acceptance_criteria` is supplied as a list or a string) return a schema-valid JSON assessment containing `schema_version`, `rag_enabled`, `graph_evidence`, all eight scores within `1`–`5`, a non-empty `rationale`, `suggested_user_story`, and `suggested_acceptance_criteria` as a list of strings.
- **SC-002**: When evaluating the same requirement against an unchanged local knowledge graph with RAG enabled, 100% of repeated runs deterministically retrieve the exact same ordered set of relevant graph nodes, edges, and evidence identifiers.
- **SC-003**: Submitting a requirement with RAG disabled (`?use_rag=false`) executes 0 knowledge graph queries and completes using only the language model while returning 100% schema-compatible output with RAG-enabled responses.
- **SC-004**: `GET /api/knowledge-graph` returns 100% of persisted nodes and edges from the local database with accurate summary counts, zero raw embedding arrays in the payload, and responds in under 1 second for a representative catalog of up to 500 nodes and 2,000 edges.
- **SC-005**: 100% of invalid requests (malformed JSON, empty requirements, invalid query parameter values) are rejected before calling the language model, and 100% of startup attempts with a missing or unreadable local database path fail fast with an actionable error message and non-zero exit code.
- **SC-006**: 0 mutations occur to the local knowledge graph across any volume of `GET /api/knowledge-graph` and `POST /api/requirement-assessment` requests.

## Assumptions

- **Target Users & Deployment Model**: Single-user local workstation execution matching the rest of Reality Check; no authentication, multi-tenancy, rate limiting, or distributed worker processes are included in this basic harness.
- **Query Parameter Name**: The optional query parameter on `POST /api/requirement-assessment` to toggle GraphRAG defaults to `use_rag` (boolean, default `true`; setting `use_rag=false` disables graph retrieval).
- **Local Database Parameter Convention**: The web server accepts the local knowledge graph database path via `--db <path>` (consistent with the existing ingestion CLI command) and assumes the database has already been created/populated by the existing ingestion pipeline.
- **Language Model Service Compatibility**: The server reuses the project's existing configurable OpenAI-compatible language model (and optional embedding) endpoint convention, allowing users to point the harness at local runtimes (such as a local inference server) or compatible endpoints via configuration parameters without coupling core assessment logic to a specific vendor.
- **Scope Boundaries**:
  - Interactive Web UI / browser frontend is out of scope for this feature; this feature delivers the HTTP REST API server and GraphRAG harness.
  - Persistent storage of historical requirement assessments, user accounts, or interactive editing of the knowledge graph via HTTP endpoints are out of scope.
  - Multi-agent orchestration loops are out of scope for this basic harness; this feature delivers a single, bounded, deterministic GraphRAG retrieval + language model assessment pipeline.
