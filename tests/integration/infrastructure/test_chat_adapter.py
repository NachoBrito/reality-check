"""Offline integration tests for OpenAICompatibleChatAdapter SSE & JSON streaming."""

import json

import pytest

from reality_check.application.ports import AgentChatError
from reality_check.domain.chat import ChatErrorCode, ChatMessage, ChatRole
from reality_check.domain.mcp import McpToolDefinition
from reality_check.infrastructure.local_llm.chat_adapter import OpenAICompatibleChatAdapter
from reality_check.infrastructure.local_llm.client import (
    LocalLlmClient,
    LocalLlmClientError,
    LocalLlmTimeoutError,
)


def _sample_messages() -> tuple[ChatMessage, ...]:
    return (ChatMessage(role=ChatRole.USER, content="Hello"),)


def _sample_tools() -> tuple[McpToolDefinition, ...]:
    return (
        McpToolDefinition(
            server_id="knowledge_graph",
            raw_name="kg_get_overview",
            qualified_name="kg_get_overview",
            description="Overview",
            input_schema_json='{"type":"object"}',
        ),
    )


def test_sse_streaming_emits_deltas_and_assembles_fragmented_tool_calls() -> None:
    sse_lines = [
        'data: {"choices":[{"delta":{"content":"Checking "},"finish_reason":null}]}\n',
        'data: {"choices":[{"delta":{"content":"graph..."},"finish_reason":null}]}\n',
        (
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_9",'
            '"function":{"name":"kg_get_","arguments":"{\\"q\\":"}}]},"finish_reason":null}]}\n'
        ),
        (
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,'
            '"function":{"name":"overview","arguments":"\\"Cart\\"}"}}]},'
            '"finish_reason":"tool_calls"}]}\n'
        ),
        "data: [DONE]\n",
    ]
    captured_payload: dict[str, object] = {}

    def _fake_stream(
        _url: str,
        payload: dict[str, object],
        _timeout: float,
    ) -> tuple[str, list[str]]:
        captured_payload.update(payload)
        return "text/event-stream", sse_lines

    adapter = OpenAICompatibleChatAdapter(
        LocalLlmClient(stream_transport=_fake_stream),
        model_name="qwen-local",
    )
    deltas: list[str] = []
    result = adapter.stream_completion(
        _sample_messages(),
        _sample_tools(),
        on_text_delta=deltas.append,
        is_cancelled=lambda: False,
    )
    assert captured_payload["stream"] is True
    assert deltas == ["Checking ", "graph..."]
    assert result.text == "Checking graph..."
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].call_id == "call_9"
    assert result.tool_calls[0].tool_name == "kg_get_overview"
    assert result.tool_calls[0].arguments_json == '{"q":"Cart"}'
    assert result.finish_reason == "tool_calls"


def test_json_fallback_cancellation_and_error_mapping() -> None:
    json_body = json.dumps(
        {
            "choices": [
                {
                    "message": {"role": "assistant", "content": "Non-stream reply"},
                    "finish_reason": "stop",
                }
            ]
        }
    )
    adapter = OpenAICompatibleChatAdapter(
        LocalLlmClient(
            stream_transport=lambda _u, _p, _t: ("application/json", [json_body]),
        )
    )
    chunks: list[str] = []
    res = adapter.stream_completion(
        _sample_messages(),
        (),
        on_text_delta=chunks.append,
        is_cancelled=lambda: False,
    )
    assert chunks == ["Non-stream reply"]
    assert res.text == "Non-stream reply"

    def _raise_timeout(_u: str, _p: dict[str, object], _t: float) -> tuple[str, list[str]]:
        msg = "timed out"
        raise LocalLlmTimeoutError(msg)

    timeout_adapter = OpenAICompatibleChatAdapter(LocalLlmClient(stream_transport=_raise_timeout))
    with pytest.raises(AgentChatError) as exc_timeout:
        timeout_adapter.stream_completion(_sample_messages(), (), lambda _c: None, lambda: False)
    assert exc_timeout.value.code is ChatErrorCode.LLM_TIMEOUT

    def _raise_unavail(_u: str, _p: dict[str, object], _t: float) -> tuple[str, list[str]]:
        msg = "refused"
        raise LocalLlmClientError(msg)

    unavail_adapter = OpenAICompatibleChatAdapter(LocalLlmClient(stream_transport=_raise_unavail))
    with pytest.raises(AgentChatError) as exc_unavail:
        unavail_adapter.stream_completion(_sample_messages(), (), lambda _c: None, lambda: False)
    assert exc_unavail.value.code is ChatErrorCode.LLM_UNAVAILABLE

    bad_sse = OpenAICompatibleChatAdapter(
        LocalLlmClient(stream_transport=lambda _u, _p, _t: ("text/event-stream", ["data: {bad\n"]))
    )
    with pytest.raises(AgentChatError) as exc_bad:
        bad_sse.stream_completion(_sample_messages(), (), lambda _c: None, lambda: False)
    assert exc_bad.value.code is ChatErrorCode.LLM_INVALID_RESPONSE
