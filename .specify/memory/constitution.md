# reality-check Constitution

This constitution defines non-negotiable engineering, architecture, testing, and
scope-discipline rules for `reality-check` across all Spec-Kit stages
(`specify`, `plan`, `tasks`, and `implement`). It governs how software is
specified, built, and verified; product-agent prompts, personas, and domain
behavior MUST NOT be documented here (they belong in feature specs, skills, and
evaluation datasets).

## Core Principles

### 1. Minimum Viable Increment and Diff

- **Rule**: Implement ONLY what is explicitly requested—nothing more—across
  `spec.md`, `plan.md`, `tasks.md`, and code diffs. Deliver small,
  independently verifiable vertical slices exercisable through a real entry
  point (CLI, REST API, or Web UI); MUST NOT ship dead scaffolding or
  "foundation-only" code (`vulture` MUST remain clean). MUST NOT add
  unrequested features, speculative configuration, extra CLI flags, new
  dependencies (`pyproject.toml`/`uv.lock`), or "while I'm here" refactors. If
  a cleaner design requires touching unrelated files, propose it in one
  sentence and wait for explicit approval before editing.
- **Rationale**: Prevents over-engineering, gold-plating, speculative
  abstractions, and unrequested scope creep at every stage of delivery.
- **Verification**: Reviewer compares `spec.md`, `plan.md`, `tasks.md`, and
  `git diff` against the user request to confirm zero unrequested files, flags,
  config keys, or dependencies; `uv run vulture` exits 0; every increment is
  exercised end-to-end through a real entry point.

### 2. Ambiguity Halts Execution

- **Rule**: MUST NOT guess business rules, knowledge-graph schemas, ingestion
  semantics, API contracts, or edge-case behavior. When a prompt or
  specification admits multiple valid interpretations or omits required
  constraints, STOP before finalizing plans or writing code and ask at most 3
  concise, high-leverage clarifying questions.
- **Rationale**: Unverified assumptions bake incorrect semantics into graph
  schemas, ingestion pipelines, and API contracts that are costly to reverse.
- **Verification**: `spec.md` and `plan.md` contain zero unconfirmed
  assumptions or unresolved ambiguity markers prior to implementation; any
  clarified ambiguity traces directly to an explicit user answer.

### 3. Do Not Distribute by Default

- **Rule**: Operate as a single deployable repository with in-process,
  local-first execution. Introducing a background worker, message queue,
  microservice, or separate datastore process is forbidden without explicit
  spec approval and written justification tied to a concrete bottleneck
  (working-set overflow, independent compute lifecycle, or concurrency
  isolation).
- **Rationale**: Distributed topology multiplies failure modes, deployment
  overhead, and testing complexity without delivering value until a measured
  bottleneck demands it.
- **Verification**: `plan.md` and diffs introduce no new runtime processes,
  queues, or services unless an approved spec documents the concrete bottleneck
  and records the justification in `plan.md` Complexity Tracking.

### 4. Clean Architecture, Deletable Modules, and Explicit Composition

- **Rule**: Enforce the 4-layer dependency boundaries under
  `src/reality_check/`: `domain/` imports ONLY `reality_check.domain` and the
  pure stdlib allowlist (`tests/architecture/test_architecture.py`), with all
  domain dataclasses declared `frozen=True`; `application/` depends ONLY on
  `domain/`; `api/` and `infrastructure/` MUST NOT import each other;
  `infrastructure/` MUST NOT import `api/`; zero cyclic imports and zero
  relative imports (`ban-relative-imports = "all"`). Define lightweight
  `typing.Protocol` ports in `domain/` or `application/` ONLY for active
  consumers in the current increment; MUST NOT create speculative class
  hierarchies or generic base classes. Keep modules small enough to rewrite in
  a day, extracting small pure helpers where needed to stay within complexity
  (`C901 <= 10`, `max-branches <= 12`, `max-statements <= 50`) and
  duplicate-code (`pylint` 6+ lines) limits. MUST NOT use global mutable state
  or import-time I/O; wire `infrastructure/` adapters into `application/`
  services and `api/`/CLI handlers exclusively in top-level composition root
  modules under `reality_check`, grouping cohesive dependencies into small
  objects to satisfy Ruff `max-args = 5`.
- **Rationale**: Strict layer isolation, immutability, and explicit wiring keep
  core business logic pure, independently testable, and cheap to delete or
  replace.
- **Verification**: `uv run lint-imports`, `uv run pytest tests/architecture`,
  `uv run ruff check .`, and
  `uv run pylint --disable=all --enable=duplicate-code src` pass; review
  confirms zero unused protocols, speculative base classes, global mutable
  state, or import-time I/O, and confirms wiring occurs only in top-level
  composition roots.

### 5. Typed Contracts at Every External Boundary

- **Rule**: Every external boundary—CLI input datasets, knowledge-graph
  persistence, REST API request/response DTOs, and LLM/tool I/O—MUST define an
  explicit typed schema. Validate and map external payloads to and from pure
  `domain/` value objects at the boundary; MUST NOT pass untyped
  `dict[str, Any]` or third-party framework/SDK objects into `domain/` or
  `application/`. Add explicit schema versions ONLY to durable external
  interfaces (REST API routes, persisted or exported formats), never to
  internal glue.
- **Rationale**: Boundary validation rejects malformed payloads early and
  shields core logic from framework and SDK type leakage.
- **Verification**: `uv run mypy src tests` passes under `--strict`; diff
  review confirms no `dict[str, Any]` or third-party SDK objects cross into
  `domain/` or `application/`, and verifies explicit versions appear only on
  durable REST, persisted, or exported contracts.

### 6. Idempotent, Fail-Fast Knowledge-Graph Ingestion and CLI Discipline

- **Rule**: CLI loaders MUST validate input records against boundary schemas
  before mutating graph state, MUST fail fast with actionable diagnostics
  (never silently drop malformed records), and MUST be idempotent on re-run
  (producing zero duplicate nodes or edges). CLI loader entrypoints MUST NOT
  import web or LLM modules at startup. CLI commands MUST write user or machine
  results to `stdout` and structured diagnostics to `stderr` (never bare
  `print()`, per Ruff `T20`), exiting with deterministic exit codes.
- **Rationale**: Knowledge-graph pipelines stay trustworthy and fast only when
  re-runs are safe, malformed inputs fail loudly before mutation, and CLI
  startup avoids heavy web or model dependencies.
- **Verification**: Unit and integration tests prove pre-mutation validation,
  non-zero exit codes with actionable `stderr` diagnostics on invalid records,
  unchanged graph state on re-run (no duplicate nodes or edges), clean
  `stdout`/`stderr` separation, and no web/LLM imports in CLI loader
  entrypoints; `uv run ruff check .` enforces `T20`.

### 7. Deterministic Core, Isolated and Bounded Agentic GraphRAG

- **Rule**: Graph traversal, retrieval ranking, filtering, and
  provenance/citation assembly MUST remain deterministic and pure inside
  `domain/` and `application/`. All non-deterministic LLM, embedding, and
  external model calls MUST be isolated behind typed `infrastructure/` ports.
  Agentic execution loops MUST enforce explicit bounds (max steps/iterations,
  timeouts, and context limits). Agent tools over the knowledge graph MUST be
  read-only by default unless a feature spec explicitly authorizes mutation.
  GraphRAG responses MUST surface explicit graph provenance/evidence IDs rather
  than ungrounded free text.
- **Rationale**: Confining stochastic calls behind typed ports with strict
  execution bounds makes retrieval reproducible, prevents runaway loops or
  accidental graph corruption, and anchors answers to verifiable graph facts.
- **Verification**: Architecture and unit tests confirm `domain/` and
  `application/` make zero model or network calls and return deterministic
  retrieval/provenance results; tests and review verify explicit loop bounds
  (steps, timeout, context), read-only tool defaults, and provenance/evidence
  IDs in GraphRAG response schemas.

### 8. Thin Delivery Adapters and Web UI Minimalism

- **Rule**: CLI commands and REST API routes MUST remain thin delivery adapters
  over shared `application/` use cases—MUST NOT duplicate business logic
  between them. The Web UI MUST consume the documented REST API contract rather
  than bypassing it. MUST NOT introduce a new frontend runtime or build
  toolchain (e.g., Node or an SPA framework) unless explicitly approved in a
  feature spec; any approved frontend toolchain MUST add equivalent lint, type,
  and test gates locally and in CI.
- **Rationale**: Thin adapters eliminate behavioral drift between CLI and API
  entry points, while deferring frontend toolchains prevents premature build
  and dependency sprawl.
- **Verification**: Diff review confirms CLI and REST adapters perform only
  input parsing, delegation to `application/`, and response serialization; Web
  UI calls only documented REST routes; no frontend runtime or build config is
  added without explicit spec approval and matching local/CI gates.

### 9. Offline Deterministic Tests and an Unbroken Quality Bar

- **Rule**: Test pure `domain/` and `application/` logic with fast,
  deterministic unit tests under `tests/unit/` using in-memory fakes for
  external I/O ports—MUST NOT make network, filesystem, database, or live LLM
  calls in `pytest`. Cover `infrastructure/` and `api/` boundaries with focused
  integration tests under `tests/integration/`. Every bug fix MUST start with a
  failing regression test. Preserve all repository quality gates without
  weakening them: `ruff`, `mypy --strict`, `import-linter`, `vulture`, `pylint`
  R0801, `tests/architecture/`, `uv audit`, `>= 80%` branch coverage, and
  `>= 80%` `mutmut` mutation score on `domain/` and `application/`. MUST NOT
  silence checks with blanket `# noqa` or `# type: ignore` (specific rule/error
  codes and brief justification are required).
- **Rationale**: Deterministic offline tests paired with strict static
  analysis, branch coverage, and mutation testing guarantee fast feedback and
  prevent silent quality erosion.
- **Verification**: All Section 3 verification commands pass with zero
  errors, `pytest` runs completely offline with `>= 80%` branch coverage,
  `mutmut` achieves `>= 80%` kill score on `domain/` and `application/`, and
  diff review confirms no blanket suppressions and a regression test for every
  bug fix.

### 10. Structured Run-Level Observability and Local/CI Parity

- **Rule**: Emit structured events via Python's stdlib `logging` to `stderr`
  (MUST NOT add new observability libraries unless explicitly requested). Log
  ONLY contextual fields that actually exist in the workflow: e.g., `run_id`,
  source identifier, record counts, and duration for CLI loads; `run_id`,
  `request_id`, retrieved graph entity IDs, tool calls, latency, and model or
  token usage for GraphRAG runs. Every repeatable verification and development
  command MUST be documented in one canonical place (`AGENTS.md`) and match
  `.github/workflows/ci.yml` without hidden arguments.
- **Rationale**: Stdlib structured logging gives actionable run-level
  traceability without third-party bloat, and local/CI command parity prevents
  environment-specific failures.
- **Verification**: Tests verify stdlib `logging` emits structured events to
  `stderr` containing only real workflow fields with no unapproved logging
  dependencies; every quality and test command in `.github/workflows/ci.yml` is
  documented identically in `AGENTS.md`.

## Architecture & Technical Constraints

- **Stack & Packaging**: Python `>=3.15` managed via `uv` (`pyproject.toml`,
  `uv.lock`), built with `hatchling` from `src/reality_check`. Keep runtime
  `dependencies` minimal; add dependencies only when required by an approved
  increment.
- **4-Layer Clean Architecture & Composition Root**:
  - `src/reality_check/domain/` — Pure entities, value objects (`frozen=True`
    dataclasses), business rules, and ports; restricted to
    `reality_check.domain` and the stdlib allowlist enforced by
    `tests/architecture/test_architecture.py` (`__future__`, `abc`,
    `collections`, `dataclasses`, `datetime`, `decimal`, `enum`, `fractions`,
    `functools`, `itertools`, `math`, `re`, `types`, `typing`, `uuid`).
  - `src/reality_check/application/` — Use cases, service orchestration, and
    deterministic GraphRAG retrieval/provenance logic; depends ONLY on
    `domain/`.
  - `src/reality_check/infrastructure/` — Persistence, knowledge-graph storage,
    and LLM/embedding/HTTP adapters implementing `domain/`/`application/`
    ports; MUST NOT import `api/`.
  - `src/reality_check/api/` — Thin CLI commands, REST API handlers, and Web UI
    delivery; calls `application/` and MUST NOT import `infrastructure/`.
  - **Top-Level Composition Root**: Wiring of concrete `infrastructure/`
    adapters into `application/` services and `api/`/CLI entry points lives
    exclusively in top-level composition root modules directly under
    `src/reality_check/`.
- **Two Entry Points Over a Shared Core**:
  1. **CLI Loaders**: Fast-starting ingestion utilities that validate input
     records and idempotently populate the internal knowledge graph without
     loading web or LLM stacks.
  2. **Agentic Interface (REST API + Web UI)**: Thin REST API serving GraphRAG
     use cases over the knowledge graph, paired with a minimal Web UI consuming
     the documented REST contract.
- **Protected Paths (Explicit User Approval Required)**:
  Per `AGENTS.md`, agents MUST NOT modify the following without explicit user
  approval:
  - `uv.lock`
  - `.github/workflows/`
  - `[tool.importlinter]` contracts in `pyproject.toml`
  - `[tool.mypy]` strictness settings in `pyproject.toml`
  - `tests/architecture/`

## Development Workflow & Quality Gates

All repeatable verification commands are maintained in `AGENTS.md` in parity
with `.github/workflows/ci.yml`.

**Standard Local & CI Verification Gate** (MUST pass before every increment is
considered complete):

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run lint-imports
uv run vulture
uv run pylint --disable=all --enable=duplicate-code src
uv run pytest
```

**Security Audit & Mutation Testing Gate** (enforced in
`.github/workflows/ci.yml` and run locally when touching dependencies,
`domain/`, or `application/`):

```bash
uv audit --frozen --preview-features audit-command
uv run mutmut run
```

CI additionally exports `mutmut` statistics via `uv run mutmut export-cicd-stats`
and fails if `killed / total < 80.0%` across `src/reality_check/domain` and
`src/reality_check/application` (tested via `tests/unit`).

**Increment Completion Criteria**:

- Delivers a minimal, request-scoped vertical slice exercisable through a real
  entry point (CLI, REST API, or Web UI) with zero dead code or speculative
  scaffolding.
- All standard verification commands pass locally with `>= 80%` branch coverage
  across `src/reality_check/`.
- `uv audit` passes cleanly and `mutmut` maintains `>= 80%` kill score on
  `domain/` and `application/`.
- No protected path was edited without explicit user approval, and any new
  repeatable verification command is documented in `AGENTS.md` matching CI.

## Governance

- **Priority Order & Escalation**: Principles 1 (*Minimum Viable Increment and
  Diff*) and 2 (*Ambiguity Halts Execution*) supersede all other principles. If
  satisfying any other principle would require building unrequested
  infrastructure, adding a new dependency, or introducing a new toolchain, the
  agent MUST pause and ask the user whether to build it or use the minimal
  compliant stub.
- **Constitution Scope**: This constitution supersedes ad-hoc engineering
  conventions across all Spec-Kit stages. Operational commands live in
  `AGENTS.md`; product-agent prompts, personas, and domain behavior belong in
  feature specs, skills, and eval datasets—never in this file.
- **Versioning Policy**: Semantic versioning (`MAJOR.MINOR.PATCH`):
  - `MAJOR`: Backward-incompatible principle removals, redefinitions, or
    priority changes.
  - `MINOR`: New principle or section added, or materially expanded mandatory
    governance rules.
  - `PATCH`: Clarifications, wording improvements, or non-semantic refinements.
- **Amendment Procedure**: Propose amendments with explicit rationale, version
  bump classification, and impact on active specs/plans; commit changes to
  `.specify/memory/constitution.md` only after explicit user approval.
  Production-ops and SRE governance rules (e.g., deployment rollbacks, SLOs,
  alerting, incident response) are intentionally deferred until a concrete
  deployment target exists and will be introduced via a `MINOR` amendment.
- **Compliance & Constitution Check**: Every feature `plan.md` MUST pass a
  `Constitution Check` against Principles 1–10 before Phase 0 research and again
  after Phase 1 design, recording any spec-approved exception (such as a
  distributed component under Principle 3 or a frontend toolchain under
  Principle 8) in the plan's Complexity Tracking table. Every PR and code
  review MUST verify compliance with this constitution and Section 3 gates.

**Version**: 1.0.0 | **Ratified**: 2026-12-28 | **Last Amended**: 2026-12-28
