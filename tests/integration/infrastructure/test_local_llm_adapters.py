"""Offline integration tests for OpenAI-compatible local LLM adapters (llama.cpp, Ollama, etc.)."""

import json

import pytest

from reality_check.application.ports import LinkingContext
from reality_check.domain.enums import EdgeType, SchemaKind
from reality_check.domain.nodes import (
    Attribute,
    DomainEntity,
    Endpoint,
    SchemaDTO,
    SchemaProperty,
    UIComponent,
)
from reality_check.infrastructure.local_llm.client import LocalLlmClient, LocalLlmClientError
from reality_check.infrastructure.local_llm.embedding_adapter import (
    OpenAICompatibleEmbeddingAdapter,
)
from reality_check.infrastructure.local_llm.linking_adapter import (
    OpenAICompatibleLinkInferenceAdapter,
)


def test_local_llm_client_validates_url_and_timeout() -> None:
    with pytest.raises(ValueError, match="http"):
        LocalLlmClient(base_url="ftp://localhost:8080")
    with pytest.raises(ValueError, match="positive"):
        LocalLlmClient(timeout_seconds=0)

    seen: list[tuple[str, dict[str, object], float]] = []

    def fake_transport(url: str, payload: dict[str, object], timeout: float) -> dict[str, object]:
        seen.append((url, payload, timeout))
        return {"ok": True}

    client = LocalLlmClient(
        "http://localhost:8080/", timeout_seconds=12.0, transport=fake_transport
    )
    assert client.post_json("v1/embeddings", {"a": 1}) == {"ok": True}
    assert seen[0][0] == "http://localhost:8080/v1/embeddings"
    assert seen[0][2] == 12.0


def test_openai_compatible_embedding_adapter_sorts_by_index_and_validates() -> None:
    seen_urls: list[str] = []

    def fake_transport(url: str, _p: dict[str, object], _t: float) -> dict[str, object]:
        seen_urls.append(url)
        return {
            "data": [
                {"index": 1, "embedding": [0.3, 0.4]},
                {"index": 0, "embedding": [0.1, 0.2]},
            ]
        }

    client = LocalLlmClient("http://localhost:8081", transport=fake_transport)
    adapter = OpenAICompatibleEmbeddingAdapter(client, model_name="bge-small")
    assert adapter.model_name == "bge-small"
    assert adapter.embed_texts(()) == ()
    assert adapter.embed_texts(("a", "b")) == ((0.1, 0.2), (0.3, 0.4))
    assert seen_urls == ["http://localhost:8081/v1/embeddings"]

    bad_client = LocalLlmClient(transport=lambda _u, _p, _t: {"wrong": []})
    with pytest.raises(LocalLlmClientError, match="data"):
        OpenAICompatibleEmbeddingAdapter(bad_client).embed_texts(("a",))

    non_numeric = LocalLlmClient(
        transport=lambda _u, _p, _t: {"data": [{"index": 0, "embedding": ["bad"]}]}
    )
    with pytest.raises(LocalLlmClientError, match="non-numeric"):
        OpenAICompatibleEmbeddingAdapter(non_numeric).embed_texts(("a",))


def test_openai_compatible_linking_adapter_uses_chat_completions_json_mode() -> None:
    llm_json = json.dumps(
        {
            "candidates": [
                {
                    "edge_type": "RENDERS",
                    "source_id": "ui:@ui/Banner:Banner",
                    "target_id": "entity:Product",
                    "confidence": 0.78,
                },
                {
                    "edge_type": "IMPLEMENTS",
                    "source_id": "dto:S:shared:D",
                    "target_id": "entity:Product",
                    "confidence": 0.85,
                    "coverage": "full",
                },
                {
                    "edge_type": "READS",
                    "source_id": "endpoint:S:list",
                    "target_id": "entity:Product",
                    "confidence": 0.72,
                    "operation": "list",
                },
                {"edge_type": "CONSUMES", "source_id": "u", "target_id": "e", "confidence": 0.9},
                {"edge_type": "RENDERS", "source_id": "u", "target_id": "e", "confidence": 2.5},
                "not-a-dict",
            ]
        }
    )
    captured: list[tuple[str, dict[str, object]]] = []

    def fake_transport(url: str, payload: dict[str, object], _t: float) -> dict[str, object]:
        captured.append((url, payload))
        return {"choices": [{"message": {"role": "assistant", "content": llm_json}}]}

    client = LocalLlmClient("http://localhost:8080", transport=fake_transport)
    adapter = OpenAICompatibleLinkInferenceAdapter(
        client, model_name="qwen2.5-coder", max_items_per_batch=10
    )
    context = LinkingContext(
        domain_entities=(DomainEntity("entity:Product", "e1", "Product", "Item", "Catalog"),),
        attributes=(Attribute("attr:Product:sku", "a1", "Product", "sku", "string", True, ""),),
        unmapped_dtos=(SchemaDTO("dto:S:shared:D", "S", "D", SchemaKind.SHARED, "{}"),),
        unmapped_properties=(
            SchemaProperty("prop:S:shared:D:sku", "dto:S:shared:D", "sku", "string", True),
        ),
        unmapped_endpoints=(Endpoint("endpoint:S:list", "S", "list", "GET", "/items", "List", ""),),
        unmapped_ui_components=(
            UIComponent("ui:@ui/Banner:Banner", "Banner", "@ui/Banner", "B", "{}"),
        ),
    )

    candidates = adapter.propose_links(context)
    assert captured[0][0] == "http://localhost:8080/v1/chat/completions"
    assert captured[0][1]["response_format"] == {"type": "json_object"}
    assert captured[0][1]["temperature"] == 0.0
    assert len(candidates) == 3
    assert {c.edge_type for c in candidates} == {
        EdgeType.RENDERS,
        EdgeType.IMPLEMENTS,
        EdgeType.READS,
    }

    bad_json_client = LocalLlmClient(
        transport=lambda _u, _p, _t: {"choices": [{"message": {"content": "{not-json"}}]}
    )
    with pytest.raises(LocalLlmClientError, match="valid JSON"):
        OpenAICompatibleLinkInferenceAdapter(bad_json_client).propose_links(context)

    empty_choices = LocalLlmClient(transport=lambda _u, _p, _t: {"choices": []})
    with pytest.raises(LocalLlmClientError, match="choices"):
        OpenAICompatibleLinkInferenceAdapter(empty_choices).propose_links(context)


def test_stage2_prompt_specifies_edge_type_pairings_and_client_default_timeout() -> None:
    seen_timeouts: list[float] = []
    seen_messages: list[object] = []

    def fake_transport(_url: str, payload: dict[str, object], timeout: float) -> dict[str, object]:
        seen_timeouts.append(timeout)
        seen_messages.append(payload.get("messages"))
        return {"choices": [{"message": {"role": "assistant", "content": '{"candidates": []}'}}]}

    client = LocalLlmClient(transport=fake_transport)
    adapter = OpenAICompatibleLinkInferenceAdapter(client)
    context = LinkingContext(
        domain_entities=(DomainEntity("entity:Product", "e1", "Product", "Item", "Catalog"),),
        attributes=(Attribute("attr:Product:sku", "a1", "Product", "sku", "string", True, ""),),
        unmapped_dtos=(),
        unmapped_properties=(),
        unmapped_endpoints=(),
        unmapped_ui_components=(),
    )

    assert adapter.propose_links(context) == ()
    assert seen_timeouts == [120.0]

    messages = seen_messages[0]
    assert isinstance(messages, list)
    system_content = messages[0]["content"]
    assert "unmapped_dtos" in system_content
    assert "unmapped_properties" in system_content
    assert "attributes" in system_content
    assert "unmapped_endpoints" in system_content
    assert "unmapped_ui_components" in system_content
    assert "domain_entities" in system_content
    assert "attr:" in system_content
    assert "entity:" in system_content
