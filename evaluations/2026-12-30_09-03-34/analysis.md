# Agentic Flow Evaluation Analysis: 2026-12-30_09-03-34

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_09-03-34` |
| **Git HEAD** | `349e67e` (`fix: require skill reference onboarding before unlocking gated tools and normalize blank alias context`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`14` passed**, **`6` failed** (`70.0%` pass rate) |
| **Individual Checks** | **`106/120` passed (`88.3%`)** |
| **Deterministic Checks** | **`71/80`** |
| **Total Duration** | `25m 13s` (`1512.56s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **FAIL** | `response_quality` |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **PASS** | None |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality` |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **PASS** | None |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **FAIL** | `groundedness` |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `trajectory_match`, `groundedness`, `response_quality` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **PASS** | None |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **FAIL** | `trajectory_match`, `tool_policy` |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **PASS** | None |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **PASS** | None |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **PASS** | None |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `16/20` | `parameter_normalization_alias_casing_and_context`, `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `edge_case_unmapped_operational_artifacts` |
| `tool_policy` | Deterministic | `19/20` | `multi_turn_alias_then_cross_layer_followup` |
| `efficiency_budget` | Deterministic | `20/20` | None |
| `groundedness` | Deterministic | `16/20` | `parameter_normalization_alias_casing_and_context`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts` |
| `trajectory_quality` | LLM Judge | `18/20` | `parameter_normalization_alias_casing_and_context`, `edge_case_unmapped_operational_artifacts` |
| `response_quality` | LLM Judge | `17/20` | `happy_path_graph_overview`, `multi_entity_buyer_and_item_comparison`, `edge_case_unmapped_operational_artifacts` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded `skill_loaded: True` on all 6 failing scenarios and achieved `20/20` on `efficiency_budget`. One scenario (`happy_path_graph_overview`) appeared in `judge_only_failures`. Each of the 6 failing scenarios maps to one primary root-cause bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

Two scenarios failed because of stale or incomplete tool-onboarding and schema guidance in `src/reality_check/application/agent_service.py` and `src/reality_check/application/mcp_graph_service.py`.

1. **`parameter_normalization_alias_casing_and_context`** (`trajectory_match`, `groundedness`, `trajectory_quality`):
   - **Evidence from `report`:** The agent called `activate_skill` for `domain-explorer` and then stopped without calling `read_skill_resource` or any `kg_*` tool. It fabricated `entity:StockKeepingUnit` and `/api/v1/entities/StockKeepingUnit`.
   - **Root cause:** In `src/reality_check/application/agent_service.py`, `_visible_tools` hides all `kg_*` tools until the agent reads `references/checklist.md`. However, `_dispatch_skill_payload` omits any note that required references unlock `allowed-tools`. In addition, the `read_skill_resource` tool description still says `when required before your final answer`. The model saw zero `kg_*` tools after `activate_skill`, did not recognize `read_skill_resource` as the unlock step, and answered from prior knowledge.

2. **`parameter_normalization_active_only_endpoints`** (`groundedness`):
   - **Evidence from `report`:** The agent called `activate_skill`, `read_skill_resource`, `kg_search_nodes` for `Order`, and `kg_traverse_neighborhood` with `start_node_ids: ['entity:Order']`, `direction: 'outgoing'`, `edge_types: ['WRITES']`, and `include_deprecated: False`. The traversal returned zero edges, and the agent reported no active endpoints.
   - **Root cause:** In the knowledge graph, `WRITES`, `READS`, `IMPLEMENTS`, `RENDERS`, and `APPLIES_TO` edges point from technical or rule nodes into `DomainEntity` nodes. In `src/reality_check/application/mcp_graph_service.py`, the `kg_traverse_neighborhood` schema describes `direction` neutrally as `outgoing, incoming, or both`. It omits the graph direction convention, so the model chose `outgoing` from `entity:Order` and missed incoming `WRITES` edges.

### Bucket 2: Evaluator and Judge Bugs

One scenario failed as a judge-only failure (`judge_only_failures` contains `happy_path_graph_overview`).

1. **`happy_path_graph_overview`** (`response_quality` only):
   - **Evidence from `report`:** All four deterministic checks and `trajectory_quality` passed. The agent called `activate_skill`, `read_skill_resource`, and `kg_get_overview`, then reported `49` nodes, `66` edges, `28` domain nodes, `21` technical nodes, `18` verified edges, and `1` unverified edge. The judge failed `response_quality` because the answer omitted confidence scores for the unverified edge and did not flag deprecated endpoints.
   - **Root cause:** `kg_get_overview` returns aggregate counts only and never returns per-edge confidence scores or endpoint deprecation metadata. In `evals/evaluators/llm_judge.py`, `RESPONSE_QUALITY_TEMPLATE` unconditionally requires flagging deprecated endpoints and reporting confidence scores for inferred links on every response. Those two rules do not defer to the `Task Rubric` or available tool outputs.
   - **Required offline unit test:** Add a unit test in `tests/test_eval_framework.py` that verifies `RESPONSE_QUALITY_TEMPLATE` qualifies deprecated-endpoint and confidence-score checks to cases where tool outputs and `Task Rubric` require them.

### Bucket 3: Skill and Agent Memory Gaps

Three scenarios had `skill_loaded: True` and failed because `src/reality_check/skills/domain-explorer/SKILL.md` left gaps in post-lookup traversal and single-node tool selection.

1. **`multi_entity_buyer_and_item_comparison`** (`trajectory_match`, `groundedness`, `response_quality`):
   - **Evidence from `report`:** The agent called `activate_skill`, `read_skill_resource`, `kg_resolve_alias` for `buyer` with `context: 'PRD'`, and `kg_resolve_alias` for `item` with `context: 'PRD'`. Both calls returned canonical entities (`entity:Customer` and `entity:Product`), but the agent stopped without calling `kg_traverse_neighborhood` and fabricated attributes and UI components (`CustomerProfile`, `OrderSummary`, `CatalogSearch`).
   - **Root cause:** Step 4 of `SKILL.md` warns against traversal on alias-only turns, and Step 5 forbids stopping after `kg_search_nodes` only. Step 4 lacks the positive rule that after `kg_resolve_alias`, the agent must call `kg_traverse_neighborhood` whenever the user also asks for attributes, rules, endpoints, schemas, or UI components. Step 4 also cites `PRD` as an inline example, which nudged the model to pass `context: 'PRD'` without a user request.

2. **`multi_turn_alias_then_cross_layer_followup`** (`trajectory_match`, `tool_policy`):
   - **Evidence from `report`:** Turn 0 succeeded cleanly (`activate_skill`, `read_skill_resource`, `kg_resolve_alias` for `basket`). On Turn 1, the user asked to map `Cart` to attributes, business rules, UI components, and API endpoints. The agent called `kg_get_node` on `entity:Cart` instead of `kg_traverse_neighborhood`.
   - **Root cause:** Step 3 of `SKILL.md` instructs calling `kg_get_node` when an exact node ID is known, and `kg_get_node` states that it returns 1-hop incident edges. `SKILL.md` does not reserve `kg_get_node` strictly for single-node inspection requests and does not require `kg_traverse_neighborhood` for all cross-layer entity mapping questions.

3. **`edge_case_unmapped_operational_artifacts`** (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`):
   - **Evidence from `report`:** The agent called `activate_skill`, `read_skill_resource`, `kg_search_nodes` for `getHealth`, and `kg_search_nodes` for `PromoBanner`. It found both exact node IDs (`endpoint:Commerce Core API:getHealth` and `ui:@acme/ui/marketing/PromoBanner:PromoBanner`), saw `"Unmapped"` in their descriptions, and stopped without calling `kg_traverse_neighborhood`. It missed the unverified `RENDERS` edge from `PromoBanner` to `entity:Product` at confidence `0.5`.
   - **Root cause:** Step 5 of `SKILL.md` forbids stopping after `kg_search_nodes` only when the user asks about endpoints, rules, schemas, or UI components. It omits reverse queries that map technical artifacts to domain entities, and it does not instruct traversing edges even when a node description says `"Unmapped"`.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
