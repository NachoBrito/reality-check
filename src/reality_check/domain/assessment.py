"""Immutable requirement assessment value objects and scoring invariants."""

import math
from dataclasses import dataclass

from reality_check.domain.edges import GraphEdge
from reality_check.domain.nodes import GraphNode

ASSESSMENT_SCHEMA_VERSION = "1.0"
MIN_QUALITY_SCORE = 1.0
MAX_QUALITY_SCORE = 5.0
MAX_REQUIREMENT_TEXT_CHARS = 16_000
MAX_RETRIEVAL_SEEDS = 8
MAX_RETRIEVAL_HOPS = 2
MAX_CONTEXT_NODES = 40
MAX_CONTEXT_EDGES = 80


def _validate_score(value: float, field_name: str) -> None:
    if (
        isinstance(value, bool)
        or not math.isfinite(value)
        or not (MIN_QUALITY_SCORE <= value <= MAX_QUALITY_SCORE)
    ):
        msg = (
            f"{field_name} must be a finite number within "
            f"[{MIN_QUALITY_SCORE}, {MAX_QUALITY_SCORE}]"
        )
        raise ValueError(msg)


def _validate_sorted_unique_ids(ids: tuple[str, ...], field_name: str) -> None:
    if any(not item.strip() for item in ids):
        msg = f"{field_name} must not contain empty identifiers"
        raise ValueError(msg)
    if ids != tuple(sorted(set(ids))):
        msg = f"{field_name} must be deduplicated and sorted ascending"
        raise ValueError(msg)


def _validate_assessment_prose(
    rationale: str,
    suggested_user_story: str,
    suggested_acceptance_criteria: tuple[str, ...],
) -> None:
    if not rationale.strip():
        msg = "rationale must not be empty"
        raise ValueError(msg)
    if not suggested_user_story.strip():
        msg = "suggested_user_story must not be empty"
        raise ValueError(msg)
    if not suggested_acceptance_criteria or any(
        not item.strip() for item in suggested_acceptance_criteria
    ):
        msg = "suggested_acceptance_criteria must contain at least one non-empty string"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class RequirementInput:
    """Validated candidate software requirement submitted for quality assessment."""

    description: str = ""
    user_story: str = ""
    acceptance_criteria: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if any(not item.strip() for item in self.acceptance_criteria):
            msg = "RequirementInput.acceptance_criteria must not contain empty items"
            raise ValueError(msg)
        has_content = (
            bool(self.description.strip())
            or bool(self.user_story.strip())
            or bool(self.acceptance_criteria)
        )
        if not has_content:
            msg = (
                "At least one of description, user_story, or acceptance_criteria must be non-empty"
            )
            raise ValueError(msg)
        total_chars = (
            len(self.description)
            + len(self.user_story)
            + sum(len(item) for item in self.acceptance_criteria)
        )
        if total_chars > MAX_REQUIREMENT_TEXT_CHARS:
            msg = f"Requirement text length {total_chars} exceeds max {MAX_REQUIREMENT_TEXT_CHARS}"
            raise ValueError(msg)

    def combined_text(self) -> str:
        """Return deterministic concatenated text for lexical matching and embedding."""
        parts: list[str] = []
        if self.description.strip():
            parts.append(self.description.strip())
        if self.user_story.strip():
            parts.append(self.user_story.strip())
        parts.extend(item.strip() for item in self.acceptance_criteria)
        return "\n".join(parts)


@dataclass(frozen=True, slots=True)
class GraphEvidence:
    """Deterministic provenance identifiers grounding a GraphRAG assessment."""

    node_ids: tuple[str, ...] = ()
    edge_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_sorted_unique_ids(self.node_ids, "GraphEvidence.node_ids")
        _validate_sorted_unique_ids(self.edge_ids, "GraphEvidence.edge_ids")


@dataclass(frozen=True, slots=True)
class RetrievedGraphContext:
    """Bounded subgraph extracted from the local knowledge graph for LLM grounding."""

    seed_node_ids: tuple[str, ...] = ()
    nodes: tuple[GraphNode, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    evidence: GraphEvidence = GraphEvidence()
    truncated: bool = False

    def __post_init__(self) -> None:
        if len(self.seed_node_ids) > MAX_RETRIEVAL_SEEDS:
            msg = f"seed_node_ids count {len(self.seed_node_ids)} exceeds max {MAX_RETRIEVAL_SEEDS}"
            raise ValueError(msg)
        if len(self.nodes) > MAX_CONTEXT_NODES:
            msg = f"nodes count {len(self.nodes)} exceeds max {MAX_CONTEXT_NODES}"
            raise ValueError(msg)
        if len(self.edges) > MAX_CONTEXT_EDGES:
            msg = f"edges count {len(self.edges)} exceeds max {MAX_CONTEXT_EDGES}"
            raise ValueError(msg)

        node_ids = tuple(node.node_id for node in self.nodes)
        edge_ids = tuple(edge.edge_id for edge in self.edges)
        if node_ids != tuple(sorted(set(node_ids))):
            msg = "RetrievedGraphContext.nodes must be unique and sorted by node_id"
            raise ValueError(msg)
        if edge_ids != tuple(sorted(set(edge_ids))):
            msg = "RetrievedGraphContext.edges must be unique and sorted by edge_id"
            raise ValueError(msg)

        node_id_set = set(node_ids)
        for edge in self.edges:
            if edge.source_id not in node_id_set or edge.target_id not in node_id_set:
                msg = f"Edge '{edge.edge_id}' references node outside RetrievedGraphContext.nodes"
                raise ValueError(msg)

        if self.evidence.node_ids != node_ids or self.evidence.edge_ids != edge_ids:
            msg = "RetrievedGraphContext.evidence must match nodes and edges exactly"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class QualityScores:
    """Eight 1-5 quality scores where higher uniformly indicates better quality."""

    ambiguity_score: float
    completeness_score: float
    consistency_score: float
    correctness_score: float
    relevance_score: float
    traceability_score: float
    feasibility_score: float
    overall_score: float

    def __post_init__(self) -> None:
        score_fields = (
            ("ambiguity_score", self.ambiguity_score),
            ("completeness_score", self.completeness_score),
            ("consistency_score", self.consistency_score),
            ("correctness_score", self.correctness_score),
            ("relevance_score", self.relevance_score),
            ("traceability_score", self.traceability_score),
            ("feasibility_score", self.feasibility_score),
            ("overall_score", self.overall_score),
        )
        for name, value in score_fields:
            _validate_score(value, f"QualityScores.{name}")


@dataclass(frozen=True, slots=True)
class LlmAssessmentDraft:
    """Validated structured assessment draft returned by the LLM provider port."""

    scores: QualityScores
    rationale: str
    suggested_user_story: str
    suggested_acceptance_criteria: tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_assessment_prose(
            self.rationale,
            self.suggested_user_story,
            self.suggested_acceptance_criteria,
        )


@dataclass(frozen=True, slots=True)
class RequirementAssessment:
    """Final versioned requirement quality assessment with explicit graph provenance."""

    rag_enabled: bool
    graph_evidence: GraphEvidence
    scores: QualityScores
    rationale: str
    suggested_user_story: str
    suggested_acceptance_criteria: tuple[str, ...]
    schema_version: str = ASSESSMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.schema_version.strip():
            msg = "RequirementAssessment.schema_version must not be empty"
            raise ValueError(msg)
        if not self.rag_enabled and (self.graph_evidence.node_ids or self.graph_evidence.edge_ids):
            msg = "graph_evidence must be empty when rag_enabled is False"
            raise ValueError(msg)
        _validate_assessment_prose(
            self.rationale,
            self.suggested_user_story,
            self.suggested_acceptance_criteria,
        )
