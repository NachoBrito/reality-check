# AGENTS.md

Operational guide for AI coding agents working in the `graphrag` repository.

## Architecture & Boundaries

This repository uses a layered Clean Architecture under `src/graphrag/`:

- `src/graphrag/domain/` — Pure business logic, entities, value objects, and domain interfaces. No framework, database, network, or I/O imports; dataclasses must be `frozen=True`.
- `src/graphrag/application/` — Use cases and service orchestration. Depends only on `domain`.
- `src/graphrag/infrastructure/` — Database adapters, HTTP clients, external integrations. Implements interfaces defined in `domain`/`application`.
- `src/graphrag/api/` — Entry points (CLI, FastAPI, controllers). Calls `application` services.

### Enforced Architecture Rules (`import-linter` + `tests/architecture/`)

1. `graphrag.domain` MUST NOT import from `graphrag.application`, `graphrag.infrastructure`, or `graphrag.api`.
2. `graphrag.domain` MUST ONLY import from `graphrag.domain` and the pure stdlib allowlist enforced in `tests/architecture/test_architecture.py` (no I/O, DB, HTTP, OS, or third-party frameworks).
3. `graphrag.application` MUST NOT import from `graphrag.infrastructure` or `graphrag.api`.
4. `graphrag.api` MUST NOT import directly from `graphrag.infrastructure` (must go through `graphrag.application`).
5. `graphrag.infrastructure` MUST NOT import from `graphrag.api`.
6. No cyclic imports are allowed anywhere under `src/graphrag/`.
7. All dataclasses in `src/graphrag/domain/` must be immutable (`frozen=True`).

## Coding Conventions

- **Python 3.15+** managed via `uv`.
- **Type Hints:** Required on all public and private functions, methods, and return types across both `src/` and `tests/` (`mypy --strict` plus extra error codes such as `explicit-override`, `ignore-without-code`, `possibly-undefined`, `truthy-bool`, and `unused-awaitable`).
- **Pure Domain Logic:** Keep `domain/` free of side effects and external I/O.
- **Ruff Rules:** Code must satisfy `E`, `W`, `F`, `I`, `B`, `C90`, `SIM`, `PL`, `S`, `UP`, `RUF`, `ANN`, `N`, `SLF`, `T20`, `PGH`, `DTZ`, `TRY`, `BLE`, `ARG`, `RET`, `PTH`, `PT`, `PERF`, `TID`, and `ERA` (`S101`, `ANN`, and `PLR2004` are relaxed only under `tests/`). Relative imports are banned (`ban-relative-imports = "all"`).
- **No Dead Code or Copy-Paste:** `vulture` checks for dead code and `pylint` (`R0801`) checks for duplicated blocks.
- **Docstrings:** Add docstrings only where behavior, invariants, or contracts are non-obvious; avoid redundant docstrings that restate signatures.

## Verification Commands

Run all of the following commands and confirm they pass before considering any task complete:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run lint-imports
uv run vulture
uv run pylint --disable=all --enable=duplicate-code src
uv run pytest
```

For dependency security auditing and mutation testing (also run in CI):

```bash
uv audit --frozen --preview-features audit-command
uv run mutmut run
```

## Testing Rules

- Mirror `src/graphrag/` under `tests/unit/` and `tests/integration/`, and maintain structural/purity rules under `tests/architecture/`.
- Write fast, deterministic unit tests for `domain/` and `application/` without network, filesystem, or database calls.
- Maintain at least 80% branch coverage across `src/graphrag/` and ensure tests kill mutants under `domain/` and `application/`.
- Do not weaken existing type checks or silence lint/type errors with blanket `# noqa` or `# type: ignore` (specific rule/error codes and justification are required).

## Do Not Modify Without Asking

Do not edit the following without explicit user approval:

- Lockfiles (`uv.lock`)
- CI workflows (`.github/workflows/`)
- `import-linter` contracts in `pyproject.toml`
- `mypy` strictness settings in `pyproject.toml`
- Architecture tests under `tests/architecture/`
