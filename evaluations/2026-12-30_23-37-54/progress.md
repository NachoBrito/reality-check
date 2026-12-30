# Evaluation Progress Report: 2026-12-30_23-37-54 Compared with 2026-12-30_22-47-13

## 1. Overall Verdict

- **Summary:** Net regression: `16/20` (`80.0%`) compared with `17/20` (`85.0%`) scenarios, and `111/120` (`92.5%`) compared with `112/120` (`93.3%`) checks.
- **Key Wins:** Two previously failing scenarios moved to `PASS` (`6/6`): `happy_path_verified_vs_inferred_product` and `multi_turn_alias_then_cross_layer_followup`. The `response_quality` judge rose to `19/20` (`95.0%`), `tool_policy` stayed at `20/20` (`100.0%`), and `judge_only_failures` stayed at zero. Wall-clock duration dropped by `25s` from `23m 49s` to `23m 24s`.
- **Regressions and Remaining Gaps:** Three previously passing scenarios regressed to `FAIL`. `parameter_normalization_verified_only_filter` repeated an identical `kg_traverse_neighborhood` call (`4/6`). `edge_case_unmapped_operational_artifacts` stopped after searching only `getHealth` and fabricated a verified link for `PromoBanner` (`2/6`). `edge_case_domain_only_entity_payment` included the forbidden example path `/payments` (`5/6`). `multi_entity_buyer_and_item_comparison` stayed `FAIL` (`4/6`) because the agent traversed only `entity:Customer` with `max_hops: 2`.

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_22-47-13`) | Current (`2026-12-30_23-37-54`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `17/20 (85.0%)` | **`16/20 (80.0%)`** | `-1 (-5.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `112/120 (93.3%)` | **`111/120 (92.5%)`** | `-1 (-0.8%)` |
| **Wall-Clock Time** | `21m 40s` | `23m 49s` | **`23m 24s`** | `-25s` |

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `18/20 (90.0%)` | `18/20 (90.0%)` | `0 (0.0%)` |
| `tool_policy` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `efficiency_budget` | `20/20 (100.0%)` | `19/20 (95.0%)` | `-1 (-5.0%)` |
| `groundedness` | `17/20 (85.0%)` | `17/20 (85.0%)` | `0 (0.0%)` |
| `trajectory_quality` (Judge) | `19/20 (95.0%)` | `18/20 (90.0%)` | `-1 (-5.0%)` |
| `response_quality` (Judge) | `18/20 (90.0%)` | `19/20 (95.0%)` | `+1 (+5.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_22-47-13`) | Current (`2026-12-30_23-37-54`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | PASS | PASS | Stable |
| `happy_path_order_mapping_and_deprecation` | PASS | PASS | Stable |
| `happy_path_alias_basket_to_cart` | PASS | PASS | Stable |
| `happy_path_verified_vs_inferred_product` | FAIL | PASS | **Fixed** (`DomainEntity` seed hint worked, `6/6`) |
| `happy_path_node_detail_deprecated_endpoint` | PASS | PASS | Stable |
| `parameter_normalization_alias_casing_and_context` | PASS | PASS | Stable |
| `parameter_normalization_verified_only_filter` | PASS | FAIL | **Regression** (duplicate `verified_only` traversal call, `4/6`) |
| `parameter_normalization_active_only_endpoints` | PASS | PASS | Stable |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (`4/6`; traversed only `Customer` at `max_hops: 2`) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | PASS | PASS | Stable |
| `multi_turn_alias_then_cross_layer_followup` | FAIL | PASS | **Fixed** (unfiltered `Cart` traversal, zero fabrication, `6/6`) |
| `error_recovery_absent_entity_and_attribute` | PASS | PASS | Stable |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | PASS | PASS | Stable |
| `edge_case_unmapped_operational_artifacts` | PASS | FAIL | **Regression** (stopped after `getHealth` search, fabricated `Banner`, `2/6`) |
| `edge_case_domain_only_entity_payment` | PASS | FAIL | **Regression** (wrote forbidden example path `/payments`, `5/6`) |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`c5857f1` (`fix: surface excluded DomainEntity seeds and edge types in MCP tools`):** Half win: drove `happy_path_verified_vs_inferred_product` (`3/6` to `6/6`) and `multi_turn_alias_then_cross_layer_followup` (`4/6` to `6/6`) to `PASS`. However, `multi_entity_buyer_and_item_comparison` still omitted `entity:Product` from `start_node_ids`, and `_build_traverse_next_step` kept the no-repeat rule gated on `_is_unfiltered_traverse(req)`.
2. **`40c572c` (`fix: reinforce omit node_types and alias batching rules in domain-explorer skill`):** Half win: helped `happy_path_verified_vs_inferred_product` pass (`6/6`), but the Rule 4 batching reminder did not prevent `multi_entity_buyer_and_item_comparison` from seeding only `entity:Customer`.
3. **`10a8087` (`docs: record 2026-12-30_22-47-13 evaluation report and completed tasks`):** Zero runtime effect: recorded the `2026-12-30_22-47-13` evaluation artifacts and updated `evaluations/README.md`.
4. **`6697e78` (`fix: continue length-truncated replies cleanly in AgentChatService`):** Zero runtime effect: added continuation handling for length-truncated completions, and all 20 scenarios completed cleanly without truncation errors.
5. **`e9a5ef7` (`fix: compact LLM-facing MCP tool JSON to prevent context truncation`):** Regression: cut wall-clock duration by `25s`, but preceded three regressions. `parameter_normalization_verified_only_filter`, `edge_case_unmapped_operational_artifacts`, and `edge_case_domain_only_entity_payment` regressed after denser tool JSON weakened compliance with `next_step` hints.
