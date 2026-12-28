# Data Model: Local Knowledge Graph Schema & Multi-Format Ingestion

**Feature**: `001-knowledge-graph-ingestion`
**Date**: 2026-12-28
**Spec**: [spec.md](./spec.md)

All domain entities and edges are modeled as immutable `frozen=True` dataclasses in `src/reality_check/domain/` using only the pure stdlib allowlist (`tests/architecture/test_architecture.py`). Persisted storage uses **LadybugDB** (`ladybug>=0.23.1`) with an explicit schema version (`schema_version = 1`) in `infrastructure/ladybug_graph.py`.

---

## 1. Deterministic Natural Identity Keys

Every node has a stable, deterministic `node_id` derived from its natural key so re-ingestion performs idempotent upserts with zero duplicates:

| Node Type | Plane | Natural Key | Canonical `node_id` Format | Searchable (Embedding) |
| --- | --- | --- | --- | --- |
| `DomainEntity` | Domain & Semantic | `canonical_name` (unique) | `entity:<canonical_name>` | Yes |
| `Attribute` | Domain & Semantic | `(entity_canonical_name, name)` | `attr:<entity_canonical_name>:<name>` | No |
| `TermAlias` | Domain & Semantic | `(term_normalized, context)` | `alias:<context>:<term_normalized>` | Yes |
| `BusinessRule` | Domain & Semantic | `id` | `rule:<id>` | No |
| `StandardConcept` | Domain & Semantic | `(vocabulary, concept_id)` | `std:<vocabulary>:<concept_id>` | No |
| `Service` | Technical Implementation | `name` | `service:<name>` | No |
| `Endpoint` | Technical Implementation | `(service_name, operation_id)` | `endpoint:<service_name>:<operation_id>` | Yes |
| `SchemaDTO` | Technical Implementation | `(service_name, schema_type, name)` | `dto:<service_name>:<schema_type>:<name>` | No |
| `SchemaProperty` | Technical Implementation | `(schema_dto_id, name)` | `prop:<service_name>:<schema_type>:<dto_name>:<name>` | No |
| `UIComponent` | Technical Implementation | `(library_path, component_name)` | `ui:<library_path>:<component_name>` | Yes |

*Note*: If an explicit `id` is provided in a Domain Model YAML/JSON for `DomainEntity` or `Attribute`, it is preserved on `DomainEntity.entity_id` or `Attribute.attribute_id` while `canonical_name` remains globally unique and enforces idempotency; if `id` is omitted, it defaults to the deterministic `node_id`. Deterministic normalization rules: `term_normalized = " ".join(term.strip().casefold().split())`; when an OpenAPI operation omits `operationId`, `operation_id = f"{method.lower()}_{re.sub(r'[^a-z0-9]+', '_', path.lower()).strip('_') or 'root'}"`.

---

## 2. Node Definitions

### Domain & Semantic Plane

#### `DomainEntity`
- `node_id: str` (non-empty, PRIMARY KEY)
- `entity_id: str` (user-supplied `id` or derived `node_id`, non-empty)
- `canonical_name: str` (non-empty, globally unique across graph)
- `description: str`
- `bounded_context: str` (non-empty, e.g., `Catalog`, `Cart`, `Orders`, `Payments`)
- `embedding: tuple[float, ...] | None` (optional finite vector)

#### `Attribute`
- `node_id: str`
- `attribute_id: str` (user-supplied `id` or derived `node_id`, non-empty)
- `entity_canonical_name: str` (owning `DomainEntity.canonical_name`)
- `name: str` (non-empty, unique within owning `DomainEntity`)
- `data_type: str` (non-empty, e.g., `string`, `decimal`, `uuid`, `enum`)
- `required: bool`
- `description: str`

#### `TermAlias`
- `node_id: str`
- `term: str` (non-empty, e.g., `"item"`, `"SKU"`, `"basket"`, `"buyer"`)
- `context: str` (non-empty, e.g., `"PRD"`, `"Legacy"`, `"Support"`, or `"default"`)
- `source: str` (origin reference, e.g., file or glossary source)
- `embedding: tuple[float, ...] | None`

#### `BusinessRule` *(optional)*
- `node_id: str`
- `rule_id: str` (non-empty, unique)
- `description: str` (non-empty)
- `severity: RuleSeverity` (`error` | `warning` | `info`)

#### `StandardConcept`
- `node_id: str`
- `concept_id: str` (non-empty, e.g., `https://schema.org/Product` or `schema:Product`)
- `vocabulary: str` (non-empty, e.g., `Schema.org`)
- `type_name: str` (non-empty, e.g., `Product`, `Offer`, `Order`, `Invoice`)
- `version: str`
- `description: str`

### Technical Implementation Plane

#### `Service`
- `node_id: str`
- `name: str` (non-empty, unique)
- `version: str` (non-empty)
- `base_url: str`
- `owner_team: str`
- `status: LifecycleStatus` (`active` | `deprecated`)

#### `Endpoint`
- `node_id: str`
- `service_name: str` (owning `Service.name`)
- `operation_id: str` (non-empty, unique within `Service`)
- `method: str` (uppercase HTTP verb: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`, `OPTIONS`)
- `path: str` (non-empty, starts with `/`)
- `summary: str`
- `description: str`
- `status: LifecycleStatus` (`active` | `deprecated`, defaults to `active`)
- `embedding: tuple[float, ...] | None`

#### `SchemaDTO`
- `node_id: str`
- `service_name: str`
- `name: str` (non-empty)
- `schema_type: SchemaKind` (`request` | `response` | `shared`)
- `json_schema: str` (canonical JSON string representation of the schema)

#### `SchemaProperty`
- `node_id: str`
- `schema_dto_id: str` (owning `SchemaDTO.node_id`)
- `name: str` (non-empty, unique within `SchemaDTO`)
- `prop_type: str` (normalized OpenAPI 3.0/3.1 type string)
- `required: bool`
- `enum_values: tuple[str, ...]` (empty tuple if non-enumerated)

#### `UIComponent`
- `node_id: str`
- `component_name: str` (non-empty)
- `library_path: str` (non-empty, e.g., `@acme/ui/catalog/ProductCard`)
- `description: str`
- `props_schema: str` (canonical JSON string representation of component props)
- `embedding: tuple[float, ...] | None`

---

## 3. Relationship Definitions

Each edge has a deterministic `edge_id` derived from `(edge_type, source_id, target_id, discriminator)` so re-ingestion is strictly idempotent.

| Edge Type | Source → Target | Discriminator | Properties | Provenance Rule |
| --- | --- | --- | --- | --- |
| `REFERS_TO` | `TermAlias` → `DomainEntity` | `""` | `confidence: float` (`0.0..1.0`) | Domain-defined |
| `RELATES_TO` | `DomainEntity` → `DomainEntity` | `relation_type` | `relation_type: str`, `cardinality: str` | Domain-defined |
| `HAS_ATTRIBUTE` | `DomainEntity` → `Attribute` | `""` | `{}` | Structural |
| `MAPPED_TO_STANDARD` | `DomainEntity` → `StandardConcept` | `""` | `{}` | Domain-defined |
| `APPLIES_TO` *(optional)* | `BusinessRule` → `DomainEntity` | `""` | `{}` | Domain-defined |
| `SUBCLASS_OF` *(optional)* | `StandardConcept` → `StandardConcept` | `""` | `{}` | Standard vocab |
| `EXPOSES` | `Service` → `Endpoint` | `""` | `{}` | Structural |
| `ACCEPTS` | `Endpoint` → `SchemaDTO` | `""` | `{}` | Structural |
| `RETURNS` | `Endpoint` → `SchemaDTO` | `status_code` | `status_code: str` (e.g., `"200"`, `"201"`, `"400"`) | Structural |
| `HAS_PROPERTY` | `SchemaDTO` → `SchemaProperty` | `""` | `{}` | Structural |
| `IMPLEMENTS` | `SchemaDTO` → `DomainEntity` | `""` | `coverage: str` (`full` \| `partial`), `verified: bool`, `confidence: float \| None` | Stage 1 (`verified=True`) or Stage 2 (`verified=False`, `confidence` required) |
| `MAPS_TO` | `SchemaProperty` → `Attribute` | `""` | `verified: bool`, `confidence: float \| None` | Stage 1 or Stage 2 |
| `READS` | `Endpoint` → `DomainEntity` | `operation` | `operation: str`, `verified: bool`, `confidence: float \| None` | Stage 1 or Stage 2 |
| `WRITES` | `Endpoint` → `DomainEntity` | `operation` | `operation: str`, `verified: bool`, `confidence: float \| None` | Stage 1 or Stage 2 |
| `RENDERS` | `UIComponent` → `DomainEntity` | `""` | `verified: bool`, `confidence: float \| None` | Stage 1 or Stage 2 |
| `CONSUMES` | `UIComponent` → `Endpoint` | `""` | `verified: bool`, `confidence: float \| None` | Stage 1 (`verified=True`) |

### Cross-Layer Provenance Invariants
1. Every cross-layer edge (`IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`, `CONSUMES`) MUST store an explicit boolean `verified`.
2. If `verified == False`, `confidence` MUST be present and satisfy `0.0 <= confidence <= 1.0`.
3. If `verified == True`, `confidence` MUST be `None` (persisted as `NULL` in LadybugDB `DOUBLE`), unambiguously distinguishing deterministic authority from inferred scores.
4. **Immutability Guard**: Stage 2 assisted linking MUST NEVER overwrite, delete, or downgrade an existing edge with `verified == True`, nor propose a duplicate unverified edge for a `(source_id, edge_type)` already linked via `verified == True` to the same target.

---

## 4. State Transitions

### Endpoint Lifecycle State Machine
```text
[Not Present] --(OpenAPI ingest)--> active
active        --(Re-ingest with endpoint present)--> active (metadata updated in place)
active        --(Re-ingest of same Service without endpoint)--> deprecated
deprecated    --(Re-ingest of same Service with endpoint restored)--> active
```

### Cross-Layer Link Lifecycle State Machine
```text
[Unmapped]       --(Stage 1 explicit mapping)--> verified=True
[Unmapped]       --(Stage 2 assisted proposal)--> verified=False (with confidence)
verified=False   --(Repeated Stage 2 proposal)--> verified=False (confidence updated idempotently)
verified=False   --(Later Stage 1 explicit mapping)--> verified=True (promoted cleanly)
verified=True    --(Stage 2 assisted proposal)--> verified=True (protected; ignored/preserved)
```

---

## 5. Embedded LadybugDB Cypher Schema (`schema_version = 1`)

Implemented in `src/reality_check/infrastructure/ladybug_graph.py`. Every node table uses `node_id STRING PRIMARY KEY` and every relationship table stores `edge_id STRING` (for deterministic upsert/deduplication). Searchable node tables store `embedding FLOAT[]` (variable-length list, empty `[]` when not yet embedded) and `embedding_model STRING` so embeddings work 100% offline across any pluggable embedding model without fixed-dimension DDL lock-in.

```cypher
-- Schema metadata table (stores key='schema_version', value='1')
CREATE NODE TABLE IF NOT EXISTS KgMeta (
    meta_key STRING PRIMARY KEY,
    meta_value STRING
);

-- Domain & Semantic Plane Node Tables
CREATE NODE TABLE IF NOT EXISTS DomainEntity (
    node_id STRING PRIMARY KEY,
    entity_id STRING,
    canonical_name STRING,
    description STRING,
    bounded_context STRING,
    embedding FLOAT[],
    embedding_model STRING
);

CREATE NODE TABLE IF NOT EXISTS Attribute (
    node_id STRING PRIMARY KEY,
    attribute_id STRING,
    entity_canonical_name STRING,
    name STRING,
    data_type STRING,
    required BOOLEAN,
    description STRING
);

CREATE NODE TABLE IF NOT EXISTS TermAlias (
    node_id STRING PRIMARY KEY,
    term STRING,
    context STRING,
    source STRING,
    embedding FLOAT[],
    embedding_model STRING
);

CREATE NODE TABLE IF NOT EXISTS BusinessRule (
    node_id STRING PRIMARY KEY,
    rule_id STRING,
    description STRING,
    severity STRING
);

CREATE NODE TABLE IF NOT EXISTS StandardConcept (
    node_id STRING PRIMARY KEY,
    concept_id STRING,
    vocabulary STRING,
    type_name STRING,
    version STRING,
    description STRING
);

-- Technical Implementation Plane Node Tables
CREATE NODE TABLE IF NOT EXISTS Service (
    node_id STRING PRIMARY KEY,
    name STRING,
    version STRING,
    base_url STRING,
    owner_team STRING,
    status STRING
);

CREATE NODE TABLE IF NOT EXISTS Endpoint (
    node_id STRING PRIMARY KEY,
    service_name STRING,
    operation_id STRING,
    method STRING,
    path STRING,
    summary STRING,
    description STRING,
    status STRING,
    embedding FLOAT[],
    embedding_model STRING
);

CREATE NODE TABLE IF NOT EXISTS SchemaDTO (
    node_id STRING PRIMARY KEY,
    service_name STRING,
    name STRING,
    schema_type STRING,
    json_schema STRING
);

CREATE NODE TABLE IF NOT EXISTS SchemaProperty (
    node_id STRING PRIMARY KEY,
    schema_dto_id STRING,
    name STRING,
    prop_type STRING,
    required BOOLEAN,
    enum_values STRING[]
);

CREATE NODE TABLE IF NOT EXISTS UIComponent (
    node_id STRING PRIMARY KEY,
    component_name STRING,
    library_path STRING,
    description STRING,
    props_schema STRING,
    embedding FLOAT[],
    embedding_model STRING
);

-- Domain & Semantic Plane Relationship Tables
CREATE REL TABLE IF NOT EXISTS REFERS_TO (
    FROM TermAlias TO DomainEntity,
    edge_id STRING,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS RELATES_TO (
    FROM DomainEntity TO DomainEntity,
    edge_id STRING,
    relation_type STRING,
    cardinality STRING
);

CREATE REL TABLE IF NOT EXISTS HAS_ATTRIBUTE (
    FROM DomainEntity TO Attribute,
    edge_id STRING
);

CREATE REL TABLE IF NOT EXISTS MAPPED_TO_STANDARD (
    FROM DomainEntity TO StandardConcept,
    edge_id STRING
);

CREATE REL TABLE IF NOT EXISTS APPLIES_TO (
    FROM BusinessRule TO DomainEntity,
    edge_id STRING
);

CREATE REL TABLE IF NOT EXISTS SUBCLASS_OF (
    FROM StandardConcept TO StandardConcept,
    edge_id STRING
);

-- Technical Structural Relationship Tables
CREATE REL TABLE IF NOT EXISTS EXPOSES (
    FROM Service TO Endpoint,
    edge_id STRING
);

CREATE REL TABLE IF NOT EXISTS ACCEPTS (
    FROM Endpoint TO SchemaDTO,
    edge_id STRING
);

CREATE REL TABLE IF NOT EXISTS RETURNS (
    FROM Endpoint TO SchemaDTO,
    edge_id STRING,
    status_code STRING
);

CREATE REL TABLE IF NOT EXISTS HAS_PROPERTY (
    FROM SchemaDTO TO SchemaProperty,
    edge_id STRING
);

-- Cross-Layer Bridge Relationship Tables (all carry explicit verified + confidence)
CREATE REL TABLE IF NOT EXISTS IMPLEMENTS (
    FROM SchemaDTO TO DomainEntity,
    edge_id STRING,
    coverage STRING,
    verified BOOLEAN,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS MAPS_TO (
    FROM SchemaProperty TO Attribute,
    edge_id STRING,
    verified BOOLEAN,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS READS (
    FROM Endpoint TO DomainEntity,
    edge_id STRING,
    operation STRING,
    verified BOOLEAN,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS WRITES (
    FROM Endpoint TO DomainEntity,
    edge_id STRING,
    operation STRING,
    verified BOOLEAN,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS RENDERS (
    FROM UIComponent TO DomainEntity,
    edge_id STRING,
    verified BOOLEAN,
    confidence DOUBLE
);

CREATE REL TABLE IF NOT EXISTS CONSUMES (
    FROM UIComponent TO Endpoint,
    edge_id STRING,
    verified BOOLEAN,
    confidence DOUBLE
);
```

### Atomicity & Consistency Guarantees
- Every batch commit runs inside an explicit LadybugDB transaction (`BEGIN TRANSACTION` ... `COMMIT`), issuing `ROLLBACK` on any exception so prior graph contents remain completely untouched on failure.
- Upsert queries match by `node_id` / `edge_id` using parameterized Cypher statements (`parameters={...}`) and compare persisted properties before mutating so unchanged nodes and edges accurately report `unchanged` rather than `updated`, with zero duplicates on re-run.
- In-memory mode (`lb.Database(":memory:")`) is used in `tests/integration/infrastructure/test_ladybug_graph.py` for fast, isolated, offline testing.
