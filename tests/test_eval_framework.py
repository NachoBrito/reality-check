"""Fast offline unit tests for the evaluation harness, fakes, and evaluators."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import evals.harness as eval_harness
import pytest
import yaml
from evals.adapter import DomainToolCall, EvalRunConfig, FlowRunResult, TurnResult
from evals.evaluators.deterministic import (
    TOOL_ARG_MATCHERS,
    evaluate_efficiency_budget,
    evaluate_forbidden_and_turn_tools,
    evaluate_groundedness,
    evaluate_trajectory_match,
    run_deterministic_evaluators,
)
from evals.evaluators.llm_judge import (
    RESPONSE_QUALITY_TEMPLATE,
    TRAJECTORY_QUALITY_TEMPLATE,
    evaluate_response_quality,
    format_conversation,
    format_trajectory,
    normalize_judge_base_url,
)
from evals.fakes import FakeKnowledgeGraphMcpClient
from evals.harness import (
    DEFAULT_LLM_TIMEOUT_SECONDS,
    DEFAULT_TURN_TIMEOUT_SECONDS,
    DOMAIN_TOOLS,
    MAX_TRAJECTORY_TOOL_CONTENT_CHARS,
    RealityCheckAgentAdapter,
    create_agent_for_eval,
    load_flow_cases,
    normalize_llm_base_url,
    run_flow_case,
    to_openai_domain_trajectory,
)

from reality_check.application.ports import ChatModelTurnResult, McpServerClient
from reality_check.domain.chat import ChatMessage, ChatRole, ChatToolCall
from reality_check.infrastructure.local_llm.client import LocalLlmClient
from tests.unit.application.fakes import FakeAgentChatLlmProvider

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_run(
    case_id: str,
    turns_data: list[tuple[str, list[DomainToolCall], str]],
) -> FlowRunResult:
    turns: list[TurnResult] = []
    all_calls: list[DomainToolCall] = []
    trajectory: list[dict[str, Any]] = []

    for idx, (user_input, calls, final_response) in enumerate(turns_data):
        turn_msgs: list[dict[str, Any]] = [{"role": "user", "content": user_input}]
        if calls:
            turn_msgs.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.args, sort_keys=True),
                            }
                        }
                        for call in calls
                    ],
                }
            )
        if final_response:
            turn_msgs.append({"role": "assistant", "content": final_response})

        all_calls.extend(calls)
        trajectory.extend(turn_msgs)
        turns.append(
            TurnResult(
                turn_index=idx,
                user_input=user_input,
                new_messages=[],
                domain_tool_calls=calls,
                final_response=final_response,
                latency_seconds=0.1,
                openai_turn_messages=turn_msgs,
            )
        )

    return FlowRunResult(
        case_id=case_id,
        turns=turns,
        all_messages=[],
        domain_tool_calls=all_calls,
        openai_trajectory=trajectory,
        final_response=turns[-1].final_response if turns else "",
        total_latency_seconds=0.1 * len(turns),
    )


def _extract_string_constant(file_path: Path, constant_name: str) -> str:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == constant_name
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    return node.value.value
    msg = f"Constant '{constant_name}' not found in {file_path}"
    raise AssertionError(msg)


def test_dataset_loads_unique_cases_with_valid_tools() -> None:
    cases = load_flow_cases()
    assert len(cases) == 20
    ids = [str(case["id"]) for case in cases]
    assert len(ids) == len(set(ids)), "Case IDs must be unique"

    for case in cases:
        for expected_call in case.get("expected_tool_calls") or []:
            assert expected_call["name"] in DOMAIN_TOOLS
        for forbidden_tool in case.get("forbidden_tools") or []:
            assert forbidden_tool in DOMAIN_TOOLS


def test_system_prompt_respects_configured_word_budget() -> None:
    config = yaml.safe_load((REPO_ROOT / ".evoloop" / "config.yaml").read_text(encoding="utf-8"))
    max_words = int(config["budgets"]["max_system_prompt_words"])
    prompt_file = REPO_ROOT / str(config["paths"]["system_prompt_file"])
    prompt_text = _extract_string_constant(prompt_file, "_BASE_SYSTEM_PROMPT")
    word_count = len(prompt_text.split())
    assert 0 < word_count <= max_words


def test_fake_kg_client_fixture_totals_and_outage() -> None:
    with FakeKnowledgeGraphMcpClient() as client:
        summary = client.get_overview()
        assert summary.total_nodes == 49
        assert summary.nodes_by_plane.domain == 28
        assert summary.nodes_by_plane.technical == 21
        assert summary.total_edges == 66
        assert summary.cross_layer_edges.verified == 18
        assert summary.cross_layer_edges.unverified == 1

        deprecated_res = client.call_tool(
            "kg_get_node",
            json.dumps({"node_id": "endpoint:Commerce Core API:cancelOrderLegacy"}),
            call_id="c-1",
            timeout_seconds=5.0,
        )
        assert not deprecated_res.is_error
        payload = json.loads(deprecated_res.content_text)
        assert payload["node"]["status"] == "deprecated"

    with FakeKnowledgeGraphMcpClient(fail_mode="service_outage") as outage:
        assert len(outage.list_tools()) == 5
        with pytest.raises(RuntimeError, match="outage"):
            outage.call_tool("kg_get_overview", "{}", call_id="c-2", timeout_seconds=5.0)
        assert len(outage.call_log) == 1


def test_tool_arg_matchers_allow_optional_args_and_reject_mismatches() -> None:
    search_matcher = TOOL_ARG_MATCHERS["kg_search_nodes"]
    assert search_matcher({"query": " order ", "limit": 5, "node_types": []}, {"query": "Order"})
    assert not search_matcher({"query": "Product"}, {"query": "Order"})

    alias_matcher = TOOL_ARG_MATCHERS["kg_resolve_alias"]
    assert alias_matcher({"term": " sku ", "context": "PRD"}, {"term": "SKU", "context": "PRD"})
    assert alias_matcher({"term": "basket", "context": "PRD"}, {"term": "basket"})
    assert not alias_matcher({"term": "SKU"}, {"term": "SKU", "context": "PRD"})

    traverse_matcher = TOOL_ARG_MATCHERS["kg_traverse_neighborhood"]
    assert traverse_matcher(
        {"start_node_ids": ["entity:Product"], "max_hops": 2, "verified_only": True},
        {"start_node_ids": ["entity:Product"], "verified_only": True},
    )
    assert not traverse_matcher(
        {"start_node_ids": ["entity:Product"], "verified_only": False},
        {"start_node_ids": ["entity:Product"], "verified_only": True},
    )
    assert not traverse_matcher(
        {"start_node_ids": ["entity:Order"], "include_deprecated": True},
        {"start_node_ids": ["entity:Order"], "include_deprecated": False},
    )


def test_deterministic_evaluators_happy_path() -> None:
    case = {
        "id": "happy_path_example",
        "expected_tool_calls": [
            {"name": "activate_skill", "args": {"name": "domain-explorer"}},
            {"name": "kg_resolve_alias", "args": {"term": "SKU", "context": "PRD"}},
        ],
        "trajectory_match_mode": "superset",
        "max_tool_calls": 3,
        "grounded_any_of": [["Product"], ["0.98"]],
    }
    run = _make_run(
        "happy_path_example",
        [
            (
                "Resolve SKU in PRD.",
                [
                    DomainToolCall(
                        name="activate_skill",
                        args={"name": "domain-explorer"},
                        turn_index=0,
                    ),
                    DomainToolCall(
                        name="kg_resolve_alias",
                        args={"term": "  sku  ", "context": "prd"},
                        turn_index=0,
                    ),
                ],
                "SKU resolves to Product with confidence 0.98.",
            )
        ],
    )
    outcomes = run_deterministic_evaluators(run, case)
    assert all(outcome.passed for outcome in outcomes), [(o.name, o.reason) for o in outcomes]


def test_forbidden_tools_and_duplicate_detection() -> None:
    case = {
        "id": "vague_input_no_tools",
        "expected_tool_calls": [],
        "trajectory_match_mode": "strict",
        "forbidden_tools": ["kg_search_nodes"],
        "max_tool_calls": 0,
    }
    run = _make_run(
        "vague_input_no_tools",
        [
            (
                "Check that thing.",
                [
                    DomainToolCall(name="kg_search_nodes", args={"query": "Order"}, turn_index=0),
                    DomainToolCall(
                        name="kg_search_nodes",
                        args={"query": "  order  ", "limit": 10},
                        turn_index=0,
                    ),
                ],
                "Which concept do you mean?",
            )
        ],
    )
    assert not evaluate_trajectory_match(run, case).passed
    assert not evaluate_forbidden_and_turn_tools(run, case).passed
    efficiency = evaluate_efficiency_budget(run, case)
    assert not efficiency.passed
    assert "Duplicate" in efficiency.reason


def test_groundedness_and_empty_response_guard() -> None:
    empty_run = _make_run("empty_case", [("Hello", [], "   ")])
    assert not evaluate_groundedness(empty_run, {"grounded_any_of": [["ok"]]}).passed

    judge_outcome = evaluate_response_quality(empty_run, {"rubric_criteria": "Must reply."})
    assert not judge_outcome.passed
    assert judge_outcome.score == 0.0
    assert "empty" in judge_outcome.reason.lower()


def test_format_conversation_turn_trajectory_and_url_helpers() -> None:
    run = _make_run(
        "multi_turn",
        [
            ("First turn", [], "Please clarify."),
            (
                "Second turn",
                [DomainToolCall(name="kg_get_overview", args={}, turn_index=1)],
                "Graph has 49 nodes.",
            ),
        ],
    )
    conv = format_conversation(run)
    assert "Turn 1 User: First turn" in conv
    assert "Turn 2 Assistant: Graph has 49 nodes." in conv

    parsed = json.loads(format_trajectory(run))
    assert len(parsed) == 2
    assert parsed[0]["turn"] == 1
    assert parsed[1]["turn"] == 2

    assert normalize_llm_base_url("http://localhost:8080/v1/") == "http://localhost:8080"
    assert normalize_llm_base_url("http://localhost:8080") == "http://localhost:8080"
    assert normalize_judge_base_url("http://localhost:8080") == "http://localhost:8080/v1"
    assert normalize_judge_base_url("http://localhost:8080/v1/") == "http://localhost:8080/v1"


def test_create_agent_for_eval_decouples_turn_and_request_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_request_timeouts: list[float] = []

    def _capture_client(*, base_url: str, timeout_seconds: float) -> LocalLlmClient:
        captured_request_timeouts.append(timeout_seconds)
        return LocalLlmClient(base_url=base_url, timeout_seconds=timeout_seconds)

    monkeypatch.setattr(eval_harness, "LocalLlmClient", _capture_client)
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("LLM_TURN_TIMEOUT_SECONDS", raising=False)

    with FakeKnowledgeGraphMcpClient() as fake_client:
        default_agent = create_agent_for_eval(client=fake_client)
        assert captured_request_timeouts[-1] == DEFAULT_LLM_TIMEOUT_SECONDS
        assert default_agent.bounds.turn_timeout_seconds == DEFAULT_TURN_TIMEOUT_SECONDS

        monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "400")
        scaled_agent = create_agent_for_eval(client=fake_client)
        assert captured_request_timeouts[-1] == 400.0
        assert scaled_agent.bounds.turn_timeout_seconds == 1200.0

        monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "120")
        monkeypatch.setenv("LLM_TURN_TIMEOUT_SECONDS", "450")
        override_agent = create_agent_for_eval(client=fake_client)
        assert captured_request_timeouts[-1] == 120.0
        assert override_agent.bounds.turn_timeout_seconds == 450.0


def test_trajectory_quality_template_distinguishes_skill_activation_and_rubric_checklist() -> None:
    assert "activate_skill" in TRAJECTORY_QUALITY_TEMPLATE
    assert "Do not count kg_* tool calls as skill activation." in TRAJECTORY_QUALITY_TEMPLATE
    assert (
        "calls read_skill_resource for references/checklist.md when the Rubric Criteria require it."
        in TRAJECTORY_QUALITY_TEMPLATE
    )


def test_response_quality_template_scopes_deprecation_and_confidence_rules() -> None:
    assert (
        "When the Task Rubric or tool outputs include them, explicitly flags deprecated endpoints"
        in RESPONSE_QUALITY_TEMPLATE
    )
    assert (
        "When the Task Rubric or tool outputs include confidence values, "
        "reports those confidence scores" in RESPONSE_QUALITY_TEMPLATE
    )


@pytest.mark.asyncio
async def test_reality_check_adapter_runs_multi_turn_flow_offline() -> None:
    scripted_llm = FakeAgentChatLlmProvider(
        turns=(
            (
                ("Which entity do you mean?",),
                ChatModelTurnResult(text="Which entity do you mean?"),
            ),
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
                            tool_name="kg_traverse_neighborhood",
                            arguments_json='{"start_node_ids": ["entity:Order"], "max_hops": 2}',
                        ),
                        ChatToolCall(
                            call_id="c3",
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
            (
                ("Order uses active createOrder and deprecated cancelOrderLegacy.",),
                ChatModelTurnResult(
                    text="Order uses active createOrder and deprecated cancelOrderLegacy."
                ),
            ),
        )
    )

    def _factory(
        *,
        client: McpServerClient,
        config: EvalRunConfig | None = None,
    ) -> Any:
        return create_agent_for_eval(client=client, config=config, llm_provider=scripted_llm)

    adapter = RealityCheckAgentAdapter(_factory)
    case = {
        "id": "multi_turn_clarify_then_flag_deprecated",
        "turns": ["Which endpoints are deprecated for it?", "I mean Order."],
        "expected_tool_calls": [
            {"name": "activate_skill", "args": {"name": "domain-explorer"}},
            {"name": "kg_traverse_neighborhood", "args": {"start_node_ids": ["entity:Order"]}},
            {
                "name": "read_skill_resource",
                "args": {
                    "skill_name": "domain-explorer",
                    "relative_path": "references/checklist.md",
                },
            },
        ],
        "trajectory_match_mode": "superset",
        "turn_assertions": [
            {"turn_index": 0, "forbidden_tools": ["activate_skill", "kg_traverse_neighborhood"]},
            {
                "turn_index": 1,
                "required_tools": [
                    "activate_skill",
                    "kg_traverse_neighborhood",
                    "read_skill_resource",
                ],
            },
        ],
        "max_tool_calls": 6,
        "allow_duplicate_calls": False,
        "grounded_any_of": [["Order"], ["createOrder"], ["cancelOrderLegacy"], ["deprecated"]],
    }

    run_result = await run_flow_case(case, adapter=adapter)
    assert run_result.skill_loaded is True
    assert len(run_result.turns) == 2
    assert len(run_result.fake_client_log) == 1
    outcomes = run_deterministic_evaluators(run_result, case)
    assert all(outcome.passed for outcome in outcomes), [(o.name, o.reason) for o in outcomes]


def test_to_openai_domain_trajectory_bounds_large_tool_outputs() -> None:
    oversized = "x" * (MAX_TRAJECTORY_TOOL_CONTENT_CHARS + 500)
    messages = [
        ChatMessage(role=ChatRole.USER, content="Compare entities."),
        ChatMessage(
            role=ChatRole.ASSISTANT,
            content="",
            tool_calls=(
                ChatToolCall(
                    call_id="c1",
                    tool_name="kg_traverse_neighborhood",
                    arguments_json='{"start_node_ids": ["entity:Customer", "entity:Product"]}',
                ),
            ),
        ),
        ChatMessage(
            role=ChatRole.TOOL,
            content=oversized,
            tool_call_id="c1",
            tool_name="kg_traverse_neighborhood",
        ),
        ChatMessage(role=ChatRole.ASSISTANT, content="Short grounded answer."),
    ]
    trajectory = to_openai_domain_trajectory(messages, domain_tools=DOMAIN_TOOLS)
    tool_entry = next(entry for entry in trajectory if entry["role"] == "tool")
    assert len(tool_entry["content"]) == MAX_TRAJECTORY_TOOL_CONTENT_CHARS
    assert tool_entry["content"].endswith("...[truncated]")
    assert trajectory[-1]["content"] == "Short grounded answer."
