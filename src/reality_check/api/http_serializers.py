"""Strict boundary JSON parsers and v1.0 serializers for the GraphRAG REST API."""

import json
import urllib.parse

from reality_check.domain.assessment import RequirementAssessment, RequirementInput
from reality_check.domain.snapshot import KnowledgeGraphSnapshot, SnapshotPropertyValue

MAX_REQUEST_BODY_BYTES = 65_536

_TRUE_VALUES: frozenset[str] = frozenset({"true", "1"})
_FALSE_VALUES: frozenset[str] = frozenset({"false", "0"})


class HttpRequestError(ValueError):
    """Structured HTTP client validation error mapped directly to 4xx responses."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def parse_use_rag_query(query_string: str) -> bool:
    """Parse optional ?use_rag boolean query parameter (defaults to True)."""
    if not query_string:
        return True
    parsed = urllib.parse.parse_qs(query_string, keep_blank_values=True)
    values = parsed.get("use_rag")
    if values is None:
        return True
    if len(values) != 1:
        msg = "Query parameter 'use_rag' must be provided at most once."
        raise HttpRequestError(400, "INVALID_REQUEST", msg)
    raw = values[0].strip().casefold()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    msg = f"Invalid value '{values[0]}' for query parameter 'use_rag'; expected true or false."
    raise HttpRequestError(400, "INVALID_REQUEST", msg)


def _normalize_optional_string(data: dict[str, object], field: str) -> str:
    raw = data.get(field)
    if raw is None:
        return ""
    if not isinstance(raw, str):
        msg = f"Field '{field}' must be a string."
        raise HttpRequestError(422, "VALIDATION_ERROR", msg)
    return raw.strip()


def _normalize_acceptance_criteria(data: dict[str, object]) -> tuple[str, ...]:
    raw = data.get("acceptance_criteria")
    if raw is None:
        return ()
    if isinstance(raw, str):
        lines = [line.strip().lstrip("-*•").strip() for line in raw.splitlines()]
        return tuple(line for line in lines if line)
    if isinstance(raw, list):
        items: list[str] = []
        for idx, entry in enumerate(raw):
            if not isinstance(entry, str):
                msg = f"Field 'acceptance_criteria[{idx}]' must be a string."
                raise HttpRequestError(422, "VALIDATION_ERROR", msg)
            stripped = entry.strip()
            if stripped:
                items.append(stripped)
        return tuple(items)
    msg = "Field 'acceptance_criteria' must be a string or an array of strings."
    raise HttpRequestError(422, "VALIDATION_ERROR", msg)


def parse_requirement_request(
    raw_body: bytes,
    max_bytes: int = MAX_REQUEST_BODY_BYTES,
) -> RequirementInput:
    """Validate raw HTTP JSON body bytes into a domain RequirementInput."""
    if len(raw_body) > max_bytes:
        msg = f"Request body exceeds maximum size of {max_bytes} bytes."
        raise HttpRequestError(413, "PAYLOAD_TOO_LARGE", msg)
    try:
        decoded: object = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"Request body must be valid UTF-8 JSON: {exc}"
        raise HttpRequestError(400, "INVALID_REQUEST", msg) from exc

    if not isinstance(decoded, dict):
        msg = "Request body must be a JSON object."
        raise HttpRequestError(400, "INVALID_REQUEST", msg)

    obj = {str(k): v for k, v in decoded.items()}
    description = _normalize_optional_string(obj, "description")
    user_story = _normalize_optional_string(obj, "user_story")
    acceptance_criteria = _normalize_acceptance_criteria(obj)
    try:
        return RequirementInput(
            description=description,
            user_story=user_story,
            acceptance_criteria=acceptance_criteria,
        )
    except ValueError as exc:
        raise HttpRequestError(422, "VALIDATION_ERROR", str(exc)) from exc


def assessment_to_dict(assessment: RequirementAssessment) -> dict[str, object]:
    """Serialize RequirementAssessment to the v1.0 REST response contract."""
    return {
        "schema_version": assessment.schema_version,
        "rag_enabled": assessment.rag_enabled,
        "graph_evidence": {
            "node_ids": list(assessment.graph_evidence.node_ids),
            "edge_ids": list(assessment.graph_evidence.edge_ids),
        },
        "ambiguity_score": assessment.scores.ambiguity_score,
        "completeness_score": assessment.scores.completeness_score,
        "consistency_score": assessment.scores.consistency_score,
        "correctness_score": assessment.scores.correctness_score,
        "relevance_score": assessment.scores.relevance_score,
        "traceability_score": assessment.scores.traceability_score,
        "feasibility_score": assessment.scores.feasibility_score,
        "overall_score": assessment.scores.overall_score,
        "rationale": assessment.rationale,
        "suggested_user_story": assessment.suggested_user_story,
        "suggested_acceptance_criteria": list(assessment.suggested_acceptance_criteria),
    }


def _serialize_property_value(value: SnapshotPropertyValue) -> object:
    if isinstance(value, tuple):
        return list(value)
    return value


def snapshot_to_dict(snapshot: KnowledgeGraphSnapshot) -> dict[str, object]:
    """Serialize KnowledgeGraphSnapshot to the v1.0 GET /api/knowledge-graph contract."""
    return {
        "schema_version": snapshot.schema_version,
        "summary": {
            "total_nodes": snapshot.summary.total_nodes,
            "total_edges": snapshot.summary.total_edges,
            "nodes_by_type": {nt.value: count for nt, count in snapshot.summary.nodes_by_type},
            "edges_by_type": {et.value: count for et, count in snapshot.summary.edges_by_type},
            "nodes_by_plane": {
                "domain": snapshot.summary.nodes_by_plane.domain,
                "technical": snapshot.summary.nodes_by_plane.technical,
            },
            "cross_layer_edges": {
                "verified": snapshot.summary.cross_layer_edges.verified,
                "unverified": snapshot.summary.cross_layer_edges.unverified,
            },
        },
        "nodes": [
            {
                "id": node.id,
                "node_type": node.node_type.value,
                "plane": node.plane.value,
                "label": node.label,
                "has_embedding": node.has_embedding,
                "status": node.status.value if node.status is not None else None,
                "properties": {k: _serialize_property_value(v) for k, v in node.properties},
            }
            for node in snapshot.nodes
        ],
        "edges": [
            {
                "id": edge.id,
                "edge_type": edge.edge_type.value,
                "source": edge.source,
                "target": edge.target,
                "verified": edge.verified,
                "confidence": edge.confidence,
                "properties": dict(edge.properties),
            }
            for edge in snapshot.edges
        ],
    }


def error_to_dict(code: str, message: str, request_id: str) -> dict[str, object]:
    """Serialize structured API error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        }
    }
