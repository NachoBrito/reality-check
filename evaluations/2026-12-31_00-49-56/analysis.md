# Agentic Flow Evaluation Analysis: 2026-12-31_00-49-56

## 1. Execution Summary and Metrics

| Metric | Value |
| :--- | :--- |
| **Timestamp** | `2026-12-31_00-49-56` |
| **Git HEAD** | `1ed2453` (`fix: bound trajectory tool content in eval harness for 8k judge context`) |
| **Command** | `uv run pytest tests/test_agentic_flows.py --run-live-agent --run-judge` |
| **Scenarios** | `20` total: **`20` passed**, **`0` failed** (`100.0%` pass rate) |
| **Individual Checks** | **`120/120` passed (`100.0%`)** |
| **Deterministic Checks** | **`80/80`** |
| **Total Duration** | `22m 33s` (`1353.09s`) |
| **Raw Output** | [report](./report) |
| **Progress Comparison** | [progress.md](./progress.md) |
| **Proposed Tasks** | [tasks.md](./tasks.md) |

All 20 scenarios passed with zero runtime timeouts and zero errors. Every scenario passed all four deterministic evaluators and both Large Language Model (LLM) judges. Every evaluator reached `20/20` (`100.0%`), and individual checks reached `120/120` (`100.0%`).

### Scenario Breakdown

| # | Scenario | Category | Status | Failed Evaluators |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `happy_path_graph_overview` | `happy_path` | **PASS** | None |
| 2 | `happy_path_order_mapping_and_deprecation` | `happy_path` | **PASS** | None |
| 3 | `happy_path_alias_basket_to_cart` | `happy_path` | **PASS** | None |
| 4 | `happy_path_verified_vs_inferred_product` | `happy_path` | **PASS** | None |
| 5 | `happy_path_node_detail_deprecated_endpoint` | `happy_path` | **PASS** | None |
| 6 | `parameter_normalization_alias_casing_and_context` | `parameter_normalization` | **PASS** | None |
| 7 | `parameter_normalization_verified_only_filter` | `parameter_normalization` | **PASS** | None |
| 8 | `parameter_normalization_active_only_endpoints` | `parameter_normalization` | **PASS** | None |
| 9 | `multi_entity_buyer_and_item_comparison` | `multi_entity` | **PASS** | None |
| 10 | `input_validation_ambiguous_concept_request` | `input_validation` | **PASS** | None |
| 11 | `multi_turn_clarify_then_flag_deprecated` | `multi_turn` | **PASS** | None |
| 12 | `multi_turn_alias_then_cross_layer_followup` | `multi_turn` | **PASS** | None |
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
| `trajectory_match` | Deterministic | `20/20` | None |
| `tool_policy` | Deterministic | `20/20` | None |
| `efficiency_budget` | Deterministic | `20/20` | None |
| `groundedness` | Deterministic | `20/20` | None |
| `trajectory_quality` | LLM Judge | `20/20` | None |
| `response_quality` | LLM Judge | `20/20` | None |

---

## 2. Root-Cause Analysis (Four-Bucket Triage)

This run passed all 20 scenarios (`120/120` checks) and recorded zero entries in `judge_only_failures`. No root-cause triage items remain across the four buckets.

### Bucket 1: Code, Harness, and Agent Runtime Bugs

None. All 20 scenarios completed cleanly without runtime, harness, or tool errors.

### Bucket 2: Evaluator and Judge Bugs

None. `judge_only_failures` is empty (`0`), and both LLM judges passed `20/20` scenarios.

### Bucket 3: Skill and Agent Memory Gaps

None. No skill or agent memory gaps appeared in this run.

### Bucket 4: Scenario Definition Issues

None. All 20 scenarios in `evals/datasets/domain_explorer_flows.yaml` match `evals/fakes.py` and pass cleanly.
