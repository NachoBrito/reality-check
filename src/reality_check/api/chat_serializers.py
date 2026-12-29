"""Strict v1.0 JSON message parser and event serializers for /api/ws/chat."""

import json
import uuid

from reality_check.application.ports import AgentChatError
from reality_check.domain.chat import (
    CHAT_PROTOCOL_SCHEMA_VERSION,
    MAX_WS_MESSAGE_BYTES,
    AgentTurnOutcome,
    ChatErrorCode,
    UserChatPrompt,
)


def parse_chat_client_message(
    raw_text: str,
    max_bytes: int = MAX_WS_MESSAGE_BYTES,
) -> UserChatPrompt:
    """Validate an incoming /api/ws/chat JSON frame into a domain UserChatPrompt."""
    if len(raw_text.encode("utf-8")) > max_bytes:
        msg = f"WebSocket chat message exceeds maximum size of {max_bytes} bytes."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)
    try:
        decoded: object = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        msg = f"Chat frame must be valid JSON: {exc}"
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg) from exc
    if not isinstance(decoded, dict):
        msg = "Chat frame must be a JSON object."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)

    version = decoded.get("schema_version", CHAT_PROTOCOL_SCHEMA_VERSION)
    if version != CHAT_PROTOCOL_SCHEMA_VERSION:
        msg = f"Unsupported schema_version '{version}'; expected '{CHAT_PROTOCOL_SCHEMA_VERSION}'."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)
    if decoded.get("type") != "chat":
        msg = f"Unsupported message type '{decoded.get('type')}'; expected 'chat'."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)

    raw_message = decoded.get("message")
    if not isinstance(raw_message, str):
        msg = "Field 'message' must be a string."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)

    raw_turn_id = decoded.get("turn_id")
    if raw_turn_id is None:
        turn_id = f"turn-{uuid.uuid4()}"
    elif isinstance(raw_turn_id, str):
        turn_id = raw_turn_id.strip()
    else:
        msg = "Field 'turn_id' must be a string when provided."
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, msg)

    try:
        return UserChatPrompt(message=raw_message.strip(), turn_id=turn_id)
    except ValueError as exc:
        raise AgentChatError(ChatErrorCode.INVALID_MESSAGE, str(exc)) from exc


def delta_event_to_json(turn_id: str, text: str) -> str:
    """Serialize one incremental assistant text chunk event."""
    return json.dumps(
        {
            "schema_version": CHAT_PROTOCOL_SCHEMA_VERSION,
            "type": "delta",
            "turn_id": turn_id,
            "text": text,
        },
        sort_keys=False,
    )


def done_event_to_json(outcome: AgentTurnOutcome) -> str:
    """Serialize turn-complete event including deterministic graph_evidence."""
    return json.dumps(
        {
            "schema_version": CHAT_PROTOCOL_SCHEMA_VERSION,
            "type": "done",
            "turn_id": outcome.turn_id,
            "graph_evidence": {
                "node_ids": list(outcome.graph_evidence.node_ids),
                "edge_ids": list(outcome.graph_evidence.edge_ids),
            },
            "invoked_tools": list(outcome.invoked_tools),
            "activated_skills": list(outcome.activated_skills),
            "steps_used": outcome.steps_used,
        },
        sort_keys=False,
    )


def error_event_to_json(turn_id: str, code: ChatErrorCode, message: str) -> str:
    """Serialize structured error event without tearing down a healthy session."""
    return json.dumps(
        {
            "schema_version": CHAT_PROTOCOL_SCHEMA_VERSION,
            "type": "error",
            "turn_id": turn_id,
            "error": {"code": code.value, "message": message},
        },
        sort_keys=False,
    )
