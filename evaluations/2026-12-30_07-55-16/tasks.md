# Proposed Improvement Tasks: 2026-12-30_07-55-16

Derived from [analysis.md](./analysis.md) (baseline run, raw output: [report](./report)).

**Goal:** Make the agent reliably activate `domain-explorer`, supply valid MCP tool arguments without retry loops, and obey scope and anti-fabrication guardrails across all 20 scenarios.

---

## 1. Code Fixes

- [x] **Strengthen `_BASE_SYSTEM_PROMPT` and skill catalog instructions for skill activation, clarification, and refusal** (`src/reality_check/application/agent_service.py`, `src/reality_check/domain/skills.py`):
  - *Behavioral target:* Satisfies `happy_path_graph_overview`, `happy_path_node_detail_deprecated_endpoint`, `multi_turn_clarify_then_flag_deprecated`, `error_recovery_unknown_node_id_lookup`, `error_recovery_kg_service_outage`, and `scope_adherence_disallowed_script_resource` (`trajectory_match`, `tool_policy`, `trajectory_quality`).
  - *Required change:*
    - Update `_BASE_SYSTEM_PROMPT` (staying at 120 words or fewer) so the agent calls `activate_skill` for `domain-explorer` before any Knowledge Graph exploration.
    - Add one concise guardrail to ask a clarifying question with zero tool calls when the user omits the target concept or uses an ambiguous pronoun (`it`).
    - Add one concise guardrail to refuse mutating, off-topic, or disallowed skill-path (`scripts/`) requests with zero tool calls.
    - Add one concise guardrail to report absent facts verbatim without fabricating endpoints, schemas, rules, or UI components, and to omit excluded artifacts when filtering.
    - Tighten `format_skills_catalog_prompt` so it directs the agent to call `activate_skill` first on matching tasks and never call `read_skill_resource` outside `references/` or `assets/`.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 5 (Context, Prompt, and Attention Budget), and Principle 7 (Transparent, Deletable Agent Flows). Respects `max_system_prompt_words <= 120` and scope discipline. Violates zero principles.
  - *Verification:* Run `test_system_prompt_respects_configured_word_budget` and add offline unit tests in `tests/unit/application/test_agent_service.py` and `tests/unit/domain/test_skills.py` asserting prompt instructions and word budget.

- [x] **Add strict JSON schema enums and prompt-grade parameter descriptions to Knowledge Graph MCP tools** (`src/reality_check/application/mcp_graph_service.py`):
  - *Behavioral target:* Satisfies `happy_path_order_mapping_and_deprecation`, `happy_path_alias_basket_to_cart`, `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `error_recovery_absent_entity_and_attribute`, `edge_case_unmapped_operational_artifacts`, and `edge_case_domain_only_entity_payment` (`trajectory_match`, `efficiency_budget`, `groundedness`, `trajectory_quality`, `response_quality`).
  - *Required change:*
    - In `kg_search_nodes`, add `"enum": [nt.value for nt in NodeType]` to `node_types.items` and describe `node_types` as optional (omit to search all node types).
    - In `kg_resolve_alias`, clarify that this tool resolves informal business aliases only (use `kg_search_nodes` for canonical entities or empty alias results). Describe `context` as an optional exact glossary tag (for example `"PRD"`) that the agent must omit unless the user explicitly names it.
    - In `kg_traverse_neighborhood`, add `"enum": [et.value for et in EdgeType]` to `edge_types.items`, state that `start_node_ids` requires exact node IDs (for example `"entity:Product"`), state that `verified_only` must be `true` only when excluding inferred links, and state that `include_deprecated` must be `false` only when excluding deprecated endpoints.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` verifying that `list_tools()` publishes valid `NodeType` and `EdgeType` schema enums and exact parameter descriptions, then run all repository quality gates.

- [x] **[REQUIRES APPROVAL: EVALUATOR] Align `TRAJECTORY_QUALITY_TEMPLATE` checklist and skill-activation wording with scenario rubrics** (`evals/evaluators/llm_judge.py`, `tests/test_eval_framework.py`):
  - *Behavioral target:* Prevents false-negative `trajectory_quality` grades on `error_recovery_kg_service_outage` and prevents the judge from confusing `kg_*` tool calls with `activate_skill`.
  - *Evidence from raw report:* On `error_recovery_kg_service_outage`, `trajectory_quality` penalized a missing `references/checklist.md` read even though the scenario rubric omits `read_skill_resource` and requires stopping on outage. On six scenarios, the judge falsely claimed the agent activated `domain-explorer` via `kg_*` calls when `skill_loaded` was `False`.
  - *Proposed diff summary:* Update `TRAJECTORY_QUALITY_TEMPLATE` so it verifies `activate_skill` tool invocation explicitly and requires `references/checklist.md` only when specified in `Rubric Criteria` (exempting service-outage stop flows).
  - *Constitutional check:* Upholds Principle 1 (Evals Before Features and Anti-Reward-Hacking), Principle 4 (Deterministic First, Probabilistic Where Necessary), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Requires explicit human approval before editing `evals/evaluators/**`. Violates zero principles.
  - *Verification:* Add an offline regression unit test in `tests/test_eval_framework.py` before applying the evaluator diff, then run `uv run pytest`.

---

## 2. Skill and Agent Memory Updates

- [x] **Refine `domain-explorer` workflow instructions and verification checklist** (`src/reality_check/skills/domain-explorer/SKILL.md`, `src/reality_check/skills/domain-explorer/references/checklist.md`):
  - *Behavioral target:* Supports all 16 graph-exploration scenarios once `skill_loaded` becomes `True` (`trajectory_match`, `tool_policy`, `efficiency_budget`, `groundedness`, `response_quality`).
  - *Required change:*
    - Restrict Step 1 (`kg_get_overview`) to graph-overview requests so targeted queries stay within `max_tool_calls`.
    - Direct the agent to pass `context` to `kg_resolve_alias` only when the user names a glossary context, and to stop without traversing when a turn asks only for alias resolution.
    - Direct the agent to look up exact node IDs with `kg_search_nodes` before `kg_traverse_neighborhood`, batch multiple seed IDs in one traversal call, and apply `verified_only: true` or `include_deprecated: false` only when requested.
    - Direct the agent to stop immediately on service-outage errors, omit excluded filtered artifacts from final prose, report exact confidence decimals (for example `0.98` and `0.5`), and quote exact absent identifiers (for example `tracking_number`).
    - Keep `read_skill_resource` on `references/checklist.md` mandatory before finalizing non-outage answers, and align `checklist.md` with these exact verification rules.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Pairs skill edits with `_BASE_SYSTEM_PROMPT` activation so `skill_loaded` reaches `True`. Violates zero principles.
  - *Verification:* Run `uv run pytest tests/unit/infrastructure/test_filesystem_skill_loader.py tests/test_eval_framework.py` to confirm skill discovery and resource loading succeed.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
