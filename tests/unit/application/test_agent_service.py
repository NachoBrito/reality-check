"""Offline unit tests for bounded streaming AgentChatService orchestration."""

import logging

import pytest

from reality_check.application.agent_service import (
    AgentChatService,
    _compact_tool_output_for_llm,
)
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
from reality_check.domain.edges import GraphEdge
from reality_check.domain.enums import EdgeType, LifecycleStatus
from reality_check.domain.mcp import McpToolCallResult, McpToolDefinition
from reality_check.domain.nodes import (
    Attribute,
    DomainEntity,
    Endpoint,
    TermAlias,
    UIComponent,
)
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


def _make_rich_kg_client() -> InProcessKnowledgeGraphMcpClient:
    repo = InMemoryKnowledgeGraphRepository()
    repo.nodes["entity:Product"] = DomainEntity(
        node_id="entity:Product",
        entity_id="ent_product",
        canonical_name="Product",
        bounded_context="Catalog",
        description="Sellable catalog item.",
    )
    repo.nodes["attr:Product:sku"] = Attribute(
        node_id="attr:Product:sku",
        attribute_id="attr_sku",
        entity_canonical_name="Product",
        name="sku",
        data_type="string",
        required=True,
        description="Stock keeping unit code.",
    )
    repo.nodes["alias:PRD:item"] = TermAlias(
        node_id="alias:PRD:item",
        term="item",
        context="PRD",
        source="glossary-v1",
    )
    repo.nodes["endpoint:Catalog:legacyProduct"] = Endpoint(
        node_id="endpoint:Catalog:legacyProduct",
        service_name="Catalog",
        operation_id="legacyProduct",
        method="GET",
        path="/legacy/products/{id}",
        summary="Legacy endpoint summary",
        description="Deprecated product lookup.",
        status=LifecycleStatus.DEPRECATED,
    )
    repo.nodes["ui:@acme/ui:PromoBanner"] = UIComponent(
        node_id="ui:@acme/ui:PromoBanner",
        component_name="PromoBanner",
        library_path="@acme/ui",
        description="Promotional banner.",
        props_schema='{"type":"object","properties":{"headline":{"type":"string"}}}',
    )
    edges = (
        GraphEdge(
            edge_id="edge:HAS_ATTRIBUTE:entity:Product->attr:Product:sku:",
            edge_type=EdgeType.HAS_ATTRIBUTE,
            source_id="entity:Product",
            target_id="attr:Product:sku",
        ),
        GraphEdge(
            edge_id="edge:REFERS_TO:alias:PRD:item->entity:Product:",
            edge_type=EdgeType.REFERS_TO,
            source_id="alias:PRD:item",
            target_id="entity:Product",
            confidence=0.92,
        ),
        GraphEdge(
            edge_id="edge:READS:endpoint:Catalog:legacyProduct->entity:Product:",
            edge_type=EdgeType.READS,
            source_id="endpoint:Catalog:legacyProduct",
            target_id="entity:Product",
            verified=True,
            operation="get",
        ),
        GraphEdge(
            edge_id="edge:RENDERS:ui:@acme/ui:PromoBanner->entity:Product:",
            edge_type=EdgeType.RENDERS,
            source_id="ui:@acme/ui:PromoBanner",
            target_id="entity:Product",
            verified=False,
            confidence=0.5,
        ),
    )
    for edge in edges:
        repo.edges[edge.edge_id] = edge
    return InProcessKnowledgeGraphMcpClient(KnowledgeGraphMcpService(repository=repo))


def test_compact_tool_output_handles_non_json_and_preserves_meaningful_fields() -> None:
    import json  # noqa: PLC0415

    assert _compact_tool_output_for_llm("Node 'entity:Invoice' not found.") == (
        "Node 'entity:Invoice' not found."
    )
    assert _compact_tool_output_for_llm("[1, 2, 3]") == "[1, 2, 3]"

    raw_payload = json.dumps(
        {
            "evidence": {"node_ids": ["n1"], "edge_ids": ["e1"]},
            "edges": ["raw-entry", {"custom": 1}],
            "nodes": [
                "raw-node",
                {"custom": 2},
                {
                    "id": "attr:Product:subtitle",
                    "node_type": "Attribute",
                    "plane": "domain",
                    "label": "Product.subtitle",
                    "has_embedding": False,
                    "status": None,
                    "properties": {
                        "attribute_id": "attr_sub",
                        "name": "subtitle",
                        "required": False,
                        "rank": 0,
                        "summary": "Keep summary when description is absent",
                        "description": "",
                        "empty_list": [],
                        "empty_dict": {},
                        "null_val": None,
                    },
                },
            ],
            "hits": ["raw-hit", {"score": 1.0}],
            "matches": ["raw-match", {"confidence": 0.9}],
        }
    )
    compacted = json.loads(_compact_tool_output_for_llm(raw_payload))
    assert "evidence" not in compacted
    assert compacted["edges"] == ["raw-entry", {"custom": 1}]
    assert compacted["hits"] == ["raw-hit", {"score": 1.0}]
    assert compacted["matches"] == ["raw-match", {"confidence": 0.9}]
    attr_node = compacted["nodes"][2]
    assert "has_embedding" not in attr_node
    assert "plane" not in attr_node
    assert "status" not in attr_node
    assert attr_node["properties"] == {
        "name": "subtitle",
        "required": False,
        "rank": 0,
        "summary": "Keep summary when description is absent",
    }


def test_agent_compacts_overview_search_alias_and_node_payloads_for_llm() -> None:
    import json  # noqa: PLC0415

    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("c1", "kg_get_overview", "{}"),
                        ChatToolCall("c2", "kg_search_nodes", '{"query": "Product"}'),
                        ChatToolCall("c3", "kg_resolve_alias", '{"term": "item"}'),
                        ChatToolCall(
                            "c4",
                            "kg_get_node",
                            '{"node_id": "endpoint:Catalog:legacyProduct"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Summary ready.",), ChatModelTurnResult(text="Summary ready.")),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(_make_rich_kg_client(),))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Inspect catalog", turn_id="t-compact-meta"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    tool_msgs = [m for m in llm.calls[1][0] if m.role.value == "tool"]

    overview = json.loads(tool_msgs[0].content)
    assert "evidence" not in overview
    assert overview["summary"]["total_nodes"] == 5
    assert overview["summary"]["nodes_by_plane"] == {"domain": 3, "technical": 2}
    assert overview["summary"]["cross_layer_edges"] == {"verified": 1, "unverified": 1}

    search = json.loads(tool_msgs[1].content)
    assert "evidence" not in search
    first_hit_node = search["hits"][0]["node"]
    assert "has_embedding" not in first_hit_node
    assert "plane" not in first_hit_node

    alias = json.loads(tool_msgs[2].content)
    assert "evidence" not in alias
    match = alias["matches"][0]
    assert match["confidence"] == 0.92
    assert match["alias"]["properties"] == {
        "context": "PRD",
        "source": "glossary-v1",
        "term": "item",
    }
    assert "entity_id" not in match["entity"]["properties"]

    node_detail = json.loads(tool_msgs[3].content)
    assert "evidence" not in node_detail
    assert node_detail["node"]["status"] == "deprecated"
    assert "summary" not in node_detail["node"]["properties"]
    assert node_detail["node"]["properties"]["method"] == "GET"
    assert node_detail["node"]["properties"]["path"] == "/legacy/products/{id}"
    assert "id" not in node_detail["incident_edges"][0]
    assert "has_embedding" not in node_detail["neighbor_nodes"][0]
    assert "endpoint:Catalog:legacyProduct" in outcome.graph_evidence.node_ids
    assert (
        "edge:READS:endpoint:Catalog:legacyProduct->entity:Product:"
        in outcome.graph_evidence.edge_ids
    )


def test_agent_compacts_traverse_payload_while_preserving_facts_and_full_evidence() -> None:
    import json  # noqa: PLC0415

    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            "c1",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Product"]}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (("Mapped Product.",), ChatModelTurnResult(text="Mapped Product.")),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(_make_rich_kg_client(),))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Map Product", turn_id="t-compact-trav"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    raw_tool_content = next(m.content for m in llm.calls[1][0] if m.role.value == "tool")
    assert '": ' not in raw_tool_content
    payload = json.loads(raw_tool_content)

    assert "evidence" not in payload
    assert payload["returned_attributes"] == ["Product.sku"]
    assert "returned_node_types" in payload
    assert "next_step" in payload
    assert payload["inferred_edges"] == [
        {
            "edge_type": "RENDERS",
            "source": "ui:@acme/ui:PromoBanner",
            "target": "entity:Product",
            "confidence": 0.5,
        }
    ]

    for edge in payload["edges"]:
        assert "id" not in edge
        assert all(val is not None for val in edge.values())
        if "properties" in edge:
            assert edge["properties"]

    inferred_edge = next(e for e in payload["edges"] if e["edge_type"] == "RENDERS")
    assert inferred_edge == {
        "edge_type": "RENDERS",
        "source": "ui:@acme/ui:PromoBanner",
        "target": "entity:Product",
        "verified": False,
        "confidence": 0.5,
    }
    reads_edge = next(e for e in payload["edges"] if e["edge_type"] == "READS")
    assert reads_edge["verified"] is True
    assert reads_edge["properties"] == {"operation": "get"}

    nodes_by_id = {node["id"]: node for node in payload["nodes"]}
    for node in nodes_by_id.values():
        assert "has_embedding" not in node
        assert "plane" not in node
    assert nodes_by_id["endpoint:Catalog:legacyProduct"]["status"] == "deprecated"
    assert "props_schema" not in nodes_by_id["ui:@acme/ui:PromoBanner"]["properties"]
    assert "attribute_id" not in nodes_by_id["attr:Product:sku"]["properties"]
    assert nodes_by_id["attr:Product:sku"]["properties"]["required"] is True

    assert outcome.graph_evidence == GraphEvidence(
        node_ids=(
            "alias:PRD:item",
            "attr:Product:sku",
            "endpoint:Catalog:legacyProduct",
            "entity:Product",
            "ui:@acme/ui:PromoBanner",
        ),
        edge_ids=(
            "edge:HAS_ATTRIBUTE:entity:Product->attr:Product:sku:",
            "edge:READS:endpoint:Catalog:legacyProduct->entity:Product:",
            "edge:REFERS_TO:alias:PRD:item->entity:Product:",
            "edge:RENDERS:ui:@acme/ui:PromoBanner->entity:Product:",
        ),
    )


def _make_multi_alias_kg_client() -> InProcessKnowledgeGraphMcpClient:
    repo = InMemoryKnowledgeGraphRepository()
    repo.nodes["entity:Customer"] = DomainEntity(
        node_id="entity:Customer",
        entity_id="Customer",
        canonical_name="Customer",
        bounded_context="Accounts",
        description="Registered buyer.",
    )
    repo.nodes["entity:Product"] = DomainEntity(
        node_id="entity:Product",
        entity_id="Product",
        canonical_name="Product",
        bounded_context="Catalog",
        description="Sellable item.",
    )
    repo.nodes["alias:PRD:buyer"] = TermAlias(
        node_id="alias:PRD:buyer",
        term="buyer",
        context="PRD",
        source="glossary",
    )
    repo.nodes["alias:PRD:item"] = TermAlias(
        node_id="alias:PRD:item",
        term="item",
        context="PRD",
        source="glossary",
    )
    repo.edges["edge:REFERS_TO:buyer->Customer"] = GraphEdge(
        edge_id="edge:REFERS_TO:buyer->Customer",
        edge_type=EdgeType.REFERS_TO,
        source_id="alias:PRD:buyer",
        target_id="entity:Customer",
        confidence=0.95,
    )
    repo.edges["edge:REFERS_TO:item->Product"] = GraphEdge(
        edge_id="edge:REFERS_TO:item->Product",
        edge_type=EdgeType.REFERS_TO,
        source_id="alias:PRD:item",
        target_id="entity:Product",
        confidence=0.92,
    )
    return InProcessKnowledgeGraphMcpClient(KnowledgeGraphMcpService(repository=repo))


def _make_domain_explorer_skill_repo() -> FakeSkillRepository:
    doc = AgentSkillDocument(
        metadata=AgentSkillMetadata(
            name="domain-explorer",
            description="Inspect domain entities and cross-layer artifacts.",
            allowed_tools=(
                "kg_get_overview",
                "kg_search_nodes",
                "kg_resolve_alias",
                "kg_get_node",
                "kg_traverse_neighborhood",
            ),
        ),
        instructions="Follow the workflow.",
        available_resources=("references/checklist.md",),
    )
    return FakeSkillRepository(
        documents=(doc,),
        resources={("domain-explorer", "references/checklist.md"): "Checklist rules."},
    )


def test_agent_injects_untraversed_resolved_entities_and_retries_omitted_alias_once() -> None:
    import json  # noqa: PLC0415

    kg_client = _make_multi_alias_kg_client()
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("a1", "kg_resolve_alias", '{"term": "buyer"}'),
                        ChatToolCall("a2", "kg_resolve_alias", '{"term": "item"}'),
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
                            "t1",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Customer"]}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Premature answer omitting Product.",),
                ChatModelTurnResult(text="Premature answer omitting Product."),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            "t2",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Customer", "entity:Product"]}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Final comparison of Customer and Product.",),
                ChatModelTurnResult(text="Final comparison of Customer and Product."),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    emitted: list[str] = []

    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Compare buyer and item", turn_id="t-guard-b"),
        history=(),
        on_text_delta=emitted.append,
        is_cancelled=lambda: False,
    )

    assert emitted == ["Final comparison of Customer and Product."]
    assert outcome.response_text == "Final comparison of Customer and Product."
    assert outcome.steps_used == 5

    # First traverse tool message includes untraversed_resolved_entities and reminder.
    first_trav_msg = next(
        msg
        for msg in llm.calls[2][0]
        if msg.role.value == "tool" and msg.tool_name == "kg_traverse_neighborhood"
    )
    first_trav_payload = json.loads(first_trav_msg.content)
    assert first_trav_payload["untraversed_resolved_entities"] == ["entity:Product"]
    assert "['entity:Customer', 'entity:Product']" in first_trav_payload["next_step"]

    # Guard B retry inserts an assistant message before the user nudge for role alternation.
    assert llm.calls[3][0][-2].role.value == "assistant"
    assert llm.calls[3][0][-1].role.value == "user"
    assert "['entity:Product']" in llm.calls[3][0][-1].content
    assert "['entity:Customer', 'entity:Product']" in llm.calls[3][0][-1].content
    assert all("Premature answer" not in msg.content for msg in outcome.updated_history)

    # Second traverse covering both seeds omits untraversed_resolved_entities.
    second_trav_msgs = [
        msg
        for msg in llm.calls[4][0]
        if msg.role.value == "tool" and msg.tool_name == "kg_traverse_neighborhood"
    ]
    second_trav_payload = json.loads(second_trav_msgs[-1].content)
    assert "untraversed_resolved_entities" not in second_trav_payload


def test_agent_does_not_trigger_alias_guard_on_single_alias_only_turn() -> None:
    kg_client = _make_multi_alias_kg_client()
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(ChatToolCall("a1", "kg_resolve_alias", '{"term": "buyer"}'),),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("buyer resolves to Customer.",),
                ChatModelTurnResult(text="buyer resolves to Customer."),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="What entity does buyer refer to?", turn_id="t-single-alias"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.response_text == "buyer resolves to Customer."
    assert outcome.steps_used == 2


def test_agent_guards_premature_search_only_stop_once_and_skips_empty_hits() -> None:
    kg_client = _make_rich_kg_client()
    skill_repo = _make_domain_explorer_skill_repo()

    # Premature stop after search hits triggers one bounded retry and discards early text.
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("s0", "activate_skill", '{"name": "domain-explorer"}'),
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
                            "s1",
                            "read_skill_resource",
                            '{"skill_name": "domain-explorer", '
                            '"relative_path": "references/checklist.md"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(ChatToolCall("k1", "kg_search_nodes", '{"query": "Product"}'),),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Premature search-only reply.",),
                ChatModelTurnResult(text="Premature search-only reply."),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            "k2",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Product"]}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Grounded traversed answer.",),
                ChatModelTurnResult(text="Grounded traversed answer."),
            ),
        )
    )
    service = AgentChatService(
        llm_provider=llm,
        mcp_clients=(kg_client,),
        skill_repository=skill_repo,
    )
    emitted: list[str] = []
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Map Product", turn_id="t-guard-a"),
        history=(),
        on_text_delta=emitted.append,
        is_cancelled=lambda: False,
    )
    assert emitted == ["Grounded traversed answer."]
    assert outcome.response_text == "Grounded traversed answer."
    assert outcome.steps_used == 6
    assert any("kg_traverse_neighborhood" in msg.content for msg in llm.calls[4][0])
    assert all("Premature search-only reply." not in msg.content for msg in outcome.updated_history)

    # Empty search hits never trigger Guard A.
    llm_empty = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("s0", "activate_skill", '{"name": "domain-explorer"}'),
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
                            "s1",
                            "read_skill_resource",
                            '{"skill_name": "domain-explorer", '
                            '"relative_path": "references/checklist.md"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(ChatToolCall("k1", "kg_search_nodes", '{"query": "Shipment"}'),),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Shipment does not exist.",),
                ChatModelTurnResult(text="Shipment does not exist."),
            ),
        )
    )
    service_empty = AgentChatService(
        llm_provider=llm_empty,
        mcp_clients=(kg_client,),
        skill_repository=skill_repo,
    )
    empty_outcome = service_empty.run_turn(
        prompt=UserChatPrompt(message="Map Shipment", turn_id="t-guard-a-empty"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert empty_outcome.response_text == "Shipment does not exist."
    assert empty_outcome.steps_used == 4

    # Guard A fires at most once if the model answers again without tools.
    llm_bounded = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall("s0", "activate_skill", '{"name": "domain-explorer"}'),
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
                            "s1",
                            "read_skill_resource",
                            '{"skill_name": "domain-explorer", '
                            '"relative_path": "references/checklist.md"}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(ChatToolCall("k1", "kg_search_nodes", '{"query": "Product"}'),),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("First early answer.",),
                ChatModelTurnResult(text="First early answer."),
            ),
            (
                ("Second answer accepted.",),
                ChatModelTurnResult(text="Second answer accepted."),
            ),
        )
    )
    service_bounded = AgentChatService(
        llm_provider=llm_bounded,
        mcp_clients=(kg_client,),
        skill_repository=skill_repo,
    )
    bounded_outcome = service_bounded.run_turn(
        prompt=UserChatPrompt(message="Map Product", turn_id="t-guard-a-bounded"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert bounded_outcome.response_text == "Second answer accepted."
    assert bounded_outcome.steps_used == 5


def test_agent_compacts_superseded_traversal_payloads_in_model_messages_only() -> None:
    import json  # noqa: PLC0415

    repo = InMemoryKnowledgeGraphRepository()
    repo.nodes["entity:Order"] = DomainEntity(
        node_id="entity:Order",
        entity_id="Order",
        canonical_name="Order",
        bounded_context="checkout",
        description="Order entity",
    )
    repo.nodes["entity:Product"] = DomainEntity(
        node_id="entity:Product",
        entity_id="Product",
        canonical_name="Product",
        bounded_context="catalog",
        description="Product entity",
    )
    kg_client = InProcessKnowledgeGraphMcpClient(KnowledgeGraphMcpService(repository=repo))
    llm = FakeAgentChatLlmProvider(
        turns=(
            (
                (),
                ChatModelTurnResult(
                    text="",
                    tool_calls=(
                        ChatToolCall(
                            "t1",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Order"], "max_hops": 1}',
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
                            "t2",
                            "kg_traverse_neighborhood",
                            '{"start_node_ids": ["entity:Order", "entity:Product"], "max_hops": 1}',
                        ),
                    ),
                    finish_reason="tool_calls",
                ),
            ),
            (
                ("Combined answer.",),
                ChatModelTurnResult(text="Combined answer."),
            ),
        )
    )
    service = AgentChatService(llm_provider=llm, mcp_clients=(kg_client,))
    outcome = service.run_turn(
        prompt=UserChatPrompt(message="Compare Order and Product", turn_id="t-dedupe-trav"),
        history=(),
        on_text_delta=lambda _c: None,
        is_cancelled=lambda: False,
    )
    assert outcome.response_text == "Combined answer."

    # Third LLM call sees the superseded first traversal compacted and the second intact.
    step3_tool_msgs = [m for m in llm.calls[2][0] if m.role.value == "tool"]
    assert len(step3_tool_msgs) == 2
    first_for_llm = json.loads(step3_tool_msgs[0].content)
    second_for_llm = json.loads(step3_tool_msgs[1].content)
    assert first_for_llm["superseded"] is True
    assert "nodes" not in first_for_llm
    assert "entity:Product" in second_for_llm["seed_node_ids"]

    # Updated history preserves the full unmodified first traversal payload for auditability.
    history_tool_msgs = [m for m in outcome.updated_history if m.role.value == "tool"]
    assert len(history_tool_msgs) == 2
    first_in_history = json.loads(history_tool_msgs[0].content)
    assert "superseded" not in first_in_history
    assert first_in_history["seed_node_ids"] == ["entity:Order"]
