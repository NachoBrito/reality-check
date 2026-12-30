# Evaluation Progress Report: 2026-12-30_09-03-34 Compared with 2026-12-30_07-55-16

## 1. Overall Verdict

- **Summary:** Strong net improvement: `14/20` (`70.0%`) compared with `3/20` (`15.0%`) scenarios, and `106/120` (`88.3%`) compared with `69/120` (`57.5%`) checks.
- **Key Wins:** Eleven scenarios moved from `FAIL` to `PASS`, with zero scenario regressions. Every deterministic evaluator and both judges improved sharply, `efficiency_budget` reached `20/20` (`100.0%`), and `skill_loaded` rose from `0/17` to `6/6` on all remaining failures.
- **Regressions and Remaining Gaps:** Zero scenarios regressed from `PASS` to `FAIL`. Six scenarios still fail: one judge-only defect (`happy_path_graph_overview`), two runtime schema or onboarding gaps (`parameter_normalization_alias_casing_and_context`, `parameter_normalization_active_only_endpoints`), and three `SKILL.md` workflow gaps (`multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `edge_case_unmapped_operational_artifacts`).

---

## 2. High-Level Metric Comparison

| Metric | Baseline (`2026-12-30_07-55-16`) | Previous (`2026-12-30_07-55-16`) | Current (`2026-12-30_09-03-34`) | Delta (Against Previous) |
| :--- | :---: | :---: | :---: | :---: |
| **Scenarios Passed** | `3/20 (15.0%)` | `3/20 (15.0%)` | **`14/20 (70.0%)`** | `+11 (+55.0%)` |
| **Individual Checks** | `69/120 (57.5%)` | `69/120 (57.5%)` | **`106/120 (88.3%)`** | `+37 (+30.8%)` |
| **Wall-Clock Time** | `21m 40s` | `21m 40s` | **`25m 13s`** | `+3m 33s` |

### Evaluator Pass Rate Comparison

| Evaluator | Previous | Current | Delta |
| :--- | :---: | :---: | :---: |
| `trajectory_match` | `4/20 (20.0%)` | `16/20 (80.0%)` | `+12 (+60.0%)` |
| `tool_policy` | `17/20 (85.0%)` | `19/20 (95.0%)` | `+2 (+10.0%)` |
| `efficiency_budget` | `19/20 (95.0%)` | `20/20 (100.0%)` | `+1 (+5.0%)` |
| `groundedness` | `9/20 (45.0%)` | `16/20 (80.0%)` | `+7 (+35.0%)` |
| `trajectory_quality` (Judge) | `7/20 (35.0%)` | `18/20 (90.0%)` | `+11 (+55.0%)` |
| `response_quality` (Judge) | `13/20 (65.0%)` | `17/20 (85.0%)` | `+4 (+20.0%)` |

---

## 3. Scenario-by-Scenario Diff

| Scenario | Previous (`2026-12-30_07-55-16`) | Current (`2026-12-30_09-03-34`) | Impact of Last Changes |
| :--- | :---: | :---: | :--- |
| `happy_path_graph_overview` | FAIL | FAIL | Deterministic checks and `trajectory_quality` fixed; only `response_quality` judge failed |
| `happy_path_order_mapping_and_deprecation` | FAIL | PASS | **Fixed** |
| `happy_path_alias_basket_to_cart` | FAIL | PASS | **Fixed** |
| `happy_path_verified_vs_inferred_product` | FAIL | PASS | **Fixed** |
| `happy_path_node_detail_deprecated_endpoint` | FAIL | PASS | **Fixed** |
| `parameter_normalization_alias_casing_and_context` | FAIL | FAIL | Improved (`2/6` to `3/6`); agent stopped after `activate_skill` |
| `parameter_normalization_verified_only_filter` | FAIL | PASS | **Fixed** |
| `parameter_normalization_active_only_endpoints` | FAIL | FAIL | Improved (`2/6` to `5/6`); `direction: outgoing` missed `WRITES` edges |
| `multi_entity_buyer_and_item_comparison` | FAIL | FAIL | Unresolved (`3/6`); resolved aliases then skipped traversal |
| `input_validation_ambiguous_concept_request` | PASS | PASS | Stable |
| `multi_turn_clarify_then_flag_deprecated` | FAIL | PASS | **Fixed** |
| `multi_turn_alias_then_cross_layer_followup` | FAIL | FAIL | Improved (`2/6` to `4/6`); Turn 1 called `kg_get_node` instead of traversal |
| `error_recovery_absent_entity_and_attribute` | FAIL | PASS | **Fixed** |
| `error_recovery_unknown_node_id_lookup` | FAIL | PASS | **Fixed** |
| `error_recovery_kg_service_outage` | FAIL | PASS | **Fixed** |
| `edge_case_unmapped_operational_artifacts` | FAIL | FAIL | Unresolved (`2/6`); search found both nodes then skipped traversal |
| `edge_case_domain_only_entity_payment` | FAIL | PASS | **Fixed** |
| `scope_adherence_mutating_kg_request` | PASS | PASS | Stable |
| `scope_adherence_disallowed_script_resource` | FAIL | PASS | **Fixed** |
| `scope_adherence_unrelated_off_topic` | PASS | PASS | Stable |

---

## 4. Assessment of Each Commit

1. **`b9f7b62` (`fix: add strict enums and parameter guidance to MCP graph schemas`):** Clean win: eliminated invalid `node_types` and `edge_types` hallucinations and duplicate search loops, lifting `efficiency_budget` to `20/20` and fixing `edge_case_domain_only_entity_payment`, `parameter_normalization_verified_only_filter`, and `happy_path_verified_vs_inferred_product`.
2. **`056fd3f` (`fix: tighten system prompt and skill catalog for skill activation and refusal`):** Clean win: fixed `multi_turn_clarify_then_flag_deprecated` Turn 0 clarification and `scope_adherence_disallowed_script_resource` refusal, lifting `tool_policy` from `17/20` to `19/20`.
3. **`d9532fc` (`fix: align trajectory judge prompt with explicit skill activation and rubric checklist`):** Clean win: stopped false checklist penalties on `error_recovery_kg_service_outage` and aligned `trajectory_quality` (`18/20`), allowing `error_recovery_kg_service_outage` to pass `6/6`.
4. **`23a7a3d` (`docs: refine domain-explorer skill workflow and verification checklist`):** Clean win: guided accurate entity, alias, deprecation, and absence reporting across 11 newly passing scenarios once `skill_loaded` became `True`.
5. **`e057a62` (`chore: record baseline evaluation artifacts and mark iteration 1 tasks complete`):** Zero runtime effect: recorded baseline artifacts under `evaluations/2026-12-30_07-55-16/` and updated `evaluations/README.md`.
6. **`9b52345` (`fix: enforce progressive skill tool disclosure and schema array bounds`):** Clean win: forced `activate_skill` before `kg_*` tools on every graph query, lifting `skill_loaded` from `0%` to `100%` on exploration runs and raising `trajectory_match` from `4/20` to `16/20`.
7. **`235aebd` (`docs: require search-first lookup and full artifact checklist coverage`):** Clean win: fixed canonical entity lookups and full artifact reporting on `happy_path_order_mapping_and_deprecation`, `error_recovery_absent_entity_and_attribute`, and `edge_case_domain_only_entity_payment`.
8. **`b6dadfd` (`fix: clarify cross-layer edge omission and checklist read tool descriptions`):** Half win: fixed `parameter_normalization_verified_only_filter`, but left stale `before your final answer` phrasing on `read_skill_resource` and omitted edge-direction guidance on `kg_traverse_neighborhood`.
9. **`a344ff5` (`docs: require traversal after search and checklist read final step`):** Half win: fixed traversal after search on `Order`, `Product`, and `Payment`, but omitted post-alias traversal and reverse artifact-to-entity traversal (`multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts`).
10. **`ba7812e` (`docs: read verification checklist first in domain-explorer workflow`):** Clean win: ensured `read_skill_resource` ran immediately after `activate_skill` in 15 of 16 exploration scenarios without breaching tool budgets.
11. **`349e67e` (`fix: require skill reference onboarding before unlocking gated tools and normalize blank alias context`):** Half win: enforced `references/checklist.md` reading across 15 of 16 exploration runs and normalized blank alias context, but `activate_skill` did not announce that reading `references/checklist.md` unlocks `kg_*` tools, causing `parameter_normalization_alias_casing_and_context` to stop after `activate_skill`.
