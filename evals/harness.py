"""Execution harness for single-turn and multi-turn domain-explorer flow evaluations."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from evals.adapter import AgentAdapter, DomainToolCall, EvalRunConfig, FlowRunResult, TurnResult
from evals.fakes import FakeDomainClient, FakeKnowledgeGraphMcpClient
from reality_check.application.agent_service import AgentChatService
from reality_check.application.ports import AgentChatLlmProvider, McpServerClient
from reality_check.domain.chat import AgentTurnBounds, ChatMessage, ChatRole, UserChatPrompt
from reality_check.infrastructure.local_llm.chat_adapter import OpenAICompatibleChatAdapter
from reality_check.infrastructure.local_llm.client import LocalLlmClient
from reality_check.infrastructure.skills.filesystem_loader import FilesystemSkillRepository
from reality_check.wiring import DEFAULT_SKILLS_DIR

DOMAIN_TOOLS: frozenset[str] = frozenset(
    {
        "activate_skill",
        "read_skill_resource",
        "kg_get_overview",
        "kg_search_nodes",
        "kg_resolve_alias",
        "kg_get_node",
        "kg_traverse_neighborhood",
    }
)
DEFAULT_DATASET_PATH: Path = Path(__file__).parent / "datasets" / "domain_explorer_flows.yaml"
DEFAULT_LLM_BASE_URL = "http://localhost:8080"
DEFAULT_LLM_MODEL = "default"
DEFAULT_LLM_TIMEOUT_SECONDS = 300.0
DEFAULT_TURN_TIMEOUT_SECONDS = 900.0
EVAL_MAX_HISTORY_MESSAGES = 100
MAX_TRAJECTORY_TOOL_CONTENT_CHARS = 1_200
_TRAJECTORY_TRUNCATION_SUFFIX = "...[truncated]"


def normalize_llm_base_url(base_url: str) -> str:
    """Normalize an OpenAI-compatible base URL for LocalLlmClient."""
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/v1"):
        return cleaned[:-3]
    return cleaned


def load_flow_cases(path: Path | str = DEFAULT_DATASET_PATH) -> list[dict[str, Any]]:
    """Load evaluation flow cases from a YAML dataset file."""
    dataset_path = Path(path)
    with dataset_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return list((data or {}).get("cases", []))


def build_fake_client(case: dict[str, Any]) -> FakeKnowledgeGraphMcpClient:
    """Create a deterministic fake MCP client configured for a specific flow case."""
    cfg = case.get("fake_client") or {}
    return FakeKnowledgeGraphMcpClient(fail_mode=cfg.get("fail_mode"))


def _decode_tool_args(arguments_json: str) -> dict[str, Any]:
    if not arguments_json.strip():
        return {}
    try:
        decoded: object = json.loads(arguments_json)
    except json.JSONDecodeError:
        return {}
    if not isinstance(decoded, dict):
        return {}
    return {str(key): value for key, value in decoded.items()}


def extract_domain_tool_calls(
    messages: list[ChatMessage],
    *,
    domain_tools: frozenset[str],
    turn_index: int = 0,
) -> list[DomainToolCall]:
    """Extract domain tool calls from ChatMessage objects for one turn."""
    calls: list[DomainToolCall] = []
    for msg in messages:
        if msg.role is ChatRole.ASSISTANT and msg.tool_calls:
            calls.extend(
                DomainToolCall(
                    name=tc.tool_name,
                    args=_decode_tool_args(tc.arguments_json),
                    turn_index=turn_index,
                    call_id=tc.call_id,
                )
                for tc in msg.tool_calls
                if tc.tool_name in domain_tools
            )
    return calls


def _bound_trajectory_tool_content(content: str) -> str:
    """Keep trajectory tool payloads compact so judge prompts fit local context limits."""
    trimmed = content.strip()
    if len(trimmed) <= MAX_TRAJECTORY_TOOL_CONTENT_CHARS:
        return trimmed
    cutoff = MAX_TRAJECTORY_TOOL_CONTENT_CHARS - len(_TRAJECTORY_TRUNCATION_SUFFIX)
    return f"{trimmed[:cutoff]}{_TRAJECTORY_TRUNCATION_SUFFIX}"


def to_openai_domain_trajectory(
    messages: list[ChatMessage],
    *,
    domain_tools: frozenset[str],
) -> list[dict[str, Any]]:
    """Convert ChatMessage history into OpenAI-style trajectory dictionaries."""
    trajectory: list[dict[str, Any]] = []
    domain_call_ids: set[str] = set()

    for msg in messages:
        if msg.role is ChatRole.USER:
            trajectory.append({"role": "user", "content": msg.content.strip()})
        elif msg.role is ChatRole.ASSISTANT:
            filtered_calls: list[dict[str, Any]] = []
            for tc in msg.tool_calls:
                if tc.tool_name in domain_tools:
                    domain_call_ids.add(tc.call_id)
                    parsed_args = _decode_tool_args(tc.arguments_json)
                    filtered_calls.append(
                        {
                            "function": {
                                "name": tc.tool_name,
                                "arguments": json.dumps(parsed_args, sort_keys=True),
                            }
                        }
                    )
            text = msg.content.strip()
            if filtered_calls:
                trajectory.append(
                    {
                        "role": "assistant",
                        "content": text,
                        "tool_calls": filtered_calls,
                    }
                )
            elif text:
                trajectory.append({"role": "assistant", "content": text})
        elif msg.role is ChatRole.TOOL and (
            msg.tool_name in domain_tools
            or (msg.tool_call_id is not None and msg.tool_call_id in domain_call_ids)
        ):
            trajectory.append(
                {"role": "tool", "content": _bound_trajectory_tool_content(msg.content)}
            )

    return trajectory


def create_agent_for_eval(
    *,
    client: McpServerClient,
    config: EvalRunConfig | None = None,
    llm_provider: AgentChatLlmProvider | None = None,
) -> AgentChatService:
    """Create an AgentChatService wired to the fake MCP client and local skills."""
    resolved_config = config or EvalRunConfig()
    timeout_raw = os.environ.get("LLM_TIMEOUT_SECONDS")
    timeout_seconds = float(timeout_raw) if timeout_raw else DEFAULT_LLM_TIMEOUT_SECONDS
    turn_timeout_raw = os.environ.get("LLM_TURN_TIMEOUT_SECONDS")
    turn_timeout_seconds = (
        float(turn_timeout_raw)
        if turn_timeout_raw
        else max(timeout_seconds * 3.0, DEFAULT_TURN_TIMEOUT_SECONDS)
    )

    provider = llm_provider
    if provider is None:
        raw_base_url = (
            resolved_config.base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL
        )
        resolved_model = resolved_config.model or os.environ.get("LLM_MODEL") or DEFAULT_LLM_MODEL
        http_client = LocalLlmClient(
            base_url=normalize_llm_base_url(raw_base_url),
            timeout_seconds=timeout_seconds,
        )
        provider = OpenAICompatibleChatAdapter(http_client, model_name=resolved_model)

    skill_repo = (
        FilesystemSkillRepository(str(DEFAULT_SKILLS_DIR)) if DEFAULT_SKILLS_DIR.is_dir() else None
    )
    return AgentChatService(
        llm_provider=provider,
        mcp_clients=(client,),
        skill_repository=skill_repo,
        bounds=AgentTurnBounds(
            turn_timeout_seconds=turn_timeout_seconds,
            max_history_messages=EVAL_MAX_HISTORY_MESSAGES,
        ),
    )


def _ignore_delta(_chunk: str) -> None:
    return None


def _never_cancelled() -> bool:
    return False


class RealityCheckAgentAdapter:
    """AgentAdapter that executes single-turn and multi-turn flows on AgentChatService."""

    def __init__(self, agent_factory: Callable[..., AgentChatService]) -> None:
        self._agent_factory = agent_factory

    async def run_case(
        self,
        case: dict[str, Any],
        *,
        fake_client: object,
        domain_tools: frozenset[str],
        config: EvalRunConfig | None = None,
    ) -> FlowRunResult:
        """Run every user turn in the case and collect full trajectory telemetry."""
        agent = self._agent_factory(client=fake_client, config=config)
        case_id = str(case["id"])
        turns: list[TurnResult] = []
        all_messages: list[ChatMessage] = []
        all_domain_calls: list[DomainToolCall] = []
        history: tuple[ChatMessage, ...] = ()
        total_latency = 0.0
        skill_loaded = False

        for turn_index, user_prompt in enumerate(case["turns"]):
            prev_len = len(history)
            started = time.perf_counter()
            outcome = agent.run_turn(
                prompt=UserChatPrompt(
                    message=str(user_prompt),
                    turn_id=f"{case_id}-turn-{turn_index}",
                ),
                history=history,
                on_text_delta=_ignore_delta,
                is_cancelled=_never_cancelled,
            )
            latency = time.perf_counter() - started
            total_latency += latency

            history = outcome.updated_history
            new_messages = list(history[prev_len:])
            all_messages.extend(new_messages)
            skill_loaded = skill_loaded or bool(outcome.activated_skills)

            turn_calls = extract_domain_tool_calls(
                new_messages,
                domain_tools=domain_tools,
                turn_index=turn_index,
            )
            all_domain_calls.extend(turn_calls)

            turns.append(
                TurnResult(
                    turn_index=turn_index,
                    user_input=str(user_prompt),
                    new_messages=new_messages,
                    domain_tool_calls=turn_calls,
                    final_response=outcome.response_text.strip(),
                    latency_seconds=latency,
                    openai_turn_messages=to_openai_domain_trajectory(
                        new_messages,
                        domain_tools=domain_tools,
                    ),
                )
            )

        final_response = turns[-1].final_response if turns else ""
        openai_trajectory = to_openai_domain_trajectory(
            all_messages,
            domain_tools=domain_tools,
        )
        call_log = list(getattr(fake_client, "call_log", []))

        return FlowRunResult(
            case_id=case_id,
            turns=turns,
            all_messages=all_messages,
            domain_tool_calls=all_domain_calls,
            openai_trajectory=openai_trajectory,
            final_response=final_response,
            total_latency_seconds=total_latency,
            fake_client_log=call_log,
            skill_loaded=skill_loaded,
        )


def build_adapter() -> AgentAdapter:
    """Return the configured AgentAdapter for Reality Check."""
    return RealityCheckAgentAdapter(create_agent_for_eval)


async def run_flow_case(
    case: dict[str, Any],
    *,
    adapter: AgentAdapter | None = None,
    config: EvalRunConfig | None = None,
) -> FlowRunResult:
    """Execute a single-turn or multi-turn evaluation case through the configured adapter."""
    resolved_adapter = adapter or build_adapter()
    fake_client = build_fake_client(case)
    try:
        return await resolved_adapter.run_case(
            case,
            fake_client=fake_client,
            domain_tools=DOMAIN_TOOLS,
            config=config,
        )
    finally:
        fake_client.close()


__all__ = [
    "DEFAULT_DATASET_PATH",
    "DEFAULT_LLM_TIMEOUT_SECONDS",
    "DEFAULT_TURN_TIMEOUT_SECONDS",
    "DOMAIN_TOOLS",
    "AgentAdapter",
    "DomainToolCall",
    "EvalRunConfig",
    "FakeDomainClient",
    "FakeKnowledgeGraphMcpClient",
    "FlowRunResult",
    "RealityCheckAgentAdapter",
    "TurnResult",
    "build_adapter",
    "build_fake_client",
    "create_agent_for_eval",
    "extract_domain_tool_calls",
    "load_flow_cases",
    "normalize_llm_base_url",
    "run_flow_case",
    "to_openai_domain_trajectory",
]
