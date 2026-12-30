# Evaluation Progress Report: 2026-12-30_11-08-44 Compared with 2026-12-30_09-03-34

## 1. Overall Verdict

- **Summary:** Runtime regression caused by server latency: `11/20` (`55.0%`) compared with `14/20` (`70.0%`) scenarios, and `119/120` (`99.2%`) reported checks compared with `106/120` (`88.3%`).
- **Key Wins:** Three previously failing scenarios moved from `FAIL` to `PASS` (`happy_path_graph_overview`, `parameter_normalization_alias_casing_and_context`, and `multi_turn_alias_then_cross_layer_followup`). Eleven of the 12 scenarios that completed without a timeout passed all 6 checks (`6/6`).
- **Regressions and Remaining Gaps:** Six previously passing scenarios regressed to `FAIL`. Five regressions and 3 unresolved failures aborted with `TURN_TIMEOUT` at `300.0s` because `llama-server` ran about 5 times slower (`125m 23s` compared with `25m 13s`). One completed scenario (`error_recovery_kg_service_outage`) regressed on `groundedness` by fabricating `cancelOrderLegacy` during a simulated outage.

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_09-03-34`) | Current (`2026-12-30_11-08-44`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `14/20 (70.0%)` | **`11/20 (55.0%)`** | `-3 (-15.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `106/120 (88.3%)` | **`119/120 (99.2%)`** | `+13 (+10.9%)` |
| **Wall-Clock Time** | `21m 40s` | `25m 13s` | **`125m 23s`** | `+100m 10s` |

> **IMPORTANT:** Eight failed scenarios aborted with `TURN_TIMEOUT` before evaluators ran, so `parsed.json` reports `119/120` checks passed without deducting those crashes.

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `16/20 (80.0%)` | `20/20 (100.0%)` | `+4 (+20.0%)` |
| `tool_policy` | `19/20 (95.0%)` | `20/20 (100.0%)` | `+1 (+5.0%)` |
| `efficiency_budget` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `groundedness` | `16/20 (80.0%)` | `19/20 (95.0%)` | `+3 (+15.0%)` |
| `trajectory_quality` (Judge) | `18/20 (90.0%)` | `20/20 (100.0%)` | `+2 (+10.0%)` |
| `response_quality` (Judge) | `17/20 (85.0%)` | `20/20 (100.0%)` | `+3 (+15.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_09-03-34`) | Current (`2026-12-30_11-08-44`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | FAIL | PASS | **Fixed** |
| `happy_path_order_mapping_and_deprecation` | PASS | FAIL | **Regression** (`TURN_TIMEOUT` at `300.0s`) |
| `happy_path_alias_basket_to_cart` | PASS | PASS | Stable |
| `happy_path_verified_vs_inferred_product` | PASS | FAIL | **Regression** (`TURN_TIMEOUT` at `300.0s`) |
| `happy_path_node_detail_deprecated_endpoint` | PASS | FAIL | **Regression** (`TURN_TIMEOUT` at `300.0s`) |
| `parameter_normalization_alias_casing_and_context` | FAIL | PASS | **Fixed** |
| `parameter_normalization_verified_only_filter` | PASS | FAIL | **Regression** (`TURN_TIMEOUT` at `300.0s`) |
| `parameter_normalization_active_only_endpoints` | FAIL | FAIL | Unresolved (`TURN_TIMEOUT` at `300.0s`) |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (`TURN_TIMEOUT` at `300.0s`, batched IDs queued) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | PASS | FAIL | **Regression** (`TURN_TIMEOUT` at `300.0s`) |
| `multi_turn_alias_then_cross_layer_followup` | FAIL | PASS | **Fixed** |
| `error_recovery_absent_entity_and_attribute` | PASS | PASS | Stable |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | PASS | FAIL | **Regression** (`groundedness`: fabricated `cancelOrderLegacy`) |
| `edge_case_unmapped_operational_artifacts` | FAIL | FAIL | Unresolved (`TURN_TIMEOUT` at `300.0s`) |
| `edge_case_domain_only_entity_payment` | PASS | PASS | Stable |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`1581ea8` (`fix: expose skill reference unlock guidance and clarify knowledge graph tool contracts`):** Clean win: fixed `parameter_normalization_alias_casing_and_context` (`3/6` to `6/6`) and `multi_turn_alias_then_cross_layer_followup` (`4/6` to `6/6`).
2. **`7a6fe78` (`fix: scope response quality deprecation and confidence checks to rubric and tool output`):** Clean win: eliminated the judge-only false negative on `happy_path_graph_overview` (`5/6` to `6/6`) and reduced `judge_only_failures` to zero.
3. **`48c8177` (`docs: clarify post-alias, reverse-mapping, direction, and single-node rules in domain-explorer`):** Half win: fixed `multi_turn_alias_then_cross_layer_followup` (`6/6`), while `multi_entity_buyer_and_item_comparison` and `edge_case_unmapped_operational_artifacts` timed out before completion.
4. **`3e58d17` (`docs: record completed iteration 2 tasks for 2026-12-30_09-03-34 evaluation`):** Zero runtime effect: recorded Iteration 2 evaluation artifacts and updated `evaluations/README.md`.
5. **`ec50169` (`fix: include traversal hints in search and alias results and clarify context and edge_types schemas`):** Half win: queued traversal on `multi_entity_buyer_and_item_comparison` omitted `edge_types`, but `error_recovery_kg_service_outage` still passed `context: 'PRD'` and 8 multi-step runs timed out.
6. **`8767a37` (`docs: tighten glossary context and cross-layer edge_types omission rules in domain-explorer`):** Half win: `multi_entity_buyer_and_item_comparison` omitted `edge_types`, but Step 4 kept `PRD` as an example and `error_recovery_kg_service_outage` passed `context: 'PRD'`.
7. **`d7a387e` (`fix: require all resolved alias IDs in traversal and forbid edge_types on cross-layer mapping`):** Half win: `multi_entity_buyer_and_item_comparison` queued both `entity:Customer` and `entity:Product` without `edge_types`, but `TURN_TIMEOUT` aborted execution before evaluators ran.
8. **`2ea38fe` (`docs: require batching all resolved alias IDs and omitting edge_types on cross-layer queries`):** Half win: reinforced batched traversal on `multi_entity_buyer_and_item_comparison`, though `parameter_normalization_active_only_endpoints` still queued `edge_types: ["WRITES"]` before timeout.
9. **`ce8326e` (`docs: forbid hypothetical example paths for absent artifacts in domain-explorer checklist`):** Half win: kept `error_recovery_absent_entity_and_attribute` passing (`6/6`), but did not prevent manual fallback fabrication during a service outage on `error_recovery_kg_service_outage`.
10. **`dbc663d` (`fix: raise eval harness default turn timeout to 300 seconds`):** Half win: allowed 12 scenarios to finish under slower `llama-server` latency, but `300.0s` remained too short for 8 multi-step turns when one step took 60 to 120 seconds.
