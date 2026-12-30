# Agentic Flow Evaluation Analysis: 2026-12-30_22-02-10

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_22-02-10` |
| **Git HEAD** | `5a46e91` (`fix: state omit-context and keep-deprecated defaults first in domain-explorer skill`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`15` passed**, **`5` failed** (`75.0%` pass rate) |
| **Individual Checks** | **`108/120` passed (`90.0%`)** |
| **Deterministic Checks** | **`72/80`** |
| **Total Duration** | `24m 30s` (`1470.22s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

All 20 scenarios completed with zero runtime timeouts. Every scenario reached both deterministic evaluators and Large Language Model (LLM) judges.

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **PASS** | None |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **FAIL** | `trajectory_match`, `groundedness` |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **PASS** | None |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **PASS** | None |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `trajectory_match`, `groundedness`, `response_quality` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **PASS** | None |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **PASS** | None |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **FAIL** | `efficiency_budget`, `trajectory_quality` |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **PASS** | None |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **PASS** | None |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **FAIL** | `groundedness` |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `17/20` | `happy_path_alias_basket_to_cart`, `parameter_normalization_alias_casing_and_context`, `multi_entity_buyer_and_item_comparison` |
| `tool_policy` | Deterministic | `20/20` | None |
| `efficiency_budget` | Deterministic | `19/20` | `error_recovery_absent_entity_and_attribute` |
| `groundedness` | Deterministic | `16/20` | `happy_path_alias_basket_to_cart`, `parameter_normalization_alias_casing_and_context`, `multi_entity_buyer_and_item_comparison`, `edge_case_domain_only_entity_payment` |
| `trajectory_quality` | LLM Judge | `18/20` | `happy_path_alias_basket_to_cart`, `error_recovery_absent_entity_and_attribute` |
| `response_quality` | LLM Judge | `18/20` | `happy_path_alias_basket_to_cart`, `multi_entity_buyer_and_item_comparison` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded zero entries in `judge_only_failures`. All 5 failing scenarios loaded `domain-explorer` (`skill_loaded: True`) and passed `tool_policy`. Each failing scenario maps to one primary bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

1. **`happy_path_alias_basket_to_cart`** (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_resolve_alias` with `term: 'basket'` and `context: 'business'`. That lookup returned zero matches because the stored alias uses context `'PRD'`. The agent then called `kg_search_nodes` with `node_types` excluding `TermAlias`, received zero hits, and declared `'basket'` absent.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_resolve_alias` enforces an unmatched `context` filter strictly and returns empty `matches`. It does not fall back deterministically to unfiltered aliases when a supplied `context` matches zero aliases.

2. **`multi_entity_buyer_and_item_comparison`** (`trajectory_match`, `groundedness`, `response_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_resolve_alias` with `context: 'business'` for both `'buyer'` and `'item'` and received zero matches. It retried `'buyer'` without `context`, searched `'item'` with `kg_search_nodes`, and traversed only `entity:Customer`. That omitted `entity:Product`, `price_cents`, `ProductCard`, and `PromoBanner`.
   - **Root cause:** Same deterministic defect in `_exec_resolve_alias` in `src/reality_check/application/mcp_graph_service.py`. Returning empty `matches` for an unmatched generic `context` wastes recovery calls and fragments multi-alias batching before `kg_traverse_neighborhood`.

3. **`error_recovery_absent_entity_and_attribute`** (`efficiency_budget`, `trajectory_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_search_nodes` for `'Shipment'`, then called `kg_resolve_alias` with `term: 'Shipment'` and `context: 'entity'`. It then repeated the exact duplicate `kg_search_nodes` call for `'Shipment'`. The final answer was accurate and grounded, but the duplicate call failed `efficiency_budget` and `trajectory_quality`.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, the empty-match `next_step` in `_exec_resolve_alias` tells the model to call `kg_search_nodes` unconditionally. It does not instruct the model to skip `kg_search_nodes` when an earlier search already ran for the same term.

4. **`edge_case_domain_only_entity_payment`** (`groundedness`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) passed 5 of 6 checks, including both LLM judges, and fabricated zero endpoints or paths. It reported `std:Schema.org:schema:PaymentMethod` and `SETTLED_BY` to `Order`, but omitted the returned attribute `payment_id`.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_traverse` surfaces `inferred_edges` and `returned_node_types` in its payload and `next_step`. It does not surface returned `Attribute` labels or remind the model to list returned domain attributes when technical artifacts are absent.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty (`0`). Every `trajectory_quality` and `response_quality` failure corresponds to a deterministic `trajectory_match`, `efficiency_budget`, or `groundedness` failure.

### Bucket 3: Skill and Agent Memory Gaps

1. **`parameter_normalization_alias_casing_and_context`** (`trajectory_match`, `groundedness`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) resolved `'SKU'` to `entity:Product`, traversed `entity:Product`, and passed both LLM judges. It called `kg_resolve_alias` with `term: 'SKU'` and omitted `context: 'PRD'`. It also omitted the alias confidence decimal `0.98` from the final answer.
   - **Root cause:** Commit `5a46e91` put the negative rule "Omit `context`" first in `src/reality_check/skills/domain-explorer/SKILL.md` Rule 4 without a positive uppercase-acronym pattern. As a result, the model dropped `context: 'PRD'` even when the prompt wrote `PRD` verbatim. In addition, `_exec_resolve_alias` does not remind the model in `next_step` to report the alias `confidence` decimal in the final answer.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
