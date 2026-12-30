"""Immutable Agent Skills (agentskills.io) domain models and pure containment validators."""

import re
from dataclasses import dataclass

SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SKILL_NAME_LEN = 64
MAX_SKILL_DESCRIPTION_LEN = 1024
MAX_SKILL_COMPATIBILITY_LEN = 500
ALLOWED_SKILL_RESOURCE_DIRS: frozenset[str] = frozenset({"references", "assets"})
MAX_SKILL_RESOURCE_BYTES = 65_536
_MIN_RESOURCE_PATH_PARTS = 2


def validate_skill_name(name: str, directory_name: str) -> None:
    """Validate skill name against agentskills naming rules and parent directory match."""
    if not name or len(name) > MAX_SKILL_NAME_LEN or not SKILL_NAME_PATTERN.match(name):
        msg = (
            f"Invalid skill name '{name}': must be 1..{MAX_SKILL_NAME_LEN} lowercase "
            "alphanumeric characters and single hyphens."
        )
        raise ValueError(msg)
    if name != directory_name:
        msg = f"Skill name '{name}' must match parent directory name '{directory_name}'."
        raise ValueError(msg)


def validate_skill_resource_path(relative_path: str) -> str:
    """Validate a read-only bundled resource path under references/ or assets/ only."""
    if not relative_path or not relative_path.strip():
        msg = "Skill resource path must not be empty."
        raise ValueError(msg)
    if "\x00" in relative_path or "\\" in relative_path or relative_path.startswith("/"):
        msg = f"Invalid skill resource path '{relative_path}'."
        raise ValueError(msg)
    parts = [part for part in relative_path.split("/") if part != ""]
    if len(parts) < _MIN_RESOURCE_PATH_PARTS or any(part in {".", ".."} for part in parts):
        msg = f"Skill resource path '{relative_path}' must be a clean relative path."
        raise ValueError(msg)
    if parts[0] not in ALLOWED_SKILL_RESOURCE_DIRS:
        allowed = ", ".join(sorted(ALLOWED_SKILL_RESOURCE_DIRS))
        msg = (
            f"Skill resource path '{relative_path}' is not permitted; "
            f"only read-only files under ({allowed}) are accessible."
        )
        raise ValueError(msg)
    return "/".join(parts)


@dataclass(frozen=True, slots=True)
class AgentSkillMetadata:
    """Lightweight Agent Skills discovery metadata injected into initial agent context."""

    name: str
    description: str
    license: str | None = None
    compatibility: str | None = None
    metadata: tuple[tuple[str, str], ...] = ()
    allowed_tools: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not self.name
            or len(self.name) > MAX_SKILL_NAME_LEN
            or not SKILL_NAME_PATTERN.match(self.name)
        ):
            msg = f"Invalid AgentSkillMetadata.name '{self.name}'"
            raise ValueError(msg)
        trimmed_desc = self.description.strip()
        if not trimmed_desc or len(trimmed_desc) > MAX_SKILL_DESCRIPTION_LEN:
            msg = (
                f"AgentSkillMetadata.description must be 1..{MAX_SKILL_DESCRIPTION_LEN} characters"
            )
            raise ValueError(msg)
        if self.compatibility is not None and len(self.compatibility) > MAX_SKILL_COMPATIBILITY_LEN:
            msg = (
                f"AgentSkillMetadata.compatibility exceeds max "
                f"{MAX_SKILL_COMPATIBILITY_LEN} characters"
            )
            raise ValueError(msg)
        keys = tuple(key for key, _ in self.metadata)
        if keys != tuple(sorted(set(keys))):
            msg = "AgentSkillMetadata.metadata keys must be unique and sorted ascending"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class AgentSkillDocument:
    """Full activated skill instructions and sorted read-only resource paths."""

    metadata: AgentSkillMetadata
    instructions: str
    available_resources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for rel_path in self.available_resources:
            validate_skill_resource_path(rel_path)
        if self.available_resources != tuple(sorted(set(self.available_resources))):
            msg = "AgentSkillDocument.available_resources must be deduplicated and sorted"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SkillResourceContent:
    """Read-only bundled file content loaded from a skill's references/ or assets/."""

    skill_name: str
    relative_path: str
    content: str

    def __post_init__(self) -> None:
        if not self.skill_name.strip():
            msg = "SkillResourceContent.skill_name must not be empty"
            raise ValueError(msg)
        validate_skill_resource_path(self.relative_path)
        if len(self.content.encode("utf-8")) > MAX_SKILL_RESOURCE_BYTES:
            msg = f"SkillResourceContent exceeds max {MAX_SKILL_RESOURCE_BYTES} bytes"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SkillDiscoveryWarning:
    """Structured diagnostic emitted when a skill directory fails validation."""

    skill_dir: str
    reason: str

    def __post_init__(self) -> None:
        if not self.skill_dir.strip() or not self.reason.strip():
            msg = "SkillDiscoveryWarning requires non-empty skill_dir and reason"
            raise ValueError(msg)


def format_skills_catalog_prompt(skills: tuple[AgentSkillMetadata, ...]) -> str:
    """Format the skill discovery catalog with names and descriptions for the system prompt."""
    if not skills:
        return ""
    ordered = sorted(skills, key=lambda item: item.name)
    lines = [
        "Available Agent Skills:",
        "Call `activate_skill` first on every task that matches a listed skill.",
        "Never call `read_skill_resource` for paths outside `references/` or `assets/`.",
    ]
    lines.extend(f"- {skill.name}: {skill.description.strip()}" for skill in ordered)
    return "\n".join(lines)
