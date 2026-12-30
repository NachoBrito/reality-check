# Evaluation Progress Report: 2026-12-30_22-47-13 Compared with 2026-12-30_22-02-10

## 1. Overall Verdict

- **Summary:** Net improvement to a new project high: `17/20` (`85.0%`) compared with `15/20` (`75.0%`) scenarios, and `112/120` (`93.3%`) compared with `108/120` (`90.0%`) checks.
- **Key Wins:** Four previously failing scenarios moved to `PASS` (`6/6`): `happy_path_alias_basket_to_cart`, `parameter_normalization_alias_casing_and_context`, `error_recovery_absent_entity_and_attribute`, and `edge_case_domain_only_entity_payment`. Both `tool_policy` and `efficiency_budget` reached `20/20` (`100.0%`), `trajectory_quality` rose to `19/20` (`95.0%`), and `judge_only_failures` stayed at zero. Wall-clock duration dropped by `41s` from `24m 30s` to `23m 49s`.
- **Regressions and Remaining Gaps:** Two previously passing scenarios regressed to `FAIL`. `happy_path_verified_vs_inferred_product` filtered `kg_search_nodes` with `node_types` excluding `DomainEntity` and failed `3/6`. `multi_turn_alias_then_cross_layer_followup` filtered `kg_traverse_neighborhood` with `edge_types`, missed `Cart` attributes, rules, and UI, and fabricated `updateCart` (`4/6`). `multi_entity_buyer_and_item_comparison` stayed at `3/6` because the agent traversed only `entity:Customer` after resolving both aliases.

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_22-02-10`) | Current (`2026-12-30_22-47-13`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `15/20 (75.0%)` | **`17/20 (85.0%)`** | `+2 (+10.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `108/120 (90.0%)` | **`112/120 (93.3%)`** | `+4 (+3.3%)` |
| **Wall-Clock Time** | `21m 40s` | `24m 30s` | **`23m 49s`** | `-41s` |

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `17/20 (85.0%)` | `18/20 (90.0%)` | `+1 (+5.0%)` |
| `tool_policy` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `efficiency_budget` | `19/20 (95.0%)` | `20/20 (100.0%)` | `+1 (+5.0%)` |
| `groundedness` | `16/20 (80.0%)` | `17/20 (85.0%)` | `+1 (+5.0%)` |
| `trajectory_quality` (Judge) | `18/20 (90.0%)` | `19/20 (95.0%)` | `+1 (+5.0%)` |
| `response_quality` (Judge) | `18/20 (90.0%)` | `18/20 (90.0%)` | `0 (0.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_22-02-10`) | Current (`2026-12-30_22-47-13`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | PASS | PASS | Stable |
| `happy_path_order_mapping_and_deprecation` | PASS | PASS | Stable |
| `happy_path_alias_basket_to_cart` | FAIL | PASS | **Fixed** (alias fallback resolved `Cart`, `6/6`) |
| `happy_path_verified_vs_inferred_product` | PASS | FAIL | **Regression** (`node_types` excluded `DomainEntity`, `3/6`) |
| `happy_path_node_detail_deprecated_endpoint` | PASS | PASS | Stable |
| `parameter_normalization_alias_casing_and_context` | FAIL | PASS | **Fixed** (passed `context: 'PRD'` and `0.98`, `6/6`) |
| `parameter_normalization_verified_only_filter` | PASS | PASS | Stable |
| `parameter_normalization_active_only_endpoints` | PASS | PASS | Stable |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (`3/6`; resolved both aliases, traversed only `Customer`) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | PASS | PASS | Stable |
| `multi_turn_alias_then_cross_layer_followup` | PASS | FAIL | **Regression** (`edge_types` hid `Cart` links, fabricated `updateCart`, `4/6`) |
| `error_recovery_absent_entity_and_attribute` | FAIL | PASS | **Fixed** (zero duplicate searches, `6/6`) |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | PASS | PASS | Stable |
| `edge_case_unmapped_operational_artifacts` | PASS | PASS | Stable |
| `edge_case_domain_only_entity_payment` | FAIL | PASS | **Fixed** (reported `payment_id`, zero fabrication, `6/6`) |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`1a1f5e1` (`fix: add alias context fallback, confidence hints, and returned attributes in MCP tools`):** Clean win: drove four previous failures to `PASS` (`6/6`). These include `happy_path_alias_basket_to_cart`, `parameter_normalization_alias_casing_and_context`, `error_recovery_absent_entity_and_attribute`, and `edge_case_domain_only_entity_payment`. It also lifted `efficiency_budget` to `20/20` and resolved both aliases in `multi_entity_buyer_and_item_comparison`.
2. **`f2219d5` (`fix: state uppercase tag rule first and guard duplicate searches in domain-explorer skill`):** Clean win: restored `context: 'PRD'` in `parameter_normalization_alias_casing_and_context` (`6/6`) and stopped duplicate searches in `error_recovery_absent_entity_and_attribute` (`6/6`).
3. **`11242c1` (`docs: record 2026-12-30_22-02-10 evaluation report and completed tasks`):** Zero runtime effect: recorded the `2026-12-30_22-02-10` evaluation artifacts and updated `evaluations/README.md`.
4. **`6d8fcb3` (`fix: name inferred sources, block hypothetical paths, and clarify search query in MCP tools`):** Half win: kept `edge_case_domain_only_entity_payment` and `edge_case_unmapped_operational_artifacts` at `6/6`. However, the anti-fabrication warning stayed inside `if not req.edge_types`, so it did not trigger on `multi_turn_alias_then_cross_layer_followup`.
5. **`960d7bd` (`fix: clarify plain-name search queries without entity prefix in domain-explorer skill`):** Zero runtime effect: kept search queries clean without `entity:` prefixes, while `happy_path_verified_vs_inferred_product` still excluded `DomainEntity` through `node_types`.
