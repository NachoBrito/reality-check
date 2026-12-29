"""Embedded LadybugDB implementation of KnowledgeGraphRepository."""

import threading
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

import ladybug as lb

from reality_check.application.ports import (
    InferredMutationCounts,
    LinkingContext,
    PersistenceDelta,
    ValidatedBatch,
)
from reality_check.domain.edges import CrossLayerKey, GraphEdge
from reality_check.domain.enums import (
    CROSS_LAYER_EDGE_TYPES,
    SEARCHABLE_NODE_TYPES,
    EdgeType,
    LifecycleStatus,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.nodes import (
    Attribute,
    DomainEntity,
    Endpoint,
    GraphNode,
    SchemaDTO,
    SchemaProperty,
    Service,
    TermAlias,
    UIComponent,
    normalize_term,
)
from reality_check.domain.query import (
    AliasMatch,
    StoredEmbedding,
    TraversalQuery,
    TraversalResult,
)
from reality_check.domain.report import (
    DeprecatedEndpointSummary,
    MutationCounts,
    UnmappedSummary,
)
from reality_check.domain.validation import ReferenceIndex
from reality_check.infrastructure.ladybug_codec import (
    build_edge_create_cypher,
    build_edge_select_cypher,
    build_edge_update_cypher,
    build_node_merge_cypher,
    build_node_select_cypher,
    edge_to_params,
    node_to_params,
    nodes_semantically_equal,
    row_to_edge,
    row_to_node,
)
from reality_check.infrastructure.ladybug_schema import (
    LADYBUG_SCHEMA_VERSION,
    SCHEMA_DDL_STATEMENTS,
)


def _is_deprecated(node: GraphNode) -> bool:
    return isinstance(node, (Service, Endpoint)) and node.status is LifecycleStatus.DEPRECATED


@dataclass(slots=True)
class _TraversalState:
    all_nodes: dict[str, GraphNode]
    all_edges: list[GraphEdge]
    visited: dict[str, GraphNode]
    collected: dict[str, GraphEdge]


class LadybugGraphRepository:
    """Local embedded LadybugDB graph store implementing KnowledgeGraphRepository."""

    def __init__(self, db_path: str = ":memory:", *, read_only: bool = False) -> None:
        self._db_path = db_path
        self._read_only = read_only
        self._lock = threading.Lock()
        if read_only:
            self._validate_read_only_path(db_path)
            self._db = lb.Database(db_path, read_only=True)
            self._conn = lb.Connection(self._db)
            try:
                self._verify_read_only_schema()
            except Exception:
                self.close()
                raise
        else:
            self._db = lb.Database(db_path)
            self._conn = lb.Connection(self._db)
            self._initialize_schema()

    @staticmethod
    def _validate_read_only_path(db_path: str) -> None:
        cleaned = db_path.strip()
        if not cleaned or cleaned == ":memory:":
            msg = "Read-only mode requires a filesystem path to an existing local database."
            raise ValueError(msg)
        target = Path(cleaned)
        if not target.exists():
            msg = f"Local knowledge graph database not found at '{cleaned}'."
            raise FileNotFoundError(msg)
        if not target.is_file():
            msg = f"Local knowledge graph database path '{cleaned}' is not a readable file."
            raise ValueError(msg)

    def _verify_read_only_schema(self) -> None:
        rows = self._exec_rows(
            "MATCH (m:KgMeta {meta_key: $k}) RETURN m.meta_value",
            parameters={"k": "schema_version"},
        )
        if not rows or str(rows[0][0]) != LADYBUG_SCHEMA_VERSION:
            found = str(rows[0][0]) if rows else "missing"
            msg = (
                f"Local database '{self._db_path}' has unsupported or uninitialized schema "
                f"(expected '{LADYBUG_SCHEMA_VERSION}', found '{found}')."
            )
            raise ValueError(msg)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_val, exc_tb)
        self.close()

    def close(self) -> None:
        self._conn.close()
        self._db.close()

    def _exec_rows(
        self,
        query: str,
        parameters: dict[str, object] | None = None,
    ) -> list[list[object]]:
        with self._lock:
            result = self._conn.execute(query, parameters=parameters)
            single = result[-1] if isinstance(result, list) else result
            raw_rows = single.get_all()
        return [list(row) if isinstance(row, list) else list(row.values()) for row in raw_rows]

    def _initialize_schema(self) -> None:
        for stmt in SCHEMA_DDL_STATEMENTS:
            self._conn.execute(stmt)
        self._conn.execute(
            "MERGE (m:KgMeta {meta_key: $k}) SET m.meta_value = $v",
            parameters={"k": "schema_version", "v": LADYBUG_SCHEMA_VERSION},
        )

    def _fetch_all_nodes_by_type(self, node_type: NodeType) -> dict[str, GraphNode]:
        rows = self._exec_rows(build_node_select_cypher(node_type))
        result: dict[str, GraphNode] = {}
        for row in rows:
            node = row_to_node(node_type, row)
            result[node.node_id] = node
        return result

    def _fetch_all_edges_by_type(self, edge_type: EdgeType) -> dict[str, GraphEdge]:
        rows = self._exec_rows(build_edge_select_cypher(edge_type))
        result: dict[str, GraphEdge] = {}
        for row in rows:
            edge = row_to_edge(edge_type, row)
            result[edge.edge_id] = edge
        return result

    def load_reference_index(self) -> ReferenceIndex:
        node_types: list[tuple[str, NodeType]] = []
        for nt in NodeType:
            rows = self._exec_rows(f"MATCH (n:{nt.value}) RETURN n.node_id")
            node_types.extend((str(row[0]), nt) for row in rows)
        node_types.sort(key=lambda item: item[0])

        ep_rows = self._exec_rows(
            "MATCH (e:Endpoint) WHERE e.status = $st RETURN e.service_name, e.node_id",
            parameters={"st": LifecycleStatus.ACTIVE.value},
        )
        by_service: dict[str, list[str]] = {}
        for row in ep_rows:
            by_service.setdefault(str(row[0]), []).append(str(row[1]))
        active = tuple((svc, tuple(sorted(ids))) for svc, ids in sorted(by_service.items()))
        return ReferenceIndex(
            node_types_by_id=tuple(node_types),
            active_endpoints_by_service=active,
        )

    def load_verified_cross_layer_keys(self) -> frozenset[CrossLayerKey]:
        keys: set[CrossLayerKey] = set()
        for et in CROSS_LAYER_EDGE_TYPES:
            rows = self._exec_rows(build_edge_select_cypher(et, "r.verified = true"))
            for row in rows:
                keys.add(row_to_edge(et, row).cross_layer_key)
        return frozenset(keys)

    def _require_writable(self) -> None:
        if self._read_only:
            msg = f"Cannot mutate knowledge graph '{self._db_path}' opened in read-only mode."
            raise RuntimeError(msg)

    def apply_ingestion_batch(self, batch: ValidatedBatch) -> PersistenceDelta:
        self._require_writable()
        existing_nodes = self._load_existing_nodes_for_batch(batch)
        existing_edges = self._load_existing_edges_for_batch(batch)
        existing_endpoints = self._fetch_all_nodes_by_type(NodeType.ENDPOINT)

        self._conn.execute("BEGIN TRANSACTION")
        try:
            node_counts = self._upsert_nodes(batch.nodes, existing_nodes)
            edge_counts, verified_created, verified_updated = self._upsert_edges(
                batch.edges, existing_edges
            )
            deprecated = self._deprecate_removed_endpoints(
                batch.service_endpoints, existing_endpoints
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        return PersistenceDelta(
            node_counts=node_counts,
            edge_counts=edge_counts,
            verified_created=verified_created,
            verified_updated=verified_updated,
            deprecated_endpoints=deprecated,
        )

    def _load_existing_nodes_for_batch(self, batch: ValidatedBatch) -> dict[str, GraphNode]:
        needed_types = {node.node_type for node in batch.nodes}
        existing: dict[str, GraphNode] = {}
        for nt in needed_types:
            existing.update(self._fetch_all_nodes_by_type(nt))
        return existing

    def _load_existing_edges_for_batch(self, batch: ValidatedBatch) -> dict[str, GraphEdge]:
        needed_types = {edge.edge_type for edge in batch.edges}
        existing: dict[str, GraphEdge] = {}
        for et in needed_types:
            existing.update(self._fetch_all_edges_by_type(et))
        return existing

    def _upsert_nodes(
        self,
        nodes: tuple[GraphNode, ...],
        existing_nodes: dict[str, GraphNode],
    ) -> tuple[tuple[NodeType, MutationCounts], ...]:
        tally: dict[NodeType, list[int]] = {}
        for node in nodes:
            bucket = tally.setdefault(node.node_type, [0, 0, 0])
            existing = existing_nodes.get(node.node_id)
            if existing is None:
                self._conn.execute(
                    build_node_merge_cypher(node.node_type),
                    parameters=node_to_params(node, None),
                )
                bucket[0] += 1
            elif not nodes_semantically_equal(node, existing):
                self._conn.execute(
                    build_node_merge_cypher(node.node_type),
                    parameters=node_to_params(node, existing),
                )
                bucket[1] += 1
            else:
                bucket[2] += 1
        return tuple(
            (nt, MutationCounts(c[0], c[1], c[2]))
            for nt, c in sorted(tally.items(), key=lambda x: x[0].value)
        )

    def _upsert_edges(
        self,
        edges: tuple[GraphEdge, ...],
        existing_edges: dict[str, GraphEdge],
    ) -> tuple[tuple[tuple[EdgeType, MutationCounts], ...], int, int]:
        tally: dict[EdgeType, list[int]] = {}
        verified_created = 0
        verified_updated = 0
        for edge in edges:
            bucket = tally.setdefault(edge.edge_type, [0, 0, 0])
            existing = existing_edges.get(edge.edge_id)
            if existing is None:
                self._conn.execute(
                    build_edge_create_cypher(edge.edge_type),
                    parameters=edge_to_params(edge),
                )
                bucket[0] += 1
                if edge.verified is True:
                    verified_created += 1
            elif existing != edge:
                update_cypher = build_edge_update_cypher(edge.edge_type)
                if update_cypher:
                    self._conn.execute(update_cypher, parameters=edge_to_params(edge))
                bucket[1] += 1
                if edge.verified is True:
                    verified_updated += 1
            else:
                bucket[2] += 1
        sorted_tally = tuple(
            (et, MutationCounts(c[0], c[1], c[2]))
            for et, c in sorted(tally.items(), key=lambda x: x[0].value)
        )
        return sorted_tally, verified_created, verified_updated

    def _deprecate_removed_endpoints(
        self,
        service_endpoints: tuple[tuple[str, tuple[str, ...]], ...],
        existing_endpoints: dict[str, GraphNode],
    ) -> tuple[DeprecatedEndpointSummary, ...]:
        deprecated: list[DeprecatedEndpointSummary] = []
        for svc_name, current_ids in service_endpoints:
            current_set = set(current_ids)
            for node in existing_endpoints.values():
                if (
                    isinstance(node, Endpoint)
                    and node.service_name == svc_name
                    and node.status is LifecycleStatus.ACTIVE
                    and node.node_id not in current_set
                ):
                    self._conn.execute(
                        "MATCH (e:Endpoint {node_id: $nid}) SET e.status = $st",
                        parameters={"nid": node.node_id, "st": LifecycleStatus.DEPRECATED.value},
                    )
                    deprecated.append(
                        DeprecatedEndpointSummary(
                            node_id=node.node_id,
                            service_name=node.service_name,
                            operation_id=node.operation_id,
                        )
                    )
        deprecated.sort(key=lambda d: d.node_id)
        return tuple(deprecated)

    def apply_inferred_links(self, links: tuple[GraphEdge, ...]) -> InferredMutationCounts:
        self._require_writable()
        if not links:
            return InferredMutationCounts(created=0, updated=0, unchanged=0, by_type=())
        needed_types = {link.edge_type for link in links}
        existing: dict[str, GraphEdge] = {}
        for et in needed_types:
            existing.update(self._fetch_all_edges_by_type(et))

        tally: dict[EdgeType, list[int]] = {}
        created = 0
        updated = 0
        unchanged = 0

        self._conn.execute("BEGIN TRANSACTION")
        try:
            for link in links:
                bucket = tally.setdefault(link.edge_type, [0, 0, 0])
                prev = existing.get(link.edge_id)
                if prev is None:
                    self._conn.execute(
                        build_edge_create_cypher(link.edge_type),
                        parameters=edge_to_params(link),
                    )
                    bucket[0] += 1
                    created += 1
                elif prev.verified is True:
                    bucket[2] += 1
                    unchanged += 1
                elif prev != link:
                    update_cypher = build_edge_update_cypher(link.edge_type)
                    if update_cypher:
                        self._conn.execute(update_cypher, parameters=edge_to_params(link))
                    bucket[1] += 1
                    updated += 1
                else:
                    bucket[2] += 1
                    unchanged += 1
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        return InferredMutationCounts(
            created=created,
            updated=updated,
            unchanged=unchanged,
            by_type=tuple(
                (et, MutationCounts(c[0], c[1], c[2]))
                for et, c in sorted(tally.items(), key=lambda x: x[0].value)
            ),
        )

    def list_unmapped_artifacts(self) -> UnmappedSummary:
        mapped_entities = self._collect_target_ids(
            (EdgeType.IMPLEMENTS, EdgeType.READS, EdgeType.WRITES, EdgeType.RENDERS)
        )
        mapped_endpoints = self._collect_source_ids((EdgeType.READS, EdgeType.WRITES))
        mapped_dtos = self._collect_source_ids((EdgeType.IMPLEMENTS,))
        mapped_props = self._collect_source_ids((EdgeType.MAPS_TO,))
        mapped_ui = self._collect_source_ids((EdgeType.RENDERS,))

        all_entities = self._collect_node_ids(NodeType.DOMAIN_ENTITY)
        active_endpoints = {
            str(r[0])
            for r in self._exec_rows(
                "MATCH (e:Endpoint) WHERE e.status = $st RETURN e.node_id",
                parameters={"st": LifecycleStatus.ACTIVE.value},
            )
        }
        all_dtos = self._collect_node_ids(NodeType.SCHEMA_DTO)
        all_props = self._collect_node_ids(NodeType.SCHEMA_PROPERTY)
        all_ui = self._collect_node_ids(NodeType.UI_COMPONENT)

        return UnmappedSummary(
            domain_entities=tuple(sorted(all_entities - mapped_entities)),
            endpoints=tuple(sorted(active_endpoints - mapped_endpoints)),
            schema_dtos=tuple(sorted(all_dtos - mapped_dtos)),
            schema_properties=tuple(sorted(all_props - mapped_props)),
            ui_components=tuple(sorted(all_ui - mapped_ui)),
        )

    def _collect_node_ids(self, node_type: NodeType) -> set[str]:
        rows = self._exec_rows(f"MATCH (n:{node_type.value}) RETURN n.node_id")
        return {str(row[0]) for row in rows}

    def _collect_source_ids(self, edge_types: tuple[EdgeType, ...]) -> set[str]:
        ids: set[str] = set()
        for et in edge_types:
            rows = self._exec_rows(f"MATCH (a)-[:{et.value}]->() RETURN a.node_id")
            ids.update(str(row[0]) for row in rows)
        return ids

    def _collect_target_ids(self, edge_types: tuple[EdgeType, ...]) -> set[str]:
        ids: set[str] = set()
        for et in edge_types:
            rows = self._exec_rows(f"MATCH ()-[:{et.value}]->(b) RETURN b.node_id")
            ids.update(str(row[0]) for row in rows)
        return ids

    def load_unmapped_linking_context(self, max_items: int = 50) -> LinkingContext:
        unmapped = self.list_unmapped_artifacts()
        entities_map = self._fetch_all_nodes_by_type(NodeType.DOMAIN_ENTITY)
        attrs_map = self._fetch_all_nodes_by_type(NodeType.ATTRIBUTE)
        dtos_map = self._fetch_all_nodes_by_type(NodeType.SCHEMA_DTO)
        props_map = self._fetch_all_nodes_by_type(NodeType.SCHEMA_PROPERTY)
        endpoints_map = self._fetch_all_nodes_by_type(NodeType.ENDPOINT)
        ui_map = self._fetch_all_nodes_by_type(NodeType.UI_COMPONENT)

        entities = tuple(
            ent
            for nid in sorted(entities_map)
            if isinstance((ent := entities_map[nid]), DomainEntity)
        )
        attrs = tuple(
            attr for nid in sorted(attrs_map) if isinstance((attr := attrs_map[nid]), Attribute)
        )
        dtos = tuple(
            dto
            for nid in unmapped.schema_dtos[:max_items]
            if isinstance((dto := dtos_map.get(nid)), SchemaDTO)
        )
        props = tuple(
            prop
            for nid in unmapped.schema_properties[:max_items]
            if isinstance((prop := props_map.get(nid)), SchemaProperty)
        )
        endpoints = tuple(
            ep
            for nid in unmapped.endpoints[:max_items]
            if isinstance((ep := endpoints_map.get(nid)), Endpoint)
        )
        ui_comps = tuple(
            ui
            for nid in unmapped.ui_components[:max_items]
            if isinstance((ui := ui_map.get(nid)), UIComponent)
        )
        return LinkingContext(
            domain_entities=entities,
            attributes=attrs,
            unmapped_dtos=dtos,
            unmapped_properties=props,
            unmapped_endpoints=endpoints,
            unmapped_ui_components=ui_comps,
            max_items=max_items,
        )

    def get_node(self, node_id: str) -> GraphNode | None:
        for nt in NodeType:
            rows = self._exec_rows(
                build_node_select_cypher(nt, "n.node_id = $nid"),
                parameters={"nid": node_id},
            )
            if rows:
                return row_to_node(nt, rows[0])
        return None

    def find_aliases(self, term: str, context: str | None = None) -> tuple[AliasMatch, ...]:
        norm = normalize_term(term)
        rows = self._exec_rows(
            "MATCH (a:TermAlias)-[r:REFERS_TO]->(e:DomainEntity) "
            "RETURN a.node_id, a.term, a.context, a.source, a.embedding, a.embedding_model, "
            "e.node_id, e.entity_id, e.canonical_name, e.description, e.bounded_context, "
            "e.embedding, e.embedding_model, r.confidence"
        )
        matches: list[AliasMatch] = []
        for row in rows:
            alias = row_to_node(NodeType.TERM_ALIAS, row[0:6])
            entity = row_to_node(NodeType.DOMAIN_ENTITY, row[6:13])
            conf_raw = row[13]
            conf = float(conf_raw) if isinstance(conf_raw, (int, float)) else 0.0
            if not isinstance(alias, TermAlias) or not isinstance(entity, DomainEntity):
                continue
            if normalize_term(alias.term) != norm:
                continue
            if context is not None and alias.context != context:
                continue
            matches.append(AliasMatch(alias=alias, entity=entity, confidence=conf))
        matches.sort(key=lambda m: (-m.confidence, m.alias.node_id, m.entity.node_id))
        return tuple(matches)

    def traverse(self, query: TraversalQuery) -> TraversalResult:
        state = _TraversalState(
            all_nodes=self._load_all_nodes(),
            all_edges=self._load_edges_for_traversal(query.edge_types),
            visited={},
            collected={},
        )
        frontier: set[str] = set()

        for nid in query.start_node_ids:
            node = state.all_nodes.get(nid)
            if node is None or (not query.include_deprecated and _is_deprecated(node)):
                continue
            state.visited[nid] = node
            frontier.add(nid)

        for _ in range(query.max_hops):
            frontier = self._expand_frontier(frontier, query, state)
            if not frontier:
                break

        return TraversalResult(
            nodes=tuple(state.visited[k] for k in sorted(state.visited)),
            edges=tuple(state.collected[k] for k in sorted(state.collected)),
        )

    def load_all_nodes_and_edges(
        self,
    ) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...]]:
        all_nodes = self._load_all_nodes()
        all_edges = self._load_edges_for_traversal(())
        sorted_nodes = tuple(all_nodes[nid] for nid in sorted(all_nodes))
        sorted_edges = tuple(sorted(all_edges, key=lambda edge: edge.edge_id))
        return sorted_nodes, sorted_edges

    def _load_all_nodes(self) -> dict[str, GraphNode]:
        all_nodes: dict[str, GraphNode] = {}
        for nt in NodeType:
            all_nodes.update(self._fetch_all_nodes_by_type(nt))
        return all_nodes

    def _load_edges_for_traversal(self, edge_types: tuple[EdgeType, ...]) -> list[GraphEdge]:
        selected = edge_types or tuple(EdgeType)
        edges: list[GraphEdge] = []
        for et in selected:
            edges.extend(self._fetch_all_edges_by_type(et).values())
        return edges

    def _expand_frontier(
        self,
        frontier: set[str],
        query: TraversalQuery,
        state: _TraversalState,
    ) -> set[str]:
        next_frontier: set[str] = set()
        for edge in state.all_edges:
            if query.verified_only and edge.verified is False:
                continue
            for neighbor_id in self._matching_neighbors(edge, frontier, query.direction):
                neighbor = state.all_nodes.get(neighbor_id)
                if neighbor is None or (not query.include_deprecated and _is_deprecated(neighbor)):
                    continue
                state.collected[edge.edge_id] = edge
                if neighbor_id not in state.visited:
                    state.visited[neighbor_id] = neighbor
                    next_frontier.add(neighbor_id)
        return next_frontier

    @staticmethod
    def _matching_neighbors(
        edge: GraphEdge,
        frontier: set[str],
        direction: TraversalDirection,
    ) -> list[str]:
        neighbors: list[str] = []
        if (
            direction in {TraversalDirection.OUTGOING, TraversalDirection.BOTH}
            and edge.source_id in frontier
        ):
            neighbors.append(edge.target_id)
        if (
            direction in {TraversalDirection.INCOMING, TraversalDirection.BOTH}
            and edge.target_id in frontier
        ):
            neighbors.append(edge.source_id)
        return neighbors

    def load_embeddings(
        self,
        node_types: tuple[NodeType, ...],
        include_deprecated: bool = False,
    ) -> tuple[StoredEmbedding, ...]:
        selected = node_types or tuple(sorted(SEARCHABLE_NODE_TYPES, key=lambda n: n.value))
        results: list[StoredEmbedding] = []
        for nt in selected:
            if nt not in SEARCHABLE_NODE_TYPES:
                continue
            where = ""
            if nt is NodeType.ENDPOINT and not include_deprecated:
                where = f"n.status = '{LifecycleStatus.ACTIVE.value}'"
            rows = self._exec_rows(build_node_select_cypher(nt, where))
            for row in rows:
                node = row_to_node(nt, row)
                if isinstance(node, (DomainEntity, TermAlias, Endpoint, UIComponent)) and (
                    node.embedding
                ):
                    results.append(
                        StoredEmbedding(
                            node_id=node.node_id,
                            node_type=node.node_type,
                            model_name=node.embedding_model,
                            vector=node.embedding,
                        )
                    )
        results.sort(key=lambda s: s.node_id)
        return tuple(results)
