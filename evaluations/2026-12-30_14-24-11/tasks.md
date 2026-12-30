# Proposed Improvement Tasks: 2026-12-30_14-24-11

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Fix the 1 alias-context tool contract defect and 5 skill-checklist gaps so all 20 scenarios pass `6/6` checks (`120/120`).

---

## 1. Code Fixes

- [x] **Clarify `kg_resolve_alias` context schema and add empty-match and multi-target tool hints** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `parameter_normalization_alias_casing_and_context` (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`) and reinforces `edge_case_unmapped_operational_artifacts`.
  - *Required change:*
    - Update `kg_resolve_alias` `context` description to accept only an exact uppercase source tag from the user prompt.
    - Forbid generic values such as `business` or `glossary` in `context`.
    - In `_exec_resolve_alias`, emit a `next_step` hint when `matches` is empty to retry without `context` or call `kg_search_nodes`.
    - In `_exec_search_nodes` and `_exec_traverse`, state that each call inspects only the queried target IDs.
    - Clarify that one target neighborhood never proves another unsearched target absent.
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 6 (Tools as Typed, Injectable Contracts), Principle 5 (Context, Prompt, and Attention Budget), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` for the schema text and empty-match `next_step` payload. Run all repository quality gates.

---

## 2. Skill and Agent Memory Updates

- [x] **Consolidate inferred-link confidence, active-endpoint contrast, domain-only grounding, and multi-target search rules in `domain-explorer`** (`src/reality_check/skills/domain-explorer/SKILL.md`, `src/reality_check/skills/domain-explorer/references/checklist.md`, `tests/integration/infrastructure/test_skills_loader.py`):
  - *Behavioral target:* Fixes `happy_path_verified_vs_inferred_product`, `multi_entity_buyer_and_item_comparison`, `multi_turn_clarify_then_flag_deprecated`, `edge_case_unmapped_operational_artifacts`, and `edge_case_domain_only_entity_payment`.
  - *Required change:*
    - In `SKILL.md` Rule 4, ban the literal value `glossary` in `context`.
    - On empty alias matches, instruct the agent to retry without `context` or call `kg_search_nodes`.
    - In `SKILL.md` Rule 5, instruct the agent to call `kg_search_nodes` for each named target before `kg_traverse_neighborhood`.
    - In `references/checklist.md`, require both verified (`verified: true`) and inferred (`verified: false`) returned cross-layer artifacts unless the user excludes inferred links.
    - Require the exact `confidence` decimal on every inferred cross-layer link.
    - In `references/checklist.md`, instruct the agent to list returned active endpoints when it flags deprecated endpoints, unless the user excludes them.
    - In `references/checklist.md`, define inferred links strictly as `verified: false` tool edges and forbid domain-logic guesses.
    - Require reporting all returned domain attributes when technical artifacts are absent.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Verified `skill_loaded: True` on all 6 failing scenarios before proposing skill edits. Violates zero principles.
  - *Verification:* Add assertions in `tests/integration/infrastructure/test_skills_loader.py` for the consolidated rules. Run `uv run pytest`.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and test valid product behavior.
