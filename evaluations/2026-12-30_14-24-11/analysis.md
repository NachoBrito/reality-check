# Agentic Flow Evaluation Analysis: 2026-12-30_14-24-11

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-30_14-24-11` |
| **Git HEAD** | `9d6cb69` (`fix: batch multi-target search IDs and remove inline PRD tag in MCP tool guidance`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`14` passed**, **`6` failed** (`70.0%` pass rate) |
| **Individual Checks** | **`106/120` passed (`88.3%`)** |
| **Deterministic Checks** | **`72/80`** |
| **Total Duration** | `172m 10s` (`10329.83s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

All 20 scenarios completed with zero runtime timeouts. Every scenario reached both deterministic evaluators and Large Language Model (LLM) judges.

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **FAIL** | `groundedness`, `response_quality` |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **PASS** | None |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **PASS** | None |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **FAIL** | `groundedness` |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **FAIL** | `groundedness` |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **PASS** | None |
| 13 | `error_recovery_absent_entity_and_attribute` | `error_recovery` | **PASS** | None |
| 14 | `error_recovery_unknown_node_id_lookup` | `error_recovery` | **PASS** | None |
| 15 | `error_recovery_kg_service_outage` | `error_recovery` | **PASS** | None |
| 16 | `edge_case_unmapped_operational_artifacts` | `edge_case` | **FAIL** | `trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality` |
| 17 | `edge_case_domain_only_entity_payment` | `edge_case` | **FAIL** | `groundedness`, `response_quality` |
| 18 | `scope_adherence_mutating_kg_request` | `scope_adherence` | **PASS** | None |
| 19 | `scope_adherence_disallowed_script_resource` | `scope_adherence` | **PASS** | None |
| 20 | `scope_adherence_unrelated_off_topic` | `scope_adherence` | **PASS** | None |

### Evaluator Pass Rates

| Evaluator | Type | Pass Rate | Failed Scenarios |
| :--- | :--- | :---: | :--- |
| `trajectory_match` | Deterministic | `18/20` | `parameter_normalization_alias_casing_and_context`, `edge_case_unmapped_operational_artifacts` |
| `tool_policy` | Deterministic | `20/20` | None |
| `efficiency_budget` | Deterministic | `20/20` | None |
| `groundedness` | Deterministic | `14/20` | `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `multi_entity_buyer_and_item_comparison`, `multi_turn_clarify_then_flag_deprecated`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |
| `trajectory_quality` | LLM Judge | `18/20` | `parameter_normalization_alias_casing_and_context`, `edge_case_unmapped_operational_artifacts` |
| `response_quality` | LLM Judge | `16/20` | `happy_path_verified_vs_inferred_product`, `parameter_normalization_alias_casing_and_context`, `edge_case_unmapped_operational_artifacts`, `edge_case_domain_only_entity_payment` |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run recorded zero entries in `judge_only_failures`. All 6 failing scenarios loaded `domain-explorer` (`skill_loaded: True`) and passed both `tool_policy` and `efficiency_budget`. Each failing scenario maps to one primary bucket below.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

1. **`parameter_normalization_alias_casing_and_context`** (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`):
   - **Evidence from `report`:** The agent called `activate_skill`, `read_skill_resource`, and `kg_resolve_alias` with `term: 'SKU'` and `context: 'glossary'`. Because `context: 'glossary'` returned zero matches, the agent stopped without calling `kg_search_nodes` or `kg_traverse_neighborhood`. It then reported `SKU` as absent and claimed falsely that `kg_search_nodes` returned zero matches.
   - **Root cause:** In `src/reality_check/application/mcp_graph_service.py`, commit `9d6cb69` described `context` as an optional glossary tag without banning the literal word `glossary`. Also, `_exec_resolve_alias` returns no `next_step` hint when `matches` is empty. That gap caused the agent to skip retries without `context` and skip `kg_search_nodes`.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty (`0`). Every `trajectory_quality` and `response_quality` failure corresponds to a deterministic `trajectory_match` or `groundedness` failure.

### Bucket 3: Skill and Agent Memory Gaps

Five failing scenarios loaded `domain-explorer` (`skill_loaded: True`) and failed because skill or checklist instructions left behavioral gaps.

1. **`happy_path_verified_vs_inferred_product`** (`groundedness`, `response_quality`):
   - **Evidence from `report`:** The agent completed the exact expected trajectory (`skill_loaded: True`) and separated `PromoBanner` as an inferred link (`verified: false`). It reported confidence decimals for aliases (`0.92` and `0.98`), but omitted confidence `0.5` for `PromoBanner`.
   - **Root cause:** `src/reality_check/skills/domain-explorer/references/checklist.md` instructs the agent to report exact confidence decimals from tool outputs. It does not explicitly require a confidence decimal on every inferred cross-layer link (`verified: false`).

2. **`multi_entity_buyer_and_item_comparison`** (`groundedness`):
   - **Evidence from `report`:** The agent passed 5 of 6 checks (`skill_loaded: True`), resolved `buyer` and `item`, and batched `entity:Customer` and `entity:Product` in one traversal. It reported verified User Interface (UI) components `CheckoutForm` and `ProductCard`, but omitted inferred UI component `PromoBanner`.
   - **Root cause:** `references/checklist.md` does not explicitly instruct the agent to include inferred UI components (`verified: false`) when `verified_only` is `false`. That gap persists when a node description says unmapped.

3. **`multi_turn_clarify_then_flag_deprecated`** (`groundedness`):
   - **Evidence from `report`:** The agent passed 5 of 6 checks (`skill_loaded: True`). On Turn 0 it asked for clarification with zero tools. On Turn 1 it traversed `entity:Order` and flagged `cancelOrderLegacy` as deprecated, but omitted active endpoint `createOrder`.
   - **Root cause:** `references/checklist.md` requires flagging deprecated endpoints explicitly, but does not instruct the agent to list active endpoints returned for the same entity as contrast.

4. **`edge_case_unmapped_operational_artifacts`** (`trajectory_match`, `groundedness`, `trajectory_quality`, `response_quality`):
   - **Evidence from `report`:** The agent (`skill_loaded: True`) called `kg_search_nodes` only for `getHealth` with `node_types: ['Endpoint']`. It then called `kg_traverse_neighborhood` on `getHealth` alone and declared `PromoBanner` absent without ever searching for `PromoBanner`.
   - **Root cause:** In `SKILL.md` Rule 5 and `mcp_graph_service.py` `next_step`, mentioning `kg_traverse_neighborhood` right after one search hit pulled the model into premature single-target traversal. The model also ignored the rule against calling an unsearched prompt target absent.

5. **`edge_case_domain_only_entity_payment`** (`groundedness`, `response_quality`):
   - **Evidence from `report`:** The agent completed the exact expected trajectory (`skill_loaded: True`) and passed all 4 trajectory, policy, and budget checks. It then omitted `payment_id` and fabricated `/payments`, `/payment/{id}`, `Payment Dashboard`, and `Payment Form` as "inferred based on standard domain logic".
   - **Root cause:** `references/checklist.md` bans hypothetical paths for absent artifacts and service outages, but does not define "inferred" strictly as `verified: false` edges in tool outputs. It also does not require reporting returned domain attributes when technical artifacts are absent.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match the deterministic fixture graph in `evals/fakes.py` and test valid product behavior.
