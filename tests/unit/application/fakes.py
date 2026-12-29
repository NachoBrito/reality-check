"""Pure in-memory fakes for offline deterministic unit testing of application services."""

from collections.abc import Callable, Sequence

from reality_check.application.ports import (
    ArtifactSource,
    ChatModelTurnResult,
    InferredMutationCounts,
    LinkingContext,
    ParseOutcome,
    PersistenceDelta,
    ValidatedBatch,
)
from reality_check.domain.assessment import (
    LlmAssessmentDraft,
    QualityScores,
    RequirementInput,
    RetrievedGraphContext,
)
from reality_check.domain.chat import ChatMessage
from reality_check.domain.edges import CandidateLink, CrossLayerKey, GraphEdge
from reality_check.domain.enums import (
    CROSS_LAYER_EDGE_TYPES,
    ArtifactKind,
    EdgeType,
    LifecycleStatus,
    NodeType,
    TraversalDirection,
)
from reality_check.domain.mcp import McpToolCallResult, McpToolDefinition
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
from reality_check.domain.skills import (
    AgentSkillDocument,
    AgentSkillMetadata,
    SkillResourceContent,
    validate_skill_resource_path,
)
from reality_check.domain.validation import ReferenceIndex


def _bump_counts(
    counts: dict[NodeType, list[int]] | dict[EdgeType, list[int]],
    key: object,
    idx: int,
) -> None:
    bucket = counts.setdefault(key, [0, 0, 0])  # type: ignore[arg-type]
    bucket[idx] += 1


def _is_deprecated_node(node: GraphNode) -> bool:
    return isinstance(node, (Service, Endpoint)) and node.status is LifecycleStatus.DEPRECATED


class InMemoryKnowledgeGraphRepository:
    """In-memory implementation of KnowledgeGraphRepository for fast offline unit tests."""

    def __init__(self) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.edges: dict[str, GraphEdge] = {}
        self.fail_on_commit: Exception | None = None
        self.read_calls: int = 0

    def load_reference_index(self) -> ReferenceIndex:
        node_types = tuple((nid, self.nodes[nid].node_type) for nid in sorted(self.nodes))
        by_service: dict[str, list[str]] = {}
        for node in self.nodes.values():
            if isinstance(node, Endpoint) and node.status is LifecycleStatus.ACTIVE:
                by_service.setdefault(node.service_name, []).append(node.node_id)
        active = tuple((svc, tuple(sorted(ids))) for svc, ids in sorted(by_service.items()))
        return ReferenceIndex(node_types_by_id=node_types, active_endpoints_by_service=active)

    def load_verified_cross_layer_keys(self) -> frozenset[CrossLayerKey]:
        return frozenset(
            edge.cross_layer_key
            for edge in self.edges.values()
            if edge.edge_type in CROSS_LAYER_EDGE_TYPES and edge.verified is True
        )

    def apply_ingestion_batch(self, batch: ValidatedBatch) -> PersistenceDelta:
        if self.fail_on_commit is not None:
            raise self.fail_on_commit

        next_nodes = dict(self.nodes)
        next_edges = dict(self.edges)
        node_tally = self._apply_nodes(batch.nodes, next_nodes)
        edge_tally, verified_created, verified_updated = self._apply_edges(batch.edges, next_edges)
        deprecated = self._apply_deprecations(batch.service_endpoints, next_nodes)

        self.nodes = next_nodes
        self.edges = next_edges
        return PersistenceDelta(
            node_counts=tuple(
                (nt, MutationCounts(c[0], c[1], c[2]))
                for nt, c in sorted(node_tally.items(), key=lambda x: x[0].value)
            ),
            edge_counts=tuple(
                (et, MutationCounts(c[0], c[1], c[2]))
                for et, c in sorted(edge_tally.items(), key=lambda x: x[0].value)
            ),
            verified_created=verified_created,
            verified_updated=verified_updated,
            deprecated_endpoints=deprecated,
        )

    @staticmethod
    def _apply_nodes(
        nodes: tuple[GraphNode, ...],
        store: dict[str, GraphNode],
    ) -> dict[NodeType, list[int]]:
        tally: dict[NodeType, list[int]] = {}
        for node in nodes:
            existing = store.get(node.node_id)
            if existing is None:
                store[node.node_id] = node
                _bump_counts(tally, node.node_type, 0)
            elif existing != node:
                store[node.node_id] = node
                _bump_counts(tally, node.node_type, 1)
            else:
                _bump_counts(tally, node.node_type, 2)
        return tally

    @staticmethod
    def _apply_edges(
        edges: tuple[GraphEdge, ...],
        store: dict[str, GraphEdge],
    ) -> tuple[dict[EdgeType, list[int]], int, int]:
        tally: dict[EdgeType, list[int]] = {}
        verified_created = 0
        verified_updated = 0
        for edge in edges:
            existing = store.get(edge.edge_id)
            if existing is None:
                store[edge.edge_id] = edge
                _bump_counts(tally, edge.edge_type, 0)
                verified_created += int(edge.verified is True)
            elif existing != edge:
                store[edge.edge_id] = edge
                _bump_counts(tally, edge.edge_type, 1)
                verified_updated += int(edge.verified is True)
            else:
                _bump_counts(tally, edge.edge_type, 2)
        return tally, verified_created, verified_updated

    @staticmethod
    def _apply_deprecations(
        service_endpoints: tuple[tuple[str, tuple[str, ...]], ...],
        store: dict[str, GraphNode],
    ) -> tuple[DeprecatedEndpointSummary, ...]:
        deprecated: list[DeprecatedEndpointSummary] = []
        for svc_name, current_ep_ids in service_endpoints:
            current_set = set(current_ep_ids)
            for nid, existing_node in list(store.items()):
                if (
                    isinstance(existing_node, Endpoint)
                    and existing_node.service_name == svc_name
                    and existing_node.status is LifecycleStatus.ACTIVE
                    and nid not in current_set
                ):
                    store[nid] = Endpoint(
                        node_id=existing_node.node_id,
                        service_name=existing_node.service_name,
                        operation_id=existing_node.operation_id,
                        method=existing_node.method,
                        path=existing_node.path,
                        summary=existing_node.summary,
                        description=existing_node.description,
                        status=LifecycleStatus.DEPRECATED,
                        embedding=existing_node.embedding,
                        embedding_model=existing_node.embedding_model,
                    )
                    deprecated.append(
                        DeprecatedEndpointSummary(
                            node_id=existing_node.node_id,
                            service_name=existing_node.service_name,
                            operation_id=existing_node.operation_id,
                        )
                    )
        deprecated.sort(key=lambda d: d.node_id)
        return tuple(deprecated)

    def apply_inferred_links(self, links: tuple[GraphEdge, ...]) -> InferredMutationCounts:
        tally: dict[EdgeType, list[int]] = {}
        created = 0
        updated = 0
        unchanged = 0
        for link in links:
            existing = self.edges.get(link.edge_id)
            if existing is None:
                self.edges[link.edge_id] = link
                _bump_counts(tally, link.edge_type, 0)
                created += 1
            elif existing.verified is True:
                _bump_counts(tally, link.edge_type, 2)
                unchanged += 1
            elif existing != link:
                self.edges[link.edge_id] = link
                _bump_counts(tally, link.edge_type, 1)
                updated += 1
            else:
                _bump_counts(tally, link.edge_type, 2)
                unchanged += 1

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
        mapped_entities = {
            e.target_id
            for e in self.edges.values()
            if e.edge_type
            in {EdgeType.IMPLEMENTS, EdgeType.READS, EdgeType.WRITES, EdgeType.RENDERS}
        }
        mapped_endpoints = {
            e.source_id
            for e in self.edges.values()
            if e.edge_type in {EdgeType.READS, EdgeType.WRITES}
        }
        mapped_dtos = {
            e.source_id for e in self.edges.values() if e.edge_type is EdgeType.IMPLEMENTS
        }
        mapped_props = {e.source_id for e in self.edges.values() if e.edge_type is EdgeType.MAPS_TO}
        mapped_ui = {e.source_id for e in self.edges.values() if e.edge_type is EdgeType.RENDERS}

        return UnmappedSummary(
            domain_entities=tuple(
                sorted(
                    n.node_id
                    for n in self.nodes.values()
                    if isinstance(n, DomainEntity) and n.node_id not in mapped_entities
                )
            ),
            endpoints=tuple(
                sorted(
                    n.node_id
                    for n in self.nodes.values()
                    if isinstance(n, Endpoint)
                    and n.status is LifecycleStatus.ACTIVE
                    and n.node_id not in mapped_endpoints
                )
            ),
            schema_dtos=tuple(
                sorted(
                    n.node_id
                    for n in self.nodes.values()
                    if isinstance(n, SchemaDTO) and n.node_id not in mapped_dtos
                )
            ),
            schema_properties=tuple(
                sorted(
                    n.node_id
                    for n in self.nodes.values()
                    if isinstance(n, SchemaProperty) and n.node_id not in mapped_props
                )
            ),
            ui_components=tuple(
                sorted(
                    n.node_id
                    for n in self.nodes.values()
                    if isinstance(n, UIComponent) and n.node_id not in mapped_ui
                )
            ),
        )

    def load_unmapped_linking_context(self, max_items: int = 50) -> LinkingContext:
        unmapped = self.list_unmapped_artifacts()
        entities = tuple(
            sorted(
                (n for n in self.nodes.values() if isinstance(n, DomainEntity)),
                key=lambda x: x.node_id,
            )
        )
        attrs = tuple(
            sorted(
                (n for n in self.nodes.values() if isinstance(n, Attribute)),
                key=lambda x: x.node_id,
            )
        )
        dtos = tuple(
            n
            for nid in unmapped.schema_dtos[:max_items]
            if isinstance((n := self.nodes.get(nid)), SchemaDTO)
        )
        props = tuple(
            n
            for nid in unmapped.schema_properties[:max_items]
            if isinstance((n := self.nodes.get(nid)), SchemaProperty)
        )
        endpoints = tuple(
            n
            for nid in unmapped.endpoints[:max_items]
            if isinstance((n := self.nodes.get(nid)), Endpoint)
        )
        ui_comps = tuple(
            n
            for nid in unmapped.ui_components[:max_items]
            if isinstance((n := self.nodes.get(nid)), UIComponent)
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

    def load_all_nodes_and_edges(
        self,
    ) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...]]:
        self.read_calls += 1
        sorted_nodes = tuple(self.nodes[nid] for nid in sorted(self.nodes))
        sorted_edges = tuple(self.edges[eid] for eid in sorted(self.edges))
        return sorted_nodes, sorted_edges

    def get_node(self, node_id: str) -> GraphNode | None:
        self.read_calls += 1
        return self.nodes.get(node_id)

    def find_aliases(self, term: str, context: str | None = None) -> tuple[AliasMatch, ...]:
        self.read_calls += 1
        norm = normalize_term(term)
        matches: list[AliasMatch] = []
        for edge in self.edges.values():
            if edge.edge_type is not EdgeType.REFERS_TO:
                continue
            alias = self.nodes.get(edge.source_id)
            entity = self.nodes.get(edge.target_id)
            if not isinstance(alias, TermAlias) or not isinstance(entity, DomainEntity):
                continue
            if normalize_term(alias.term) != norm:
                continue
            if context is not None and alias.context != context:
                continue
            matches.append(
                AliasMatch(alias=alias, entity=entity, confidence=edge.confidence or 0.0)
            )
        matches.sort(key=lambda m: (-m.confidence, m.alias.node_id, m.entity.node_id))
        return tuple(matches)

    def traverse(self, query: TraversalQuery) -> TraversalResult:
        self.read_calls += 1
        visited_nodes: dict[str, GraphNode] = {}
        collected_edges: dict[str, GraphEdge] = {}
        frontier: set[str] = set()

        for nid in query.start_node_ids:
            node = self.nodes.get(nid)
            if node is None or (not query.include_deprecated and _is_deprecated_node(node)):
                continue
            visited_nodes[nid] = node
            frontier.add(nid)

        for _ in range(query.max_hops):
            frontier = self._expand_hop(frontier, query, visited_nodes, collected_edges)
            if not frontier:
                break

        return TraversalResult(
            nodes=tuple(visited_nodes[k] for k in sorted(visited_nodes)),
            edges=tuple(collected_edges[k] for k in sorted(collected_edges)),
        )

    def _expand_hop(
        self,
        frontier: set[str],
        query: TraversalQuery,
        visited_nodes: dict[str, GraphNode],
        collected_edges: dict[str, GraphEdge],
    ) -> set[str]:
        allowed_edges = set(query.edge_types)
        next_frontier: set[str] = set()
        for edge in self.edges.values():
            if (allowed_edges and edge.edge_type not in allowed_edges) or (
                query.verified_only and edge.verified is False
            ):
                continue
            for neighbor_id in self._matching_neighbors(edge, frontier, query.direction):
                neighbor = self.nodes.get(neighbor_id)
                if neighbor is None or (
                    not query.include_deprecated and _is_deprecated_node(neighbor)
                ):
                    continue
                collected_edges[edge.edge_id] = edge
                if neighbor_id not in visited_nodes:
                    visited_nodes[neighbor_id] = neighbor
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
        self.read_calls += 1
        allowed = set(node_types)
        results: list[StoredEmbedding] = []
        for node in self.nodes.values():
            if allowed and node.node_type not in allowed:
                continue
            if not include_deprecated and _is_deprecated_node(node):
                continue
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


class FakeArtifactParser:
    def __init__(self, kind: ArtifactKind, outcome: ParseOutcome) -> None:
        self._kind = kind
        self._outcome = outcome

    @property
    def artifact_kind(self) -> ArtifactKind:
        return self._kind

    def parse(self, source: ArtifactSource) -> ParseOutcome:
        _ = source
        return self._outcome


class FakeEmbeddingProvider:
    def __init__(
        self,
        vectors: tuple[tuple[float, ...], ...] | None = None,
        *,
        model: str = "fake-embed",
        error: Exception | None = None,
    ) -> None:
        self._vectors = vectors
        self._model = model
        self._error = error

    @property
    def model_name(self) -> str:
        return self._model

    def embed_texts(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        if self._error is not None:
            raise self._error
        if self._vectors is not None:
            return self._vectors
        return tuple((float(len(text)), 1.0, 0.5) for text in texts)


class FakeLinkInferenceProvider:
    def __init__(
        self,
        candidates: tuple[CandidateLink, ...] = (),
        *,
        model: str = "fake-llm",
        error: Exception | None = None,
    ) -> None:
        self._candidates = candidates
        self._model = model
        self._error = error

    @property
    def model_name(self) -> str:
        return self._model

    def propose_links(self, context: LinkingContext) -> tuple[CandidateLink, ...]:
        _ = context
        if self._error is not None:
            raise self._error
        return self._candidates


class FakeAssessmentLlmProvider:
    """In-memory RequirementAssessmentLlmProvider capturing received requirement & graph context."""

    def __init__(
        self,
        draft: LlmAssessmentDraft | None = None,
        *,
        model: str = "fake-assess-llm",
        error: Exception | None = None,
    ) -> None:
        self._draft = draft or LlmAssessmentDraft(
            scores=QualityScores(
                ambiguity_score=4.0,
                completeness_score=3.5,
                consistency_score=4.5,
                correctness_score=4.0,
                relevance_score=5.0,
                traceability_score=4.0,
                feasibility_score=4.0,
                overall_score=4.1,
            ),
            rationale="Grounded assessment rationale.",
            suggested_user_story="As a Customer, I want to manage my Cart.",
            suggested_acceptance_criteria=(
                "Given a Customer with a Cart, when an item is removed, then total updates.",
            ),
        )
        self._model = model
        self._error = error
        self.calls: list[tuple[RequirementInput, RetrievedGraphContext | None]] = []

    @property
    def model_name(self) -> str:
        return self._model

    def assess_requirement(
        self,
        requirement: RequirementInput,
        graph_context: RetrievedGraphContext | None,
    ) -> LlmAssessmentDraft:
        self.calls.append((requirement, graph_context))
        if self._error is not None:
            raise self._error
        return self._draft


class FakeMcpServerClient:
    """In-memory McpServerClient fake for deterministic unit testing."""

    def __init__(
        self,
        server_id: str,
        tools: tuple[McpToolDefinition, ...] = (),
        *,
        handler: Callable[[str, str, str, float], McpToolCallResult] | None = None,
        list_error: Exception | None = None,
    ) -> None:
        self._server_id = server_id
        self._tools = tools
        self._handler = handler
        self._list_error = list_error
        self.calls: list[tuple[str, str, str, float]] = []

    @property
    def server_id(self) -> str:
        return self._server_id

    def list_tools(self) -> tuple[McpToolDefinition, ...]:
        if self._list_error is not None:
            raise self._list_error
        return self._tools

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult:
        self.calls.append((tool_name, arguments_json, call_id, timeout_seconds))
        if self._handler is not None:
            return self._handler(tool_name, arguments_json, call_id, timeout_seconds)
        return McpToolCallResult(
            call_id=call_id,
            tool_name=tool_name,
            content_text=f'{{"ok": true, "tool": "{tool_name}"}}',
        )


class FakeAgentChatLlmProvider:
    """Scripted streaming AgentChatLlmProvider fake for deterministic unit testing."""

    def __init__(
        self,
        turns: Sequence[tuple[tuple[str, ...], ChatModelTurnResult]] = (),
        *,
        model: str = "fake-chat-llm",
        error: Exception | None = None,
    ) -> None:
        self._turns = list(turns)
        self._model = model
        self._error = error
        self.calls: list[tuple[tuple[ChatMessage, ...], tuple[McpToolDefinition, ...]]] = []

    @property
    def model_name(self) -> str:
        return self._model

    def stream_completion(
        self,
        messages: tuple[ChatMessage, ...],
        tools: tuple[McpToolDefinition, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> ChatModelTurnResult:
        self.calls.append((messages, tools))
        if self._error is not None:
            raise self._error
        if not self._turns:
            if not is_cancelled():
                on_text_delta("Default reply.")
            return ChatModelTurnResult(text="Default reply.")
        chunks, result = self._turns.pop(0)
        for chunk in chunks:
            if is_cancelled():
                break
            on_text_delta(chunk)
        return result


class FakeSkillRepository:
    """In-memory SkillRepository fake for offline Agent Skills unit tests."""

    def __init__(
        self,
        documents: tuple[AgentSkillDocument, ...] = (),
        resources: dict[tuple[str, str], str] | None = None,
    ) -> None:
        self._docs = {doc.metadata.name: doc for doc in documents}
        self._resources = dict(resources or {})

    def list_skills(self) -> tuple[AgentSkillMetadata, ...]:
        return tuple(self._docs[name].metadata for name in sorted(self._docs))

    def load_skill(self, name: str) -> AgentSkillDocument | None:
        return self._docs.get(name)

    def read_resource(self, skill_name: str, relative_path: str) -> SkillResourceContent:
        if skill_name not in self._docs:
            msg = f"Unknown skill '{skill_name}'."
            raise ValueError(msg)
        normalized = validate_skill_resource_path(relative_path)
        content = self._resources.get((skill_name, normalized))
        if content is None:
            msg = f"Resource '{normalized}' not found in skill '{skill_name}'."
            raise ValueError(msg)
        return SkillResourceContent(
            skill_name=skill_name,
            relative_path=normalized,
            content=content,
        )
