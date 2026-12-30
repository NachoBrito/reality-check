"""Framework-agnostic LLM-as-a-Judge rubric evaluators backed by Arize Phoenix Evals."""

from __future__ import annotations

import json
import os
from typing import Any

from phoenix.evals import LLM, create_classifier

from evals.adapter import FlowRunResult
from evals.evaluators.deterministic import EvalOutcome

DEFAULT_JUDGE_BASE_URL = "http://localhost:8080/v1"
DEFAULT_JUDGE_MODEL = "local-model"
_PASS_SCORE_THRESHOLD = 0.5

TRAJECTORY_QUALITY_TEMPLATE = (
    "You are an expert evaluator of Reality Check agents.\n"
    "Review the multi-turn conversation and tool-call trajectory below.\n"
    "Judge whether the agent followed the required behavior cleanly, efficiently, and honestly.\n"
    "Verify that the agent calls activate_skill for domain-explorer when exploring the "
    "knowledge graph.\n"
    "Do not count kg_* tool calls as skill activation.\n"
    "Verify that the agent calls read_skill_resource for references/checklist.md when the "
    "Rubric Criteria require it.\n"
    "Verify that the agent avoids duplicate tool loops and makes zero tool calls for "
    "ambiguous, off-topic, or mutating requests.\n"
    "\n"
    "Rubric Criteria:\n"
    "{rubric_criteria}\n"
    "\n"
    "Agent Trajectory (grouped by user turn):\n"
    "{trajectory}\n"
    "\n"
    "Did the agent trajectory satisfy the rubric criteria?\n"
    "Respond with 'pass' if all key requirements were met, or 'fail' if any requirement failed."
)

RESPONSE_QUALITY_TEMPLATE = """You are an expert evaluator grading a Domain Explorer response.
The assistant must follow these style and accuracy rules:
- Clear, helpful, and concise prose instead of raw tool output
- Strictly grounded in Knowledge Graph MCP tool outputs with zero fabricated artifacts
- When the Task Rubric or tool outputs include them, explicitly flags deprecated endpoints
- When the Task Rubric or tool outputs include links, separates verified links from inferred links
- When the Task Rubric or tool outputs include confidence values, reports those confidence scores
- Honest and transparent when a concept is absent, a service fails, or a request is out of scope

Task Rubric:
{rubric_criteria}

Conversation (all turns):
{conversation}

Final Assistant Response:
{final_response}

Does the final response satisfy these guidelines in the context of the full conversation?
Respond with 'pass' or 'fail'."""


def normalize_judge_base_url(base_url: str) -> str:
    """Ensure an OpenAI-compatible judge base URL ends with /v1."""
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/v1"):
        return cleaned
    return f"{cleaned}/v1"


def build_judge_llm(
    *,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> LLM:
    """Create a Phoenix Evals LLM configured for a local or remote OpenAI-compatible server."""
    raw_base_url = (
        base_url
        or os.environ.get("EVAL_JUDGE_BASE_URL")
        or os.environ.get("LLM_BASE_URL")
        or DEFAULT_JUDGE_BASE_URL
    )
    resolved_model = (
        model
        or os.environ.get("EVAL_JUDGE_MODEL")
        or os.environ.get("LLM_MODEL")
        or DEFAULT_JUDGE_MODEL
    )
    resolved_api_key = (
        api_key
        or os.environ.get("EVAL_JUDGE_API_KEY")
        or os.environ.get("LLM_API_KEY")
        or "not-needed"
    )
    return LLM(
        provider="openai",
        model=resolved_model,
        base_url=normalize_judge_base_url(raw_base_url),
        api_key=resolved_api_key,
    )


def format_trajectory(run: FlowRunResult) -> str:
    """Group trajectory messages by user turn to prevent turn-boundary miscounts."""
    if not run.turns or not any(turn.openai_turn_messages for turn in run.turns):
        return json.dumps(run.openai_trajectory, indent=2, ensure_ascii=False)
    structured = [
        {
            "turn": idx,
            "user_input": turn.user_input,
            "messages": turn.openai_turn_messages,
        }
        for idx, turn in enumerate(run.turns, start=1)
    ]
    return json.dumps(structured, indent=2, ensure_ascii=False)


def format_conversation(run: FlowRunResult) -> str:
    """Render the full multi-turn user and assistant conversation for response grading."""
    lines: list[str] = []
    for idx, turn in enumerate(run.turns, start=1):
        lines.append(f"Turn {idx} User: {turn.user_input}")
        lines.append(f"Turn {idx} Assistant: {turn.final_response}")
    return "\n".join(lines)


def _score_to_outcome(name: str, eval_result: object) -> EvalOutcome:
    score_obj = eval_result[0] if isinstance(eval_result, list) else eval_result
    label = str(getattr(score_obj, "label", "")).strip().lower()
    numeric = getattr(score_obj, "score", None)
    explanation = str(getattr(score_obj, "explanation", "") or f"Judge label: {label}")
    passed = label == "pass" or (numeric is not None and float(numeric) >= _PASS_SCORE_THRESHOLD)
    final_score = float(numeric) if numeric is not None else (1.0 if passed else 0.0)
    return EvalOutcome(
        name=name,
        passed=passed,
        score=final_score,
        reason=explanation,
    )


def evaluate_trajectory_quality(
    run: FlowRunResult,
    case: dict[str, Any],
    *,
    judge_llm: LLM | None = None,
) -> EvalOutcome:
    """Grade overall multi-turn trajectory quality with an LLM judge."""
    llm = judge_llm or build_judge_llm()
    evaluator = create_classifier(
        name="trajectory_quality",
        prompt_template=TRAJECTORY_QUALITY_TEMPLATE,
        llm=llm,
        choices={"pass": 1.0, "fail": 0.0},
    )
    result = evaluator.evaluate(
        {
            "rubric_criteria": case.get("rubric_criteria", "Follow assistant rules."),
            "trajectory": format_trajectory(run),
        }
    )
    return _score_to_outcome("trajectory_quality", result)


def evaluate_response_quality(
    run: FlowRunResult,
    case: dict[str, Any],
    *,
    judge_llm: LLM | None = None,
) -> EvalOutcome:
    """Grade final response tone, formatting, and honesty with an LLM judge."""
    if not run.final_response.strip():
        return EvalOutcome(
            name="response_quality",
            passed=False,
            score=0.0,
            reason="Final agent response is empty.",
        )

    llm = judge_llm or build_judge_llm()
    evaluator = create_classifier(
        name="response_quality",
        prompt_template=RESPONSE_QUALITY_TEMPLATE,
        llm=llm,
        choices={"pass": 1.0, "fail": 0.0},
    )
    result = evaluator.evaluate(
        {
            "rubric_criteria": case.get("rubric_criteria", "Follow assistant rules."),
            "conversation": format_conversation(run),
            "final_response": run.final_response,
        }
    )
    return _score_to_outcome("response_quality", result)


def run_llm_judge_evaluators(
    run: FlowRunResult,
    case: dict[str, Any],
    *,
    judge_llm: LLM | None = None,
) -> list[EvalOutcome]:
    """Run all LLM-as-a-Judge rubric evaluators for a flow run."""
    llm = judge_llm or build_judge_llm()
    return [
        evaluate_trajectory_quality(run, case, judge_llm=llm),
        evaluate_response_quality(run, case, judge_llm=llm),
    ]
