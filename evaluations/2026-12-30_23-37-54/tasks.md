# Proposed Improvement Tasks: 2026-12-30_23-37-54

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Add deterministic traversal flags in `mcp_graph_service.py` and turn guardrails in `agent_service.py` to recover all three regressions and reach `20/20` scenarios.

---

## 1. Code Fixes

- [x] **Add `verified_only` confirmation, `absent_artifact_types`, and `unexpanded_domain_entities` to `_exec_traverse`** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `parameter_normalization_verified_only_filter` (`efficiency_budget`, `trajectory_quality`), `edge_case_domain_only_entity_payment` (`groundedness`), and `multi_entity_buyer_and_item_comparison` (`trajectory_match`, `groundedness`).
  - *Required change:*
    - Add a `verified_only` branch in `_build_traverse_next_step` confirming that inferred links stayed excluded.
    - Direct the model in that branch to keep this result and not repeat the call.
    - Compute `absent_artifact_types` in `_exec_traverse` from `BusinessRule`, `Endpoint`, `SchemaDTO`, and `UIComponent` when absent on unfiltered traversals.
    - Include `absent_artifact_types` in the payload and state in `_build_traverse_next_step` that zero further queries exist for those types.
    - Compute `unexpanded_domain_entities` in `_exec_traverse` for non-seed `DomainEntity` nodes returned at `max_hops >= 2`.
    - Include `unexpanded_domain_entities` in the payload and warn that their attributes and UI components require seeding `start_node_ids`.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` for `verified_only` hints, `absent_artifact_types`, and `unexpanded_domain_entities`. Run all repository quality gates.

- [x] **Surface untraversed resolved entities and guard premature search-only stops in `AgentChatService`** (`src/reality_check/application/agent_service.py`, `tests/unit/application/test_agent_service.py`):
  - *Behavioral target:* Fixes `multi_entity_buyer_and_item_comparison` (`trajectory_match`, `groundedness`) and `edge_case_unmapped_operational_artifacts` (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`).
  - *Required change:*
    - Record canonical entity IDs from `kg_resolve_alias` and seed IDs from `kg_traverse_neighborhood` in `_TurnTracker`.
    - If `kg_traverse_neighborhood` omits earlier resolved entity IDs in the same turn, add `untraversed_resolved_entities` to the compacted tool message.
    - If `kg_search_nodes` returns hits (`edges_included: false`) with zero traversal calls and the model stops early, issue one bounded retry prompt.
    - Instruct the model in that retry prompt to search remaining named targets and call `kg_traverse_neighborhood` before it answers.
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 5 (Context, Prompt, and Attention Budget), Principle 7 (Transparent, Deletable Agent Flows), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_agent_service.py` for `untraversed_resolved_entities` and single-retry search-only guarding. Run all repository quality gates.

---

## 2. Skill and Agent Memory Updates

- [x] **No skill or `AGENTS.md` changes required:** All 4 failing scenarios loaded `domain-explorer` (`skill_loaded: True`), and `SKILL.md` and `references/checklist.md` already specify the required rules. Upholds Principle 5 (Context, Prompt, and Attention Budget) by avoiding duplicate prompt patches.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and verify valid product behavior. Upholds Principle 1 (Evals Before Features and Anti-Reward-Hacking).
