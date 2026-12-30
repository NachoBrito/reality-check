# Agentic Flow Evaluation Analysis: 2026-12-30_23-37-54

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_23-37-54` |
| **Git HEAD** | `e9a5ef7` (`fix: compact LLM-facing MCP tool JSON to prevent context truncation`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`16` passed**, **`4` failed** (`80.0%` pass rate) |
| **Individual Checks** | **`111/120` passed (`92.5%`)** |
| **Deterministic Checks** | **`74/80`** |
| **Total Duration** | `23m 24s` (`1404.41s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

All 20 scenarios completed with zero runtime timeouts. Every scenario reached both deterministic evaluators and Large Language Model (LLM) judges. The `tool_policy` evaluator stayed at `20/20` (`100.0%`), and `response_quality` rose to `19/20` (`95.0%`).

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **PASS** | None |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **PASS** | None |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **FAIL** | `efficiency_budget`, `trajectory_quality` |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **PASS** | None |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `trajectory_match`, `groundedness` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **PASS** | None |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **PASS** | None |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **PASS** | None |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **PASS** | None |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **FAIL** | `groundedness` |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `18/20` | `multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts` |
| `tool_policy` | Deterministic | `20/20` | None |
| `efficiency_budget` | Deterministic | `19/20` | `parameter_normalization_verified_only_filter` |
| `groundedness` | Deterministic | `17/20` | `multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |
| `trajectory_quality` | LLM Judge | `18/20` | `parameter_normalization_verified_only_filter`, `edge_case_unmapped_operational_artifacts` |
| `response_quality` | LLM Judge | `19/20` | `edge_case_unmapped_operational_artifacts` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded zero entries in `judge_only_failures`. All 4 failing scenarios loaded `domain-explorer` (`skill_loaded: True`) and passed `tool_policy`. Each failing scenario maps to one primary bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

1. **`parameter_normalization_verified_only_filter`** (`efficiency_budget`, `trajectory_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_search_nodes` for `Product` and called `kg_traverse_neighborhood` with `start_node_ids: ['entity:Product']`, `direction: 'both'`, and `verified_only: True`. The agent then issued the exact same `kg_traverse_neighborhood` call a second time in turn 0. The final answer excluded `PromoBanner` and passed `groundedness` and `response_quality`.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_build_traverse_next_step` gates the no-repeat sentence behind `_is_unfiltered_traverse(req)`, which requires `not req.verified_only`. Unlike `include_deprecated`, `verified_only` has zero confirmation branch in `_build_traverse_next_step`. As a result, the tool never confirms that inferred links stayed excluded or tells the model not to repeat the call.

2. **`multi_entity_buyer_and_item_comparison`** (`trajectory_match`, `groundedness`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) resolved both `'buyer'` (`entity:Customer`) and `'item'` (`entity:Product`). The agent then called `kg_traverse_neighborhood` with `start_node_ids: ['entity:Customer']` and `max_hops: 2`, omitting `entity:Product`. That call returned `entity:Product` as a two-hop neighbor through `entity:Order`. The agent read the `Product` description and fabricated `Product.SKU`, `Product.pricing`, and `Product.inventory_state`, omitting `price_cents`, `ProductCard`, and `PromoBanner`.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_traverse` does not mark non-seed `DomainEntity` nodes returned at `max_hops >= 2` as unexpanded frontier entities. In `src/reality_check/application/agent_service.py`, `_TurnTracker` does not track entity IDs returned by `kg_resolve_alias`. Therefore, the runtime never names omitted resolved entity IDs when `kg_traverse_neighborhood` excludes them.

3. **`edge_case_unmapped_operational_artifacts`** (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `activate_skill`, `read_skill_resource`, and `kg_search_nodes` for `getHealth` only. The agent then stopped calling tools without searching `PromoBanner` or calling `kg_traverse_neighborhood`. In the final answer, the agent fabricated a verified `RENDERS` mapping from `PromoBanner` to `DomainEntity:Banner` and omitted `Product` and `0.5`.
   - **Root cause:** In `src/reality_check/application/agent_service.py`, `_handle_text_step` accepts a final reply right after `kg_search_nodes` returns hits (`edges_included: False`) with zero traversal calls. Compact tool JSON (`e9a5ef7`) also made the prose reminder in `next_step` denser, so the model stopped after it read the description of `getHealth`.

4. **`edge_case_domain_only_entity_payment`** (`groundedness`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) ran the exact expected trajectory and passed `trajectory_match`, `tool_policy`, `efficiency_budget`, `trajectory_quality`, and `response_quality`. It failed `groundedness` on one forbidden substring because the final answer wrote `"To identify specific endpoints (e.g., /payments), further traversal or explicit searches for Endpoint node types would be required."`
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, `_exec_traverse` reports `returned_node_types` and omits an explicit `absent_artifact_types` list for unfiltered traversals. Without a top-level list showing that `BusinessRule`, `Endpoint`, `SchemaDTO`, and `UIComponent` are absent, the model suggested searching for `/payments`.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty (`0`). Every `trajectory_quality` and `response_quality` failure pairs with a deterministic failure. In `parameter_normalization_verified_only_filter`, the `trajectory_quality` judge also mentioned `PromoBanner` inaccurately, but the scenario already failed `efficiency_budget` and the duplicate-loop rubric check deterministically.

### Bucket 3: Skill and Agent Memory Gaps

None as primary root cause. All 4 failing scenarios loaded `domain-explorer` (`skill_loaded: True`). Both `src/reality_check/skills/domain-explorer/SKILL.md` and `references/checklist.md` already document non-repeating calls, alias seed batching, multi-artifact search before traversal, and banning hypothetical URL paths.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and verify valid product behavior.
