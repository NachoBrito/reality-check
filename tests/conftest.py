"""Pytest configuration and CLI options for agentic flow evaluations."""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register CLI flags for live agentic flow evaluations."""
    parser.addoption(
        "--run-live-agent",
        action="store_true",
        default=False,
        help="Run end-to-end agentic flow evals against the configured LLM server.",
    )
    parser.addoption(
        "--run-judge",
        action="store_true",
        default=False,
        help="Run LLM-as-a-Judge rubric evaluators on live agent flows.",
    )
    parser.addoption(
        "--llm-base-url",
        action="store",
        default=None,
        help="Override LLM_BASE_URL for live agentic flow evaluations.",
    )
    parser.addoption(
        "--llm-model",
        action="store",
        default=None,
        help="Pin an explicit model ID for live agentic flow evaluations.",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Register the live_agent pytest marker."""
    config.addinivalue_line(
        "markers",
        "live_agent: marks end-to-end tests that require a running LLM server.",
    )


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """Skip live_agent tests unless the caller passes --run-live-agent."""
    if config.getoption("--run-live-agent"):
        return
    skip_live = pytest.mark.skip(reason="Pass --run-live-agent to run live LLM flow evals.")
    for item in items:
        if "live_agent" in item.keywords:
            item.add_marker(skip_live)
