# Contract: Agent Skills (`agentskills` Format) — Read-Only Progressive Disclosure

**Feature**: `003-agentic-harness` | **Standard**: `https://github.com/agentskills/agentskills`

This contract defines how the Reality Check agent harness discovers, validates, exposes, and reads Agent Skills directories under `--skills-dir <path>`.

---

## 1. Directory Layout & `SKILL.md` Frontmatter Validation

Each immediate subdirectory under `--skills-dir` represents a candidate skill:

```text
<skills-dir>/
└── <skill-name>/
    ├── SKILL.md           # Required: YAML frontmatter + Markdown instructions
    ├── references/        # Optional: read-only reference files
    ├── assets/            # Optional: read-only text templates / assets
    └── scripts/           # Ignored & blocked: script execution is NOT supported
```

### Frontmatter Schema (`SKILL.md`)

`SKILL.md` MUST begin with YAML frontmatter enclosed in `---` delimiters, parsed via `yaml.safe_load`:

| Field | Required | Validation Rule |
| --- | --- | --- |
| `name` | Yes | String, 1–64 chars, matches `^[a-z0-9]+(?:-[a-z0-9]+)*$`, and MUST equal the parent directory name `<skill-name>` |
| `description` | Yes | Non-empty string, 1–1024 chars |
| `license` | No | String (if present) |
| `compatibility` | No | String, `<= 500` chars (if present) |
| `metadata` | No | Mapping of `str -> str` (if present) |
| `allowed-tools` | No | Space-separated string parsed into `tuple[str, ...]` (if present); preserved as informational metadata only (no runtime tool allowlist filtering is enforced in this basic increment) |

### Fault-Tolerant Discovery Behavior (FR-015)

- If `--skills-dir` is omitted, no skills are loaded (zero error).
- If `--skills-dir` is provided but does not exist or is not a directory, server startup fails fast with exit code `2` (validation error) or `3` (I/O error).
- Within a valid `--skills-dir`, any individual subdirectory that is missing `SKILL.md`, has invalid YAML frontmatter, fails field validation, or has duplicate `name` emits a structured warning (`event=skill_validation_warning skill_dir=... reason=...`) and is skipped without preventing valid sibling skills from loading.

---

## 2. Progressive Disclosure Lifecycle

### Stage 1: Discovery (Initial System Prompt)

Only lightweight metadata (`name` and `description`) of validated skills is appended to the agent's system prompt, sorted deterministically by `name`:

```text
Available Agent Skills (call `activate_skill` before following a skill's workflow):
- requirement-review: Evaluate candidate software requirements against domain rules and APIs.
```

Full `SKILL.md` instructions and bundled files are **never** preloaded into the initial system prompt.

### Stage 2: Activation (`activate_skill` Built-In Tool)

Registered whenever at least one valid skill is loaded:

- **Tool Name**: `activate_skill`
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "name": {"type": "string", "minLength": 1, "maxLength": 64}
    },
    "required": ["name"],
    "additionalProperties": false
  }
  ```
- **Success Result** (`isError: false`): JSON containing `name`, `description`, `instructions` (Markdown body stripped of YAML frontmatter), and `available_resources` (deterministically sorted relative POSIX paths of regular files under `references/` and `assets/` only — `scripts/` files are never listed).
- **Unknown Skill**: Returns `isError: true` with `"Unknown skill '<name>'."`.

### Stage 3: Read-Only Bundled Resources (`read_skill_resource` Built-In Tool)

Registered whenever at least one valid skill is loaded:

- **Tool Name**: `read_skill_resource`
- **Input Schema**:
  ```json
  {
    "type": "object",
    "properties": {
      "skill_name": {"type": "string", "minLength": 1, "maxLength": 64},
      "relative_path": {"type": "string", "minLength": 1, "maxLength": 256}
    },
    "required": ["skill_name", "relative_path"],
    "additionalProperties": false
  }
  ```
- **Security & Containment Rules (FR-016, FR-017)**:
  1. `relative_path` MUST be a clean relative POSIX path starting strictly with `references/` or `assets/`.
  2. Paths starting with `scripts/`, `/`, `..`, containing `..` or `.` segments, backslashes `\`, or null bytes are rejected immediately with `isError: true`.
  3. The resolved filesystem target (`target.resolve()`) MUST stay strictly inside the skill's resolved root directory (`skill_root.resolve().is_relative_to(...)` check inverted: `resolved_target.is_relative_to(resolved_root)`), blocking symlink escapes outside the skill directory.
  4. Target must be a regular UTF-8 text file with size `<= 65,536` bytes (`64 KiB`).
  5. Script execution is strictly unsupported and unavailable.
