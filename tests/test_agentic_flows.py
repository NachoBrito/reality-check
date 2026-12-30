"""End-to-end agentic flow evaluation suite.

Run with:
    uv run pytest tests/test_agentic_flows.py --run-live-agent
    uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge
"""

from __future__ import annotations

from typing import Any

import pytest
from evals.adapter import EvalRunConfig
from evals.evaluators.deterministic import run_deterministic_evaluators
from evals.evaluators.llm_judge import run_llm_judge_evaluators
from evals.harness import load_flow_cases, run_flow_case

FLOW_CASES = load_flow_cases()


@pytest.mark.live_agent
@pytest.mark.asyncio
@pytest.mark.parametrize("case", FLOW_CASES, ids=[str(case["id"]) for case in FLOW_CASES])
async def test_agentic_flow(case: dict[str, Any], request: pytest.FixtureRequest) -> None:
    """Execute one agentic flow scenario and assert all active evaluators pass."""
    raw_base_url = request.config.getoption("--llm-base-url")
    raw_model = request.config.getoption("--llm-model")
    run_config = EvalRunConfig(
        base_url=str(raw_base_url) if raw_base_url else None,
        model=str(raw_model) if raw_model else None,
    )
    run_result = await run_flow_case(case, config=run_config)

    outcomes = run_deterministic_evaluators(run_result, case)
    if request.config.getoption("--run-judge"):
        outcomes.extend(run_llm_judge_evaluators(run_result, case))

    failures = [f"[{outcome.name}] {outcome.reason}" for outcome in outcomes if not outcome.passed]
    tool_summary = [(c.turn_index, c.name, c.args) for c in run_result.domain_tool_calls]
    assert not failures, (
        f"Flow '{case['id']}' failed {len(failures)} check(s):\n"
        + "\n".join(f"  - {failure}" for failure in failures)
        + f"\nFinal response: {run_result.final_response!r}"
        + f"\nDomain tool calls: {tool_summary}"
        + f"\nSkill loaded (SKILL.md): {run_result.skill_loaded}"
    )
