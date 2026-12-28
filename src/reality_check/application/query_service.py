"""Deterministic graph traversal, vector similarity, and hybrid retrieval use cases."""

from reality_check.application.ports import KnowledgeGraphRepository
from reality_check.domain.enums import TraversalDirection
from reality_check.domain.nodes import GraphNode
from reality_check.domain.query import (
    AliasMatch,
    HybridQuery,
    HybridQueryResult,
    TraversalQuery,
    TraversalResult,
    VectorMatch,
    VectorSearchQuery,
)
from reality_check.domain.validation import rank_embeddings


class QueryService:
    """Read-only deterministic retrieval and provenance assembly over the knowledge graph."""

    def __init__(self, repository: KnowledgeGraphRepository) -> None:
        self._repository = repository

    def get_node(self, node_id: str) -> GraphNode | None:
        if not node_id.strip():
            return None
        return self._repository.get_node(node_id.strip())

    def resolve_term_alias(
        self,
        term: str,
        context: str | None = None,
    ) -> tuple[AliasMatch, ...]:
        return self._repository.find_aliases(term, context=context)

    def traverse(self, query: TraversalQuery) -> TraversalResult:
        return self._repository.traverse(query)

    def vector_search(self, query: VectorSearchQuery) -> tuple[VectorMatch, ...]:
        stored = self._repository.load_embeddings(
            query.node_types,
            include_deprecated=query.include_deprecated,
        )
        return rank_embeddings(
            query_vector=query.query_vector,
            stored=stored,
            top_k=query.top_k,
            min_score=query.min_score,
        )

    def hybrid_retrieve(self, query: HybridQuery) -> HybridQueryResult:
        seeds = self.vector_search(
            VectorSearchQuery(
                query_vector=query.query_vector,
                node_types=query.seed_node_types,
                top_k=query.top_k,
                min_score=query.min_score,
                include_deprecated=query.include_deprecated,
            )
        )
        if not seeds:
            return HybridQueryResult(
                seed_matches=(),
                nodes=(),
                edges=(),
                evidence_node_ids=(),
                evidence_edge_ids=(),
            )

        seed_ids = tuple(match.node_id for match in seeds)
        if query.max_hops == 0:
            found_nodes = tuple(
                node
                for nid in sorted(seed_ids)
                if (node := self._repository.get_node(nid)) is not None
            )
            return HybridQueryResult(
                seed_matches=seeds,
                nodes=found_nodes,
                edges=(),
                evidence_node_ids=tuple(n.node_id for n in found_nodes),
                evidence_edge_ids=(),
            )

        traversal = self._repository.traverse(
            TraversalQuery(
                start_node_ids=seed_ids,
                edge_types=query.edge_types,
                direction=TraversalDirection.BOTH,
                max_hops=query.max_hops,
                verified_only=query.verified_only,
                include_deprecated=query.include_deprecated,
            )
        )
        return HybridQueryResult(
            seed_matches=seeds,
            nodes=traversal.nodes,
            edges=traversal.edges,
            evidence_node_ids=traversal.evidence_node_ids,
            evidence_edge_ids=traversal.evidence_edge_ids,
        )
