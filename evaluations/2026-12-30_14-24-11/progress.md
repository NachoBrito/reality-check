# Evaluation Progress Report: 2026-12-30_14-24-11 Compared with 2026-12-30_11-08-44

## 1. Overall Verdict

- **Summary:** Net improvement in completed scenarios: `14/20` (`70.0%`) compared with `11/20` (`55.0%`) scenarios, and `106/120` (`88.3%`) checks compared with `119/120` (`99.2%`) unadjusted checks. This matches the Iteration 2 best pass rate (`14/20`, `106/120`) with `+1` deterministic check (`72/80` compared with `71/80`).
- **Key Wins:** All 20 scenarios finished with zero `TURN_TIMEOUT` aborts. Five Iteration 3 failures moved to `PASS`: `happy_path_order_mapping_and_deprecation`, `happy_path_node_detail_deprecated_endpoint`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, and `error_recovery_kg_service_outage`. Both `tool_policy` and `efficiency_budget` reached `20/20` (`100.0%`), and `judge_only_failures` stayed at zero.
- **Regressions and Remaining Gaps:** Two previously passing scenarios regressed to `FAIL`. `parameter_normalization_alias_casing_and_context` passed `context: 'glossary'` instead of `PRD`, and `edge_case_domain_only_entity_payment` invented `/payments` from domain logic while omitting `payment_id`. Four completed scenarios remained `FAIL`: `happy_path_verified_vs_inferred_product` (`4/6`), `multi_entity_buyer_and_item_comparison` (`5/6`), `multi_turn_clarify_then_flag_deprecated` (`5/6`), and `edge_case_unmapped_operational_artifacts` (`2/6`).

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_11-08-44`) | Current (`2026-12-30_14-24-11`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `11/20 (55.0%)` | **`14/20 (70.0%)`** | `+3 (+15.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `119/120 (99.2%)` | **`106/120 (88.3%)`** | `-13 (-10.9%)` |
| **Wall-Clock Time** | `21m 40s` | `125m 23s` | **`172m 10s`** | `+46m 47s` |

> **IMPORTANT:** In `2026-12-30_11-08-44`, 8 scenarios aborted with `TURN_TIMEOUT` before evaluators ran, inflating reported checks to `119/120`. In `2026-12-30_14-24-11`, all 20 scenarios ran to completion and evaluated all 120 checks.

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `20/20 (100.0%)` | `18/20 (90.0%)` | `-2 (-10.0%)` |
| `tool_policy` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `efficiency_budget` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `groundedness` | `19/20 (95.0%)` | `14/20 (70.0%)` | `-5 (-25.0%)` |
| `trajectory_quality` (Judge) | `20/20 (100.0%)` | `18/20 (90.0%)` | `-2 (-10.0%)` |
| `response_quality` (Judge) | `20/20 (100.0%)` | `16/20 (80.0%)` | `-4 (-20.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_11-08-44`) | Current (`2026-12-30_14-24-11`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | PASS | PASS | Stable |
| `happy_path_order_mapping_and_deprecation` | FAIL | PASS | **Fixed** (zero timeout, `6/6`) |
| `happy_path_alias_basket_to_cart` | PASS | PASS | Stable |
| `happy_path_verified_vs_inferred_product` | FAIL | FAIL | Unresolved (completed, omitted `0.5` confidence) |
| `happy_path_node_detail_deprecated_endpoint` | FAIL | PASS | **Fixed** (zero timeout, `6/6`) |
| `parameter_normalization_alias_casing_and_context` | PASS | FAIL | **Regression** (`context: 'glossary'`, skipped fallback) |
| `parameter_normalization_verified_only_filter` | FAIL | PASS | **Fixed** (zero timeout, `6/6`) |
| `parameter_normalization_active_only_endpoints` | FAIL | PASS | **Fixed** (zero timeout, `6/6`, beats Iteration 2) |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (completed `5/6`, omitted `PromoBanner`) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | FAIL | FAIL | Unresolved (completed `5/6`, omitted `createOrder`) |
| `multi_turn_alias_then_cross_layer_followup` | PASS | PASS | Stable |
| `error_recovery_absent_entity_and_attribute` | PASS | PASS | Stable |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | FAIL | PASS | **Fixed** (zero outage fabrication, `6/6`) |
| `edge_case_unmapped_operational_artifacts` | FAIL | FAIL | Unresolved (searched only `getHealth`) |
| `edge_case_domain_only_entity_payment` | PASS | FAIL | **Regression** (omitted `payment_id`, invented `/payments`) |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`1373b1e` (`fix: decouple whole-turn timeout from per-request HTTP timeout in eval harness`):** Clean win: eliminated all 8 `TURN_TIMEOUT` aborts and enabled 4 timed-out scenarios (`happy_path_order_mapping_and_deprecation`, `happy_path_node_detail_deprecated_endpoint`, `parameter_normalization_verified_only_filter`, and `parameter_normalization_active_only_endpoints`) to pass `6/6`.
2. **`dcd153c` (`docs: forbid outage fabrication and remove inline PRD tag in domain-explorer`):** Half win: fixed `error_recovery_kg_service_outage` (`6/6`). However, the prompt lost the `PRD` and `0.5` cues. After that edit, `parameter_normalization_alias_casing_and_context` passed `context: 'glossary'`, and `happy_path_verified_vs_inferred_product` omitted `0.5`.
3. **`a9a7138` (`docs: record evaluation report and completed tasks for 2026-12-30_11-08-44`):** Zero runtime effect: recorded Iteration 3 evaluation artifacts and updated `evaluations/README.md`.
4. **`e51d4f2` (`docs: require searching every named artifact before graph traversal`):** Zero runtime effect: on `edge_case_unmapped_operational_artifacts`, the agent still searched only `getHealth` and reported `PromoBanner` absent without searching it.
5. **`9d6cb69` (`fix: batch multi-target search IDs and remove inline PRD tag in MCP tool guidance`):** Half win: `multi_entity_buyer_and_item_comparison` batched both entity IDs cleanly (`5/6`), but `edge_case_unmapped_operational_artifacts` still skipped searching `PromoBanner` and `parameter_normalization_alias_casing_and_context` passed `context: 'glossary'`.
