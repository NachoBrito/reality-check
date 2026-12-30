# Agentic Flow Evaluation Analysis: 2026-12-30_11-08-44

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_11-08-44` |
| **Git HEAD** | `dbc663d` (`fix: raise eval harness default turn timeout to 300 seconds`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`11` passed**, **`9` failed** (`55.0%` pass rate) |
| **Individual Checks** | **`119/120` passed (`99.2%`)** |
| **Deterministic Checks** | **`79/80`** |
| **Total Duration** | `125m 23s` (`7523.19s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

> **IMPORTANT:** Eight failed scenarios aborted with `AgentChatError` (`TURN_TIMEOUT` at `300.0s`) before evaluators ran. Because `parse_report.py` counts only evaluator failure lines, `parsed.json` reports `119/120` checks passed across all 20 scenarios.

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **PASS** | None |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **PASS** | None |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **PASS** | None |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **FAIL** | `groundedness` |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **FAIL** | Runtime `TURN_TIMEOUT` (`300.0s`) |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **PASS** | None |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `20/20` | None (8 scenarios timed out before evaluation) |
| `tool_policy` | Deterministic | `20/20` | None (8 scenarios timed out before evaluation) |
| `efficiency_budget` | Deterministic | `20/20` | None (8 scenarios timed out before evaluation) |
| `groundedness` | Deterministic | `19/20` | `error_recovery_kg_service_outage` |
| `trajectory_quality` | LLM Judge | `20/20` | None (8 scenarios timed out before evaluation) |
| `response_quality` | LLM Judge | `20/20` | None (8 scenarios timed out before evaluation) |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded zero entries in `judge_only_failures`. Twelve scenarios completed and reached evaluators, and 11 of those 12 passed every check (`6/6`). Eight scenarios aborted early with `TURN_TIMEOUT` at `300.0s`. Each of the 9 failing scenarios maps to one primary bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

Eight scenarios aborted inside `AgentChatService._run_tool_calls` (`src/reality_check/application/agent_service.py`) because the whole-turn deadline expired at `300.0s`.

- **Shared root cause:** Total suite duration jumped from `25m 13s` in Iteration 2 to `125m 23s` after the `llama-server` restart. Each LLM step took roughly 60 to 120 seconds. In `evals/harness.py`, `create_agent_for_eval` passes `DEFAULT_LLM_TIMEOUT_SECONDS` (`300.0s`) to both `LocalLlmClient` and `AgentTurnBounds.turn_timeout_seconds`. Because a graph turn requires 3 to 5 sequential LLM calls, the whole-turn timer fired even when each request succeeded.

1. **`happy_path_order_mapping_and_deprecation`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_search_nodes` ran for `Order` (`node_types: ["DomainEntity"]`).
2. **`happy_path_verified_vs_inferred_product`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_traverse_neighborhood` ran on `entity:Product` with `direction: "both"` and `verified_only: false`.
3. **`happy_path_node_detail_deprecated_endpoint`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_get_node` ran on `endpoint:Commerce Core API:cancelOrderLegacy`.
4. **`parameter_normalization_verified_only_filter`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_search_nodes` ran for `Product` (`node_types: ["DomainEntity"]`).
5. **`parameter_normalization_active_only_endpoints`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_traverse_neighborhood` ran on `entity:Order`. The queued call used `direction: "incoming"`, `edge_types: ["WRITES"]`, `include_deprecated: false`, and `verified_only: true`.
6. **`multi_entity_buyer_and_item_comparison`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_traverse_neighborhood` ran. The queued call batched `["entity:Customer", "entity:Product"]` with `direction: "both"` and omitted `edge_types`.
7. **`multi_turn_clarify_then_flag_deprecated`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 1 exceeded `300.0s` right before `kg_traverse_neighborhood` ran on `entity:Order` with `direction: "both"` and `include_deprecated: true`.
8. **`edge_case_unmapped_operational_artifacts`** (`TURN_TIMEOUT`):
   - **Evidence from `report`:** Turn 0 exceeded `300.0s` right before `kg_resolve_alias` ran for `PromoBanner`. The agent chose `kg_resolve_alias` instead of `kg_search_nodes`, which added an unnecessary step.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty, and `happy_path_graph_overview` passed `6/6` after `7a6fe78`. As noted above, `parse_pytest_report.py` does not subtract checks for runtime crashes, but that parser script lives outside `evals/evaluators/`.

### Bucket 3: Skill and Agent Memory Gaps

One scenario completed with `skill_loaded: True` and failed `groundedness`.

1. **`error_recovery_kg_service_outage`** (`groundedness`):
   - **Evidence from `report`:** The agent called `activate_skill` for `domain-explorer`, `read_skill_resource` for `references/checklist.md`, and `kg_resolve_alias` with `term: 'Order'` and `context: 'PRD'`. The tool returned `Simulated knowledge graph service outage.` The agent reported the outage, then invented a manual checklist answer with `endpoint:OrderManagement:write`, `endpoint:OrderCancellationLegacy:cancelOrderLegacy`, and fabricated confidence decimals (`0.98`, `0.95`, `0.72`, `0.92`). `groundedness` failed on forbidden substring `cancelOrderLegacy`.
   - **Root cause:** Rule 7 in `src/reality_check/skills/domain-explorer/SKILL.md` tells the agent to stop and report the outage, but it does not forbid manual guesses. Meanwhile, `references/checklist.md` forbids hypothetical examples only for absent artifacts, and earlier checklist bullets require deprecation flags and confidence decimals such as `0.98`. The model tried to satisfy those bullets manually after the outage. In addition, Step 4 of `SKILL.md` still names `PRD` as an example tag, which caused an unrequested `context: 'PRD'` argument.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
