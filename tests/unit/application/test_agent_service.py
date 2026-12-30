"""Offline unit tests for bounded streaming AgentChatService orchestration."""

import logging

import pytest

from reality_check.application.agent_service import AgentChatService
from reality_check.application.mcp_graph_service import (
    InProcessKnowledgeGraphMcpClient,
    KnowledgeGraphMcpService,
)
from reality_check.application.ports import AgentChatError, ChatModelTurnResult
from reality_check.domain.assessment import GraphEvidence
from reality_check.domain.chat import (
    AgentTurnBounds,
    ChatErrorCode,
    ChatToolCall,
    UserChatPrompt,
)
from reality_check.domain.mcp import McpToolCallResult, McpToolDefinition
from reality_check.domain.nodes import DomainEntity
from reality_check.domain.skills import AgentSkillDocument, AgentSkillMetadata
from tests.unit.application.fakes import (
    FakeAgentChatLlmProvider,
    FakeMcpServerClient,
    FakeSkillRepository,
    InMemoryKnowledgeGraphRepository,
)


def _make_kg_client() -> InProcessKnowledgeGraphMcpClient:
    repo = InMemoryKnowledgeGraphRepository()
    repo.nodes["domain_entity:Cart"] = DomainEntity(
        node_id="domain_entity:Cart",
        entity_id="Cart",
        canonical_name="Cart",
        bounded_context="checkout",
        description="Shopping cart entity",
    )
    return InProcessKnowledgeGraphMcpClient(KnowledgeGraphMcpService(repository=repo))


def test_agent_streams_chunks_executes_kg_tools_and_collects_evidence(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="reality_check")
    kg_client = _make_kg_client()
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c1",
                            tool_name="kg_search_nodes",
                            arguments_json='{"query": "Cart"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Cart ", "is a checkout entity."),
                ChatModelTurnResult(text="Cart is a checkout entity."),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    chunks: list[str] = []

    outcome = service.run_turn(
        prompt=UserChatPrompt(message="What is Cart?", turn_id="t-1"),
        history=(),
        on_text_delta=chunks.append,
        is_cancelled=lambda: False,
    )
    assert chunks == ["Cart ", "is a checkout entity."]
    assert outcome.response_text == "Cart is a checkout entity."
    assert outcome.graph_evidence == GraphEvidence(node_ids=("domain_entity:Cart",))
    assert outcome.invoked_tools == ("kg_search_nodes",)
    assert outcome.steps_used == 2
    assert len(outcome.updated_history) == 4
    assert any("event=chat_turn_completed turn_id=t-1" in r.message for r in caplog.records)


def test_agent_enforces_max_steps_cancellation_and_tool_truncation() -> None:
    huge_tool = FakeMcpServerClient(
        server_id="big",
        tools=(
            McpToolDefinition(
                server_id="big",
                raw_name="dump",
                qualified_name="dump",
                description="Huge output",
                input_schema_json='{"type":"object"}',
            ),
        ),
        handler=lambda name, _args, cid, _t: McpToolCallResult(
            call_id=cid,
            tool_name=name,
            content_text="X" * 1000,
        ),
    )
    loop_call = ChatModelTurnResult(
        text="",
        tool_calls=(ChatToolCall(call_id="c1", tool_name="dump", arguments_json="{}"),),
        finish_reason="tool_calls",
    )
    llm = FakeAgentChatLlmProvider(turns=(((), loop_call), ((), loop_call)))
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(huge_tool,),
        bounds=AgentTurnBounds(max_steps=2, max_tool_output_chars=256),
    )

    with pytest.raises(AgentChatError) as exc_info:
        service.run_turn(
            prompt=UserChatPrompt(message="loop", turn_id="t-loop"),
            history=(),
            on_text_delta=lambda _c: None,
            is_cancelled=lambda: False,
        )
    assert exc_info.value.code is ChatErrorCode.MAX_STEPS_EXCEEDED
    sent_tool_msg = llm.calls[1][0][-1]
    assert len(sent_tool_msg.content) == 256
    assert sent_tool_msg.content.endswith("\n...[truncated]")

    cancelled = service.run_turn(
        prompt=UserChatPrompt(message="cancel me", turn_id="t-cancel"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: True,
    )
    assert cancelled.steps_used == 0
    assert cancelled.response_text == ""


def test_agent_isolates_failing_external_mcp_server_and_unknown_tools() -> None:
    kg_client = _make_kg_client()
    broken_client = FakeMcpServerClient(
        server_id="broken",
        list_error=RuntimeError("connection refused"),
    )
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(ChatToolCall(call_id="c1", tool_name="nonexistent"),),
                    finish_reason="tool_calls",
                ),
            ),
            (("Recovered.",), ChatModelTurnResult(text="Recovered.")),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client, broken_client))
    assert any(t.qualified_name == "kg_get_overview" for t in service.registered_tools)
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="hi", turn_id="t-iso"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.response_text == "Recovered."


def test_agent_supports_skill_progressive_disclosure_and_multi_server_disambiguation() -> None:
    kg_client = _make_kg_client()
    external_a = FakeMcpServerClient(
        server_id="docs",
        tools=(
            McpToolDefinition(
                server_id="docs",
                raw_name="lookup",
                qualified_name="lookup",
                description="Docs lookup",
                input_schema_json='{"type":"object"}',
            ),
        ),
        handler=lambda _n, _a, cid, _t: McpToolCallResult(
            call_id=cid,
            tool_name="lookup",
            content_text='{"doc": "Checkout RFC"}',
        ),
    )
    external_b = FakeMcpServerClient(
        server_id="wiki",
        tools=(
            McpToolDefinition(
                server_id="wiki",
                raw_name="lookup",
                qualified_name="lookup",
                description="Wiki lookup",
                input_schema_json='{"type":"object"}',
            ),
        ),
        handler=lambda _n, _a, cid, _t: McpToolCallResult(
            call_id=cid,
            tool_name="lookup",
            content_text='{"wiki": "Glossary"}',
        ),
    )
    skill_doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(
            name="domain-review",
            description="Review domain terminology and deprecated APIs.",
        ),
        instructions="Always check references/checklist.md before answering.",
        available_resources=("references/checklist.md",),
    )
    skill_repo = FakeSkillRepository(
        documents=(skill_doc,),
        resources={("domain-review", "references/checklist.md"): "Rule 1: flag deprecated."},
    )
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c1",
                            tool_name="activate_skill",
                            arguments_json='{"name": "domain-review"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c2",
                            tool_name="read_skill_resource",
                            arguments_json=(
                                '{"skill_name": "domain-review", '
                                '"relative_path": "references/checklist.md"}'
                            ),
                        ),
                        ChatToolCall(
                            call_id="c3",
                            tool_name="docs__lookup",
                            arguments_json="{}",
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Reviewed with checklist.",), ChatModelTurnResult(text="Reviewed with checklist.")),
        )
    )
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(kg_client, external_a, external_b),
        skill_repository=skill_repo,
    )
    reg_names = {tool.qualified_name for tool in service.registered_tools}
    assert "activate_skill" in reg_names
    assert "read_skill_resource" in reg_names
    assert "docs__lookup" in reg_names
    assert "wiki__lookup" in reg_names

    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Review Cart", turn_id="t-skill"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    first_system_prompt = llm.calls[0][0][0].content
    assert "domain-review" in first_system_prompt
    assert "Always check references/checklist.md" not in first_system_prompt
    assert outcome.activated_skills == ("domain-review",)
    assert outcome.invoked_tools == ("activate_skill", "read_skill_resource", "docs__lookup")
    assert len(external_a.calls) == 1
    assert len(external_b.calls) == 0


def test_agent_skill_schemas_error_paths_tool_exceptions_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import json  # noqa: PLC0415
    import time  # noqa: PLC0415

    caplog.set_level(logging.WARNING, logger="reality_check")

    def _boom(_n: str, _a: str, _cid: str, _t: float) -> McpToolCallResult:
        msg = "remote crash"
        raise RuntimeError(msg)

    exploding = FakeMcpServerClient(
        server_id="ext",
        tools=(
            McpToolDefinition(
                server_id="ext",
                raw_name="crash",
                qualified_name="crash",
                description="Crashes",
                input_schema_json='{"type":"object"}',
            ),
        ),
        handler=_boom,
    )
    skill_doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(name="guide", description="Guide desc"),
        instructions="Follow steps.",
        available_resources=("references/a.md",),
    )
    skill_repo = FakeSkillRepository(
        documents=(skill_doc,),
        resources={("guide", "references/a.md"): "Ref content"},
    )
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("e1", "activate_skill", "[]"),
                        ChatToolCall("e2", "activate_skill", '{"name": 123}'),
                        ChatToolCall("e3", "activate_skill", '{"name": "unknown"}'),
                        ChatToolCall(
                            "e4",
                            "read_skill_resource",
                            '{"skill_name": 1, "relative_path": "references/a.md"}',
                        ),
                        ChatToolCall(
                            "e5",
                            "read_skill_resource",
                            '{"skill_name": "guide", "relative_path": "scripts/x.sh"}',
                        ),
                        ChatToolCall("e6", "crash", "{}"),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Handled all errors.",), ChatModelTurnResult(text="Handled all errors.")),
        )
    )
    bounds = AgentTurnBounds(per_tool_timeout_seconds=12.0, turn_timeout_seconds=60.0)
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(exploding,),
        skill_repository=skill_repo,
        bounds=bounds,
    )
    assert service.bounds == bounds

    tool_map = {t.qualified_name: t for t in service.registered_tools}
    act_schema = json.loads(tool_map["activate_skill"].input_schema_json)
    assert act_schema["required"] == ["name"]
    assert act_schema["additionalProperties"] is False
    assert act_schema["properties"]["name"]["minLength"] == 1
    assert act_schema["properties"]["name"]["maxLength"] == 64
    assert "instructions" in tool_map["activate_skill"].description

    read_schema = json.loads(tool_map["read_skill_resource"].input_schema_json)
    assert read_schema["required"] == ["skill_name", "relative_path"]
    assert read_schema["additionalProperties"] is False
    assert read_schema["properties"]["skill_name"]["maxLength"] == 64
    assert read_schema["properties"]["relative_path"]["maxLength"] == 256
    assert "references/" in tool_map["read_skill_resource"].description
    assert "unlock the skill's knowledge graph tools" in tool_map["read_skill_resource"].description
    assert "before your final answer" not in tool_map["read_skill_resource"].description

    outcome = service.run_turn(
        prompt=UserChatPrompt(message="trigger errors", turn_id="t-err"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.response_text == "Handled all errors."
    assert exploding.calls == [("crash", "{}", "e6", 12.0)]
    tool_msgs = [m for m in llm.calls[1][0] if m.role.value == "tool"]
    assert "JSON object" in tool_msgs[0].content
    assert "non-empty string" in tool_msgs[1].content
    assert "Unknown skill" in tool_msgs[2].content
    assert "must be strings" in tool_msgs[3].content
    assert "not permitted" in tool_msgs[4].content
    assert "remote crash" in tool_msgs[5].content
    assert any(
        "event=mcp_server_error server_id=ext stage=call_tool" in r.message for r in caplog.records
    )

    # Verify TURN_TIMEOUT triggers when monotonic clock passes deadline
    ticks = iter([100.0, 200.0])
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    with pytest.raises(AgentChatError) as exc_timeout:
        service.run_turn(
            prompt=UserChatPrompt(message="slow", turn_id="t-to"),
            history=(),
            on_text_delta=lambda _c: None,
            is_cancelled=lambda: False,
        )
    assert exc_timeout.value.code is ChatErrorCode.TURN_TIMEOUT


def test_base_system_prompt_enforces_activation_refusal_and_grounding_rules() -> None:
    llm = FakeAgentChatLlmProvider(
        turns=((("Clarify please.",), ChatModelTurnResult(text="Clarify please.")),)
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(_make_kg_client(),))
    service.run_turn(
        prompt=UserChatPrompt(message="Map it", turn_id="t-prompt"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    system_prompt = llm.calls[0][0][0].content
    words = system_prompt.split()
    assert 80 <= len(words) <= 120
    assert "activate_skill for domain-explorer" in system_prompt
    assert "targets scripts/" in system_prompt
    assert "ask one clarifying question with zero tool calls." in system_prompt
    assert "Flag deprecated endpoints clearly." in system_prompt
    assert "verified=false" in system_prompt
    assert "confidence decimals" in system_prompt
    assert "never fabricate endpoints, schemas, rules, or UI components." in system_prompt
    assert "omit them from your answer." in system_prompt


def test_agent_gates_skill_allowed_tools_until_activated_and_persists_across_turns() -> None:
    kg_client = _make_kg_client()
    skill_doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(
            name="domain-explorer",
            description="Inspect domain concepts.",
            allowed_tools=("kg_get_overview", "kg_search_nodes"),
        ),
        instructions="Follow steps.",
        available_resources=("references/checklist.md",),
    )
    skill_repo = FakeSkillRepository(
        documents=(skill_doc,),
        resources={("domain-explorer", "references/checklist.md"): "Check rules."},
    )
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c0",
                            tool_name="activate_skill",
                            arguments_json='{"name": "missing-skill"}',
                        ),
                        ChatToolCall(
                            call_id="c1",
                            tool_name="activate_skill",
                            arguments_json='{"name": "domain-explorer"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c2",
                            tool_name="read_skill_resource",
                            arguments_json=(
                                '{"skill_name": "domain-explorer", '
                                '"relative_path": "references/checklist.md"}'
                            ),
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Activated.",), ChatModelTurnResult(text="Activated.")),
            (("Follow-up answered.",), ChatModelTurnResult(text="Follow-up answered.")),
        )
    )
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(kg_client,),
        skill_repository=skill_repo,
    )
    first_outcome = service.run_turn(
        prompt=UserChatPrompt(message="Inspect Cart", turn_id="t-gate-1"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    step1_tools = [t.qualified_name for t in llm.calls[0][1]]
    assert step1_tools[0] == "activate_skill"
    assert "read_skill_resource" not in step1_tools
    assert "kg_search_nodes" not in step1_tools
    assert "kg_get_overview" not in step1_tools
    assert "kg_get_node" in step1_tools

    step2_tools = [t.qualified_name for t in llm.calls[1][1]]
    assert "activate_skill" not in step2_tools
    assert "read_skill_resource" in step2_tools
    assert "kg_search_nodes" not in step2_tools
    assert "kg_get_overview" not in step2_tools

    step3_tools = [t.qualified_name for t in llm.calls[2][1]]
    assert "activate_skill" not in step3_tools
    assert "read_skill_resource" not in step3_tools
    assert "kg_search_nodes" in step3_tools
    assert "kg_get_overview" in step3_tools

    service.run_turn(
        prompt=UserChatPrompt(message="Now traverse it", turn_id="t-gate-2"),
        history=first_outcome.updated_history,
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    turn2_tools = [t.qualified_name for t in llm.calls[3][1]]
    assert "activate_skill" not in turn2_tools
    assert "read_skill_resource" not in turn2_tools
    assert "kg_search_nodes" in turn2_tools
    assert "kg_get_overview" in turn2_tools


def test_activate_skill_payload_exposes_unlock_guidance_for_gated_skills_only() -> None:
    import json  # noqa: PLC0415

    gated_doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(
            name="domain-explorer",
            description="Inspect domain concepts.",
            allowed_tools=("kg_search_nodes", "kg_get_overview"),
        ),
        instructions="Follow steps.",
        available_resources=("references/checklist.md",),
    )
    ungated_doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(
            name="plain-helper",
            description="General helper.",
        ),
        instructions="Help directly.",
        available_resources=("references/notes.md",),
    )
    skill_repo = FakeSkillRepository(
        documents=(gated_doc, ungated_doc),
        resources={
            ("domain-explorer", "references/checklist.md"): "Checklist.",
            ("plain-helper", "references/notes.md"): "Notes.",
        },
    )
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c1",
                            tool_name="activate_skill",
                            arguments_json='{"name": "domain-explorer"}',
                        ),
                        ChatToolCall(
                            call_id="c2",
                            tool_name="activate_skill",
                            arguments_json='{"name": "plain-helper"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Done.",), ChatModelTurnResult(text="Done.")),
        )
    )
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(_make_kg_client(),),
        skill_repository=skill_repo,
    )
    service.run_turn(
        prompt=UserChatPrompt(message="Activate skills", turn_id="t-unlock"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    tool_msgs = [m for m in llm.calls[1][0] if m.role.value == "tool"]
    gated_payload = json.loads(tool_msgs[0].content)
    assert gated_payload["required_resources"] == ["references/checklist.md"]
    assert gated_payload["unlocks_tools"] == ["kg_get_overview", "kg_search_nodes"]
    assert "Do not answer yet." in gated_payload["next_step"]
    assert "read_skill_resource" in gated_payload["next_step"]
    assert "required_resources" in gated_payload["next_step"]

    ungated_payload = json.loads(tool_msgs[1].content)
    assert "required_resources" not in ungated_payload
    assert "unlocks_tools" not in ungated_payload
    assert "next_step" not in ungated_payload


def test_agent_strips_leaked_reasoning_and_retries_empty_final_reply() -> None:
    kg_client = _make_kg_client()
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                ("partial thought\n</think>",),
                ChatModelTurnResult(
                    text="partial thought\n</think>",
                    tool_calls=(
                        ChatToolCall(
                            call_id="c1",
                            tool_name="kg_search_nodes",
                            arguments_json='{"query": "Cart"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("<think>only reasoning</think>",),
                ChatModelTurnResult(text="<think>only reasoning</think>"),
            ),
            (
                ("orphan tail</think>\n\nCart is canonical.",),
                ChatModelTurnResult(text="orphan tail</think>\n\nCart is canonical."),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="What is Cart?", turn_id="t-think"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.response_text == "Cart is canonical."
    assert outcome.steps_used == 3
    assistant_tool_msg = outcome.updated_history[1]
    assert assistant_tool_msg.content == ""
    assert all("no visible answer" not in msg.content for msg in outcome.updated_history)
    assert any("no visible answer" in msg.content for msg in llm.calls[2][0])


def test_agent_continues_length_truncated_final_reply() -> None:
    kg_client = _make_kg_client()
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                ("- `attr:Product:price_cents`",),
                ChatModelTurnResult(
                    text="- `attr:Product:price_cents`",
                    finish_reason="length",
                ),
            ),
            (
                ("- `attr:Product:sku`\n- `ProductCard`",),
                ChatModelTurnResult(
                    text="- `attr:Product:sku`\n- `ProductCard`",
                    finish_reason="stop",
                ),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="List Product attributes", turn_id="t-trunc"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.steps_used == 2
    assert outcome.response_text == (
        "- `attr:Product:price_cents`\n- `attr:Product:sku`\n- `ProductCard`"
    )
    assert len(outcome.updated_history) == 2
    assert outcome.updated_history[1].content == outcome.response_text
    assert any("output length limit" in msg.content for msg in llm.calls[1][0])

    # Empty continuation preserves partial text already received.
    llm_empty_cont = FakeAgentChatLlmProvider(
        turns=(
            (
                ("Partial answer.",),
                ChatModelTurnResult(text="Partial answer.", finish_reason="length"),
            ),
            (
                ("<think>done</think>",),
                ChatModelTurnResult(text="<think>done</think>", finish_reason="stop"),
            ),
        )
    )
    service_empty = AgentChatService(llm_provider=llm_empty_cont, mcp_clients=(kg_client,))
    outcome_empty = service_empty.run_turn(
        prompt=UserChatPrompt(message="Continue", turn_id="t-trunc-empty"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome_empty.response_text == "Partial answer."
