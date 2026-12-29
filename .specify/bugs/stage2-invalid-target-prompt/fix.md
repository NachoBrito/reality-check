# Bug Fix: Stage 2 Prompt Edge-Type Constraints & 120s Default Provider Timeout

- **Slug**: stage2-invalid-target-prompt
- **Fixed**: 2026-12-29
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

Tightened `SYSTEM_PROMPT` in `OpenAICompatibleLinkInferenceAdapter` to explicitly specify allowed `(source_id -> target_id)` node-type pairings and ID prefixes for all five Stage 2 edge types (`IMPLEMENTS`, `MAPS_TO`, `READS`, `WRITES`, `RENDERS`), and raised the default local model server timeout from `30.0`s to `120.0`s across CLI options, `LocalLlmClient`, and documentation.

## Changes

| File | Change | Notes |
| --- | --- | --- |
| `src/reality_check/infrastructure/local_llm/linking_adapter.py` | modified | Updated `SYSTEM_PROMPT` with explicit `(source_id -> target_id)` rules (`MAPS_TO`: `prop:...` → `attr:...` only, never `entity:...`; `IMPLEMENTS`/`READS`/`WRITES`/`RENDERS` → `entity:...`) and instruction to omit weak/unrelated items. |
| `src/reality_check/infrastructure/local_llm/client.py` | modified | Raised `LocalLlmClient.__init__` default `timeout_seconds` from `30.0` to `120.0`. |
| `src/reality_check/api/cli.py` | modified | Raised `ProviderSettings.provider_timeout` and `--provider-timeout` default from `30.0` to `120.0`. |
| `tests/integration/infrastructure/test_local_llm_adapters.py` | added test | Added regression test pinning the `SYSTEM_PROMPT` edge-type rules and `120.0`s default client timeout (verified failing before fix). |
| `tests/integration/api/test_cli_and_library.py` | updated test | Asserted `120.0`s CLI default timeout and verified explicit `--provider-timeout` override (verified failing before fix). |
| `docs/guides/knowledge-graph-ingestion.md` | modified | Updated `--provider-timeout` default in CLI reference table to `120.0`. |
| `specs/001-knowledge-graph-ingestion/contracts/cli-and-report.md` | modified | Updated `--provider-timeout` default to `120.0`. |
| `specs/001-knowledge-graph-ingestion/contracts/library-and-ports.md` | modified | Updated `timeout_seconds` default to `120.0`. |
| `specs/001-knowledge-graph-ingestion/research.md` | modified | Updated documented timeout bound default to `120s`. |

## Diff Highlights

```python
SYSTEM_PROMPT = (
    "You propose cross-layer links between unmapped technical artifacts and canonical "
    "e-commerce domain concepts using ONLY exact node_id strings from the provided JSON. "
    "Allowed edge_type pairings (source_id -> target_id): "
    "IMPLEMENTS: unmapped_dtos (dto:...) -> domain_entities (entity:...), requires coverage "
    "('full' or 'partial'); "
    "MAPS_TO: unmapped_properties (prop:...) -> attributes (attr:...) ONLY, never entity:...; "
    "READS or WRITES: unmapped_endpoints (endpoint:...) -> domain_entities (entity:...), "
    "requires operation; "
    "RENDERS: unmapped_ui_components (ui:...) -> domain_entities (entity:...). "
    "Omit unrelated or weak artifacts; return an empty list if no valid match exists. "
    'Return ONLY JSON: {"candidates": [{"edge_type": "IMPLEMENTS|MAPS_TO|READS|WRITES|RENDERS", '
    '"source_id": "...", "target_id": "...", "confidence": 0.0-1.0, '
    '"coverage": "full|partial", "operation": "..."}]}.'
)
```

## Tests Added or Updated

- `tests/integration/infrastructure/test_local_llm_adapters.py::test_stage2_prompt_specifies_edge_type_pairings_and_client_default_timeout` — Verifies `LocalLlmClient()` passes `120.0`s timeout by default and that the Stage 2 system prompt explicitly specifies every source/target context list and `attr:`/`entity:` prefix.
- `tests/integration/api/test_cli_and_library.py::test_parse_cli_args_collects_repeatable_sources_and_flags` — Verifies `--provider-timeout` defaults to `120.0` and honors explicit CLI overrides (`240.0`).

## Local Verification

- Pre-fix TDD red run: `uv run --offline pytest -o addopts="" tests/integration/infrastructure/test_local_llm_adapters.py tests/integration/api/test_cli_and_library.py` → `2 failed, 5 passed` (both regression tests failed as expected against `30.0`s default).
- Post-fix full gate:
  - `uv run --offline ruff format --check .` → `68 files already formatted`
  - `uv run --offline ruff check .` → `All checks passed!`
  - `uv run --offline mypy src tests` → `Success: no issues found in 53 source files`
  - `uv run --offline lint-imports` → `4 kept, 0 broken`
  - `uv run --offline vulture` → `0 warnings`
  - `uv run --offline pylint --disable=all --enable=duplicate-code src` → `10.00/10`
  - `uv run --offline pytest -q` → `131 passed in 2.47s`, `87.70%` branch coverage

## Deviations from Assessment

None. All edits stayed strictly within the files and preferred remediation defined in `./assessment.md`.

## Follow-ups

- Re-run your live `llama-server` ingestion command without `--provider-timeout` to verify both timeout headroom and zero `STAGE2_INVALID_TARGET` warnings with your local GGUF model.
