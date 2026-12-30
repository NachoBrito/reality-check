# Proposed Improvement Tasks: 2026-12-30_11-08-44

Derived from [analysis.md](./analysis.md) and [progress.md](./progress.md) (raw output: [report](./report)).

**Goal:** Resolve the 8 multi-step turn timeouts and the 1 outage fabrication regression so all 20 scenarios pass `6/6` checks (`120/120`).

---

## 1. Code Fixes

- [x] **Decouple whole-turn timeout from per-request HTTP timeout in the evaluation harness and restore `llama-server` speed** (`evals/harness.py`, `tests/test_eval_framework.py`):
  - *Behavioral target:* Eliminates the 8 `TURN_TIMEOUT` aborts (`happy_path_order_mapping_and_deprecation`, `happy_path_verified_vs_inferred_product`, `happy_path_node_detail_deprecated_endpoint`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `multi_turn_clarify_then_flag_deprecated`, and `edge_case_unmapped_operational_artifacts`).
  - *Required change:*
    - In `evals/harness.py`, read an optional `LLM_TURN_TIMEOUT_SECONDS` environment variable or compute `AgentTurnBounds.turn_timeout_seconds` separately from the per-request `LocalLlmClient` timeout so 4 to 6 sequential tool steps do not expire mid-turn.
    - Before the next live evaluation, inspect `llama-server` startup flags and GPU offload to restore Iteration 2 throughput (`~25m` for 20 scenarios instead of `125m 23s`).
    - Keep `_BASE_SYSTEM_PROMPT` unchanged and at 120 words or fewer.
  - *Constitutional check:* Upholds Principle 6 (Tools as Typed, Injectable Contracts) and Principle 9 (Pinned Models, Fast Offline Gates, and Discoverable Commands). Respects `max_system_prompt_words` budget and scope discipline. Violates zero principles.
  - *Verification:* Add an offline unit test in `tests/test_eval_framework.py` that verifies `create_agent_for_eval` configures whole-turn timeout independently from per-request timeout, then run all repository quality gates.

---

## 2. Skill and Agent Memory Updates

- [x] **Forbid manual fallback guesses during service outages and remove the inline `PRD` tag example in `domain-explorer`** (`src/reality_check/skills/domain-explorer/SKILL.md`, `src/reality_check/skills/domain-explorer/references/checklist.md`, `tests/integration/infrastructure/test_skills_loader.py`):
  - *Behavioral target:* Fixes the regression on `error_recovery_kg_service_outage` (`groundedness`) and prevents unrequested `context: 'PRD'` arguments on canonical entity queries.
  - *Required change:*
    - In `SKILL.md` Rule 7, instruct the agent to stop after a service outage error, report unavailability only, and omit all guessed entities, endpoints, deprecation flags, and confidence values.
    - In `SKILL.md` Step 4, remove the inline `PRD` tag example so the model passes `context` only when the user writes a glossary tag in the prompt.
    - In `references/checklist.md`, extend the anti-fabrication rule to cover service outages as well as absent artifacts, and clarify that deprecation and confidence checks apply only to returned tool outputs.
  - *Constitutional check:* Upholds Principle 5 (Context, Prompt, and Attention Budget) and Principle 10 (Traceable Atomic Commits and Fast Rollback). Verified `skill_loaded: True` on `error_recovery_kg_service_outage` before proposing `SKILL.md` and `references/checklist.md` edits. Violates zero principles.
  - *Verification:* Add assertions in `tests/integration/infrastructure/test_skills_loader.py` for the service-outage anti-fabrication rule, then run `uv run pytest`.

---

## 3. Scenario Updates

- [x] **No scenario changes required:** All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and test valid product behavior.
