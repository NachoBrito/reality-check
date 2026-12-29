"""Requirement assessment GraphRAG orchestration service (deterministic retrieval + LLM port)."""

import logging
import time
from dataclasses import dataclass

from reality_check.application.ports import (
    AssessmentProviderError,
    AssessmentProviderErrorCode,
    EmbeddingProvider,
    GraphReadRepository,
    RequirementAssessmentLlmProvider,
)
from reality_check.domain.assessment import (
    ASSESSMENT_SCHEMA_VERSION,
    MAX_CONTEXT_EDGES,
    MAX_CONTEXT_NODES,
    MAX_RETRIEVAL_HOPS,
    MAX_RETRIEVAL_SEEDS,
    GraphEvidence,
    RequirementAssessment,
    RequirementInput,
    RetrievedGraphContext,
)
from reality_check.domain.enums import TraversalDirection
from reality_check.domain.query import TraversalQuery
from reality_check.domain.retrieval import bound_subgraph, merge_seed_ids, rank_lexical_seeds
from reality_check.domain.snapshot import KnowledgeGraphSnapshot, build_knowledge_graph_snapshot
from reality_check.domain.validation import rank_embeddings

_LOGGER = logging.getLogger("reality_check")


@dataclass(frozen=True, slots=True)
class AssessmentConfig:
    """Explicit execution bounds for deterministic GraphRAG context retrieval."""

    max_seeds: int = MAX_RETRIEVAL_SEEDS
    max_hops: int = MAX_RETRIEVAL_HOPS
    max_context_nodes: int = MAX_CONTEXT_NODES
    max_context_edges: int = MAX_CONTEXT_EDGES
    vector_min_score: float = 0.25


class KnowledgeGraphSnapshotService:
    """Builds read-only deterministic snapshots of the persisted knowledge graph."""

    def __init__(self, repository: GraphReadRepository) -> None:
        self._repository = repository

    def get_snapshot(self) -> KnowledgeGraphSnapshot:
        nodes, edges = self._repository.load_all_nodes_and_edges()
        return build_knowledge_graph_snapshot(nodes, edges)


class RequirementAssessmentService:
    """Evaluates requirement quality with optional deterministic Knowledge Graph grounding."""

    def __init__(
        self,
        repository: GraphReadRepository,
        llm_provider: RequirementAssessmentLlmProvider,
        embedding_provider: EmbeddingProvider | None = None,
        config: AssessmentConfig = AssessmentConfig(),
    ) -> None:
        self._repository = repository
        self._llm = llm_provider
        self._embedder = embedding_provider
        self._config = config

    def assess(
        self,
        requirement: RequirementInput,
        *,
        use_rag: bool = True,
    ) -> RequirementAssessment:
        started = time.perf_counter()
        graph_context: RetrievedGraphContext | None = None
        evidence = GraphEvidence()

        if use_rag:
            graph_context = self._retrieve_context(requirement)
            evidence = graph_context.evidence

        draft = self._llm.assess_requirement(requirement, graph_context)
        duration_ms = int((time.perf_counter() - started) * 1000)
        _LOGGER.info(
            "event=requirement_assessed use_rag=%s model=%s evidence_nodes=%d "
            "evidence_edges=%d duration_ms=%d",
            use_rag,
            self._llm.model_name,
            len(evidence.node_ids),
            len(evidence.edge_ids),
            duration_ms,
        )
        return RequirementAssessment(
            schema_version=ASSESSMENT_SCHEMA_VERSION,
            rag_enabled=use_rag,
            graph_evidence=evidence,
            scores=draft.scores,
            rationale=draft.rationale,
            suggested_user_story=draft.suggested_user_story,
            suggested_acceptance_criteria=draft.suggested_acceptance_criteria,
        )

    def _retrieve_context(self, requirement: RequirementInput) -> RetrievedGraphContext:
        all_nodes, _ = self._repository.load_all_nodes_and_edges()
        lexical_seeds = rank_lexical_seeds(
            requirement,
            all_nodes,
            max_seeds=self._config.max_seeds,
        )
        vector_seeds = self._find_vector_seeds(requirement)
        seed_ids = merge_seed_ids(
            lexical_seeds,
            vector_seeds,
            max_seeds=self._config.max_seeds,
        )
        if not seed_ids:
            return RetrievedGraphContext()

        traversal = self._repository.traverse(
            TraversalQuery(
                start_node_ids=seed_ids,
                direction=TraversalDirection.BOTH,
                max_hops=self._config.max_hops,
                verified_only=False,
                include_deprecated=True,
            )
        )
        return bound_subgraph(
            seed_ids=seed_ids,
            nodes=traversal.nodes,
            edges=traversal.edges,
            max_nodes=self._config.max_context_nodes,
            max_edges=self._config.max_context_edges,
        )

    def _find_vector_seeds(self, requirement: RequirementInput) -> tuple[str, ...]:
        if self._embedder is None:
            return ()
        stored = self._repository.load_embeddings((), include_deprecated=True)
        if not stored:
            return ()
        try:
            vectors = self._embedder.embed_texts((requirement.combined_text(),))
        except AssessmentProviderError:
            raise
        except Exception as exc:
            msg = f"Embedding provider failed during GraphRAG retrieval: {exc}"
            raise AssessmentProviderError(
                AssessmentProviderErrorCode.LLM_UNAVAILABLE,
                msg,
            ) from exc
        if not vectors:
            return ()
        matches = rank_embeddings(
            query_vector=vectors[0],
            stored=stored,
            top_k=self._config.max_seeds,
            min_score=self._config.vector_min_score,
        )
        return tuple(match.node_id for match in matches)
