# Proposed Improvement Tasks: 2026-12-30_09-03-34

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Eliminate the 6 remaining evaluation failures so all 20 scenarios pass `6/6` checks (`120/120`).

---

## 1. Code Fixes

- [x] **Expose skill reference unlock guidance in `activate_skill` output and `read_skill_resource` tool description** (`src/reality_check/application/agent_service.py`, `tests/unit/application/test_agent_service.py`):
  - *Behavioral target:* Satisfies `parameter_normalization_alias_casing_and_context` (`trajectory_match`, `groundedness`, `trajectory_quality`).
  - *Required change:*
    - Update the `read_skill_resource` description in `_build_skill_tool_definitions` to state that reading required `references/` files unlocks the skill's knowledge graph tools, and remove the stale `before your final answer` phrasing.
    - In `_dispatch_skill_payload` for `activate_skill`, include `required_resources` (and unlocked tool names or a concise unlock hint) when `self._skill_required_refs` gates tools behind reference onboarding.
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 7 (Transparent, Deletable Agent Flows). Respects `max_system_prompt_words` budget and scope discipline. Violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_agent_service.py` asserting that `activate_skill` returns `required_resources` and `read_skill_resource` describes reference unlocking, then run all repository quality gates.

- [x] **Clarify traversal edge direction and cross-layer tool contracts in Knowledge Graph MCP tool descriptions** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Satisfies `parameter_normalization_active_only_endpoints` (`groundedness`) and supports `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, and `edge_case_unmapped_operational_artifacts` (`trajectory_match`, `tool_policy`, `groundedness`).
  - *Required change:*
    - In `kg_traverse_neighborhood`, update the `direction` description to state that `WRITES`, `READS`, `IMPLEMENTS`, `RENDERS`, and `APPLIES_TO` edges point into `DomainEntity` nodes, so callers must keep `direction` set to `"both"` for cross-layer queries.
    - In `kg_resolve_alias`, note that it returns canonical entity summaries only and callers must run `kg_traverse_neighborhood` to inspect attributes, rules, endpoints, schemas, or UI components.
    - In `kg_search_nodes`, note that search returns node summaries without edges, so callers must follow with `kg_traverse_neighborhood` to check links even when a description says unmapped.
    - In `kg_get_node`, clarify that it inspects one user-supplied exact node ID, while cross-layer entity mapping requires `kg_traverse_neighborhood`.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` asserting the updated descriptions in `list_tools()`, then run all repository quality gates and `mutmut`.

- [x] **[REQUIRES APPROVAL: EVALUATOR] Scope `RESPONSE_QUALITY_TEMPLATE` deprecation and confidence rules to tool outputs and `Task Rubric`** (`evals/evaluators/llm_judge.py`, `tests/test_eval_framework.py`):
  - *Behavioral target:* Eliminates the judge-only false negative on `happy_path_graph_overview` (`response_quality`).
  - *Evidence from raw report:* On `happy_path_graph_overview`, all 4 deterministic checks and `trajectory_quality` passed (`5/6`), and the agent accurately reported every count from `kg_get_overview`. `response_quality` failed because `RESPONSE_QUALITY_TEMPLATE` unconditionally required confidence scores for inferred links and explicit deprecation flags even though `kg_get_overview` returns aggregate counts only.
  - *Proposed diff summary:* Update `RESPONSE_QUALITY_TEMPLATE` bullets in `evals/evaluators/llm_judge.py` so flagging deprecated endpoints and reporting confidence scores apply when present in tool outputs or required by the `Task Rubric`.
  - *Constitutional check:* Upholds Principle 1 (Evals Before Features and Anti-Reward-Hacking), Principle 4 (Deterministic First, Probabilistic Where Necessary), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Requires explicit human approval before editing `evals/evaluators/**`. Violates zero principles.
  - *Verification:* Add an offline regression unit test in `tests/test_eval_framework.py` verifying the scoped wording in `RESPONSE_QUALITY_TEMPLATE` before applying the evaluator diff, then run `uv run pytest`.

---

## 2. Skill and Agent Memory Updates

- [x] **Close post-alias, reverse-mapping, direction, and single-node workflow gaps in `domain-explorer`** (`src/reality_check/skills/domain-explorer/SKILL.md`, `tests/integration/infrastructure/test_skills_loader.py`):
  - *Behavioral target:* Satisfies `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `edge_case_unmapped_operational_artifacts`, and `parameter_normalization_active_only_endpoints` (`trajectory_match`, `tool_policy`, `groundedness`, `trajectory_quality`, `response_quality`).
  - *Required change:*
    - In Step 3, restrict `kg_get_node` to direct single-node inspection requests where the user provides an exact node ID, and explicitly direct cross-layer mapping follow-ups to `kg_traverse_neighborhood`.
    - In Step 4, add the positive rule that after `kg_resolve_alias`, if the user also asks for attributes, rules, endpoints, schemas, or UI components, the agent must call `kg_traverse_neighborhood` with the resolved entity IDs. Clarify not to pass `context` unless the user names a glossary tag in their prompt.
    - In Step 5, require `kg_traverse_neighborhood` after `kg_search_nodes` whenever the user asks about linked domain entities, attributes, endpoints, rules, schemas, or UI components, even if a node description says unmapped.
    - In Step 6, instruct keeping `direction` set to `"both"` for cross-layer queries because `WRITES` and other cross-layer edges point into `DomainEntity` nodes.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Verified `skill_loaded: True` on all affected scenarios before editing `SKILL.md`. Violates zero principles.
  - *Verification:* Run `uv run pytest tests/integration/infrastructure/test_skills_loader.py tests/test_eval_framework.py` to confirm skill loading and instructions remain valid.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
