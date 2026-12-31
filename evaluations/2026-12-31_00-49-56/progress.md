# Evaluation Progress Report: 2026-12-31_00-49-56 Compared with 2026-12-30_23-37-54

## 1. Overall Verdict

- **Summary:** Net improvement: `20/20` (`100.0%`) compared with `16/20` (`80.0%`) scenarios, and `120/120` (`100.0%`) compared with `111/120` (`92.5%`) checks.
- **Key Wins:** All four previously failing scenarios moved to `PASS` (`6/6`). These scenarios are `parameter_normalization_verified_only_filter`, `multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts`, and `edge_case_domain_only_entity_payment`. Every deterministic evaluator and LLM judge reached `20/20` (`100.0%`). Wall-clock duration dropped by `51s` from `23m 24s` to `22m 33s`.
- **Regressions and Remaining Gaps:** None. All 16 previously passing scenarios stayed `PASS`, and zero failures remain.

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_23-37-54`) | Current (`2026-12-31_00-49-56`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `16/20 (80.0%)` | **`20/20 (100.0%)`** | `+4 (+20.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `111/120 (92.5%)` | **`120/120 (100.0%)`** | `+9 (+7.5%)` |
| **Wall-Clock Time** | `21m 40s` | `23m 24s` | **`22m 33s`** | `-51s` |

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `18/20 (90.0%)` | `20/20 (100.0%)` | `+2 (+10.0%)` |
| `tool_policy` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `efficiency_budget` | `19/20 (95.0%)` | `20/20 (100.0%)` | `+1 (+5.0%)` |
| `groundedness` | `17/20 (85.0%)` | `20/20 (100.0%)` | `+3 (+15.0%)` |
| `trajectory_quality` (Judge) | `18/20 (90.0%)` | `20/20 (100.0%)` | `+2 (+10.0%)` |
| `response_quality` (Judge) | `19/20 (95.0%)` | `20/20 (100.0%)` | `+1 (+5.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_23-37-54`) | Current (`2026-12-31_00-49-56`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | PASS | PASS | Stable |
| `happy_path_order_mapping_and_deprecation` | PASS | PASS | Stable |
| `happy_path_alias_basket_to_cart` | PASS | PASS | Stable |
| `happy_path_verified_vs_inferred_product` | PASS | PASS | Stable |
| `happy_path_node_detail_deprecated_endpoint` | PASS | PASS | Stable |
| `parameter_normalization_alias_casing_and_context` | PASS | PASS | Stable |
| `parameter_normalization_verified_only_filter` | FAIL | PASS | **Fixed** (zero duplicate `verified_only` traversal calls, `6/6`) |
| `parameter_normalization_active_only_endpoints` | PASS | PASS | Stable |
| `multi_entity_buyer_and_item_comparison` | FAIL | PASS | **Fixed** (traversed both `Customer` and `Product`, `6/6`) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | PASS | PASS | Stable |
| `multi_turn_alias_then_cross_layer_followup` | PASS | PASS | Stable |
| `error_recovery_absent_entity_and_attribute` | PASS | PASS | Stable |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | PASS | PASS | Stable |
| `edge_case_unmapped_operational_artifacts` | FAIL | PASS | **Fixed** (inspected both artifacts and reported inferred link, `6/6`) |
| `edge_case_domain_only_entity_payment` | FAIL | PASS | **Fixed** (avoided hypothetical `/payments` path, `6/6`) |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`60ba8ce` (`fix: emit verified_only, absent_artifact_types, and unexpanded_domain_entities traversal hints`):** Clean win: eliminated the duplicate `verified_only` call, hypothetical `/payments` path, and unexpanded frontier entity omission. `parameter_normalization_verified_only_filter`, `edge_case_domain_only_entity_payment`, and `multi_entity_buyer_and_item_comparison` moved to `PASS` (`6/6`).
2. **`0acfbb0` (`fix: surface untraversed resolved entities and guard premature search-only stops`):** Clean win: prevented premature search-only stops and surfaced omitted alias seeds. `edge_case_unmapped_operational_artifacts` and `multi_entity_buyer_and_item_comparison` moved to `PASS` (`6/6`).
3. **`dfe29ac` (`docs: record 2026-12-30_23-37-54 evaluation report and completed tasks`):** Zero runtime effect: archived the `2026-12-30_23-37-54` evaluation artifacts and updated `evaluations/README.md`.
4. **`8fb6412` (`fix: preserve role alternation on completeness retry and flag unmapped technical seeds`):** Clean win: kept retry messages valid for strict chat templates and flagged unmapped technical seeds. `edge_case_unmapped_operational_artifacts` moved from `2/6` to `6/6` with zero runtime errors.
5. **`a3498fe` (`fix: compact superseded traversal payloads in model inputs`):** Clean win: kept multi-traversal context inside model limits and helped cut total duration by `51s`. All multi-entity and multi-turn scenarios passed `6/6`.
6. **`1ed2453` (`fix: bound trajectory tool content in eval harness for 8k judge context`):** Clean win: kept formatted trajectories inside the 8k judge context window. Both `trajectory_quality` and `response_quality` passed `20/20` (`100.0%`) with zero judge errors.
