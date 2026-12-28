"""Typed encoding and decoding between domain nodes/edges and LadybugDB Cypher rows."""

import math

from reality_check.domain.edges import EDGE_ENDPOINTS, GraphEdge
from reality_check.domain.enums import (
    CoverageLevel,
    EdgeType,
    LifecycleStatus,
    NodeType,
    RuleSeverity,
    SchemaKind,
)
from reality_check.domain.nodes import (
    Attribute,
    BusinessRule,
    DomainEntity,
    Endpoint,
    GraphNode,
    SchemaDTO,
    SchemaProperty,
    Service,
    StandardConcept,
    TermAlias,
    UIComponent,
)

NODE_SELECT_COLUMNS: dict[NodeType, tuple[str, ...]] = {
    NodeType.DOMAIN_ENTITY: (
        "node_id",
        "entity_id",
        "canonical_name",
        "description",
        "bounded_context",
        "embedding",
        "embedding_model",
    ),
    NodeType.ATTRIBUTE: (
        "node_id",
        "attribute_id",
        "entity_canonical_name",
        "name",
        "data_type",
        "required",
        "description",
    ),
    NodeType.TERM_ALIAS: (
        "node_id",
        "term",
        "context",
        "source",
        "embedding",
        "embedding_model",
    ),
    NodeType.BUSINESS_RULE: ("node_id", "rule_id", "description", "severity"),
    NodeType.STANDARD_CONCEPT: (
        "node_id",
        "concept_id",
        "vocabulary",
        "type_name",
        "version",
        "description",
    ),
    NodeType.SERVICE: ("node_id", "name", "version", "base_url", "owner_team", "status"),
    NodeType.ENDPOINT: (
        "node_id",
        "service_name",
        "operation_id",
        "method",
        "path",
        "summary",
        "description",
        "status",
        "embedding",
        "embedding_model",
    ),
    NodeType.SCHEMA_DTO: ("node_id", "service_name", "name", "schema_type", "json_schema"),
    NodeType.SCHEMA_PROPERTY: (
        "node_id",
        "schema_dto_id",
        "name",
        "prop_type",
        "required",
        "enum_values",
    ),
    NodeType.UI_COMPONENT: (
        "node_id",
        "component_name",
        "library_path",
        "description",
        "props_schema",
        "embedding",
        "embedding_model",
    ),
}

EDGE_EXTRA_COLUMNS: dict[EdgeType, tuple[str, ...]] = {
    EdgeType.REFERS_TO: ("confidence",),
    EdgeType.RELATES_TO: ("relation_type", "cardinality"),
    EdgeType.HAS_ATTRIBUTE: (),
    EdgeType.MAPPED_TO_STANDARD: (),
    EdgeType.APPLIES_TO: (),
    EdgeType.SUBCLASS_OF: (),
    EdgeType.EXPOSES: (),
    EdgeType.ACCEPTS: (),
    EdgeType.RETURNS: ("status_code",),
    EdgeType.HAS_PROPERTY: (),
    EdgeType.IMPLEMENTS: ("coverage", "verified", "confidence"),
    EdgeType.MAPS_TO: ("verified", "confidence"),
    EdgeType.READS: ("operation", "verified", "confidence"),
    EdgeType.WRITES: ("operation", "verified", "confidence"),
    EdgeType.RENDERS: ("verified", "confidence"),
    EdgeType.CONSUMES: ("verified", "confidence"),
}


def _as_str(val: object) -> str:
    return str(val) if val is not None else ""


def _as_bool(val: object) -> bool:
    return bool(val)


def _as_opt_float(val: object) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def _as_embedding(val: object) -> tuple[float, ...] | None:
    if not isinstance(val, list) or not val:
        return None
    return tuple(float(item) for item in val)


def _as_str_tuple(val: object) -> tuple[str, ...]:
    if not isinstance(val, list):
        return ()
    return tuple(str(item) for item in val)


def embeddings_equal(
    left: tuple[float, ...] | None,
    right: tuple[float, ...] | None,
) -> bool:
    if left is None and right is None:
        return True
    if left is None or right is None or len(left) != len(right):
        return False
    return all(
        math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-7) for a, b in zip(left, right, strict=True)
    )


def node_to_params(
    node: GraphNode,
    existing: GraphNode | None = None,
) -> dict[str, object]:
    """Convert a GraphNode to parameterized Cypher properties, preserving existing embeddings."""
    if isinstance(node, DomainEntity):
        emb, model = _resolve_embedding(node.embedding, node.embedding_model, existing)
        return {
            "node_id": node.node_id,
            "entity_id": node.entity_id,
            "canonical_name": node.canonical_name,
            "description": node.description,
            "bounded_context": node.bounded_context,
            "embedding": list(emb) if emb is not None else [],
            "embedding_model": model,
        }
    if isinstance(node, Attribute):
        return {
            "node_id": node.node_id,
            "attribute_id": node.attribute_id,
            "entity_canonical_name": node.entity_canonical_name,
            "name": node.name,
            "data_type": node.data_type,
            "required": node.required,
            "description": node.description,
        }
    if isinstance(node, TermAlias):
        emb, model = _resolve_embedding(node.embedding, node.embedding_model, existing)
        return {
            "node_id": node.node_id,
            "term": node.term,
            "context": node.context,
            "source": node.source,
            "embedding": list(emb) if emb is not None else [],
            "embedding_model": model,
        }
    if isinstance(node, BusinessRule):
        return {
            "node_id": node.node_id,
            "rule_id": node.rule_id,
            "description": node.description,
            "severity": node.severity.value,
        }
    if isinstance(node, StandardConcept):
        return {
            "node_id": node.node_id,
            "concept_id": node.concept_id,
            "vocabulary": node.vocabulary,
            "type_name": node.type_name,
            "version": node.version,
            "description": node.description,
        }
    return _technical_node_to_params(node, existing)


def _technical_node_to_params(
    node: GraphNode,
    existing: GraphNode | None,
) -> dict[str, object]:
    if isinstance(node, Service):
        return {
            "node_id": node.node_id,
            "name": node.name,
            "version": node.version,
            "base_url": node.base_url,
            "owner_team": node.owner_team,
            "status": node.status.value,
        }
    if isinstance(node, Endpoint):
        emb, model = _resolve_embedding(node.embedding, node.embedding_model, existing)
        return {
            "node_id": node.node_id,
            "service_name": node.service_name,
            "operation_id": node.operation_id,
            "method": node.method,
            "path": node.path,
            "summary": node.summary,
            "description": node.description,
            "status": node.status.value,
            "embedding": list(emb) if emb is not None else [],
            "embedding_model": model,
        }
    if isinstance(node, SchemaDTO):
        return {
            "node_id": node.node_id,
            "service_name": node.service_name,
            "name": node.name,
            "schema_type": node.schema_type.value,
            "json_schema": node.json_schema,
        }
    if isinstance(node, SchemaProperty):
        return {
            "node_id": node.node_id,
            "schema_dto_id": node.schema_dto_id,
            "name": node.name,
            "prop_type": node.prop_type,
            "required": node.required,
            "enum_values": list(node.enum_values),
        }
    if isinstance(node, UIComponent):
        emb, model = _resolve_embedding(node.embedding, node.embedding_model, existing)
        return {
            "node_id": node.node_id,
            "component_name": node.component_name,
            "library_path": node.library_path,
            "description": node.description,
            "props_schema": node.props_schema,
            "embedding": list(emb) if emb is not None else [],
            "embedding_model": model,
        }
    msg = f"Unsupported node type: {type(node).__name__}"
    raise TypeError(msg)


def _resolve_embedding(
    embedding: tuple[float, ...] | None,
    embedding_model: str,
    existing: GraphNode | None,
) -> tuple[tuple[float, ...] | None, str]:
    if embedding is not None:
        return embedding, embedding_model
    if isinstance(existing, (DomainEntity, TermAlias, Endpoint, UIComponent)):
        return existing.embedding, existing.embedding_model
    return None, ""


def nodes_semantically_equal(incoming: GraphNode, existing: GraphNode) -> bool:
    """Compare nodes accounting for float32 embedding storage and preserved embeddings."""
    if type(incoming) is not type(existing):
        return False
    in_params = node_to_params(incoming, existing)
    ex_params = node_to_params(existing, None)
    for key, in_val in in_params.items():
        ex_val = ex_params[key]
        if key == "embedding":
            in_list = in_val if isinstance(in_val, list) else []
            ex_list = ex_val if isinstance(ex_val, list) else []
            in_emb = tuple(float(v) for v in in_list) if in_list else None
            ex_emb = tuple(float(v) for v in ex_list) if ex_list else None
            if not embeddings_equal(in_emb, ex_emb):
                return False
        elif in_val != ex_val:
            return False
    return True


def row_to_node(node_type: NodeType, row: list[object]) -> GraphNode:
    if node_type is NodeType.DOMAIN_ENTITY:
        return DomainEntity(
            node_id=_as_str(row[0]),
            entity_id=_as_str(row[1]),
            canonical_name=_as_str(row[2]),
            description=_as_str(row[3]),
            bounded_context=_as_str(row[4]),
            embedding=_as_embedding(row[5]),
            embedding_model=_as_str(row[6]),
        )
    if node_type is NodeType.ATTRIBUTE:
        return Attribute(
            node_id=_as_str(row[0]),
            attribute_id=_as_str(row[1]),
            entity_canonical_name=_as_str(row[2]),
            name=_as_str(row[3]),
            data_type=_as_str(row[4]),
            required=_as_bool(row[5]),
            description=_as_str(row[6]),
        )
    if node_type is NodeType.TERM_ALIAS:
        return TermAlias(
            node_id=_as_str(row[0]),
            term=_as_str(row[1]),
            context=_as_str(row[2]),
            source=_as_str(row[3]),
            embedding=_as_embedding(row[4]),
            embedding_model=_as_str(row[5]),
        )
    if node_type is NodeType.BUSINESS_RULE:
        return BusinessRule(
            node_id=_as_str(row[0]),
            rule_id=_as_str(row[1]),
            description=_as_str(row[2]),
            severity=RuleSeverity(_as_str(row[3])),
        )
    if node_type is NodeType.STANDARD_CONCEPT:
        return StandardConcept(
            node_id=_as_str(row[0]),
            concept_id=_as_str(row[1]),
            vocabulary=_as_str(row[2]),
            type_name=_as_str(row[3]),
            version=_as_str(row[4]),
            description=_as_str(row[5]),
        )
    return _row_to_technical_node(node_type, row)


def _row_to_technical_node(node_type: NodeType, row: list[object]) -> GraphNode:
    if node_type is NodeType.SERVICE:
        return Service(
            node_id=_as_str(row[0]),
            name=_as_str(row[1]),
            version=_as_str(row[2]),
            base_url=_as_str(row[3]),
            owner_team=_as_str(row[4]),
            status=LifecycleStatus(_as_str(row[5])),
        )
    if node_type is NodeType.ENDPOINT:
        return Endpoint(
            node_id=_as_str(row[0]),
            service_name=_as_str(row[1]),
            operation_id=_as_str(row[2]),
            method=_as_str(row[3]),
            path=_as_str(row[4]),
            summary=_as_str(row[5]),
            description=_as_str(row[6]),
            status=LifecycleStatus(_as_str(row[7])),
            embedding=_as_embedding(row[8]),
            embedding_model=_as_str(row[9]),
        )
    if node_type is NodeType.SCHEMA_DTO:
        return SchemaDTO(
            node_id=_as_str(row[0]),
            service_name=_as_str(row[1]),
            name=_as_str(row[2]),
            schema_type=SchemaKind(_as_str(row[3])),
            json_schema=_as_str(row[4]),
        )
    if node_type is NodeType.SCHEMA_PROPERTY:
        return SchemaProperty(
            node_id=_as_str(row[0]),
            schema_dto_id=_as_str(row[1]),
            name=_as_str(row[2]),
            prop_type=_as_str(row[3]),
            required=_as_bool(row[4]),
            enum_values=_as_str_tuple(row[5]),
        )
    return UIComponent(
        node_id=_as_str(row[0]),
        component_name=_as_str(row[1]),
        library_path=_as_str(row[2]),
        description=_as_str(row[3]),
        props_schema=_as_str(row[4]),
        embedding=_as_embedding(row[5]),
        embedding_model=_as_str(row[6]),
    )


def build_node_merge_cypher(node_type: NodeType) -> str:
    cols = NODE_SELECT_COLUMNS[node_type]
    assignments: list[str] = []
    for col in cols:
        if col == "node_id":
            continue
        if col == "embedding":
            assignments.append("n.embedding = CAST($embedding AS FLOAT[])")
        elif col == "enum_values":
            assignments.append("n.enum_values = CAST($enum_values AS STRING[])")
        else:
            assignments.append(f"n.{col} = ${col}")
    return f"MERGE (n:{node_type.value} {{node_id: $node_id}}) SET {', '.join(assignments)}"


def build_node_select_cypher(node_type: NodeType, where_clause: str = "") -> str:
    cols = ", ".join(f"n.{col}" for col in NODE_SELECT_COLUMNS[node_type])
    where = f" WHERE {where_clause}" if where_clause else ""
    return f"MATCH (n:{node_type.value}){where} RETURN {cols}"


def edge_to_params(edge: GraphEdge) -> dict[str, object]:
    params: dict[str, object] = {
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "edge_id": edge.edge_id,
    }
    extra = EDGE_EXTRA_COLUMNS[edge.edge_type]
    if "confidence" in extra:
        params["confidence"] = edge.confidence
    if "relation_type" in extra:
        params["relation_type"] = edge.relation_type
    if "cardinality" in extra:
        params["cardinality"] = edge.cardinality
    if "status_code" in extra:
        params["status_code"] = edge.status_code
    if "coverage" in extra:
        params["coverage"] = edge.coverage.value if edge.coverage is not None else ""
    if "verified" in extra:
        params["verified"] = edge.verified
    if "operation" in extra:
        params["operation"] = edge.operation
    return params


def build_edge_create_cypher(edge_type: EdgeType) -> str:
    src_type, tgt_type = EDGE_ENDPOINTS[edge_type]
    props = ["edge_id: $edge_id"]
    for col in EDGE_EXTRA_COLUMNS[edge_type]:
        if col == "confidence":
            props.append("confidence: CAST($confidence AS DOUBLE)")
        else:
            props.append(f"{col}: ${col}")
    prop_block = ", ".join(props)
    return (
        f"MATCH (a:{src_type.value} {{node_id: $source_id}}), "
        f"(b:{tgt_type.value} {{node_id: $target_id}}) "
        f"CREATE (a)-[:{edge_type.value} {{{prop_block}}}]->(b)"
    )


def build_edge_update_cypher(edge_type: EdgeType) -> str:
    src_type, tgt_type = EDGE_ENDPOINTS[edge_type]
    extra = EDGE_EXTRA_COLUMNS[edge_type]
    if not extra:
        return ""
    sets = [
        "r.confidence = CAST($confidence AS DOUBLE)" if col == "confidence" else f"r.{col} = ${col}"
        for col in extra
    ]
    return (
        f"MATCH (a:{src_type.value} {{node_id: $source_id}})"
        f"-[r:{edge_type.value}]->"
        f"(b:{tgt_type.value} {{node_id: $target_id}}) "
        f"WHERE r.edge_id = $edge_id SET {', '.join(sets)}"
    )


def build_edge_select_cypher(edge_type: EdgeType, where_clause: str = "") -> str:
    src_type, tgt_type = EDGE_ENDPOINTS[edge_type]
    cols = [
        "a.node_id",
        "b.node_id",
        "r.edge_id",
        *(f"r.{c}" for c in EDGE_EXTRA_COLUMNS[edge_type]),
    ]
    where = f" WHERE {where_clause}" if where_clause else ""
    return (
        f"MATCH (a:{src_type.value})-[r:{edge_type.value}]->(b:{tgt_type.value})"
        f"{where} RETURN {', '.join(cols)}"
    )


def row_to_edge(edge_type: EdgeType, row: list[object]) -> GraphEdge:
    source_id = _as_str(row[0])
    target_id = _as_str(row[1])
    edge_id = _as_str(row[2])
    values = dict(zip(EDGE_EXTRA_COLUMNS[edge_type], row[3:], strict=True))

    relation_type = _as_str(values.get("relation_type"))
    cardinality = _as_str(values.get("cardinality"))
    status_code = _as_str(values.get("status_code"))
    operation = _as_str(values.get("operation"))
    coverage_raw = _as_str(values.get("coverage"))
    coverage = CoverageLevel(coverage_raw) if coverage_raw else None
    verified = _as_bool(values["verified"]) if "verified" in values else None
    confidence = _as_opt_float(values.get("confidence"))

    discriminator = ""
    if edge_type is EdgeType.RELATES_TO:
        discriminator = relation_type
    elif edge_type is EdgeType.RETURNS:
        discriminator = status_code
    elif edge_type in {EdgeType.READS, EdgeType.WRITES}:
        discriminator = operation

    return GraphEdge(
        edge_id=edge_id,
        edge_type=edge_type,
        source_id=source_id,
        target_id=target_id,
        discriminator=discriminator,
        verified=verified,
        confidence=confidence,
        relation_type=relation_type,
        cardinality=cardinality,
        status_code=status_code,
        coverage=coverage,
        operation=operation,
    )
