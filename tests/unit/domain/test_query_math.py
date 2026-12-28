"""Unit tests for deterministic cosine similarity and vector ranking."""

import math

import pytest

from reality_check.domain.enums import NodeType
from reality_check.domain.query import StoredEmbedding
from reality_check.domain.validation import cosine_similarity, rank_embeddings


def test_cosine_similarity_handles_identical_orthogonal_opposite_and_zero_vectors() -> None:
    assert math.isclose(cosine_similarity((1.0, 2.0), (2.0, 4.0)), 1.0)
    assert math.isclose(cosine_similarity((1.0, 0.0), (0.0, 1.0)), 0.0)
    assert math.isclose(cosine_similarity((1.0, 0.0), (-1.0, 0.0)), -1.0)
    assert math.isclose(cosine_similarity((3.0, 4.0), (4.0, 3.0)), 0.96)
    assert cosine_similarity((0.0, 0.0), (1.0, 2.0)) == 0.0
    assert cosine_similarity((1.0, 2.0), (0.0, 0.0)) == 0.0


def test_cosine_similarity_rejects_mismatched_empty_or_non_finite_vectors() -> None:
    with pytest.raises(ValueError, match="matching dimensions"):
        cosine_similarity((1.0, 2.0), (1.0,))
    with pytest.raises(ValueError, match="non-empty"):
        cosine_similarity((), ())
    with pytest.raises(ValueError, match="finite"):
        cosine_similarity((math.nan, 1.0), (1.0, 1.0))
    with pytest.raises(ValueError, match="finite"):
        cosine_similarity((1.0, 1.0), (math.inf, 1.0))


def test_rank_embeddings_deterministic_tie_break_min_score_and_dim_filter() -> None:
    stored = (
        StoredEmbedding("entity:B", NodeType.DOMAIN_ENTITY, "m", (1.0, 0.0)),
        StoredEmbedding("entity:A", NodeType.DOMAIN_ENTITY, "m", (1.0, 0.0)),
        StoredEmbedding("entity:ExactMin", NodeType.DOMAIN_ENTITY, "m", (0.5, math.sqrt(0.75))),
        StoredEmbedding("entity:Low", NodeType.DOMAIN_ENTITY, "m", (0.0, 1.0)),
        StoredEmbedding("entity:WrongDim", NodeType.DOMAIN_ENTITY, "m", (1.0, 0.0, 0.0)),
    )
    matches = rank_embeddings((1.0, 0.0), stored, top_k=3, min_score=0.5)
    assert [m.node_id for m in matches] == ["entity:A", "entity:B", "entity:ExactMin"]
    assert all(m.node_type is NodeType.DOMAIN_ENTITY for m in matches)
    assert math.isclose(matches[0].score, 1.0)
    assert math.isclose(matches[2].score, 0.5)
    assert len(rank_embeddings((1.0, 0.0), stored, top_k=2, min_score=0.5)) == 2
