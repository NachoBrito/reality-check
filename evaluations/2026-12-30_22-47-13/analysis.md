# Agentic Flow Evaluation Analysis: 2026-12-30_22-47-13

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_22-47-13` |
| **Git HEAD** | `960d7bd` (`fix: clarify plain-name search queries without entity prefix in domain-explorer skill`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`17` passed**, **`3` failed** (`85.0%` pass rate) |
| **Individual Checks** | **`112/120` passed (`93.3%`)** |
| **Deterministic Checks** | **`75/80`** |
| **Total Duration** | `23m 49s` (`1429.33s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

All 20 scenarios completed with zero runtime timeouts. Every scenario reached both deterministic evaluators and Large Language Model (LLM) judges. Both `tool_policy` and `efficiency_budget` reached `20/20` (`100.0%`).

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality` |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **PASS** | None |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **PASS** | None |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **PASS** | None |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `trajectory_match`, `groundedness`, `response_quality` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **PASS** | None |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **FAIL** | `groundedness`, `response_quality` |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **PASS** | None |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **PASS** | None |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **PASS** | None |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **PASS** | None |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `18/20` | `happy_path_verified_vs_inferred_product`, `multi_entity_buyer_and_item_comparison` |
| `tool_policy` | Deterministic | `20/20` | None |
| `efficiency_budget` | Deterministic | `20/20` | None |
| `groundedness` | Deterministic | `17/20` | `happy_path_verified_vs_inferred_product`, `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup` |
| `trajectory_quality` | LLM Judge | `19/20` | `happy_path_verified_vs_inferred_product` |
| `response_quality` | LLM Judge | `18/20` | `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded zero entries in `judge_only_failures`. All 3 failing scenarios loaded `domain-explorer` (`skill_loaded: True`) and passed both `tool_policy` and `efficiency_budget`. Each failing scenario maps to one primary bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

1. **`happy_path_verified_vs_inferred_product`** (`trajectory_match`, `groundedness`, `trajectory_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_search_nodes` with `query: 'Product'` and `node_types: ['Endpoint', 'SchemaDTO', 'UIComponent']`. That filter excluded `entity:Product`. The agent then called `kg_traverse_neighborhood` with only `ProductCard`, `ProductResponse`, and `getProductById` as seeds. One-hop traversal from those three technical nodes did not reach `PromoBanner` or its `0.5` confidence edge.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_search_nodes` accepts a `node_types` filter without `DomainEntity` and gives no hint when a matching `DomainEntity` exists. In addition, the `node_types` schema description does not warn that filtering to technical artifact types hides `DomainEntity` seed IDs.

2. **`multi_entity_buyer_and_item_comparison`** (`trajectory_match`, `groundedness`, `response_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_resolve_alias` for `'buyer'` and `'item'`, and the unmatched-context fallback resolved both `entity:Customer` and `entity:Product`. The agent then passed only `['entity:Customer']` to `kg_traverse_neighborhood` and omitted `entity:Product`. It invented `Product.SKU`, `Product.pricing`, `Product.inventory_state`, and `ItemListing` from the summary description of `entity:Product`, omitting `price_cents`, `ProductCard`, and `PromoBanner` (`0.5`).
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_build_resolve_alias_match_next_step` does not prohibit inferring attributes or UI components from the entity description. Also, `_build_traverse_next_step` warns only about unsearched prompt targets and does not instruct the model to traverse already-resolved entities omitted from `seed_node_ids`.

3. **`multi_turn_alias_then_cross_layer_followup`** (`groundedness`, `response_quality`):
   - **Evidence from `report`:** On turn 0, the agent (`skill_loaded: True`) resolved `'basket'` to `entity:Cart` cleanly. On turn 1, the agent called `kg_traverse_neighborhood` for `entity:Cart` with `edge_types: ['WRITES', 'RELATES_TO', 'IMPLEMENTS', 'EXPOSES']`. That filter excluded `HAS_ATTRIBUTE`, `APPLIES_TO`, and `RENDERS`, so `cart_id`, `subtotal_cents`, `BR-CART-001`, and `CartDrawer` did not appear in tool outputs. The agent then fabricated `addLineItemToCart`, `removeLineItemFromCart`, `updateCart`, and `checkoutCart`.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_traverse` does not surface connected edge types hidden by a non-empty `edge_types` filter. In addition, `_build_traverse_next_step` places the anti-fabrication warning inside `if not req.edge_types`, so the warning did not fire on this filtered traversal.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty (`0`). Every `trajectory_quality` and `response_quality` failure corresponds to a deterministic `trajectory_match` or `groundedness` failure.

### Bucket 3: Skill and Agent Memory Gaps

None as primary root cause. All 3 failing scenarios loaded `domain-explorer` (`skill_loaded: True`), and each failure traces to a missing deterministic tool-layer guardrail in `src/reality_check/application/mcp_graph_service.py`. Supporting rule clarifications for `domain-explorer/SKILL.md` appear in Section 2 of [tasks.md](./tasks.md).

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and verify valid product behavior.
