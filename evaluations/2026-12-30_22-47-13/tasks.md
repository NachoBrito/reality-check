# Proposed Improvement Tasks: 2026-12-30_22-47-13

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Add deterministic MCP guardrails for excluded `DomainEntity` search seeds, omitted resolved entities, and filtered `edge_types` traversals so all 20 scenarios pass `6/6` checks (`120/120`).

---

## 1. Code Fixes

- [x] **Surface excluded `DomainEntity` seed IDs in `_exec_search_nodes` and tighten `node_types` schema** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `happy_path_verified_vs_inferred_product` (`trajectory_match`, `groundedness`, `trajectory_quality`).
  - *Required change:*
    - In `_exec_search_nodes`, if `req.node_types` is non-empty and excludes `NodeType.DOMAIN_ENTITY`, run `self.search_nodes` for `req.query` restricted to `(NodeType.DOMAIN_ENTITY,)` with `limit=3`.
    - Keep `KnowledgeGraphMcpService.search_nodes` strict so the typed application contract stays unchanged.
    - If that lookup finds matching `DomainEntity` nodes, include `matching_domain_entities` (sorted node IDs) in the payload.
    - Append one `next_step` sentence stating that `node_types` excluded those `DomainEntity` IDs and directing the model to seed `kg_traverse_neighborhood` with them.
    - Update the `kg_search_nodes` `node_types` schema description to warn that omitting `node_types` returns `DomainEntity` seed IDs for cross-layer queries.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` for technical-only `node_types` searches that exclude a matching `DomainEntity`, and for searches that include `DomainEntity`. Run all repository quality gates.

- [x] **Surface excluded connected edge types and always emit anti-fabrication guidance in `_exec_traverse`** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `multi_turn_alias_then_cross_layer_followup` (`groundedness`, `response_quality`) and `multi_entity_buyer_and_item_comparison` (`trajectory_match`, `groundedness`, `response_quality`).
  - *Required change:*
    - In `_exec_traverse`, if `req.edge_types` is non-empty, compute `excluded_edge_types` by comparing returned edge types against an unfiltered traversal for the same seeds, direction, hops, and flags.
    - If `excluded_edge_types` is non-empty, add `excluded_edge_types` to the payload and instruct the model in `_build_traverse_next_step` to re-call `kg_traverse_neighborhood` with `edge_types` omitted when mapping attributes, rules, UI components, or cross-layer links.
    - Move the anti-fabrication sentence ("Never write example or hypothetical URL paths, endpoints, schemas, rules, or UI components for absent artifact types.") outside `if not req.edge_types` so every traversal emits it.
    - In `_build_traverse_next_step`, add one sentence instructing the model to traverse any other already-resolved entity ID omitted from `seed_node_ids` instead of answering from its summary description.
    - In `_build_resolve_alias_match_next_step`, add one sentence forbidding inference of attributes or UI components from an entity `description`.
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 5 (Context, Prompt, and Attention Budget), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` covering `excluded_edge_types`, unconditional anti-fabrication wording, omitted resolved-entity traversal reminders, and alias description warnings. Run all repository quality gates.

---

## 2. Skill and Agent Memory Updates

- [x] **Reinforce omit-`node_types` and multi-alias batching rules in `domain-explorer`** (`src/reality_check/skills/domain-explorer/SKILL.md`, `tests/integration/infrastructure/test_skills_loader.py`):
  - *Behavioral target:* Reinforces `happy_path_verified_vs_inferred_product` and `multi_entity_buyer_and_item_comparison`.
  - *Required change:*
    - In `SKILL.md` Rule 5, state explicitly to omit `node_types` for cross-layer entity queries so `kg_search_nodes` returns the `DomainEntity` seed ID.
    - In `SKILL.md` Rule 4, state explicitly to traverse every resolved entity ID together and never infer attributes or UI components from an entity description.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Verified `skill_loaded: True` on all 3 failing scenarios before proposing skill edits. Violates zero principles.
  - *Verification:* Update assertions in `tests/integration/infrastructure/test_skills_loader.py` for Rules 4 and 5. Run `uv run pytest`.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and verify valid product behavior.
