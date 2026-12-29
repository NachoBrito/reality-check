"""Offline unit tests for immutable chat domain models and pure bounds helpers."""

import pytest

from reality_check.domain.assessment import GraphEvidence
from reality_check.domain.chat import (
    MAX_AGENT_STEPS_CEILING,
    MAX_TURN_ID_CHARS,
    MAX_USER_MESSAGE_CHARS,
    MIN_HISTORY_MESSAGES,
    MIN_TOOL_OUTPUT_CHARS,
    AgentTurnBounds,
    AgentTurnOutcome,
    ChatMessage,
    ChatRole,
    ChatToolCall,
    UserChatPrompt,
    merge_graph_evidence,
    trim_conversation_history,
    truncate_tool_output,
)


def test_chat_tool_call_and_message_invariants() -> None:
    tc = ChatToolCall(call_id="call_1", tool_name="kg_get_overview", arguments_json="{}")
    assistant_with_call = ChatMessage(role=ChatRole.ASSISTANT, content="", tool_calls=(tc,))
    tool_reply = ChatMessage(
        role=ChatRole.TOOL,
        content="{}",
        tool_call_id="call_1",
        tool_name="kg_get_overview",
    )
    assert assistant_with_call.tool_calls == (tc,)
    assert tool_reply.tool_call_id == "call_1"

    with pytest.raises(ValueError, match="call_id"):
        ChatToolCall(call_id=" ", tool_name="kg_get_overview")
    with pytest.raises(ValueError, match="tool_name"):
        ChatToolCall(call_id="c1", tool_name=" ")
    with pytest.raises(ValueError, match="content"):
        ChatMessage(role=ChatRole.USER, content="   ")
    with pytest.raises(ValueError, match="tool_calls"):
        ChatMessage(role=ChatRole.USER, content="hi", tool_calls=(tc,))
    with pytest.raises(ValueError, match="tool_call_id"):
        ChatMessage(role=ChatRole.TOOL, content="ok", tool_call_id=None)
    with pytest.raises(ValueError, match="tool_calls"):
        ChatMessage(role=ChatRole.TOOL, content="ok", tool_call_id="c1", tool_calls=(tc,))
    with pytest.raises(ValueError, match="tool_call_id"):
        ChatMessage(role=ChatRole.ASSISTANT, content="hi", tool_call_id="c1")
    with pytest.raises(ValueError, match="non-empty content or tool_calls"):
        ChatMessage(role=ChatRole.ASSISTANT, content="   ")


def test_user_prompt_bounds_and_turn_outcome_invariants() -> None:
    prompt = UserChatPrompt(message="What is Cart?", turn_id="turn-1")
    assert prompt.message == "What is Cart?"

    with pytest.raises(ValueError, match="message"):
        UserChatPrompt(message="  ", turn_id="turn-1")
    with pytest.raises(ValueError, match="message"):
        UserChatPrompt(message="x" * (MAX_USER_MESSAGE_CHARS + 1), turn_id="turn-1")
    with pytest.raises(ValueError, match="turn_id"):
        UserChatPrompt(message="hi", turn_id=" ")
    with pytest.raises(ValueError, match="turn_id"):
        UserChatPrompt(message="hi", turn_id="t" * (MAX_TURN_ID_CHARS + 1))

    bounds = AgentTurnBounds()
    assert bounds.max_steps == 8
    with pytest.raises(ValueError, match="max_steps"):
        AgentTurnBounds(max_steps=MAX_AGENT_STEPS_CEILING + 1)
    with pytest.raises(ValueError, match="max_steps"):
        AgentTurnBounds(max_steps=True)
    with pytest.raises(ValueError, match="per_tool_timeout_seconds"):
        AgentTurnBounds(per_tool_timeout_seconds=0.0)
    with pytest.raises(ValueError, match="turn_timeout_seconds"):
        AgentTurnBounds(turn_timeout_seconds=float("inf"))
    with pytest.raises(ValueError, match="max_tool_output_chars"):
        AgentTurnBounds(max_tool_output_chars=MIN_TOOL_OUTPUT_CHARS - 1)
    with pytest.raises(ValueError, match="max_history_messages"):
        AgentTurnBounds(max_history_messages=MIN_HISTORY_MESSAGES - 1)

    outcome = AgentTurnOutcome(
        turn_id="turn-1",
        response_text="ok",
        activated_skills=("alpha", "beta"),
        steps_used=2,
    )
    assert outcome.steps_used == 2
    with pytest.raises(ValueError, match="steps_used"):
        AgentTurnOutcome(turn_id="turn-1", response_text="ok", steps_used=-1)
    with pytest.raises(ValueError, match="activated_skills"):
        AgentTurnOutcome(turn_id="turn-1", response_text="ok", activated_skills=("z", "a"))


def test_history_trimming_evidence_union_and_output_truncation() -> None:
    tc = ChatToolCall(call_id="c1", tool_name="kg_get_overview")
    msgs = (
        ChatMessage(role=ChatRole.USER, content="q1"),
        ChatMessage(role=ChatRole.ASSISTANT, content="", tool_calls=(tc,)),
        ChatMessage(role=ChatRole.TOOL, content="{}", tool_call_id="c1"),
        ChatMessage(role=ChatRole.ASSISTANT, content="a1"),
    )
    trimmed = trim_conversation_history(msgs, max_messages=2)
    assert len(trimmed) == 1
    assert trimmed[0].role is ChatRole.ASSISTANT
    assert trim_conversation_history(msgs, max_messages=0) == ()

    merged = merge_graph_evidence(
        (
            GraphEvidence(node_ids=("b", "c"), edge_ids=("e2",)),
            GraphEvidence(node_ids=("a", "b"), edge_ids=("e1", "e2")),
        )
    )
    assert merged.node_ids == ("a", "b", "c")
    assert merged.edge_ids == ("e1", "e2")

    short_text, short_trunc = truncate_tool_output("hello", 100)
    assert short_text == "hello"
    assert short_trunc is False

    long_text, long_trunc = truncate_tool_output("a" * 50, 30)
    assert long_trunc is True
    assert len(long_text) == 30
    assert long_text.endswith("\n...[truncated]")

    # Exact boundary checks for AgentTurnBounds & AgentTurnOutcome
    min_bounds = AgentTurnBounds(
        max_steps=1,
        per_tool_timeout_seconds=0.1,
        turn_timeout_seconds=0.1,
        max_tool_output_chars=MIN_TOOL_OUTPUT_CHARS,
        max_history_messages=MIN_HISTORY_MESSAGES,
    )
    assert min_bounds.max_steps == 1
    assert AgentTurnBounds(max_steps=MAX_AGENT_STEPS_CEILING).max_steps == MAX_AGENT_STEPS_CEILING
    with pytest.raises(ValueError, match="max_steps"):
        AgentTurnBounds(max_steps=0)
    with pytest.raises(ValueError, match="turn_id"):
        AgentTurnOutcome(turn_id=" ", response_text="ok")
    with pytest.raises(ValueError, match="steps_used"):
        AgentTurnOutcome(turn_id="t1", response_text="ok", steps_used=True)
    exact_text, exact_trunc = truncate_tool_output("x" * 30, 30)
    assert exact_text == "x" * 30
    assert exact_trunc is False
