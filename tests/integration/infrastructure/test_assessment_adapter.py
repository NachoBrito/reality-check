"""Offline integration tests for OpenAICompatibleAssessmentAdapter via mocked HTTP transport."""

import json

import pytest

from reality_check.application.ports import AssessmentProviderError, AssessmentProviderErrorCode
from reality_check.domain.assessment import GraphEvidence, RequirementInput, RetrievedGraphContext
from reality_check.domain.edges import GraphEdge, make_edge_id
from reality_check.domain.enums import EdgeType, LifecycleStatus
from reality_check.domain.nodes import (
    DomainEntity,
    Endpoint,
    make_domain_entity_id,
    make_endpoint_id,
)
from reality_check.infrastructure.local_llm.assessment_adapter import (
    OpenAICompatibleAssessmentAdapter,
)
from reality_check.infrastructure.local_llm.client import (
    LocalLlmClient,
    LocalLlmClientError,
    LocalLlmTimeoutError,
)


def _valid_llm_json() -> dict[str, object]:
    return {
        "ambiguity_score": 4,
        "completeness_score": 3.5,
        "consistency_score": 4.5,
        "correctness_score": 4,
        "relevance_score": 5,
        "traceability_score": 3,
        "feasibility_score": 4,
        "overall_score": 4.0,
        "rationale": "Uses clear language and aligns with Cart.",
        "suggested_user_story": "As a Customer, I want to update my Cart.",
        "suggested_acceptance_criteria": [
            "Given an active Cart, when updated, then subtotal recalculates."
        ],
    }


def _chat_wrapper(content: str) -> dict[str, object]:
    return {"choices": [{"message": {"content": content}}]}


def test_assessment_adapter_parses_json_and_fenced_json_with_graph_context() -> None:
    captured: list[dict[str, object]] = []

    def _transport(url: str, payload: dict[str, object], timeout: float) -> dict[str, object]:
        assert url == "http://localhost:8080/v1/chat/completions"
        assert timeout == 30.0
        captured.append(payload)
        return _chat_wrapper(f"```json\n{json.dumps(_valid_llm_json())}\n```")

    client = LocalLlmClient(
        base_url="http://localhost:8080", timeout_seconds=30.0, transport=_transport
    )
    adapter = OpenAICompatibleAssessmentAdapter(client=client, model_name="local-qwen")
    assert adapter.model_name == "local-qwen"

    cart = DomainEntity(
        make_domain_entity_id("Cart"), "c1", "Cart", "Shopping cart", "Checkout", (0.1, 0.2), "emb"
    )
    ep = Endpoint(
        make_endpoint_id("Orders", "oldCart"),
        "Orders",
        "oldCart",
        "GET",
        "/v1/cart",
        "Legacy",
        "",
        LifecycleStatus.DEPRECATED,
    )
    edge = GraphEdge(
        make_edge_id(EdgeType.READS, ep.node_id, cart.node_id, "get"),
        EdgeType.READS,
        ep.node_id,
        cart.node_id,
        discriminator="get",
        verified=False,
        confidence=0.72,
        operation="get",
    )
    ctx = RetrievedGraphContext(
        seed_node_ids=(cart.node_id,),
        nodes=(ep, cart) if ep.node_id < cart.node_id else (cart, ep),
        edges=(edge,),
        evidence=GraphEvidence(
            node_ids=tuple(sorted((cart.node_id, ep.node_id))),
            edge_ids=(edge.edge_id,),
        ),
    )
    draft = adapter.assess_requirement(RequirementInput(description="View cart"), ctx)
    assert draft.scores.overall_score == 4.0
    assert draft.suggested_acceptance_criteria == (
        "Given an active Cart, when updated, then subtotal recalculates.",
    )
    # Verify serialized user prompt omits raw embedding arrays and preserves deprecated + verified
    messages = captured[0]["messages"]
    assert isinstance(messages, list)
    user_content = json.loads(messages[1]["content"])
    assert user_content["knowledge_graph_context"]["edges"][0]["verified"] is False
    assert "embedding" not in json.dumps(user_content)


def test_assessment_adapter_maps_timeout_unavailable_and_invalid_responses() -> None:
    req = RequirementInput(description="Check cart")

    def _timeout_transport(_u: str, _p: dict[str, object], _t: float) -> dict[str, object]:
        msg = "timed out"
        raise LocalLlmTimeoutError(msg)

    adapter_timeout = OpenAICompatibleAssessmentAdapter(
        LocalLlmClient(transport=_timeout_transport)
    )
    with pytest.raises(AssessmentProviderError) as exc_t:
        adapter_timeout.assess_requirement(req, None)
    assert exc_t.value.code is AssessmentProviderErrorCode.LLM_TIMEOUT

    def _unavailable_transport(_u: str, _p: dict[str, object], _t: float) -> dict[str, object]:
        msg = "connection refused"
        raise LocalLlmClientError(msg)

    adapter_unavail = OpenAICompatibleAssessmentAdapter(
        LocalLlmClient(transport=_unavailable_transport)
    )
    with pytest.raises(AssessmentProviderError) as exc_u:
        adapter_unavail.assess_requirement(req, None)
    assert exc_u.value.code is AssessmentProviderErrorCode.LLM_UNAVAILABLE

    # Out-of-range score (> 5) -> LLM_INVALID_RESPONSE
    bad_score = _valid_llm_json()
    bad_score["ambiguity_score"] = 6.0
    adapter_bad_score = OpenAICompatibleAssessmentAdapter(
        LocalLlmClient(transport=lambda _u, _p, _t: _chat_wrapper(json.dumps(bad_score)))
    )
    with pytest.raises(AssessmentProviderError) as exc_s:
        adapter_bad_score.assess_requirement(req, None)
    assert exc_s.value.code is AssessmentProviderErrorCode.LLM_INVALID_RESPONSE

    # Non-JSON output -> LLM_INVALID_RESPONSE
    adapter_bad_json = OpenAICompatibleAssessmentAdapter(
        LocalLlmClient(transport=lambda _u, _p, _t: _chat_wrapper("not json"))
    )
    with pytest.raises(AssessmentProviderError) as exc_j:
        adapter_bad_json.assess_requirement(req, None)
    assert exc_j.value.code is AssessmentProviderErrorCode.LLM_INVALID_RESPONSE

    # Non-list suggested_acceptance_criteria -> LLM_INVALID_RESPONSE
    bad_ac = _valid_llm_json()
    bad_ac["suggested_acceptance_criteria"] = "single string instead of array"
    adapter_bad_ac = OpenAICompatibleAssessmentAdapter(
        LocalLlmClient(transport=lambda _u, _p, _t: _chat_wrapper(json.dumps(bad_ac)))
    )
    with pytest.raises(AssessmentProviderError) as exc_ac:
        adapter_bad_ac.assess_requirement(req, None)
    assert exc_ac.value.code is AssessmentProviderErrorCode.LLM_INVALID_RESPONSE
