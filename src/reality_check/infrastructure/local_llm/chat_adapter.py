"""OpenAI-compatible SSE streaming + tool-calling chat adapter over stdlib HTTP."""

import json
from collections.abc import Callable, Iterable

from reality_check.application.ports import AgentChatError, ChatModelTurnResult
from reality_check.domain.chat import ChatErrorCode, ChatMessage, ChatRole, ChatToolCall
from reality_check.domain.mcp import McpToolDefinition
from reality_check.infrastructure.local_llm.client import (
    LocalLlmClient,
    LocalLlmClientError,
    LocalLlmTimeoutError,
)


def _serialize_message(message: ChatMessage) -> dict[str, object]:
    payload: dict[str, object] = {"role": message.role.value, "content": message.content}
    if message.role is ChatRole.ASSISTANT and message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": tc.call_id,
                "type": "function",
                "function": {"name": tc.tool_name, "arguments": tc.arguments_json},
            }
            for tc in message.tool_calls
        ]
    if message.role is ChatRole.TOOL and message.tool_call_id is not None:
        payload["tool_call_id"] = message.tool_call_id
        if message.tool_name is not None:
            payload["name"] = message.tool_name
    return payload


def _serialize_tool(tool: McpToolDefinition) -> dict[str, object]:
    return {
        "type": "function",
        "function": {
            "name": tool.qualified_name,
            "description": tool.description,
            "parameters": json.loads(tool.input_schema_json),
        },
    }


def _accumulate_tool_call_delta(
    buffers: dict[int, dict[str, str]],
    raw_calls: object,
) -> None:
    if not isinstance(raw_calls, list):
        return
    for fallback_idx, item in enumerate(raw_calls):
        if not isinstance(item, dict):
            continue
        raw_index = item.get("index", fallback_idx)
        idx = raw_index if isinstance(raw_index, int) and not isinstance(raw_index, bool) else 0
        slot = buffers.setdefault(idx, {"id": "", "name": "", "arguments": ""})
        if isinstance(item.get("id"), str) and item["id"]:
            slot["id"] = item["id"]
        fn = item.get("function")
        if isinstance(fn, dict):
            if isinstance(fn.get("name"), str) and fn["name"]:
                slot["name"] += fn["name"]
            if isinstance(fn.get("arguments"), str):
                slot["arguments"] += fn["arguments"]


def _finalize_tool_calls(buffers: dict[int, dict[str, str]]) -> tuple[ChatToolCall, ...]:
    calls: list[ChatToolCall] = []
    for idx in sorted(buffers):
        slot = buffers[idx]
        name = slot["name"].strip()
        if not name:
            msg = f"Streaming tool call at index {idx} missing function name."
            raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)
        call_id = slot["id"].strip() or f"call_{idx}"
        args = slot["arguments"].strip() or "{}"
        calls.append(ChatToolCall(call_id=call_id, tool_name=name, arguments_json=args))
    return tuple(calls)


def _parse_json_fallback(
    raw_text: str,
    on_text_delta: Callable[[str], None],
    is_cancelled: Callable[[], bool],
) -> ChatModelTurnResult:
    try:
        decoded: object = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        msg = f"Chat completion response was not valid JSON: {exc}"
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg) from exc
    if not isinstance(decoded, dict):
        msg = "Chat completion response must be a JSON object."
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)
    choices = decoded.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        msg = "Chat completion response missing 'choices[0]' object."
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)

    first = choices[0]
    message = first.get("message")
    if not isinstance(message, dict):
        msg = "Chat completion response missing 'choices[0].message'."
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)

    raw_content = message.get("content")
    text = raw_content if isinstance(raw_content, str) else ""
    if text and not is_cancelled():
        on_text_delta(text)

    buffers: dict[int, dict[str, str]] = {}
    _accumulate_tool_call_delta(buffers, message.get("tool_calls"))
    finish = str(first.get("finish_reason") or "stop")
    return ChatModelTurnResult(
        text=text,
        tool_calls=_finalize_tool_calls(buffers),
        finish_reason=finish,
    )


def _apply_sse_event(
    data_str: str,
    text_parts: list[str],
    tool_buffers: dict[int, dict[str, str]],
    on_text_delta: Callable[[str], None],
) -> str | None:
    try:
        event: object = json.loads(data_str)
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in SSE stream event: {exc}"
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg) from exc
    if not isinstance(event, dict):
        msg = "SSE stream event must be a JSON object."
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)
    choices = event.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None
    choice = choices[0]
    delta = choice.get("delta")
    if isinstance(delta, dict):
        content = delta.get("content")
        if isinstance(content, str) and content:
            text_parts.append(content)
            on_text_delta(content)
        _accumulate_tool_call_delta(tool_buffers, delta.get("tool_calls"))
    raw_finish = choice.get("finish_reason")
    return raw_finish if isinstance(raw_finish, str) else None


def _consume_sse_lines(
    lines: Iterable[str],
    on_text_delta: Callable[[str], None],
    is_cancelled: Callable[[], bool],
) -> ChatModelTurnResult:
    text_parts: list[str] = []
    tool_buffers: dict[int, dict[str, str]] = {}
    finish_reason = "stop"
    saw_data = False

    for raw_line in lines:
        if is_cancelled():
            break
        line = raw_line.strip()
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        saw_data = True
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        next_finish = _apply_sse_event(data_str, text_parts, tool_buffers, on_text_delta)
        if next_finish is not None:
            finish_reason = next_finish

    if not saw_data and not is_cancelled():
        msg = "SSE stream ended without any data events."
        raise AgentChatError(ChatErrorCode.LLM_INVALID_RESPONSE, msg)
    return ChatModelTurnResult(
        text="".join(text_parts),
        tool_calls=_finalize_tool_calls(tool_buffers),
        finish_reason=finish_reason,
    )


class OpenAICompatibleChatAdapter:
    """Streaming + tool-calling AgentChatLlmProvider over OpenAI /v1/chat/completions."""

    def __init__(self, client: LocalLlmClient, model_name: str = "default") -> None:
        self._client = client
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    def stream_completion(
        self,
        messages: tuple[ChatMessage, ...],
        tools: tuple[McpToolDefinition, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> ChatModelTurnResult:
        payload: dict[str, object] = {
            "model": self._model_name,
            "messages": [_serialize_message(msg) for msg in messages],
            "stream": True,
            "temperature": 0.0,
        }
        if tools:
            payload["tools"] = [_serialize_tool(tool) for tool in tools]

        try:
            content_type, lines = self._client.post_sse_lines("/v1/chat/completions", payload)
            if "application/json" in content_type.casefold():
                return _parse_json_fallback("".join(lines), on_text_delta, is_cancelled)
            return _consume_sse_lines(lines, on_text_delta, is_cancelled)
        except AgentChatError:
            raise
        except LocalLlmTimeoutError as exc:
            raise AgentChatError(ChatErrorCode.LLM_TIMEOUT, str(exc)) from exc
        except LocalLlmClientError as exc:
            raise AgentChatError(ChatErrorCode.LLM_UNAVAILABLE, str(exc)) from exc
