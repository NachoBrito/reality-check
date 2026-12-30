# Evaluation Progress Report: 2026-12-30_22-02-10 Compared with 2026-12-30_14-24-11

## 1. Overall Verdict

- **Summary:** Net improvement to a new project high: `15/20` (`75.0%`) compared with `14/20` (`70.0%`) scenarios, and `108/120` (`90.0%`) compared with `106/120` (`88.3%`) checks.
- **Key Wins:** Three previous failures moved to `PASS` (`6/6`): `happy_path_verified_vs_inferred_product`, `multi_turn_clarify_then_flag_deprecated`, and `edge_case_unmapped_operational_artifacts`. Two remaining failures improved in check count: `parameter_normalization_alias_casing_and_context` rose from `2/6` to `4/6` (passing both judges), and `edge_case_domain_only_entity_payment` rose from `4/6` to `5/6` with zero fabrication. Wall-clock duration dropped by `147m 40s` from `172m 10s` to `24m 30s`, and `judge_only_failures` stayed at zero.
- **Regressions and Remaining Gaps:** Two previously passing scenarios regressed to `FAIL`. `happy_path_alias_basket_to_cart` passed generic `context: 'business'` and failed `2/6`. `error_recovery_absent_entity_and_attribute` repeated a duplicate `kg_search_nodes` call and failed `4/6`. `multi_entity_buyer_and_item_comparison` dropped from `5/6` to `3/6` after passing `context: 'business'` for both aliases and omitting `entity:Product` from traversal.

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_14-24-11`) | Current (`2026-12-30_22-02-10`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `14/20 (70.0%)` | **`15/20 (75.0%)`** | `+1 (+5.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `106/120 (88.3%)` | **`108/120 (90.0%)`** | `+2 (+1.7%)` |
| **Wall-Clock Time** | `21m 40s` | `172m 10s` | **`24m 30s`** | `-147m 40s` |

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `18/20 (90.0%)` | `17/20 (85.0%)` | `-1 (-5.0%)` |
| `tool_policy` | `20/20 (100.0%)` | `20/20 (100.0%)` | `0 (0.0%)` |
| `efficiency_budget` | `20/20 (100.0%)` | `19/20 (95.0%)` | `-1 (-5.0%)` |
| `groundedness` | `14/20 (70.0%)` | `16/20 (80.0%)` | `+2 (+10.0%)` |
| `trajectory_quality` (Judge) | `18/20 (90.0%)` | `18/20 (90.0%)` | `0 (0.0%)` |
| `response_quality` (Judge) | `16/20 (80.0%)` | `18/20 (90.0%)` | `+2 (+10.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_14-24-11`) | Current (`2026-12-30_22-02-10`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | PASS | PASS | Stable |
| `happy_path_order_mapping_and_deprecation` | PASS | PASS | Stable |
| `happy_path_alias_basket_to_cart` | PASS | FAIL | **Regression** (`context: 'business'`, skipped retry without context) |
| `happy_path_verified_vs_inferred_product` | FAIL | PASS | **Fixed** (reported `PromoBanner` with `0.5`, `6/6`) |
| `happy_path_node_detail_deprecated_endpoint` | PASS | PASS | Stable |
| `parameter_normalization_alias_casing_and_context` | FAIL | FAIL | Unresolved (improved `2/6` to `4/6`; omitted `context: 'PRD'` and `0.98`) |
| `parameter_normalization_verified_only_filter` | PASS | PASS | Stable |
| `parameter_normalization_active_only_endpoints` | PASS | PASS | Stable |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (dropped `5/6` to `3/6`; `context: 'business'` and missed `entity:Product`) |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | FAIL | PASS | **Fixed** (contrasted active `createOrder`, `6/6`) |
| `multi_turn_alias_then_cross_layer_followup` | PASS | PASS | Stable |
| `error_recovery_absent_entity_and_attribute` | PASS | FAIL | **Regression** (duplicate `kg_search_nodes` call, `4/6`) |
| `error_recovery_unknown_node_id_lookup` | PASS | PASS | Stable |
| `error_recovery_kg_service_outage` | PASS | PASS | Stable |
| `edge_case_unmapped_operational_artifacts` | FAIL | PASS | **Fixed** (inspected both targets and reported `0.5`, `6/6`) |
| `edge_case_domain_only_entity_payment` | FAIL | FAIL | Unresolved (improved `4/6` to `5/6`; zero fabrication, omitted `payment_id`) |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | PASS | PASS | Stable |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`f686fbe` (`fix: clarify alias context schema and add scoped next_step tool hints`):** Half win: helped `edge_case_unmapped_operational_artifacts` pass `6/6` and lifted `parameter_normalization_alias_casing_and_context` from `2/6` to `4/6`. However, its unconditional `kg_search_nodes` fallback hint in `_exec_resolve_alias` induced a duplicate `kg_search_nodes` call in `error_recovery_absent_entity_and_attribute`.
2. **`3379a62` (`fix: consolidate domain-explorer skill and checklist rules`):** Clean win: reinforced inferred confidence reporting, active-endpoint contrast, and domain-only grounding across `happy_path_verified_vs_inferred_product` (`6/6`), `multi_turn_clarify_then_flag_deprecated` (`6/6`), and `edge_case_domain_only_entity_payment` (zero `/payments` fabrication).
3. **`ba9c896` (`docs: record 2026-12-30_14-24-11 evaluation artifacts and completed tasks`):** Zero runtime effect: recorded the `2026-12-30_14-24-11` evaluation artifacts and updated `evaluations/README.md`.
4. **`0b3eecb` (`fix: strip leaked reasoning tags, retry empty replies, and refine MCP next_step hints`):** Clean win: eliminated leaked reasoning output, kept all 20 scenarios completing cleanly, and reduced total runtime from `172m 10s` to `24m 30s`.
5. **`aa504ad` (`fix: tighten domain-explorer unlock, alias context, verified filter, and absent path rules`):** Half win: kept filter scenarios at `6/6` and stopped `/payments` fabrication in `edge_case_domain_only_entity_payment`, but did not prevent generic `context: 'business'` or `'entity'` calls.
6. **`b34e43a` (`fix: surface missing seeds, inferred edges, and deprecated filter guidance in MCP tools`):** Clean win: explicit `inferred_edges`, `missing_seed_node_ids`, and `include_deprecated` hints drove `happy_path_verified_vs_inferred_product`, `multi_turn_clarify_then_flag_deprecated`, and `edge_case_unmapped_operational_artifacts` to `6/6`.
7. **`5a46e91` (`fix: state omit-context and keep-deprecated defaults first in domain-explorer skill`):** Half win: kept `multi_turn_clarify_then_flag_deprecated` at `6/6`, but putting "Omit `context`" first without a positive uppercase-acronym example caused `parameter_normalization_alias_casing_and_context` to omit `context: 'PRD'`.
