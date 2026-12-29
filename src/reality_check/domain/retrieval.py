"""Pure deterministic lexical/alias seed ranking and bounded subgraph assembly."""

import re

from reality_check.domain.assessment import (
    MAX_CONTEXT_EDGES,
    MAX_CONTEXT_NODES,
    MAX_RETRIEVAL_SEEDS,
    GraphEvidence,
    RequirementInput,
    RetrievedGraphContext,
)
from reality_check.domain.edges import GraphEdge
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

STOP_WORDS: frozenset[str] = frozenset(
    {
        "able",
        "all",
        "also",
        "and",
        "any",
        "are",
        "can",
        "for",
        "from",
        "given",
        "have",
        "into",
        "its",
        "must",
        "not",
        "only",
        "our",
        "should",
        "that",
        "the",
        "their",
        "then",
        "they",
        "this",
        "want",
        "when",
        "will",
        "with",
    }
)

_HIGH_PRIORITY_EXACT_SCORE = 10.0
_STANDARD_EXACT_SCORE = 6.0
_MAX_PRIMARY_TOKEN_SCORE = 4.0
_SECONDARY_TOKEN_WEIGHT = 0.5
_MAX_SECONDARY_TOKEN_SCORE = 4.0
_MIN_TOKEN_LENGTH = 2


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.casefold().split())


def extract_search_tokens(text: str) -> frozenset[str]:
    """Extract normalized alphanumeric tokens, splitting camelCase and snake_case."""
    split_camel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    raw_tokens = re.findall(r"[a-z0-9]+", split_camel.casefold())
    return frozenset(
        tok for tok in raw_tokens if len(tok) >= _MIN_TOKEN_LENGTH and tok not in STOP_WORDS
    )


def _contains_phrase(normalized_text: str, phrase: str) -> bool:
    norm_phrase = _normalize_whitespace(phrase)
    if not norm_phrase:
        return False
    pattern = rf"(?<![a-z0-9]){re.escape(norm_phrase)}(?![a-z0-9])"
    return re.search(pattern, normalized_text) is not None


def _node_search_profile(node: GraphNode) -> tuple[str, str, float, int]:
    """Return (primary_phrase, secondary_text, exact_match_weight, type_priority)."""
    if isinstance(node, TermAlias):
        return node.term, f"{node.context} {node.source}", _HIGH_PRIORITY_EXACT_SCORE, 0
    if isinstance(node, DomainEntity):
        return (
            node.canonical_name,
            f"{node.bounded_context} {node.description}",
            _HIGH_PRIORITY_EXACT_SCORE,
            1,
        )
    if isinstance(node, Attribute):
        return (
            node.name,
            f"{node.entity_canonical_name} {node.description}",
            _STANDARD_EXACT_SCORE,
            2,
        )
    if isinstance(node, BusinessRule):
        return node.rule_id, node.description, _STANDARD_EXACT_SCORE, 3
    if isinstance(node, UIComponent):
        return (
            node.component_name,
            f"{node.library_path} {node.description}",
            _STANDARD_EXACT_SCORE,
            4,
        )
    return _technical_search_profile(node)


def _technical_search_profile(
    node: Endpoint | Service | StandardConcept | SchemaDTO | SchemaProperty,
) -> tuple[str, str, float, int]:
    if isinstance(node, Endpoint):
        return (
            node.operation_id,
            f"{node.path} {node.summary} {node.description}",
            _STANDARD_EXACT_SCORE,
            5,
        )
    if isinstance(node, Service):
        return node.name, node.owner_team, _STANDARD_EXACT_SCORE, 6
    if isinstance(node, StandardConcept):
        return node.type_name, f"{node.vocabulary} {node.description}", _STANDARD_EXACT_SCORE, 7
    if isinstance(node, SchemaDTO):
        return node.name, node.service_name, _STANDARD_EXACT_SCORE, 8
    return node.name, "", _STANDARD_EXACT_SCORE, 9


def _score_node(
    normalized_req: str,
    req_tokens: frozenset[str],
    node: GraphNode,
) -> tuple[float, int]:
    primary, secondary, exact_weight, priority = _node_search_profile(node)
    score = 0.0
    if _contains_phrase(normalized_req, primary):
        score += exact_weight

    primary_tokens = extract_search_tokens(primary)
    if primary_tokens:
        overlap = len(req_tokens & primary_tokens)
        if overlap:
            score += _MAX_PRIMARY_TOKEN_SCORE * (overlap / len(primary_tokens))

    secondary_tokens = extract_search_tokens(secondary)
    if secondary_tokens:
        sec_overlap = len(req_tokens & secondary_tokens)
        if sec_overlap:
            score += min(_MAX_SECONDARY_TOKEN_SCORE, sec_overlap * _SECONDARY_TOKEN_WEIGHT)
    return score, priority


def rank_lexical_query(
    query_text: str,
    nodes: tuple[GraphNode, ...],
    max_results: int = MAX_RETRIEVAL_SEEDS,
) -> tuple[tuple[str, float], ...]:
    """Deterministically rank matching node IDs and scores for a free-text query."""
    if max_results <= 0 or not nodes or not query_text.strip():
        return ()
    normalized_req = _normalize_whitespace(query_text)
    req_tokens = extract_search_tokens(query_text)

    scored: list[tuple[float, int, str]] = []
    for node in nodes:
        score, priority = _score_node(normalized_req, req_tokens, node)
        if score > 0.0:
            scored.append((score, priority, node.node_id))

    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    return tuple((node_id, score) for score, _, node_id in scored[:max_results])


def rank_lexical_seeds(
    requirement: RequirementInput,
    nodes: tuple[GraphNode, ...],
    max_seeds: int = MAX_RETRIEVAL_SEEDS,
) -> tuple[str, ...]:
    """Deterministically rank top matching seed node IDs from a requirement."""
    ranked = rank_lexical_query(requirement.combined_text(), nodes, max_results=max_seeds)
    return tuple(node_id for node_id, _ in ranked)


def merge_seed_ids(
    lexical_ids: tuple[str, ...],
    vector_ids: tuple[str, ...],
    max_seeds: int = MAX_RETRIEVAL_SEEDS,
) -> tuple[str, ...]:
    """Deterministically combine lexical and vector seed IDs preserving lexical priority."""
    if max_seeds <= 0:
        return ()
    merged: list[str] = []
    seen: set[str] = set()
    for candidate in (*lexical_ids, *vector_ids):
        if candidate not in seen:
            seen.add(candidate)
            merged.append(candidate)
            if len(merged) >= max_seeds:
                break
    return tuple(merged)


def bound_subgraph(
    seed_ids: tuple[str, ...],
    nodes: tuple[GraphNode, ...],
    edges: tuple[GraphEdge, ...],
    max_nodes: int = MAX_CONTEXT_NODES,
    max_edges: int = MAX_CONTEXT_EDGES,
) -> RetrievedGraphContext:
    """Cap a traversed subgraph deterministically while preserving matched seeds first."""
    node_map = {node.node_id: node for node in nodes}
    ordered_seed_ids = tuple(nid for nid in seed_ids if nid in node_map)[:MAX_RETRIEVAL_SEEDS]
    seed_set = set(ordered_seed_ids)

    non_seed_ids = sorted(nid for nid in node_map if nid not in seed_set)
    kept_ids = list(ordered_seed_ids[:max_nodes])
    remaining_slots = max(0, max_nodes - len(kept_ids))
    kept_ids.extend(non_seed_ids[:remaining_slots])

    nodes_truncated = len(node_map) > len(kept_ids)
    kept_set = set(kept_ids)
    kept_nodes = tuple(node_map[nid] for nid in sorted(kept_set))

    eligible_edges = sorted(
        (
            edge
            for edge in {e.edge_id: e for e in edges}.values()
            if edge.source_id in kept_set and edge.target_id in kept_set
        ),
        key=lambda edge: edge.edge_id,
    )
    edges_truncated = len(eligible_edges) > max_edges
    kept_edges = tuple(eligible_edges[:max_edges])

    evidence = GraphEvidence(
        node_ids=tuple(node.node_id for node in kept_nodes),
        edge_ids=tuple(edge.edge_id for edge in kept_edges),
    )
    return RetrievedGraphContext(
        seed_node_ids=ordered_seed_ids,
        nodes=kept_nodes,
        edges=kept_edges,
        evidence=evidence,
        truncated=nodes_truncated or edges_truncated,
    )
