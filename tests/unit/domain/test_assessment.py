"""Offline unit tests for immutable requirement assessment domain value objects."""

import math

import pytest

from reality_check.domain.assessment import (
    ASSESSMENT_SCHEMA_VERSION,
    MAX_CONTEXT_EDGES,
    MAX_CONTEXT_NODES,
    MAX_QUALITY_SCORE,
    MAX_REQUIREMENT_TEXT_CHARS,
    MAX_RETRIEVAL_SEEDS,
    MIN_QUALITY_SCORE,
    GraphEvidence,
    LlmAssessmentDraft,
    QualityScores,
    RequirementAssessment,
    RequirementInput,
    RetrievedGraphContext,
)
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import EdgeType
from reality_check.domain.nodes import DomainEntity, make_domain_entity_id


def _valid_scores(score: float = 4.0) -> QualityScores:
    return QualityScores(
        ambiguity_score=score,
        completeness_score=score,
        consistency_score=score,
        correctness_score=score,
        relevance_score=score,
        traceability_score=score,
        feasibility_score=score,
        overall_score=score,
    )


def test_requirement_input_validation_and_combined_text() -> None:
    req = RequirementInput(
        description="  Allow basket removal  ",
        user_story="  As a buyer, remove item  ",
        acceptance_criteria=("Given basket", "Then updated"),
    )
    assert req.combined_text() == (
        "Allow basket removal\nAs a buyer, remove item\nGiven basket\nThen updated"
    )

    # Single-field inputs are valid
    assert RequirementInput(description="Only description").combined_text() == "Only description"
    assert RequirementInput(user_story="Only story").combined_text() == "Only story"
    assert RequirementInput(acceptance_criteria=("Only AC",)).combined_text() == "Only AC"

    # Empty / whitespace-only inputs fail
    with pytest.raises(ValueError, match="At least one"):
        RequirementInput(description="   ", user_story="", acceptance_criteria=())
    with pytest.raises(ValueError, match="empty items"):
        RequirementInput(description="ok", acceptance_criteria=("valid", "  "))

    # Boundary length check
    exact = RequirementInput(description="a" * MAX_REQUIREMENT_TEXT_CHARS)
    assert len(exact.description) == MAX_REQUIREMENT_TEXT_CHARS
    with pytest.raises(ValueError, match="exceeds max"):
        RequirementInput(description="a" * (MAX_REQUIREMENT_TEXT_CHARS + 1))


def test_quality_scores_strict_1_to_5_bounds() -> None:
    low = _valid_scores(MIN_QUALITY_SCORE)
    high = _valid_scores(MAX_QUALITY_SCORE)
    assert low.ambiguity_score == 1.0
    assert high.overall_score == 5.0

    for bad in (0.99, 5.01, 0.0, -1.0, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="finite number"):
            _valid_scores(bad)

    all_fields = (
        "ambiguity_score",
        "completeness_score",
        "consistency_score",
        "correctness_score",
        "relevance_score",
        "traceability_score",
        "feasibility_score",
        "overall_score",
    )
    for field in all_fields:
        kwargs = {name: 3.0 for name in all_fields}
        kwargs[field] = 0.5
        with pytest.raises(ValueError, match=rf"QualityScores\.{field}"):
            QualityScores(**kwargs)

    with pytest.raises(ValueError, match="finite number"):
        QualityScores(
            ambiguity_score=True,
            completeness_score=3.0,
            consistency_score=3.0,
            correctness_score=3.0,
            relevance_score=3.0,
            traceability_score=3.0,
            feasibility_score=3.0,
            overall_score=3.0,
        )


def test_graph_evidence_and_retrieved_context_invariants() -> None:
    ev = GraphEvidence(node_ids=("a", "b"), edge_ids=("e1", "e2"))
    assert ev.node_ids == ("a", "b")

    with pytest.raises(ValueError, match=r"GraphEvidence\.node_ids.*empty"):
        GraphEvidence(node_ids=("  ",))
    with pytest.raises(ValueError, match=r"GraphEvidence\.node_ids.*sorted ascending"):
        GraphEvidence(node_ids=("b", "a"))
    with pytest.raises(ValueError, match=r"GraphEvidence\.node_ids.*sorted ascending"):
        GraphEvidence(node_ids=("a", "a"))
    with pytest.raises(ValueError, match=r"GraphEvidence\.edge_ids.*empty"):
        GraphEvidence(edge_ids=("  ",))
    with pytest.raises(ValueError, match=r"GraphEvidence\.edge_ids.*sorted ascending"):
        GraphEvidence(edge_ids=("e2", "e1"))
    with pytest.raises(ValueError, match=r"GraphEvidence\.edge_ids.*sorted ascending"):
        GraphEvidence(edge_ids=("e1", "e1"))

    p1 = DomainEntity(make_domain_entity_id("Cart"), "c1", "Cart", "Cart", "Checkout")
    p2 = DomainEntity(make_domain_entity_id("Product"), "p1", "Product", "Prod", "Catalog")
    edge = GraphEdge(
        make_edge_id(EdgeType.RELATES_TO, p1.node_id, p2.node_id),
        EdgeType.RELATES_TO,
        p1.node_id,
        p2.node_id,
        relation_type="contains",
        cardinality="1..*",
    )
    ctx = RetrievedGraphContext(
        seed_node_ids=(p1.node_id,),
        nodes=(p1, p2),
        edges=(edge,),
        evidence=GraphEvidence(node_ids=(p1.node_id, p2.node_id), edge_ids=(edge.edge_id,)),
    )
    assert ctx.truncated is False

    # Unsorted nodes and unsorted edges rejected
    with pytest.raises(ValueError, match="sorted by node_id"):
        RetrievedGraphContext(
            nodes=(p2, p1),
            evidence=GraphEvidence(node_ids=(p1.node_id, p2.node_id)),
        )
    edge2 = GraphEdge(
        make_edge_id(EdgeType.RELATES_TO, p2.node_id, p1.node_id),
        EdgeType.RELATES_TO,
        p2.node_id,
        p1.node_id,
        relation_type="in",
        cardinality="1..1",
    )
    with pytest.raises(ValueError, match="sorted by edge_id"):
        RetrievedGraphContext(
            nodes=(p1, p2),
            edges=(edge2, edge),
            evidence=GraphEvidence(
                node_ids=(p1.node_id, p2.node_id),
                edge_ids=(edge.edge_id, edge2.edge_id),
            ),
        )

    # Edge referencing missing target or missing source rejected
    with pytest.raises(ValueError, match="outside RetrievedGraphContext"):
        RetrievedGraphContext(
            nodes=(p1,),
            edges=(edge,),
            evidence=GraphEvidence(node_ids=(p1.node_id,), edge_ids=(edge.edge_id,)),
        )
    with pytest.raises(ValueError, match="outside RetrievedGraphContext"):
        RetrievedGraphContext(
            nodes=(p2,),
            edges=(edge,),
            evidence=GraphEvidence(node_ids=(p2.node_id,), edge_ids=(edge.edge_id,)),
        )

    # Evidence node_ids and edge_ids mismatch rejected
    with pytest.raises(ValueError, match="evidence must match"):
        RetrievedGraphContext(nodes=(p1,), evidence=GraphEvidence())
    with pytest.raises(ValueError, match="evidence must match"):
        RetrievedGraphContext(
            nodes=(p1, p2),
            edges=(edge,),
            evidence=GraphEvidence(node_ids=(p1.node_id, p2.node_id), edge_ids=()),
        )

    # Exact max seed/node/edge boundaries accepted; +1 rejected
    assert (
        len(
            RetrievedGraphContext(
                seed_node_ids=tuple(f"s{i}" for i in range(MAX_RETRIEVAL_SEEDS))
            ).seed_node_ids
        )
        == MAX_RETRIEVAL_SEEDS
    )
    with pytest.raises(ValueError, match="seed_node_ids"):
        RetrievedGraphContext(seed_node_ids=tuple(f"s{i}" for i in range(MAX_RETRIEVAL_SEEDS + 1)))

    max_nodes = tuple(
        DomainEntity(f"entity:E{i:03d}", f"e{i}", f"E{i:03d}", "d", "C")
        for i in range(MAX_CONTEXT_NODES)
    )
    assert (
        len(
            RetrievedGraphContext(
                nodes=max_nodes,
                evidence=GraphEvidence(node_ids=tuple(n.node_id for n in max_nodes)),
            ).nodes
        )
        == MAX_CONTEXT_NODES
    )
    too_many_nodes = (
        *max_nodes,
        DomainEntity("entity:E999", "e999", "E999", "d", "C"),
    )
    with pytest.raises(ValueError, match="nodes count"):
        RetrievedGraphContext(
            nodes=too_many_nodes,
            evidence=GraphEvidence(node_ids=tuple(n.node_id for n in too_many_nodes)),
        )

    max_edges = tuple(
        GraphEdge(
            make_edge_id(EdgeType.RELATES_TO, p1.node_id, p2.node_id, f"r{i:03d}"),
            EdgeType.RELATES_TO,
            p1.node_id,
            p2.node_id,
            discriminator=f"r{i:03d}",
            relation_type="rel",
            cardinality="1..1",
        )
        for i in range(MAX_CONTEXT_EDGES)
    )
    assert (
        len(
            RetrievedGraphContext(
                nodes=(p1, p2),
                edges=max_edges,
                evidence=GraphEvidence(
                    node_ids=(p1.node_id, p2.node_id),
                    edge_ids=tuple(e.edge_id for e in max_edges),
                ),
            ).edges
        )
        == MAX_CONTEXT_EDGES
    )
    too_many_edges = (
        *max_edges,
        GraphEdge(
            make_edge_id(EdgeType.RELATES_TO, p1.node_id, p2.node_id, "r999"),
            EdgeType.RELATES_TO,
            p1.node_id,
            p2.node_id,
            discriminator="r999",
            relation_type="rel",
            cardinality="1..1",
        ),
    )
    with pytest.raises(ValueError, match="edges count"):
        RetrievedGraphContext(
            nodes=(p1, p2),
            edges=too_many_edges,
            evidence=GraphEvidence(
                node_ids=(p1.node_id, p2.node_id),
                edge_ids=tuple(e.edge_id for e in too_many_edges),
            ),
        )


def test_llm_draft_and_requirement_assessment_invariants() -> None:
    scores = _valid_scores(4.0)
    draft = LlmAssessmentDraft(
        scores=scores,
        rationale="Clear rationale",
        suggested_user_story="As a Customer, ...",
        suggested_acceptance_criteria=("Given X, When Y, Then Z",),
    )
    assert draft.rationale == "Clear rationale"

    with pytest.raises(ValueError, match="rationale"):
        LlmAssessmentDraft(scores, "  ", "story", ("ac",))
    with pytest.raises(ValueError, match="suggested_user_story"):
        LlmAssessmentDraft(scores, "ok", "  ", ("ac",))
    with pytest.raises(ValueError, match="suggested_acceptance_criteria"):
        LlmAssessmentDraft(scores, "ok", "story", ())
    with pytest.raises(ValueError, match="suggested_acceptance_criteria"):
        LlmAssessmentDraft(scores, "ok", "story", ("valid", " "))

    assessment = RequirementAssessment(
        rag_enabled=True,
        graph_evidence=GraphEvidence(node_ids=("entity:Cart",)),
        scores=scores,
        rationale="Grounded",
        suggested_user_story="Story",
        suggested_acceptance_criteria=("AC1",),
    )
    assert assessment.schema_version == ASSESSMENT_SCHEMA_VERSION

    with pytest.raises(ValueError, match="schema_version"):
        RequirementAssessment(
            rag_enabled=False,
            graph_evidence=GraphEvidence(),
            scores=scores,
            rationale="Ok",
            suggested_user_story="Story",
            suggested_acceptance_criteria=("AC1",),
            schema_version=" ",
        )

    with pytest.raises(ValueError, match="must be empty when rag_enabled is False"):
        RequirementAssessment(
            rag_enabled=False,
            graph_evidence=GraphEvidence(node_ids=("entity:Cart",)),
            scores=scores,
            rationale="Ok",
            suggested_user_story="Story",
            suggested_acceptance_criteria=("AC1",),
        )
    with pytest.raises(ValueError, match="must be empty when rag_enabled is False"):
        RequirementAssessment(
            rag_enabled=False,
            graph_evidence=GraphEvidence(edge_ids=("edge:1",)),
            scores=scores,
            rationale="Ok",
            suggested_user_story="Story",
            suggested_acceptance_criteria=("AC1",),
        )
