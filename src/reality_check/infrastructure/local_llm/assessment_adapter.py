"""OpenAI-compatible LLM adapter (/v1/chat/completions) for requirement quality assessment."""

import json
import re

from reality_check.application.ports import AssessmentProviderError, AssessmentProviderErrorCode
from reality_check.domain.assessment import (
    LlmAssessmentDraft,
    QualityScores,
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
from reality_check.infrastructure.local_llm.client import (
    LocalLlmClient,
    LocalLlmClientError,
    LocalLlmTimeoutError,
    extract_chat_choice_content,
)

_SCORE_KEYS: tuple[str, ...] = (
    "ambiguity_score",
    "completeness_score",
    "consistency_score",
    "correctness_score",
    "relevance_score",
    "traceability_score",
    "feasibility_score",
    "overall_score",
)

ASSESSMENT_SYSTEM_PROMPT = (
    "You are a senior software requirements quality analyst for an e-commerce platform. "
    "Evaluate the submitted software requirement on eight dimensions using a 1 to 5 numeric scale "
    "(1 = lowest quality, 5 = highest quality; higher ALWAYS means better quality across all "
    "eight scores, including ambiguity_score where 5 = completely clear/unambiguous and 1 = "
    "severely ambiguous). "
    "When knowledge_graph_context is provided, ground your rationale and suggestions in those "
    "canonical domain entities, attributes, aliases, business rules, services, endpoints, schemas, "
    "and UI components; flag deprecated endpoints/services as feasibility or consistency risks, "
    "and treat unverified (verified=false) cross-layer links cautiously as inferred. "
    "When knowledge_graph_context is null or empty, assess the requirement on its own merits and "
    "note the lack of graph evidence when appropriate. "
    "Return ONLY valid JSON with these exact keys: "
    "ambiguity_score, completeness_score, consistency_score, correctness_score, relevance_score, "
    "traceability_score, feasibility_score, overall_score, rationale (non-empty string), "
    "suggested_user_story (non-empty string), suggested_acceptance_criteria (non-empty array of "
    "non-empty strings)."
)

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _serialize_node_for_prompt(node: GraphNode) -> dict[str, object]:
    base: dict[str, object] = {"id": node.node_id, "type": node.node_type.value}
    if isinstance(node, DomainEntity):
        base.update(
            {
                "canonical_name": node.canonical_name,
                "bounded_context": node.bounded_context,
                "description": node.description,
            }
        )
    elif isinstance(node, Attribute):
        base.update(
            {
                "entity": node.entity_canonical_name,
                "name": node.name,
                "data_type": node.data_type,
                "required": node.required,
                "description": node.description,
            }
        )
    elif isinstance(node, TermAlias):
        base.update({"term": node.term, "context": node.context, "source": node.source})
    elif isinstance(node, BusinessRule):
        base.update(
            {"rule_id": node.rule_id, "severity": node.severity.value, "text": node.description}
        )
    elif isinstance(node, StandardConcept):
        base.update(
            {
                "vocabulary": node.vocabulary,
                "type_name": node.type_name,
                "description": node.description,
            }
        )
    else:
        _append_technical_prompt_fields(base, node)
    return base


def _append_technical_prompt_fields(
    base: dict[str, object],
    node: Service | Endpoint | SchemaDTO | SchemaProperty | UIComponent,
) -> None:
    if isinstance(node, Service):
        base.update({"name": node.name, "version": node.version, "status": node.status.value})
    elif isinstance(node, Endpoint):
        base.update(
            {
                "service": node.service_name,
                "operation_id": node.operation_id,
                "method": node.method,
                "path": node.path,
                "status": node.status.value,
                "summary": node.summary,
            }
        )
    elif isinstance(node, SchemaDTO):
        base.update(
            {
                "service": node.service_name,
                "name": node.name,
                "schema_type": node.schema_type.value,
            }
        )
    elif isinstance(node, SchemaProperty):
        base.update(
            {
                "name": node.name,
                "type": node.prop_type,
                "required": node.required,
                "enum_values": list(node.enum_values),
            }
        )
    else:
        base.update(
            {
                "component_name": node.component_name,
                "library_path": node.library_path,
                "description": node.description,
            }
        )


def _serialize_edge_for_prompt(edge: GraphEdge) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": edge.edge_id,
        "type": edge.edge_type.value,
        "source": edge.source_id,
        "target": edge.target_id,
    }
    if edge.verified is not None:
        payload["verified"] = edge.verified
    if edge.confidence is not None:
        payload["confidence"] = edge.confidence
    if edge.relation_type:
        payload["relation_type"] = edge.relation_type
    if edge.cardinality:
        payload["cardinality"] = edge.cardinality
    if edge.status_code:
        payload["status_code"] = edge.status_code
    if edge.coverage is not None:
        payload["coverage"] = edge.coverage.value
    if edge.operation:
        payload["operation"] = edge.operation
    return payload


def _build_user_prompt(
    requirement: RequirementInput,
    graph_context: RetrievedGraphContext | None,
) -> str:
    context_obj: dict[str, object] | None = None
    if graph_context is not None:
        context_obj = {
            "seed_node_ids": list(graph_context.seed_node_ids),
            "truncated": graph_context.truncated,
            "nodes": [_serialize_node_for_prompt(node) for node in graph_context.nodes],
            "edges": [_serialize_edge_for_prompt(edge) for edge in graph_context.edges],
        }
    payload: dict[str, object] = {
        "requirement": {
            "description": requirement.description,
            "user_story": requirement.user_story,
            "acceptance_criteria": list(requirement.acceptance_criteria),
        },
        "knowledge_graph_context": context_obj,
    }
    return json.dumps(payload, sort_keys=True)


def _decode_json_object(content: str) -> dict[str, object]:
    fenced = _FENCE_RE.match(content)
    cleaned = fenced.group(1) if fenced is not None else content.strip()
    try:
        decoded: object = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        msg = f"Language model assessment output was not valid JSON: {exc}"
        raise AssessmentProviderError(
            AssessmentProviderErrorCode.LLM_INVALID_RESPONSE,
            msg,
        ) from exc
    if not isinstance(decoded, dict):
        msg = "Language model assessment output must be a JSON object."
        raise AssessmentProviderError(AssessmentProviderErrorCode.LLM_INVALID_RESPONSE, msg)
    return {str(k): v for k, v in decoded.items()}


def _parse_scores(data: dict[str, object]) -> QualityScores:
    values: dict[str, float] = {}
    for key in _SCORE_KEYS:
        raw = data.get(key)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            msg = f"Language model output missing numeric field '{key}'."
            raise AssessmentProviderError(AssessmentProviderErrorCode.LLM_INVALID_RESPONSE, msg)
        values[key] = float(raw)
    try:
        return QualityScores(
            ambiguity_score=values["ambiguity_score"],
            completeness_score=values["completeness_score"],
            consistency_score=values["consistency_score"],
            correctness_score=values["correctness_score"],
            relevance_score=values["relevance_score"],
            traceability_score=values["traceability_score"],
            feasibility_score=values["feasibility_score"],
            overall_score=values["overall_score"],
        )
    except ValueError as exc:
        msg = f"Language model returned out-of-range quality score: {exc}"
        raise AssessmentProviderError(
            AssessmentProviderErrorCode.LLM_INVALID_RESPONSE,
            msg,
        ) from exc


def _parse_draft(data: dict[str, object]) -> LlmAssessmentDraft:
    scores = _parse_scores(data)
    rationale = data.get("rationale")
    suggested_story = data.get("suggested_user_story")
    suggested_criteria = data.get("suggested_acceptance_criteria")
    if not isinstance(rationale, str) or not isinstance(suggested_story, str):
        msg = "Language model output must include string 'rationale' and 'suggested_user_story'."
        raise AssessmentProviderError(AssessmentProviderErrorCode.LLM_INVALID_RESPONSE, msg)
    if not isinstance(suggested_criteria, list) or not all(
        isinstance(item, str) for item in suggested_criteria
    ):
        msg = "Language model output 'suggested_acceptance_criteria' must be an array of strings."
        raise AssessmentProviderError(AssessmentProviderErrorCode.LLM_INVALID_RESPONSE, msg)
    cleaned_criteria = tuple(item.strip() for item in suggested_criteria)
    try:
        return LlmAssessmentDraft(
            scores=scores,
            rationale=rationale.strip(),
            suggested_user_story=suggested_story.strip(),
            suggested_acceptance_criteria=cleaned_criteria,
        )
    except ValueError as exc:
        msg = f"Language model output failed assessment validation: {exc}"
        raise AssessmentProviderError(
            AssessmentProviderErrorCode.LLM_INVALID_RESPONSE,
            msg,
        ) from exc


class OpenAICompatibleAssessmentAdapter:
    """Evaluates requirements via POST /v1/chat/completions with strict output validation."""

    def __init__(
        self,
        client: LocalLlmClient,
        model_name: str = "default",
    ) -> None:
        if not model_name.strip():
            msg = "model_name must not be empty"
            raise ValueError(msg)
        self._client = client
        self._model_name = model_name.strip()

    @property
    def model_name(self) -> str:
        return self._model_name

    def assess_requirement(
        self,
        requirement: RequirementInput,
        graph_context: RetrievedGraphContext | None,
    ) -> LlmAssessmentDraft:
        payload: dict[str, object] = {
            "model": self._model_name,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": ASSESSMENT_SYSTEM_PROMPT},
                {"role": "user", "content": _build_user_prompt(requirement, graph_context)},
            ],
        }
        try:
            response = self._client.post_json("/v1/chat/completions", payload)
            content = extract_chat_choice_content(response)
        except LocalLlmTimeoutError as exc:
            raise AssessmentProviderError(
                AssessmentProviderErrorCode.LLM_TIMEOUT,
                str(exc),
            ) from exc
        except LocalLlmClientError as exc:
            raise AssessmentProviderError(
                AssessmentProviderErrorCode.LLM_UNAVAILABLE,
                str(exc),
            ) from exc
        decoded = _decode_json_object(content)
        return _parse_draft(decoded)
