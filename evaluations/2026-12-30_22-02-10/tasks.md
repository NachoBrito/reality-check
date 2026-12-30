# Proposed Improvement Tasks: 2026-12-30_22-02-10

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Fix deterministic alias-context fallback, alias confidence and duplicate-search hints, domain attribute surfacing, and uppercase-tag skill wording so all 20 scenarios pass `6/6` checks (`120/120`).

---

## 1. Code Fixes

- [x] **Add deterministic unmatched-context fallback, alias confidence reminder, and non-duplicate search hint in `_exec_resolve_alias`** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `happy_path_alias_basket_to_cart` (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`), `multi_entity_buyer_and_item_comparison` (`trajectory_match`, `groundedness`, `response_quality`), `error_recovery_absent_entity_and_attribute` (`efficiency_budget`, `trajectory_quality`), and reinforces `parameter_normalization_alias_casing_and_context` (`groundedness`: `0.98`).
  - *Required change:*
    - In `_exec_resolve_alias`, if `normalized_context` is set and `self.resolve_alias(req)` returns zero matches, call `self.resolve_alias(AliasResolveRequest(term=raw_term, context=None))`.
    - If that unfiltered lookup returns matches, return them in `matches` with `context_filter_unmatched` set to `normalized_context`.
    - Keep `KnowledgeGraphMcpService.resolve_alias` strict so the typed application contract stays unchanged.
    - When `matches` is non-empty, add a `next_step` instruction to report each alias match `confidence` decimal in the final answer.
    - When zero aliases match even without `context`, instruct the model to call `kg_search_nodes` only if it did not already search that term in this turn.
    - Update the `kg_resolve_alias` `context` schema description to state the positive rule first: pass an exact uppercase acronym tag written verbatim in the prompt (for example `PRD`, `ERP`, or `CRM`), and omit `context` for generic words such as `business`, `glossary`, or `entity`.
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 5 (Context, Prompt, and Attention Budget), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Update and add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` for unmatched-context fallback, truly empty alias matches with and without context, alias confidence `next_step` wording, and schema text. Run all repository quality gates.

- [x] **Surface returned `Attribute` labels in `_exec_traverse` and `_build_traverse_next_step`** (`src/reality_check/application/mcp_graph_service.py`, `tests/unit/application/test_mcp_graph_service.py`):
  - *Behavioral target:* Fixes `edge_case_domain_only_entity_payment` (`groundedness`: `payment_id`).
  - *Required change:*
    - In `_exec_traverse`, collect sorted `label` values of returned `Attribute` nodes into `returned_attributes` when at least one `Attribute` node appears.
    - In `_build_traverse_next_step`, if `returned_attributes` is non-empty, add one sentence instructing the model to report all `returned_attributes` alongside relationships and standard concepts even when zero technical artifacts exist.
  - *Constitutional check:* Upholds Principle 4 (Deterministic First, Probabilistic Where Necessary), Principle 6 (Tools as Typed, Injectable Contracts), and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects scope discipline and violates zero principles.
  - *Verification:* Add offline unit tests in `tests/unit/application/test_mcp_graph_service.py` verifying `returned_attributes` and the `next_step` reminder on a domain-only entity traversal. Run all repository quality gates.

---

## 2. Skill and Agent Memory Updates

- [x] **Restore positive uppercase-acronym `context` rule and non-duplicate search guard in `domain-explorer`** (`src/reality_check/skills/domain-explorer/SKILL.md`, `tests/integration/infrastructure/test_skills_loader.py`):
  - *Behavioral target:* Fixes `parameter_normalization_alias_casing_and_context` (`trajectory_match`: `context: "PRD"`) and reinforces `error_recovery_absent_entity_and_attribute`.
  - *Required change:*
    - In `SKILL.md` Rule 4, state the positive condition first: if the prompt writes an uppercase acronym source tag verbatim (for example `PRD`, `ERP`, or `CRM`), pass that exact tag as `context`.
    - Follow with the negative condition: otherwise omit `context`, and never pass generic words such as `business`, `glossary`, or `entity`.
    - Clarify in Rule 4 that on zero alias matches, the agent calls `kg_search_nodes` only if it did not already search that term.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Verified `skill_loaded: True` on all 5 failing scenarios before proposing skill edits. Violates zero principles.
  - *Verification:* Update assertions in `tests/integration/infrastructure/test_skills_loader.py` for Rule 4. Run `uv run pytest`.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and test valid product behavior.
