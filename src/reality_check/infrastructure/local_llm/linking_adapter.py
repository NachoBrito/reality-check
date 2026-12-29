"""Opt-in OpenAI-compatible Stage 2 linking adapter (/v1/chat/completions) for llama.cpp."""

import json
import math

from reality_check.application.ports import LinkingContext
from reality_check.domain.edges import CandidateLink
from reality_check.domain.enums import STAGE2_ALLOWED_EDGE_TYPES, CoverageLevel, EdgeType
from reality_check.infrastructure.local_llm.client import LocalLlmClient, LocalLlmClientError

SYSTEM_PROMPT = (
    "You propose cross-layer links between unmapped technical artifacts and canonical "
    "e-commerce domain concepts using ONLY exact node_id strings from the provided JSON. "
    "Allowed edge_type pairings (source_id -> target_id): "
    "IMPLEMENTS: unmapped_dtos (dto:...) -> domain_entities (entity:...), requires coverage "
    "('full' or 'partial'); "
    "MAPS_TO: unmapped_properties (prop:...) -> attributes (attr:...) ONLY, never entity:...; "
    "READS or WRITES: unmapped_endpoints (endpoint:...) -> domain_entities (entity:...), "
    "requires operation; "
    "RENDERS: unmapped_ui_components (ui:...) -> domain_entities (entity:...). "
    "Omit unrelated or weak artifacts; return an empty list if no valid match exists. "
    'Return ONLY JSON: {"candidates": [{"edge_type": "IMPLEMENTS|MAPS_TO|READS|WRITES|RENDERS", '
    '"source_id": "...", "target_id": "...", "confidence": 0.0-1.0, '
    '"coverage": "full|partial", "operation": "..."}]}.'
)


def _serialize_context(context: LinkingContext, max_items: int) -> str:
    limit = min(max_items, context.max_items)
    payload = {
        "domain_entities": [
            {
                "node_id": e.node_id,
                "canonical_name": e.canonical_name,
                "bounded_context": e.bounded_context,
                "description": e.description,
            }
            for e in context.domain_entities[:limit]
        ],
        "attributes": [
            {
                "node_id": a.node_id,
                "entity": a.entity_canonical_name,
                "name": a.name,
                "data_type": a.data_type,
            }
            for a in context.attributes[:limit]
        ],
        "unmapped_dtos": [
            {"node_id": d.node_id, "name": d.name, "schema_type": d.schema_type.value}
            for d in context.unmapped_dtos[:limit]
        ],
        "unmapped_properties": [
            {"node_id": p.node_id, "schema_dto_id": p.schema_dto_id, "name": p.name}
            for p in context.unmapped_properties[:limit]
        ],
        "unmapped_endpoints": [
            {
                "node_id": ep.node_id,
                "method": ep.method,
                "path": ep.path,
                "summary": ep.summary,
            }
            for ep in context.unmapped_endpoints[:limit]
        ],
        "unmapped_ui_components": [
            {"node_id": u.node_id, "component_name": u.component_name, "description": u.description}
            for u in context.unmapped_ui_components[:limit]
        ],
    }
    return json.dumps(payload, sort_keys=True)


def _parse_edge_type_and_confidence(
    raw_item: dict[object, object],
) -> tuple[EdgeType, str, str, float] | None:
    et_raw = raw_item.get("edge_type")
    src = raw_item.get("source_id")
    tgt = raw_item.get("target_id")
    conf = raw_item.get("confidence")
    if (
        not isinstance(et_raw, str)
        or not isinstance(src, str)
        or not isinstance(tgt, str)
        or isinstance(conf, bool)
        or not isinstance(conf, (int, float))
    ):
        return None
    try:
        edge_type = EdgeType(et_raw.strip().upper())
    except ValueError:
        return None
    confidence = float(conf)
    if (
        edge_type not in STAGE2_ALLOWED_EDGE_TYPES
        or not math.isfinite(confidence)
        or not (0.0 <= confidence <= 1.0)
    ):
        return None
    return edge_type, src.strip(), tgt.strip(), confidence


def _parse_single_candidate(raw_item: object) -> CandidateLink | None:
    if not isinstance(raw_item, dict):
        return None
    parsed = _parse_edge_type_and_confidence(raw_item)
    if parsed is None:
        return None
    edge_type, source_id, target_id, confidence = parsed

    coverage: CoverageLevel | None = None
    if edge_type is EdgeType.IMPLEMENTS:
        cov_raw = str(raw_item.get("coverage", "partial")).strip().lower()
        coverage = CoverageLevel.FULL if cov_raw == "full" else CoverageLevel.PARTIAL

    operation = ""
    if edge_type in {EdgeType.READS, EdgeType.WRITES}:
        op_raw = raw_item.get("operation")
        operation = op_raw.strip() if isinstance(op_raw, str) and op_raw.strip() else "inferred"

    try:
        return CandidateLink(
            edge_type=edge_type,
            source_id=source_id,
            target_id=target_id,
            confidence=confidence,
            coverage=coverage,
            operation=operation,
        )
    except ValueError:
        return None


def _extract_choice_content(response: dict[str, object]) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        msg = "Local /v1/chat/completions response missing non-empty 'choices' list."
        raise LocalLlmClientError(msg)
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        msg = "Local /v1/chat/completions response missing 'choices[0].message.content' string."
        raise LocalLlmClientError(msg)
    return content


class OpenAICompatibleLinkInferenceAdapter:
    """Proposes bounded Stage 2 unverified links via POST /v1/chat/completions."""

    def __init__(
        self,
        client: LocalLlmClient,
        model_name: str = "default",
        max_items_per_batch: int = 50,
    ) -> None:
        if not model_name.strip():
            msg = "model_name must not be empty"
            raise ValueError(msg)
        if max_items_per_batch <= 0:
            msg = "max_items_per_batch must be positive"
            raise ValueError(msg)
        self._client = client
        self._model_name = model_name.strip()
        self._max_items = max_items_per_batch

    @property
    def model_name(self) -> str:
        return self._model_name

    def propose_links(self, context: LinkingContext) -> tuple[CandidateLink, ...]:
        response = self._client.post_json(
            "/v1/chat/completions",
            {
                "model": self._model_name,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _serialize_context(context, self._max_items)},
                ],
            },
        )
        content = _extract_choice_content(response)
        try:
            decoded: object = json.loads(content)
        except json.JSONDecodeError as exc:
            msg = f"Local Stage 2 output was not valid JSON: {exc}"
            raise LocalLlmClientError(msg) from exc

        if not isinstance(decoded, dict) or not isinstance(decoded.get("candidates"), list):
            msg = "Local Stage 2 JSON must contain a 'candidates' list."
            raise LocalLlmClientError(msg)

        accepted: list[CandidateLink] = []
        for raw_item in decoded["candidates"]:
            candidate = _parse_single_candidate(raw_item)
            if candidate is not None:
                accepted.append(candidate)
        return tuple(accepted)
