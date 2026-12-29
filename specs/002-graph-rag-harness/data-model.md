# Phase 1 Data Model: GraphRAG Requirement Assessment Harness

**Feature**: `002-graph-rag-harness` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

All new domain types live in `src/reality_check/domain/` as immutable `@dataclass(frozen=True, slots=True)` value objects using ONLY `reality_check.domain.*` and the pure stdlib allowlist enforced by `tests/architecture/test_architecture.py`.

---

## 1. Enumerations (`src/reality_check/domain/enums.py`)

### `GraphPlane(StrEnum)`

Classifies every knowledge-graph node into one of the two logical planes defined in Feature 001:

- `DOMAIN = "domain"` — `DomainEntity`, `Attribute`, `TermAlias`, `BusinessRule`, `StandardConcept`
- `TECHNICAL = "technical"` — `Service`, `Endpoint`, `SchemaDTO`, `SchemaProperty`, `UIComponent`

`DOMAIN_PLANE_NODE_TYPES: frozenset[NodeType]` maps the 5 domain-plane node types; all other `NodeType` values belong to `GraphPlane.TECHNICAL`.

---

## 2. Knowledge Graph Snapshot Value Objects (`src/reality_check/domain/snapshot.py`)

Constant: `SNAPSHOT_SCHEMA_VERSION = "1.0"`

Type alias: `type SnapshotPropertyValue = str | int | float | bool | tuple[str, ...] | None`

### `SnapshotNode`

Immutable, embedding-free representation of a persisted `GraphNode` for `GET /api/knowledge-graph`:

| Field | Type | Validation / Derivation |
| --- | --- | --- |
| `id` | `str` | Non-empty `GraphNode.node_id` |
| `node_type` | `NodeType` | `GraphNode.node_type` |
| `plane` | `GraphPlane` | `GraphPlane.DOMAIN` if `node_type in DOMAIN_PLANE_NODE_TYPES` else `GraphPlane.TECHNICAL` |
| `label` | `str` | Non-empty human-readable display name (see Label Derivation Rules below) |
| `has_embedding` | `bool` | `True` iff searchable node has non-empty `embedding`; `False` otherwise (raw floats NEVER stored) |
| `status` | `LifecycleStatus \| None` | `Service.status` or `Endpoint.status`; `None` for all other node types |
| `properties` | `tuple[tuple[str, SnapshotPropertyValue], ...]` | Sorted immutable key-value pairs of type-specific attributes (excluding `node_id` and raw `embedding` floats; `embedding_model` MUST be included iff `has_embedding` is `True` and omitted otherwise) |

**Label Derivation Rules**:
- `DomainEntity`: `canonical_name`
- `Attribute`: `f"{entity_canonical_name}.{name}"`
- `TermAlias`: `term`
- `BusinessRule`: `rule_id`
- `StandardConcept`: `f"{vocabulary}:{type_name}"`
- `Service`: `name`
- `Endpoint`: `f"{method} {path}"`
- `SchemaDTO`: `name`
- `SchemaProperty`: `name`
- `UIComponent`: `component_name`

### `SnapshotEdge`

Immutable representation of a persisted directed `GraphEdge` for `GET /api/knowledge-graph`:

| Field | Type | Validation / Derivation |
| --- | --- | --- |
| `id` | `str` | Non-empty `GraphEdge.edge_id` |
| `edge_type` | `EdgeType` | `GraphEdge.edge_type` |
| `source` | `str` | Non-empty `GraphEdge.source_id` |
| `target` | `str` | Non-empty `GraphEdge.target_id` |
| `verified` | `bool \| None` | Explicit boolean for cross-layer edges (`IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`, `CONSUMES`); `None` for intra-layer edges |
| `confidence` | `float \| None` | Present on `REFERS_TO` and unverified cross-layer edges; `None` otherwise |
| `properties` | `tuple[tuple[str, str], ...]` | Sorted immutable key-value pairs of non-empty edge-specific fields (`relation_type`, `cardinality`, `status_code`, `coverage`, `operation`) |

### `PlaneNodeSummary`, `CrossLayerEdgeSummary`, `GraphSnapshotSummary`, `KnowledgeGraphSnapshot`

- `PlaneNodeSummary`: `domain: int`, `technical: int` (both `>= 0`)
- `CrossLayerEdgeSummary`: `verified: int`, `unverified: int` (both `>= 0`)
- `GraphSnapshotSummary`:
  - `total_nodes: int`
  - `total_edges: int`
  - `nodes_by_type: tuple[tuple[NodeType, int], ...]` (sorted by `NodeType.value`, including only non-zero counts, matching `IngestionReport.nodes.by_type`)
  - `edges_by_type: tuple[tuple[EdgeType, int], ...]` (sorted by `EdgeType.value`)
  - `nodes_by_plane: PlaneNodeSummary`
  - `cross_layer_edges: CrossLayerEdgeSummary`
- `KnowledgeGraphSnapshot`:
  - `schema_version: str = SNAPSHOT_SCHEMA_VERSION`
  - `summary: GraphSnapshotSummary`
  - `nodes: tuple[SnapshotNode, ...]` (sorted ascending by `id`)
  - `edges: tuple[SnapshotEdge, ...]` (sorted ascending by `id`)

Pure constructor: `build_knowledge_graph_snapshot(nodes: tuple[GraphNode, ...], edges: tuple[GraphEdge, ...]) -> KnowledgeGraphSnapshot`.

---

## 3. Requirement Assessment Value Objects (`src/reality_check/domain/assessment.py`)

Constants:
- `ASSESSMENT_SCHEMA_VERSION = "1.0"`
- `MIN_QUALITY_SCORE = 1.0`
- `MAX_QUALITY_SCORE = 5.0`
- `MAX_REQUIREMENT_TEXT_CHARS = 16_000`
- `MAX_RETRIEVAL_SEEDS = 8`
- `MAX_RETRIEVAL_HOPS = 2`
- `MAX_CONTEXT_NODES = 40`
- `MAX_CONTEXT_EDGES = 80`

### `RequirementInput`

| Field | Type | Validation Rules |
| --- | --- | --- |
| `description` | `str = ""` | Trimmed string; may be empty if `user_story` or `acceptance_criteria` is non-empty |
| `user_story` | `str = ""` | Trimmed string; may be empty if `description` or `acceptance_criteria` is non-empty |
| `acceptance_criteria` | `tuple[str, ...] = ()` | Tuple of non-empty trimmed criterion strings (boundary normalizes single string or list of strings into `tuple[str, ...]`) |

**Invariants**:
- At least one of `description.strip()`, `user_story.strip()`, or `acceptance_criteria` MUST be non-empty.
- Every element in `acceptance_criteria` MUST be non-empty after stripping whitespace.
- Combined length (`len(description) + len(user_story) + sum(len(c) for c in acceptance_criteria)`) MUST be `<= MAX_REQUIREMENT_TEXT_CHARS`.

**Methods**:
- `combined_text() -> str`: Deterministic newline-joined concatenation of non-empty fields used for lexical seed extraction and optional embedding generation.

### `GraphEvidence`

| Field | Type | Validation Rules |
| --- | --- | --- |
| `node_ids` | `tuple[str, ...] = ()` | Deduplicated, sorted ascending, non-empty strings |
| `edge_ids` | `tuple[str, ...] = ()` | Deduplicated, sorted ascending, non-empty strings |

### `RetrievedGraphContext`

| Field | Type | Validation Rules |
| --- | --- | --- |
| `seed_node_ids` | `tuple[str, ...] = ()` | Ordered matched seed IDs (`len <= MAX_RETRIEVAL_SEEDS`) |
| `nodes` | `tuple[GraphNode, ...] = ()` | Deterministically sorted by `node_id` (`len <= MAX_CONTEXT_NODES`) |
| `edges` | `tuple[GraphEdge, ...] = ()` | Deterministically sorted by `edge_id` (`len <= MAX_CONTEXT_EDGES`); every edge's `source_id` and `target_id` MUST exist in `nodes` |
| `evidence` | `GraphEvidence = GraphEvidence()` | `node_ids` matches `[n.node_id for n in nodes]`; `edge_ids` matches `[e.edge_id for e in edges]` |
| `truncated` | `bool = False` | `True` when traversal exceeded node or edge context caps and was deterministically bounded |

### `QualityScores`

| Field | Type | Validation Rules |
| --- | --- | --- |
| `ambiguity_score` | `float` | Finite float in `[1.0, 5.0]` (`5.0` = unambiguous/clear, `1.0` = severely ambiguous) |
| `completeness_score` | `float` | Finite float in `[1.0, 5.0]` |
| `consistency_score` | `float` | Finite float in `[1.0, 5.0]` |
| `correctness_score` | `float` | Finite float in `[1.0, 5.0]` |
| `relevance_score` | `float` | Finite float in `[1.0, 5.0]` |
| `traceability_score` | `float` | Finite float in `[1.0, 5.0]` |
| `feasibility_score` | `float` | Finite float in `[1.0, 5.0]` |
| `overall_score` | `float` | Finite float in `[1.0, 5.0]` |

**Invariant**: Every score MUST be a finite number (`not isinstance(val, bool)`, `math.isfinite(val)`, `1.0 <= val <= 5.0`); violations raise `ValueError`.

### `LlmAssessmentDraft`

Typed output returned by `RequirementAssessmentLlmProvider`:

| Field | Type | Validation Rules |
| --- | --- | --- |
| `scores` | `QualityScores` | Validated `1.0`–`5.0` scores |
| `rationale` | `str` | Non-empty after `.strip()` |
| `suggested_user_story` | `str` | Non-empty after `.strip()` |
| `suggested_acceptance_criteria` | `tuple[str, ...]` | Non-empty tuple; every entry non-empty after `.strip()` |

### `RequirementAssessment`

Final domain result returned by `RequirementAssessmentService.assess(...)`:

| Field | Type | Validation Rules |
| --- | --- | --- |
| `schema_version` | `str` | `"1.0"` |
| `rag_enabled` | `bool` | `True` when GraphRAG ran; `False` when bypassed via `?use_rag=false` |
| `graph_evidence` | `GraphEvidence` | Must be empty (`node_ids=()`, `edge_ids=()`) when `rag_enabled` is `False` |
| `scores` | `QualityScores` | Validated `1.0`–`5.0` scores |
| `rationale` | `str` | Non-empty string |
| `suggested_user_story` | `str` | Non-empty string |
| `suggested_acceptance_criteria` | `tuple[str, ...]` | Non-empty tuple of non-empty strings |

---

## 4. Pure Deterministic Retrieval Rules (`src/reality_check/domain/retrieval.py`)

- `extract_search_tokens(text: str) -> frozenset[str]`: Lowercases text, extracts alphanumeric tokens (`len >= 2`, plus splits camelCase / snake_case identifiers like `ProductCard` -> `product`, `card`), filters common English stop words.
- `rank_lexical_seeds(requirement: RequirementInput, nodes: tuple[GraphNode, ...], max_seeds: int = MAX_RETRIEVAL_SEEDS) -> tuple[str, ...]`:
  - Computes a deterministic relevance score per node:
    - Exact normalized phrase match on `TermAlias.term` or `DomainEntity.canonical_name`: `+10.0`
    - Exact normalized phrase match on `Attribute.name`, `UIComponent.component_name`, `Service.name`, `Endpoint.operation_id`, `StandardConcept.type_name`: `+6.0`
    - Token overlap ratio on primary name tokens: up to `+4.0`
    - Token overlap count on descriptions / paths / summaries / business rule statements: `+0.5 * matched_tokens` (capped at `+4.0`)
  - Filters nodes with `score > 0.0`, sorts by `(-score, node_type_priority, node_id)`, returns top `max_seeds` node IDs.
- `merge_seed_ids(lexical_ids: tuple[str, ...], vector_ids: tuple[str, ...], max_seeds: int = MAX_RETRIEVAL_SEEDS) -> tuple[str, ...]`:
  - Interleaves / preserves lexical priority first, then appends unique vector seed IDs, truncating cleanly at `max_seeds`.
- `bound_subgraph(seed_ids: tuple[str, ...], nodes: tuple[GraphNode, ...], edges: tuple[GraphEdge, ...], max_nodes: int = MAX_CONTEXT_NODES, max_edges: int = MAX_CONTEXT_EDGES) -> RetrievedGraphContext`:
  - Always preserves all seed nodes present in `nodes` first, then fills remaining capacity up to `max_nodes` with non-seed nodes sorted by `node_id`.
  - Retains edges whose `source_id` and `target_id` are both in the kept node set, sorted by `edge_id`, capped at `max_edges`.
  - Sets `truncated = True` if either node or edge list was trimmed.
  - Populates `evidence = GraphEvidence(node_ids=tuple(sorted(...)), edge_ids=tuple(sorted(...)))`.
