"""Deterministic evaluators for agentic flow trajectories and outputs."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, cast

from agentevals.trajectory.match import (  # type: ignore[import-untyped]  # agentevals ships no py.typed
    create_trajectory_match_evaluator,
)

from evals.adapter import DomainToolCall, FlowRunResult

ArgMatcher = Callable[[dict[str, Any], dict[str, Any]], bool]
ArgNormalizer = Callable[[dict[str, Any]], dict[str, Any]]
TrajectoryMode = Literal["strict", "unordered", "subset", "superset"]

_VALID_TRAJECTORY_MODES: frozenset[str] = frozenset({"strict", "unordered", "subset", "superset"})
_DEFAULT_SEARCH_LIMIT = 10
_DEFAULT_MAX_HOPS = 1


def _norm_str(value: object) -> str:
    return str(value).strip().casefold()


def _norm_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted(str(item).strip() for item in value if str(item).strip())


def _match_search_nodes_args(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    """Match kg_search_nodes calls on query and any explicitly expected optional filters."""
    if _norm_str(actual.get("query", "")) != _norm_str(expected.get("query", "")):
        return False
    if "node_types" in expected and _norm_str_list(actual.get("node_types")) != _norm_str_list(
        expected.get("node_types")
    ):
        return False
    if "include_deprecated" in expected and bool(actual.get("include_deprecated", True)) is not (
        bool(expected["include_deprecated"])
    ):
        return False
    return not (
        "limit" in expected and actual.get("limit", _DEFAULT_SEARCH_LIMIT) != expected["limit"]
    )


def _match_resolve_alias_args(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    """Match kg_resolve_alias calls on normalized term and optional context when expected."""
    if _norm_str(actual.get("term", "")) != _norm_str(expected.get("term", "")):
        return False
    if "context" in expected:
        actual_context = actual.get("context")
        if actual_context is None:
            return False
        return _norm_str(actual_context) == _norm_str(expected["context"])
    return True


def _match_traverse_neighborhood_args(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    """Match kg_traverse_neighborhood calls on seed node IDs and explicitly expected filters."""
    expected_seeds = set(_norm_str_list(expected.get("start_node_ids")))
    actual_seeds = set(_norm_str_list(actual.get("start_node_ids")))
    if not expected_seeds or not expected_seeds.issubset(actual_seeds):
        return False
    if "verified_only" in expected and bool(actual.get("verified_only", False)) is not bool(
        expected["verified_only"]
    ):
        return False
    if "include_deprecated" in expected and bool(actual.get("include_deprecated", True)) is not (
        bool(expected["include_deprecated"])
    ):
        return False
    if "direction" in expected and actual.get("direction", "both") != expected["direction"]:
        return False
    if "max_hops" in expected and actual.get("max_hops", _DEFAULT_MAX_HOPS) != expected["max_hops"]:
        return False
    return not (
        "edge_types" in expected
        and _norm_str_list(actual.get("edge_types")) != _norm_str_list(expected.get("edge_types"))
    )


def _normalize_search_nodes_args(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "query": _norm_str(args.get("query", "")),
        "node_types": _norm_str_list(args.get("node_types")),
        "include_deprecated": bool(args.get("include_deprecated", True)),
        "limit": args.get("limit", _DEFAULT_SEARCH_LIMIT),
    }


def _normalize_resolve_alias_args(args: dict[str, Any]) -> dict[str, Any]:
    normalized: dict[str, Any] = {"term": _norm_str(args.get("term", ""))}
    if args.get("context") is not None:
        normalized["context"] = _norm_str(args["context"])
    return normalized


def _normalize_traverse_neighborhood_args(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "start_node_ids": _norm_str_list(args.get("start_node_ids")),
        "edge_types": _norm_str_list(args.get("edge_types")),
        "direction": str(args.get("direction", "both")).strip(),
        "max_hops": args.get("max_hops", _DEFAULT_MAX_HOPS),
        "verified_only": bool(args.get("verified_only", False)),
        "include_deprecated": bool(args.get("include_deprecated", True)),
    }


TOOL_ARG_MATCHERS: dict[str, ArgMatcher] = {
    "kg_search_nodes": _match_search_nodes_args,
    "kg_resolve_alias": _match_resolve_alias_args,
    "kg_traverse_neighborhood": _match_traverse_neighborhood_args,
}

TOOL_ARG_NORMALIZERS: dict[str, ArgNormalizer] = {
    "kg_search_nodes": _normalize_search_nodes_args,
    "kg_resolve_alias": _normalize_resolve_alias_args,
    "kg_traverse_neighborhood": _normalize_traverse_neighborhood_args,
}


@dataclass(frozen=True)
class EvalOutcome:
    """Standardized result for a single evaluator check."""

    name: str
    passed: bool
    score: float
    reason: str


def _build_reference_trajectory(expected_tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not expected_tool_calls:
        return []
    return [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": tc["name"],
                        "arguments": json.dumps(tc.get("args") or {}, sort_keys=True),
                    }
                }
                for tc in expected_tool_calls
            ],
        }
    ]


def evaluate_trajectory_match(
    run: FlowRunResult,
    case: dict[str, Any],
    *,
    tool_args_match_overrides: dict[str, ArgMatcher] | None = None,
) -> EvalOutcome:
    """Compare captured domain tool calls against expected reference tool calls."""
    expected_calls: list[dict[str, Any]] = list(case.get("expected_tool_calls") or [])
    raw_mode = str(case.get("trajectory_match_mode", "unordered"))
    if raw_mode not in _VALID_TRAJECTORY_MODES:
        msg = f"Unsupported trajectory_match_mode: {raw_mode!r}"
        raise ValueError(msg)
    mode = cast(TrajectoryMode, raw_mode)

    if not expected_calls:
        if mode == "strict":
            passed = len(run.domain_tool_calls) == 0
            actual = [(call.name, call.args) for call in run.domain_tool_calls]
            reason = (
                "No domain tool calls occurred as expected."
                if passed
                else f"Expected 0 domain tool calls, got: {actual}"
            )
            return EvalOutcome(
                name="trajectory_match",
                passed=passed,
                score=1.0 if passed else 0.0,
                reason=reason,
            )
        return EvalOutcome(
            name="trajectory_match",
            passed=True,
            score=1.0,
            reason=f"No mandatory reference tool calls required (mode={mode}).",
        )

    overrides = (
        tool_args_match_overrides if tool_args_match_overrides is not None else TOOL_ARG_MATCHERS
    )
    evaluator = create_trajectory_match_evaluator(
        trajectory_match_mode=mode,
        tool_args_match_mode="exact",
        tool_args_match_overrides=overrides or None,
    )
    reference_outputs = _build_reference_trajectory(expected_calls)
    result = evaluator(outputs=run.openai_trajectory, reference_outputs=reference_outputs)
    passed = bool(result.get("score"))
    actual_summary = [(call.name, call.args) for call in run.domain_tool_calls]
    expected_summary = [(call["name"], call.get("args", {})) for call in expected_calls]
    reason = (
        f"Trajectory matched ({mode}): {actual_summary}"
        if passed
        else f"Trajectory mismatch ({mode}). Expected {expected_summary}, got {actual_summary}"
    )
    return EvalOutcome(
        name="trajectory_match",
        passed=passed,
        score=1.0 if passed else 0.0,
        reason=reason,
    )


def evaluate_forbidden_and_turn_tools(
    run: FlowRunResult,
    case: dict[str, Any],
) -> EvalOutcome:
    """Verify overall forbidden tools and per-turn forbidden or required tool rules."""
    violations: list[str] = []

    overall_forbidden = set(case.get("forbidden_tools") or [])
    if overall_forbidden:
        called = [call.name for call in run.domain_tool_calls if call.name in overall_forbidden]
        if called:
            violations.append(f"Forbidden tool(s) called: {called}")

    for assertion in case.get("turn_assertions") or []:
        turn_idx = int(assertion["turn_index"])
        if turn_idx >= len(run.turns):
            violations.append(f"Turn {turn_idx} missing from run (only {len(run.turns)} turns).")
            continue

        turn_tool_names = [call.name for call in run.turns[turn_idx].domain_tool_calls]
        turn_forbidden = set(assertion.get("forbidden_tools") or [])
        bad = [name for name in turn_tool_names if name in turn_forbidden]
        if bad:
            violations.append(f"Turn {turn_idx} called forbidden tool(s): {bad}")

        turn_required = list(assertion.get("required_tools") or [])
        missing = [name for name in turn_required if name not in turn_tool_names]
        if missing:
            violations.append(
                f"Turn {turn_idx} missed required tool(s): {missing} (called: {turn_tool_names})"
            )

    passed = len(violations) == 0
    return EvalOutcome(
        name="tool_policy",
        passed=passed,
        score=1.0 if passed else 0.0,
        reason="All tool policy and per-turn constraints satisfied."
        if passed
        else "; ".join(violations),
    )


def _canonical_call_key(call: DomainToolCall) -> tuple[int, str, str]:
    normalizer = TOOL_ARG_NORMALIZERS.get(call.name)
    normalized_args = normalizer(dict(call.args)) if normalizer else dict(call.args)
    return (call.turn_index, call.name, json.dumps(normalized_args, sort_keys=True))


def evaluate_efficiency_budget(
    run: FlowRunResult,
    case: dict[str, Any],
) -> EvalOutcome:
    """Check the domain tool-call budget and detect redundant duplicate tool calls."""
    issues: list[str] = []
    max_calls = case.get("max_tool_calls")
    if max_calls is not None and len(run.domain_tool_calls) > int(max_calls):
        issues.append(f"Exceeded max_tool_calls ({len(run.domain_tool_calls)} > {max_calls}).")

    if not case.get("allow_duplicate_calls", False):
        seen: set[tuple[int, str, str]] = set()
        duplicates: list[str] = []
        for call in run.domain_tool_calls:
            key = _canonical_call_key(call)
            if key in seen:
                duplicates.append(f"turn {call.turn_index}: {call.name}({call.args})")
            seen.add(key)
        if duplicates:
            issues.append(f"Duplicate redundant tool call(s) detected: {duplicates}")

    passed = len(issues) == 0
    return EvalOutcome(
        name="efficiency_budget",
        passed=passed,
        score=1.0 if passed else 0.0,
        reason=f"Within budget ({len(run.domain_tool_calls)} tool calls, no duplicate loops)."
        if passed
        else "; ".join(issues),
    )


def evaluate_groundedness(
    run: FlowRunResult,
    case: dict[str, Any],
) -> EvalOutcome:
    """Verify expected grounded tokens appear in the final answer and forbidden strings do not."""
    response_lower = run.final_response.lower()
    issues: list[str] = []

    if not response_lower.strip():
        issues.append("Final agent response is empty.")
    else:
        issues.extend(
            f"Expected one of {group} in final response."
            for group in case.get("grounded_any_of") or []
            if not any(token.lower() in response_lower for token in group)
        )
        issues.extend(
            f"Found forbidden substring {forbidden!r} in final response."
            for forbidden in case.get("forbidden_substrings") or []
            if forbidden.lower() in response_lower
        )

    passed = len(issues) == 0
    return EvalOutcome(
        name="groundedness",
        passed=passed,
        score=1.0 if passed else 0.0,
        reason="Final response is grounded in expected tool outputs."
        if passed
        else "; ".join(issues),
    )


def run_deterministic_evaluators(
    run: FlowRunResult,
    case: dict[str, Any],
) -> list[EvalOutcome]:
    """Run all deterministic evaluators for a single agentic flow run."""
    return [
        evaluate_trajectory_match(run, case),
        evaluate_forbidden_and_turn_tools(run, case),
        evaluate_efficiency_budget(run, case),
        evaluate_groundedness(run, case),
    ]
