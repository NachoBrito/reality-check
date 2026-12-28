/speckit-constitution

Write a concise, decision-ready project constitution for `reality-check`
grounded in first-principles engineering across six domains:
agent scope discipline, Clean Architecture & Python quality, CLI &
knowledge-graph data engineering, deterministic vs. agentic GraphRAG
boundaries, thin API/UI delivery, and run-level observability.

Project context to reflect directly:
- Python 3.15+ managed with `uv`, using a strict 4-layer Clean Architecture
  (`domain`, `application`, `infrastructure`, `api`) enforced by
  `import-linter` and `tests/architecture/test_architecture.py`.
- Two entry points over a shared core:
  1. CLI utilities to ingest and load data into an internal knowledge graph.
  2. An agentic interface (REST API + Web UI) implementing GraphRAG use cases
     backed by that knowledge graph.
- Existing quality gates configured in `pyproject.toml`, `AGENTS.md`, and
  `.github/workflows/ci.yml` (`ruff`, `mypy --strict`, `import-linter`,
  `vulture`, `pylint` duplicate-code, `uv audit`, `pytest` >= 80% branch
  coverage, and `mutmut` >= 80% kill score on `domain/` and `application/`).

Each principle must be decision-ready: a reviewer must be able to point at a
spec, plan, task list, or diff and say "this violates Principle X" without
interpretation.

Crucial meta-rule: The constitution must prevent the coding agent from
over-engineering, gold-plating, or inventing unrequested requirements across
all Spec-Kit stages (`specify`, `plan`, `tasks`, and `implement`). Never
document product-agent prompts, personas, or domain behavior in the
constitution (those belong in feature specs, skills, and eval datasets).

Required principles (10):

1. Minimum viable increment and diff (strict scope discipline).
   Implement only what is explicitly requested—nothing more. This applies to
   `spec.md`, `plan.md`, `tasks.md`, and code diffs. Deliver small,
   independently verifiable vertical slices exercisable through a real entry
   point (CLI, REST API, or Web UI); do not ship dead scaffolding or
   "foundation-only" code (`vulture` must stay clean). Do not add unrequested
   features, speculative config, extra CLI flags, new dependencies
   (`pyproject.toml`/`uv.lock`), or "while I'm here" refactors. If a cleaner
   design requires touching unrelated files, propose it in one sentence and
   wait for approval before editing.

2. Ambiguity halts execution (ask, never assume).
   Never guess business rules, knowledge-graph schemas, ingestion semantics,
   API contracts, or edge-case behavior. When a prompt or spec has multiple
   valid interpretations or missing constraints, stop before finalizing plans
   or writing code and ask at most 3 concise, high-leverage clarifying
   questions.

3. Do not distribute by default.
   Start with a single deployable repository and in-process/local-first
   execution. Introducing a new background worker, queue, microservice, or
   separate datastore process requires explicit spec approval and written
   justification tied to a concrete bottleneck (working-set overflow,
   independent compute lifecycle, or concurrency isolation).

4. Clean Architecture, deletable modules, and explicit composition.
   Enforce the 4-layer dependency rules (`domain` pure stdlib + `frozen=True`
   dataclasses; `application` depends only on `domain`; `api` and
   `infrastructure` never import each other; zero cyclic imports). Use
   lightweight `typing.Protocol` ports in `domain`/`application` only for
   active consumers in the current increment; reject speculative class
   hierarchies and generic base classes. Keep modules small enough to rewrite
   in a day, extracting small pure helpers where needed to satisfy `pylint`
   duplicate-code (6+ lines) and complexity (`C901 <= 10`) gates. No global
   mutable state or import-time I/O; wire `infrastructure` adapters into
   `application` services and `api`/CLI handlers exclusively in top-level
   composition root modules under `reality_check`, grouping cohesive
   dependencies into small objects to stay within Ruff `max-args = 5`.

5. Typed contracts at every external boundary.
   Every external boundary—CLI input datasets, knowledge-graph persistence,
   REST API request/response DTOs, and LLM/tool I/O—must have an explicit
   typed schema. Validate and map external payloads to and from pure `domain/`
   value objects at the boundary; never pass untyped `dict[str, Any]` or
   third-party framework/SDK objects into `domain/` or `application/`. Add
   explicit schema versions only to durable external interfaces (REST API
   routes, persisted or exported formats), not internal glue.

6. Idempotent, fail-fast knowledge-graph ingestion and CLI discipline.
   CLI loaders must validate input records against boundary schemas before
   mutating graph state, fail fast with actionable diagnostics (never silently
   drop malformed records), and be idempotent on re-run (no duplicate nodes or
   edges). Keep CLI startup fast by avoiding web/LLM imports in loader
   entrypoints. Write user/machine results to `stdout` and structured
   diagnostics to `stderr` (never bare `print()`, per Ruff `T20`), with
   deterministic exit codes.

7. Deterministic core, isolated and bounded agentic GraphRAG.
   Keep graph traversal, retrieval ranking, filtering, and provenance/citation
   assembly deterministic and pure inside `domain/` and `application/`.
   Isolate all non-deterministic LLM, embedding, and external model calls
   behind typed `infrastructure/` ports. Agentic execution loops must enforce
   explicit bounds (max steps/iterations, timeouts, context limits). Agent
   tools over the knowledge graph must be read-only by default unless a spec
   explicitly authorizes mutation. GraphRAG responses must surface explicit
   graph provenance/evidence IDs rather than ungrounded free text.

8. Thin delivery adapters and Web UI minimalism.
   CLI commands and REST API routes are thin delivery adapters over shared
   `application/` use cases—never duplicate business logic between them. The
   Web UI must consume the documented REST API contract rather than bypassing
   it. Do not introduce a new frontend runtime or build toolchain (e.g.,
   Node/SPA framework) unless explicitly approved in a feature spec; any new
   toolchain must add equivalent lint, type, and test gates locally and in CI.

9. Offline deterministic tests and an unbroken quality bar.
   Test pure `domain/` and `application/` logic with fast, deterministic unit
   tests under `tests/unit/` using in-memory fakes for external I/O ports—no
   network, filesystem, database, or live LLM calls in `pytest`. Cover
   `infrastructure/` and `api/` boundaries with focused integration tests
   under `tests/integration/`. Every bug fix requires a failing regression
   test first. Preserve all repository quality gates without weakening them:
   `ruff`, `mypy --strict`, `import-linter`, `vulture`, `pylint` R0801,
   `tests/architecture/`, `uv audit`, `>= 80%` branch coverage, and `>= 80%`
   `mutmut` mutation score on `domain/` and `application/`. Never silence
   checks with blanket `# noqa` or `# type: ignore`.

10. Structured run-level observability and local/CI parity.
    Emit structured events via Python's stdlib `logging` to `stderr` (do not
    add new observability libraries unless explicitly requested). Include only
    contextual fields that actually exist in the workflow: e.g., `run_id`,
    source identifier, record counts, and duration for CLI loads; `run_id`,
    `request_id`, retrieved graph entity IDs, tool calls, latency, and model
    or token usage for GraphRAG runs. Every repeatable verification and dev
    command must be documented in one place (`AGENTS.md`) and match CI without
    hidden arguments.

Additional required sections (populate from existing repo files, do not
invent unrequested tooling):
- Section 2 (`Architecture & Technical Constraints`): Summarize the Python
  3.15+/`uv` stack, the 4-layer Clean Architecture + top-level Composition
  Root rule, the two entry points (CLI loaders + REST API/Web UI), and
  protected paths from `AGENTS.md` that must not be modified without explicit
  user approval (`uv.lock`, `.github/workflows/`, `import-linter` contracts
  and `mypy` strictness in `pyproject.toml`, `tests/architecture/`).
- Section 3 (`Development Workflow & Quality Gates`): List the exact local
  and CI verification commands from `AGENTS.md` and `.github/workflows/ci.yml`
  and define increment completion criteria.

Governance & Priority Order:
- State that Principles 1 (Minimum Viable Increment & Diff) and 2 (Ambiguity
  Halts Execution) take precedence over all other principles.
- State that if satisfying any principle would require building unrequested
  infrastructure, adding a new dependency, or introducing a new toolchain,
  the agent must pause and ask whether to build it or use the minimal
  compliant stub.
- Include standard Spec-Kit semantic versioning (`MAJOR.MINOR.PATCH`),
  amendment procedure (including explicit note that production-ops/SRE rules
  such as rollbacks and alerting are deferred until a deployment target
  exists), and `Constitution Check` compliance expectations for `plan.md` and
  PR reviews.

Output the constitution into `.specify/memory/constitution.md` following the
resolved `constitution-template` structure, with **Rule**, **Rationale**, and
**Verification** bullets for each principle.
