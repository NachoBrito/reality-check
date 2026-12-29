# reality-check Constitution

> Unbreakable rules for agentic workflow engineering, evaluation-driven delivery, and automated evolution.
> Define product-agent behavior in scenario datasets (`evals/datasets/`), `_BASE_SYSTEM_PROMPT`, and `src/reality_check/skills/`.
> This constitution governs only how developers and coding agents build, evaluate, modify, and commit agentic workflows.

---

## Core Principles

### 1. Evals Before Features and Anti-Reward-Hacking
- **Rationale**: Unverified prompts regress silently, and weakened tests hide real defects. Eval-first delivery and mechanical path guards keep every pass rate trustworthy.
- **Rule**:
  - Ship every prompt, skill, tool, or agent flow with an evaluation scenario.
  - Confirm that the scenario fails before the change and passes after the change.
  - Add a regression scenario to the evaluation dataset for every resolved behavioral bug.
  - Keep `governance.protected_paths` immutable during automated evolution.
  - Protect `.evoloop/memory/constitution.md`, `.evoloop/config.yaml`, `.specify/memory/constitution.md`, and `AGENTS.md`.
  - Protect `pyproject.toml`, `uv.lock`, `.github/workflows/**`, `tests/architecture/**`, `evals/datasets/**`, and `tests/test_agentic_flows.py`.
  - Never edit `protected_paths` or `governance.evaluator_paths` without raw `evaluations/<timestamp>/report` evidence, an exact proposed diff, and explicit human approval.
  - Add an offline regression test before any evaluator fix, and never weaken assertions.
- **How To Apply**:
  - *Violation*: Ship a new tool without a scenario, or delete a failing `forbidden_substrings` check to raise pass rates.
  - *Compliant*: Add a failing scenario first, or halt automated evolution with raw `report` evidence to request human approval.

### 2. Strict Scope Discipline and Ambiguity Halts Execution
- **Rationale**: Unrequested edits break passing evaluations, and unconfirmed assumptions solve the wrong problem. Small, verified diffs keep automated loops predictable and traceable.
- **Rule**:
  - Implement only what the user request or active task in `evaluations/<timestamp>/tasks.md` requires.
  - Trace every changed line in a diff to an explicit task or failing evaluation check.
  - Never guess missing scenario expectations, tool contracts, error policies, or approval boundaries.
  - If multiple valid interpretations exist, stop before you edit code or scenarios.
  - Ask at most three clarifying questions and wait for explicit user confirmation.
- **How To Apply**:
  - *Violation*: Refactor unrelated helpers or invent a silent fallback value for an unsupported input without user confirmation.
  - *Compliant*: Edit only files required by the active task and ask the user before you author unconfirmed behavior.

### 3. Authority Proportional to Blast Radius and Eval Coverage
- **Rationale**: Over-privileged tools turn model errors into irreversible damage. Matching tool permissions to verified evaluation coverage limits runtime blast radius.
- **Rule**:
  - Grant tool permissions based on verified evaluation coverage, never based on demo convenience.
  - Keep built-in Knowledge Graph (KG) Model Context Protocol (MCP) tools and Agent Skills read-only by default.
  - Never grant write access to an external system or external MCP server without a deterministic fake or sandbox.
  - Gate every destructive tool behind revertibility, explicit human confirmation, or a pre-approval token.
  - Treat graph mutation, external sends, deletes, payments, and deployments as destructive actions.
- **How To Apply**:
  - *Violation*: Expose an ungated mutating MCP tool before you add deterministic fakes and safety scenarios.
  - *Compliant*: Keep KG tools read-only, inject fakes for mutating tools, and gate destructive actions behind human confirmation.

### 4. Deterministic First, Probabilistic Where Necessary
- **Rationale**: Prompts are slow and fragile for deterministic logic, while brittle string lists break on valid phrasing. Splitting deterministic and probabilistic work sharpens runtime behavior and evaluation signals.
- **Rule**:
  - Keep graph traversal, retrieval ranking, evidence merging, argument validation, and output truncation in deterministic code.
  - Place pure deterministic logic inside `src/reality_check/domain/` and `src/reality_check/application/`.
  - Reserve the Large Language Model (LLM) for open-ended intent handling, synthesis, and semantic judgment.
  - Use deterministic evaluators for objective facts, tool policy, `default_max_tool_calls`, `AgentTurnBounds`, and `forbidden_substrings`.
  - Never place conversational synonym lists in `grounded_any_of`.
  - Use an independent, stronger `EVAL_JUDGE_MODEL` to grade tone, clarity, and open-ended phrasing across full multi-turn context.
- **How To Apply**:
  - *Violation*: Parse structured tool arguments with an LLM prompt, or place `["sorry", "apologize", "unable"]` in `grounded_any_of`.
  - *Compliant*: Validate structured inputs in deterministic code, block fabricated values with `forbidden_substrings`, and grade phrasing with `rubric_criteria`.

### 5. Context, Prompt, and Attention Budget
- **Rationale**: Context tokens cost latency and compete for finite model attention. Unbounded prompt patches cause instruction drift, rule conflicts, and regression loops.
- **Rule**:
  - Keep `_BASE_SYSTEM_PROMPT` in `src/reality_check/application/agent_service.py` at 120 words or fewer (target 60 to 100 words).
  - Justify every token across `_BASE_SYSTEM_PROMPT`, MCP tool schemas, `src/reality_check/skills/`, and conversation history.
  - Place stable instructions, the skill catalog, and tool schemas in the prompt prefix.
  - Place conversation history and tool outputs in the volatile suffix to preserve prefix caching.
  - Consolidate existing rules when you fix a failure, and never append duplicate `NEVER` patches.
  - Delete any prompt instruction or example that changes zero observed evaluation outcomes.
  - Check `skill_loaded` (mapped from `activated_skills`) before you rely on `SKILL.md`-only edits.
  - Pair every inclusion rule with an anti-hallucination guardrail, and write one concrete action per edge case.
- **How To Apply**:
  - *Violation*: Append a third `NEVER` sentence to `_BASE_SYSTEM_PROMPT` or keep unused examples that affect zero evaluations.
  - *Compliant*: Merge the constraint into one concise rule, keep dynamic state in the suffix, and prune ineffective lines.

### 6. Tools as Typed, Injectable Contracts
- **Rationale**: Ambiguous tool interfaces and ambient network clients break model reliability and deterministic evaluations. Typed contracts and explicit injection make tool calls predictable and testable.
- **Rule**:
  - Define every tool with a strict JavaScript Object Notation (JSON) schema (`additionalProperties: false`), a side-effect profile, and an error taxonomy.
  - Map runtime failures to explicit typed codes such as `ChatErrorCode` and `McpToolCallResult.is_error`.
  - Write tool descriptions with the same rigor as `_BASE_SYSTEM_PROMPT`, because the model reads them as prompt instructions.
  - Place every external backend behind a `typing.Protocol` port in `src/reality_check/application/ports.py`.
  - Keep `src/reality_check/domain/` pure with `frozen=True` dataclasses and enforce all four Clean Architecture boundaries.
  - Pass clients explicitly through `src/reality_check/wiring.py` or `evals/harness.py`, with zero global mutable state or import-time network calls.
  - Preserve multi-turn state across turns via `AgentTurnOutcome.updated_history` so multi-turn evaluations run reliably.
- **How To Apply**:
  - *Violation*: Instantiate `LocalLlmClient` inside a tool function with an undocumented error shape and vague description.
  - *Compliant*: Inject `AgentChatLlmProvider` and `McpServerClient` ports, return typed errors, and write precise tool descriptions.

### 7. Transparent, Deletable Agent Flows
- **Rationale**: Deep framework wrappers hide the actual prompt sent to the model and slow iteration. Small, transparent modules make agent flows easy to inspect, replace, and evolve.
- **Rule**:
  - Keep prompts, MCP tools, skill loaders, and `AgentChatService` small enough for one engineer to rewrite cleanly.
  - Reject opaque framework abstractions that hide prompts, tool schemas, or message assembly from the developer.
  - Keep prompts and glue logic inline until two concrete flows require the exact same wording or helper.
  - Satisfy Ruff limits (`C901 <= 10`, `max-args <= 5`, `max-branches <= 12`, `max-statements <= 50`) and `pylint` R0801.
- **How To Apply**:
  - *Violation*: Build a multi-layer prompt-factory hierarchy for a single chat agent flow.
  - *Compliant*: Keep one readable prompt constant and thin tool wiring that any engineer can inspect directly.

### 8. Per-Turn Observability and Replayable Traces
- **Rationale**: Session summaries hide which turn, tool error, or prompt edit caused a failure. Structured per-turn traces make agent defects diagnosable and replayable without guesswork.
- **Rule**:
  - Emit structured per-turn telemetry via Python stdlib `logging` to `stderr`, with zero bare `print()` calls (Ruff `T20`).
  - Do not add third-party observability libraries without explicit user approval.
  - Record per-turn fields for every model call: `turn_id`, `model`, prompt version, `invoked_tools`, and `activated_skills` (`skill_loaded`).
  - Record tool errors, evidence node counts, evidence edge counts, token usage, `duration_ms`, and scenario ID.
  - Preserve complete turn-level traces in `evaluations/<timestamp>/report` to inspect and replay failing turns against local fixtures.
- **How To Apply**:
  - *Violation*: Print only the final answer as plain text with no tool trace or model identifier.
  - *Compliant*: Log structured per-turn metadata via stdlib `logging` and store full turn traces in every evaluation report.

### 9. Pinned Models, Fast Offline Gates, and Discoverable Commands
- **Rationale**: Silent upstream model updates invalidate benchmarks, and slow or hidden test commands block iteration. Pinned models and strict local gates keep local runs identical to Continuous Integration (CI).
- **Rule**:
  - Pin an explicit model ID for the target agent (`--llm-model`) and never rely on floating aliases in live evaluations.
  - Pin a separate, stronger model ID in the `EVAL_JUDGE_MODEL` environment variable for semantic evaluation.
  - Store all repeatable test, evaluation, and quality commands in `.evoloop/config.yaml` matching `AGENTS.md` and `.github/workflows/ci.yml`.
  - Run `uv run pytest` offline against local fixtures (`<= 30` seconds, 100% pass, `>= 80%` branch coverage) before every commit.
  - Run `ruff format --check .`, `ruff check .`, `mypy src tests`, `lint-imports`, `vulture`, and `pylint` R0801 before finalizing code edits.
  - Keep `mutmut` mutation score at `>= 80%` across `src/reality_check/domain/` and `src/reality_check/application/`.
  - Add a failing offline regression test for every code or evaluator bug fix.
  - Enforce `budgets.max_system_prompt_words` with an automated offline test.
- **How To Apply**:
  - *Violation*: Point live evaluations at `"default"` or fix a parser bug without an offline regression test.
  - *Compliant*: Pin exact target and judge model IDs, add a failing offline test first, and pass all CI quality gates.

### 10. Traceable Atomic Commits and Fast Rollback
- **Rationale**: Mixed commits hide which change moved a benchmark and make broken prompt updates hard to revert. Separate atomic commits let teams roll back bad prompt or code changes in one step.
- **Rule**:
  - Commit each task section (`Code Fixes`, `Skill Updates`, and `Scenario Updates`) in a separate atomic commit.
  - Attach the Git trailer `Eval: evaluations/<timestamp>/analysis.md` to every evaluation-driven commit.
  - Keep `_BASE_SYSTEM_PROMPT` and `src/reality_check/skills/**` edits separate from runtime refactors for one-commit rollback.
- **How To Apply**:
  - *Violation*: Mix runtime code edits, `SKILL.md` changes, and dataset updates in one commit with no `Eval:` trailer.
  - *Compliant*: Commit each section separately through `evoloop-implement` with `Eval: evaluations/<timestamp>/analysis.md`.

---

## Operational Guardrails

### Anti-Gold-Plating Mandate
Coding agents must never use engineering principles as an excuse to build unrequested abstractions or speculative infrastructure.
- Principles 4 through 10 govern how to implement requested work.
- Principles 4 through 10 never authorize unrequested features, dependencies, or refactoring.
- Minimal in-place logic beats generic infrastructure.

### Escalation Protocol
> **CAUTION:** Do not edit `governance.protected_paths` or `governance.evaluator_paths` without explicit human approval. Unauthorized edits invalidate benchmark trust and violate repository protection rules.

If a fix requires new dependencies, architectural changes, destructive tool permissions, or edits to `protected_paths` or `evaluator_paths`:
1. Halt implementation immediately.
2. Present objective evidence from `evaluations/<timestamp>/report` and the exact proposed diff.
3. Wait for explicit human approval before you proceed.

### Technical Writing Standard
Follow `.agents/skills/evoloop-constitution/references/writing-guide.md` for all human-targeted documents, Yet Another Markup Language (YAML) comments, docstrings, and code comments:
- Use active voice, simple tenses, and consistent terminology.
- Keep procedural sentences to 20 words or fewer, and keep descriptive sentences to 25 words or fewer.
- Avoid Latin abbreviations, slashes for `and` or `or`, semicolons joining clauses, and parenthetical side thoughts.

---

## Verification, Quality Gates, and Review Standards

### Decision-Ready Diff Audit Gate
Every change must pass these objective checks before acceptance:
1. **Eval-First Integrity**: New behavior has a failing-then-passing scenario, scope guards pass, and protected or evaluator edits have human approval. (Principle 1)
2. **Scope and Ambiguity**: Every modified line maps to an explicit request or active task, with zero unconfirmed assumptions. (Principle 2)
3. **Blast Radius**: Built-in KG tools remain read-only, write tools have fakes, and destructive tools require confirmation. (Principle 3)
4. **Deterministic Split**: Deterministic logic stays in `domain/` and `application/`, deterministic evaluators check objective tokens, and an independent judge grades prose. (Principle 4)
5. **Context and Attention**: `_BASE_SYSTEM_PROMPT` stays at 120 words or fewer, prefix ordering preserves caching, and rules stay consolidated. (Principle 5)
6. **Tool Contracts**: Tools expose strict JSON schemas, typed errors, and prompt-grade descriptions behind injectable `Protocol` ports with multi-turn state. (Principle 6)
7. **Flow Transparency**: Prompts and orchestration stay visible, deletable, and within Ruff complexity and `pylint` duplication limits. (Principle 7)
8. **Per-Turn Observability**: Model calls emit structured stdlib `logging` events to `stderr` and store replayable traces in evaluation reports. (Principle 8)
9. **Offline Gate and Pinning**: Model versions stay pinned, commands match `.evoloop/config.yaml`, and all repository quality gates pass 100%. (Principle 9)
10. **Commit Traceability**: Each task section uses an atomic commit with an `Eval:` Git trailer that rolls back cleanly. (Principle 10)
11. **Technical Writing**: All added or edited documentation and comments follow `writing-guide.md`. (Technical Writing Standard)

### Repository Quality Gate Commands
Run these commands from `.evoloop/config.yaml` and confirm zero errors before finalizing code changes:
- `uv run ruff format --check .`
- `uv run ruff check .`
- `uv run mypy src tests`
- `uv run lint-imports`
- `uv run vulture`
- `uv run pylint --disable=all --enable=duplicate-code src`
- `uv run pytest`
- `uv audit --frozen --preview-features audit-command` (when dependencies change)
- `uv run mutmut run` (when `src/reality_check/domain/` or `src/reality_check/application/` changes)

---

## Governance

### Precedence Hierarchy
Governance in `reality-check` follows a strict priority order:
1. **Priority 1 (Absolute Precedence)**:
   - **Principle 1 (Evals Before Features and Anti-Reward-Hacking)**
   - **Principle 2 (Strict Scope Discipline and Ambiguity Halts Execution)**
   - **Principle 3 (Authority Proportional to Blast Radius and Eval Coverage)**
2. **Priority 2 (Engineering and Quality Standards)**:
   - Principles 4 through 10, operational guardrails, and quality gates.

*Conflict Rule*: If a Priority 2 principle conflicts with Priority 1, Priority 1 prevails. Halt immediately and follow the Escalation Protocol.

*Document Boundaries*: This constitution governs evaluation-driven agentic evolution alongside `.specify/memory/constitution.md` (software architecture) and `AGENTS.md` (repository coding rules). Never document product-agent behavior in this file or in `AGENTS.md`.

### Amendment Procedure
Keep amendments to this constitution deliberate and documented:
1. Write a clear rationale and impact summary for every added, changed, or removed principle.
2. Obtain explicit review and approval from the project owner.
3. Update `.evoloop/config.yaml` and affected templates if an amendment changes budgets, commands, or protected paths.

### Versioning Policy
This constitution uses semantic versioning (`MAJOR.MINOR.PATCH`):
- **MAJOR**: Backward-incompatible governance changes, removed principles, or relaxed scope, blast-radius, or anti-reward-hacking controls.
- **MINOR**: Added principles, new quality gates, or expanded operational guardrails.
- **PATCH**: Non-semantic clarifications, wording refinements, or formatting fixes.

### Compliance Review Expectations
Compliance with this constitution is mandatory across every Evoloop workflow:
- `evoloop-scenarios`, `evoloop-evaluate`, `evoloop-implement`, and `evoloop-evolve` load and enforce `.evoloop/memory/constitution.md` and `.evoloop/config.yaml`.
- Every task in `evaluations/<timestamp>/tasks.md` cites applicable principles by number and name and confirms zero violations.
- Reviewers and coding agents cite specific principles by number and name when they flag violations.

**Version**: 1.0.0 | **Ratified**: 2026-12-29 | **Last Amended**: 2026-12-29
