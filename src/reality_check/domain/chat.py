"""Immutable domain value objects and pure bounds helpers for streaming agentic chat."""

import math
from dataclasses import dataclass, field
from enum import StrEnum

from reality_check.domain.assessment import GraphEvidence

CHAT_PROTOCOL_SCHEMA_VERSION = "1.0"
MAX_WS_MESSAGE_BYTES = 65_536
MAX_USER_MESSAGE_CHARS = 8_000
MAX_TURN_ID_CHARS = 128
DEFAULT_MAX_AGENT_STEPS = 8
MAX_AGENT_STEPS_CEILING = 20
DEFAULT_PER_TOOL_TIMEOUT_SECONDS = 30.0
DEFAULT_TURN_TIMEOUT_SECONDS = 120.0
DEFAULT_MAX_TOOL_OUTPUT_CHARS = 16_000
MIN_TOOL_OUTPUT_CHARS = 256
DEFAULT_MAX_HISTORY_MESSAGES = 20
MIN_HISTORY_MESSAGES = 2

_TRUNCATION_SUFFIX = "\n...[truncated]"


class ChatRole(StrEnum):
    """Canonical roles in a multi-turn tool-calling conversation."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatErrorCode(StrEnum):
    """Structured error codes emitted on /api/ws/chat error events."""

    INVALID_MESSAGE = "INVALID_MESSAGE"
    TURN_IN_PROGRESS = "TURN_IN_PROGRESS"
    MAX_STEPS_EXCEEDED = "MAX_STEPS_EXCEEDED"
    TURN_TIMEOUT = "TURN_TIMEOUT"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_INVALID_RESPONSE = "LLM_INVALID_RESPONSE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


def _require_non_empty(value: str, field_name: str) -> None:
    if not value.strip():
        msg = f"{field_name} must not be empty"
        raise ValueError(msg)


def _require_positive_finite(value: float, field_name: str) -> None:
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0.0:
        msg = f"{field_name} must be a positive finite number"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ChatToolCall:
    """One tool invocation requested by the language model during an agent step."""

    call_id: str
    tool_name: str
    arguments_json: str = "{}"

    def __post_init__(self) -> None:
        _require_non_empty(self.call_id, "ChatToolCall.call_id")
        _require_non_empty(self.tool_name, "ChatToolCall.tool_name")


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One immutable entry in a bounded conversation transcript."""

    role: ChatRole
    content: str
    tool_calls: tuple[ChatToolCall, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None

    def __post_init__(self) -> None:
        if self.role in {ChatRole.USER, ChatRole.SYSTEM}:
            _require_non_empty(self.content, f"ChatMessage({self.role.value}).content")
            if self.tool_calls or self.tool_call_id is not None:
                msg = f"{self.role.value} messages cannot carry tool_calls or tool_call_id"
                raise ValueError(msg)
        elif self.role is ChatRole.TOOL:
            if self.tool_call_id is None or not self.tool_call_id.strip():
                msg = "tool messages require non-empty tool_call_id"
                raise ValueError(msg)
            if self.tool_calls:
                msg = "tool messages cannot carry tool_calls"
                raise ValueError(msg)
        else:
            if self.tool_call_id is not None:
                msg = "assistant messages cannot carry tool_call_id"
                raise ValueError(msg)
            if not self.content.strip() and not self.tool_calls:
                msg = "assistant messages require non-empty content or tool_calls"
                raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class UserChatPrompt:
    """Validated user turn input parsed at the /api/ws/chat boundary."""

    message: str
    turn_id: str

    def __post_init__(self) -> None:
        trimmed = self.message.strip()
        if not trimmed or len(trimmed) > MAX_USER_MESSAGE_CHARS:
            msg = f"UserChatPrompt.message must be 1..{MAX_USER_MESSAGE_CHARS} characters"
            raise ValueError(msg)
        trimmed_id = self.turn_id.strip()
        if not trimmed_id or len(trimmed_id) > MAX_TURN_ID_CHARS:
            msg = f"UserChatPrompt.turn_id must be 1..{MAX_TURN_ID_CHARS} characters"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AgentTurnBounds:
    """Explicit execution guardrails enforced by the bounded agentic loop."""

    max_steps: int = DEFAULT_MAX_AGENT_STEPS
    per_tool_timeout_seconds: float = DEFAULT_PER_TOOL_TIMEOUT_SECONDS
    turn_timeout_seconds: float = DEFAULT_TURN_TIMEOUT_SECONDS
    max_tool_output_chars: int = DEFAULT_MAX_TOOL_OUTPUT_CHARS
    max_history_messages: int = DEFAULT_MAX_HISTORY_MESSAGES

    def __post_init__(self) -> None:
        if isinstance(self.max_steps, bool) or not (1 <= self.max_steps <= MAX_AGENT_STEPS_CEILING):
            msg = f"AgentTurnBounds.max_steps must be between 1 and {MAX_AGENT_STEPS_CEILING}"
            raise ValueError(msg)
        _require_positive_finite(
            self.per_tool_timeout_seconds,
            "AgentTurnBounds.per_tool_timeout_seconds",
        )
        _require_positive_finite(
            self.turn_timeout_seconds,
            "AgentTurnBounds.turn_timeout_seconds",
        )
        if (
            isinstance(self.max_tool_output_chars, bool)
            or self.max_tool_output_chars < MIN_TOOL_OUTPUT_CHARS
        ):
            msg = f"AgentTurnBounds.max_tool_output_chars must be >= {MIN_TOOL_OUTPUT_CHARS}"
            raise ValueError(msg)
        if (
            isinstance(self.max_history_messages, bool)
            or self.max_history_messages < MIN_HISTORY_MESSAGES
        ):
            msg = f"AgentTurnBounds.max_history_messages must be >= {MIN_HISTORY_MESSAGES}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AgentTurnOutcome:
    """Completed result of a single /api/ws/chat turn with deterministic provenance."""

    turn_id: str
    response_text: str
    graph_evidence: GraphEvidence = field(default_factory=GraphEvidence)
    invoked_tools: tuple[str, ...] = ()
    activated_skills: tuple[str, ...] = ()
    steps_used: int = 1
    updated_history: tuple[ChatMessage, ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty(self.turn_id, "AgentTurnOutcome.turn_id")
        if isinstance(self.steps_used, bool) or self.steps_used < 0:
            msg = "AgentTurnOutcome.steps_used must be non-negative"
            raise ValueError(msg)
        if self.activated_skills != tuple(sorted(set(self.activated_skills))):
            msg = "AgentTurnOutcome.activated_skills must be deduplicated and sorted ascending"
            raise ValueError(msg)


def trim_conversation_history(
    messages: tuple[ChatMessage, ...],
    max_messages: int,
) -> tuple[ChatMessage, ...]:
    """Keep the newest messages up to max_messages without stranding orphaned tool results."""
    if max_messages <= 0 or not messages:
        return ()
    trimmed = messages[-max_messages:]
    start = 0
    while start < len(trimmed) and trimmed[start].role is ChatRole.TOOL:
        start += 1
    return trimmed[start:]


def merge_graph_evidence(items: tuple[GraphEvidence, ...]) -> GraphEvidence:
    """Compute deterministic sorted union of consulted graph node and edge IDs."""
    node_ids = sorted({nid for item in items for nid in item.node_ids})
    edge_ids = sorted({eid for item in items for eid in item.edge_ids})
    return GraphEvidence(node_ids=tuple(node_ids), edge_ids=tuple(edge_ids))


def truncate_tool_output(text: str, max_chars: int) -> tuple[str, bool]:
    """Cap tool output length deterministically, returning (bounded_text, was_truncated)."""
    if len(text) <= max_chars:
        return text, False
    keep = max(0, max_chars - len(_TRUNCATION_SUFFIX))
    return f"{text[:keep]}{_TRUNCATION_SUFFIX}", True
