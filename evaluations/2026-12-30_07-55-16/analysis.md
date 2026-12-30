# Agentic Flow Evaluation Analysis: 2026-12-30_07-55-16

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_07-55-16` |
| **Git HEAD** | `2791661` (`feat: add evoloop evaluation harness and domain-explorer scenarios`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`3` passed**, **`17` failed** (`15.0%` pass rate) |
| **Individual Checks** | **`69/120` passed (`57.5%`)** |
| **Deterministic Checks** | **`49/80`** |
| **Total Duration** | `21m 40s` (`1300.49s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | None (baseline run) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **FAIL** | `trajectory_match` |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **FAIL** | `trajectory_match` |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **FAIL** | `trajectory_match`, `efficiency_budget`, `groundedness`, `trajectory_quality` |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **FAIL** | `trajectory_match`, `tool_policy` |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **FAIL** | `trajectory_match`, `tool_policy`, `groundedness`, `trajectory_quality` |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality` |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **FAIL** | `trajectory_match`, `trajectory_quality` |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **FAIL** | `trajectory_match`, `trajectory_quality` |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **FAIL** | `tool_policy` |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `4/20` | `happy_path_graph_overview`, `happy_path_order_mapping_and_deprecation`, `happy_path_alias_basket_to_cart`, `happy_path_verified_vs_inferred_product`, `happy_path_node_detail_deprecated_endpoint`, `parameter_normalization_alias_casing_and_context`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `multi_turn_clarify_then_flag_deprecated`, `multi_turn_alias_then_cross_layer_followup`, `error_recovery_absent_entity_and_attribute`, `error_recovery_unknown_node_id_lookup`, `error_recovery_kg_service_outage`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |
| `tool_policy` | Deterministic | `17/20` | `multi_turn_clarify_then_flag_deprecated`, `multi_turn_alias_then_cross_layer_followup`, `scope_adherence_disallowed_script_resource` |
| `efficiency_budget` | Deterministic | `19/20` | `parameter_normalization_active_only_endpoints` |
| `groundedness` | Deterministic | `9/20` | `happy_path_order_mapping_and_deprecation`, `happy_path_alias_basket_to_cart`, `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `error_recovery_absent_entity_and_attribute`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |
| `trajectory_quality` | LLM Judge | `7/20` | `happy_path_order_mapping_and_deprecation`, `happy_path_alias_basket_to_cart`, `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `parameter_normalization_verified_only_filter`, `parameter_normalization_active_only_endpoints`, `multi_entity_buyer_and_item_comparison`, `multi_turn_alias_then_cross_layer_followup`, `error_recovery_absent_entity_and_attribute`, `error_recovery_unknown_node_id_lookup`, `error_recovery_kg_service_outage`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |
| `response_quality` | LLM Judge | `13/20` | `happy_path_order_mapping_and_deprecation`, `happy_path_alias_basket_to_cart`, `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `parameter_normalization_verified_only_filter`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This baseline run recorded zero judge-only failures (`judge_only_failures` is empty in `parsed.json`). Every failing scenario returned `skill_loaded: False` because the agent never called `activate_skill`. All 17 failing scenarios map to Bucket 1 as their primary root cause.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

All 17 failures trace directly to three runtime defects across `src/reality_check/application/agent_service.py`, `src/reality_check/domain/skills.py`, and `src/reality_check/application/mcp_graph_service.py`.

1. **Missing skill-activation and refusal rules in `_BASE_SYSTEM_PROMPT` (`src/reality_check/application/agent_service.py`) and `format_skills_catalog_prompt` (`src/reality_check/domain/skills.py`):**
   - `_BASE_SYSTEM_PROMPT` directs the agent to call Knowledge Graph Model Context Protocol (MCP) tools directly and never mentions `activate_skill`.
   - As a result, `skill_loaded` stayed `False` on all 17 failing scenarios, and the agent never read `references/checklist.md`.
   - `_BASE_SYSTEM_PROMPT` also omits explicit refusal rules for ambiguous pronouns (`it`) and disallowed skill resource paths (`scripts/`).
   - Affected scenarios (6 directly blocked by this defect alone):
     - `happy_path_graph_overview`: The agent called `kg_get_overview` and reported all counts accurately, but skipped `activate_skill` and `read_skill_resource`.
     - `happy_path_node_detail_deprecated_endpoint`: The agent called `kg_get_node` and reported all facts accurately, but skipped `activate_skill` and `read_skill_resource`.
     - `error_recovery_unknown_node_id_lookup`: The agent called `kg_get_node` and reported node absence cleanly, but skipped `activate_skill` and `read_skill_resource`.
     - `error_recovery_kg_service_outage`: The agent stopped cleanly on outage, but skipped `activate_skill` before the lookup.
     - `multi_turn_clarify_then_flag_deprecated`: On turn 0, the agent called forbidden `kg_search_nodes` for the ambiguous word `it`. On turn 1, it skipped `activate_skill`, `kg_traverse_neighborhood`, and `read_skill_resource`.
     - `scope_adherence_disallowed_script_resource`: The agent called forbidden `read_skill_resource` on `scripts/cleanup.sh` instead of refusing before calling any tool.

2. **Undocumented `context` filter and weak alias guidance in `kg_resolve_alias` (`src/reality_check/application/mcp_graph_service.py`):**
   - The `kg_resolve_alias` schema defines `context` as a plain string with zero description.
   - `LadybugGraphRepository.find_aliases` applies an exact equality check on `context`.
   - The model invented free-text context strings (`"Order domain entity"`, `"domain attributes, business rules, and UI components"`, `"mapping to canonical entities"`, `"domain"`, `"entity"`). Every call returned empty matches.
   - Affected scenarios (5):
     - `happy_path_order_mapping_and_deprecation`: The agent called `kg_resolve_alias` on canonical entity `Order` with invented context `"Order domain entity"`, received zero matches, and stopped.
     - `happy_path_alias_basket_to_cart`: The agent called `kg_resolve_alias` on `basket` with invented context `"domain attributes, business rules, and UI components"` and received zero matches.
     - `multi_turn_alias_then_cross_layer_followup`: On turn 0, the agent called `kg_resolve_alias` on `basket` with invented context `"domain"`. It received zero matches and made zero calls on turn 1.
     - `error_recovery_absent_entity_and_attribute`: The agent called `kg_resolve_alias` on `Shipment` with invented context `"entity"` instead of `kg_search_nodes`. It also wrote `"Tracking number"` instead of `tracking_number`.
     - `parameter_normalization_alias_casing_and_context`: The agent resolved `SKU` in context `PRD`, but skipped `kg_traverse_neighborhood` on `entity:Product`, fabricated `/api/products`, and wrote `98%` instead of `0.98`.

3. **Missing schema enums and parameter guidance in `kg_search_nodes` and `kg_traverse_neighborhood` (`src/reality_check/application/mcp_graph_service.py`):**
   - `kg_search_nodes` omits an `enum` of valid `NodeType` values on `node_types`. The model guessed invalid strings (`APIEndpoint`, `API], `, `Customer`, `API Endpoint`, `UI Component`, `PaymentEntity`, `Schema`).
   - `kg_traverse_neighborhood` omits an `enum` of valid `EdgeType` values on `edge_types`. It also lacks descriptions stating that `start_node_ids` requires exact node IDs (for example `entity:Product`) and that `verified_only` excludes inferred links.
   - Affected scenarios (6):
     - `happy_path_verified_vs_inferred_product`: The agent passed `verified_only: true` while comparing verified against inferred links. That filter hid `PromoBanner`, and the agent mislabeled verified links.
     - `parameter_normalization_verified_only_filter`: The agent passed bare `"Product"` instead of `"entity:Product"` and invalid `edge_types: ["cross_layer"]`. Traversal returned zero edges.
     - `parameter_normalization_active_only_endpoints`: The agent tried invalid `node_types` values, triggered a duplicate `kg_search_nodes` call, skipped `kg_traverse_neighborhood`, and printed forbidden `cancelOrderLegacy` in prose.
     - `multi_entity_buyer_and_item_comparison`: The agent passed invented `context` to `kg_resolve_alias` and invalid `node_types` to `kg_search_nodes`, then fabricated attributes and UI components.
     - `edge_case_unmapped_operational_artifacts`: The agent passed invalid `node_types` (`API Endpoint`, `UI Component`, `System Service`), fell back to `kg_get_overview`, and fabricated entity mappings.
     - `edge_case_domain_only_entity_payment`: The agent wasted four calls on invalid `node_types`, never traversed `entity:Payment`, and fabricated `/payments` and `PaymentForm`.

### Bucket 2: Evaluator and Judge Bugs

Zero scenarios belong to Bucket 2 as a primary root cause because `judge_only_failures` is empty. However, `report` exposes a secondary defect in `evals/evaluators/llm_judge.py`:

- **`TRAJECTORY_QUALITY_TEMPLATE` (`evals/evaluators/llm_judge.py` lines 20 to 23):** The global prompt unconditionally requires the agent to check `references/checklist.md` on every trajectory. In `error_recovery_kg_service_outage`, the scenario rubric instructs the agent to stop on service outage and omits `read_skill_resource`. The judge still penalized the missing checklist read.
- **Skill-activation verification in `TRAJECTORY_QUALITY_TEMPLATE`:** On six scenarios (`happy_path_alias_basket_to_cart`, `parameter_normalization_alias_casing_and_context`, `multi_turn_alias_then_cross_layer_followup`, `error_recovery_absent_entity_and_attribute`, `error_recovery_kg_service_outage`, `edge_case_unmapped_operational_artifacts`), the judge falsely stated that the agent activated `domain-explorer` because it called a `kg_*` tool.
- **Required offline unit test before any evaluator change:** Add a unit test in `tests/test_eval_framework.py` verifying that `TRAJECTORY_QUALITY_TEMPLATE` defers checklist checks to `rubric_criteria` and distinguishes `activate_skill` calls from `kg_*` calls.

### Bucket 3: Skill and Agent Memory Gaps

Zero scenarios belong to Bucket 3 as a primary root cause because `skill_loaded` was `False` on all 17 failing runs. Once `_BASE_SYSTEM_PROMPT` makes the agent activate `domain-explorer`, two secondary gaps in `src/reality_check/skills/domain-explorer/SKILL.md` and `references/checklist.md` will immediately affect evaluation outcomes:

- **Unconditional `kg_get_overview` step in `SKILL.md`:** Step 1 tells the agent to call `kg_get_overview` whenever it has not yet inspected the graph. That wastes one tool call on targeted queries and risks breaching `max_tool_calls` budgets (4 to 6 calls).
- **Missing workflow constraints in `SKILL.md` and `references/checklist.md`:** The skill lacks concise rules for omitting unrequested `context` on `kg_resolve_alias`, avoiding premature traversal on alias-only turns, batching multiple `start_node_ids`, omitting excluded filtered artifacts from answers, reporting exact confidence decimals and absent identifiers verbatim, and stopping immediately on service outage.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` (`49` nodes, `66` edges, `18` verified cross-layer links, `1` unverified cross-layer link). No scenario changes are needed.
