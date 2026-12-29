"""Read-only filesystem Agent Skills loader with strict root & symlink containment."""

import logging
from pathlib import Path

import yaml

from reality_check.domain.skills import (
    ALLOWED_SKILL_RESOURCE_DIRS,
    MAX_SKILL_RESOURCE_BYTES,
    AgentSkillDocument,
    AgentSkillMetadata,
    SkillDiscoveryWarning,
    SkillResourceContent,
    validate_skill_name,
    validate_skill_resource_path,
)

_LOGGER = logging.getLogger("reality_check")


def _split_frontmatter(raw_text: str) -> tuple[dict[str, object], str]:
    lines = raw_text.splitlines()
    if not lines or lines[0].strip() != "---":
        msg = "SKILL.md must start with YAML frontmatter delimited by '---'."
        raise ValueError(msg)
    closing_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break
    if closing_idx is None:
        msg = "SKILL.md frontmatter is missing closing '---' delimiter."
        raise ValueError(msg)

    frontmatter_text = "\n".join(lines[1:closing_idx])
    try:
        parsed: object = yaml.safe_load(frontmatter_text)
    except yaml.YAMLError as exc:
        msg = f"Invalid YAML frontmatter: {exc}"
        raise ValueError(msg) from exc
    if not isinstance(parsed, dict):
        msg = "SKILL.md YAML frontmatter must be a mapping."
        raise TypeError(msg)
    body = "\n".join(lines[closing_idx + 1 :]).strip()
    return {str(k): v for k, v in parsed.items()}, body


def _parse_optional_str(frontmatter: dict[str, object], field: str) -> str | None:
    raw = frontmatter.get(field)
    if raw is None:
        return None
    if not isinstance(raw, str):
        msg = f"Frontmatter field '{field}' must be a string."
        raise TypeError(msg)
    return raw


def _parse_metadata_map(raw: object) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        msg = "Frontmatter field 'metadata' must be a string-to-string mapping."
        raise TypeError(msg)
    pairs: list[tuple[str, str]] = []
    for key, val in raw.items():
        if not isinstance(key, str) or not isinstance(val, str):
            msg = "Frontmatter field 'metadata' must contain only string keys and values."
            raise TypeError(msg)
        pairs.append((key, val))
    pairs.sort(key=lambda item: item[0])
    return tuple(pairs)


def _parse_allowed_tools(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, str):
        msg = "Frontmatter field 'allowed-tools' must be a space-separated string."
        raise TypeError(msg)
    return tuple(tok for tok in raw.split() if tok)


def _parse_skill_file(skill_dir: Path) -> tuple[AgentSkillMetadata, str]:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        msg = "Missing required SKILL.md file."
        raise ValueError(msg)
    resolved_root = skill_dir.resolve()
    resolved_md = skill_md.resolve()
    if not resolved_md.is_relative_to(resolved_root):
        msg = "SKILL.md symlink escapes skill directory root."
        raise ValueError(msg)

    raw_text = resolved_md.read_text(encoding="utf-8")
    frontmatter, body = _split_frontmatter(raw_text)
    raw_name = frontmatter.get("name")
    raw_desc = frontmatter.get("description")
    if not isinstance(raw_name, str) or not isinstance(raw_desc, str):
        msg = "Frontmatter requires string 'name' and 'description' fields."
        raise TypeError(msg)
    validate_skill_name(raw_name, skill_dir.name)
    metadata = AgentSkillMetadata(
        name=raw_name,
        description=raw_desc,
        license=_parse_optional_str(frontmatter, "license"),
        compatibility=_parse_optional_str(frontmatter, "compatibility"),
        metadata=_parse_metadata_map(frontmatter.get("metadata")),
        allowed_tools=_parse_allowed_tools(frontmatter.get("allowed-tools")),
    )
    return metadata, body


def _discover_safe_resources(resolved_root: Path) -> tuple[str, ...]:
    resources: list[str] = []
    for subdir_name in sorted(ALLOWED_SKILL_RESOURCE_DIRS):
        subdir = resolved_root / subdir_name
        if not subdir.is_dir():
            continue
        for candidate in sorted(subdir.rglob("*")):
            if not candidate.is_file():
                continue
            resolved_candidate = candidate.resolve()
            if not resolved_candidate.is_relative_to(resolved_root):
                continue
            rel = candidate.relative_to(resolved_root).as_posix()
            resources.append(rel)
    return tuple(sorted(set(resources)))


class FilesystemSkillRepository:
    """Read-only SkillRepository scanning a local Agent Skills directory."""

    def __init__(self, skills_dir: str) -> None:
        root = Path(skills_dir)
        if not root.exists():
            msg = f"Skills directory '{skills_dir}' does not exist."
            raise FileNotFoundError(msg)
        if not root.is_dir():
            msg = f"Skills path '{skills_dir}' is not a directory."
            raise ValueError(msg)

        self._root = root.resolve()
        self._skills: dict[str, tuple[AgentSkillMetadata, Path]] = {}
        self._warnings: list[SkillDiscoveryWarning] = []
        self._scan()

    def _scan(self) -> None:
        for child in sorted(self._root.iterdir(), key=lambda p: p.name):
            if not child.is_dir() or child.name.startswith("."):
                continue
            try:
                metadata, _ = _parse_skill_file(child)
            except (ValueError, TypeError, OSError, UnicodeDecodeError) as exc:
                self._record_warning(child.name, str(exc))
                continue
            if metadata.name in self._skills:
                self._record_warning(child.name, f"Duplicate skill name '{metadata.name}'.")
                continue
            self._skills[metadata.name] = (metadata, child.resolve())

    def _record_warning(self, skill_dir: str, reason: str) -> None:
        self._warnings.append(SkillDiscoveryWarning(skill_dir=skill_dir, reason=reason))
        _LOGGER.warning("event=skill_validation_warning skill_dir=%s reason=%s", skill_dir, reason)

    @property
    def warnings(self) -> tuple[SkillDiscoveryWarning, ...]:
        return tuple(self._warnings)

    def list_skills(self) -> tuple[AgentSkillMetadata, ...]:
        return tuple(self._skills[name][0] for name in sorted(self._skills))

    def load_skill(self, name: str) -> AgentSkillDocument | None:
        entry = self._skills.get(name)
        if entry is None:
            return None
        _, skill_root = entry
        metadata, instructions = _parse_skill_file(skill_root)
        resources = _discover_safe_resources(skill_root)
        return AgentSkillDocument(
            metadata=metadata,
            instructions=instructions,
            available_resources=resources,
        )

    def read_resource(self, skill_name: str, relative_path: str) -> SkillResourceContent:
        entry = self._skills.get(skill_name)
        if entry is None:
            msg = f"Unknown skill '{skill_name}'."
            raise ValueError(msg)
        _, skill_root = entry
        normalized = validate_skill_resource_path(relative_path)
        target = skill_root / normalized
        resolved_target = target.resolve()
        if not resolved_target.is_relative_to(skill_root):
            msg = f"Resource path '{relative_path}' escapes skill directory root."
            raise ValueError(msg)
        if not resolved_target.is_file():
            msg = f"Resource '{normalized}' not found in skill '{skill_name}'."
            raise ValueError(msg)
        raw_bytes = resolved_target.read_bytes()
        if len(raw_bytes) > MAX_SKILL_RESOURCE_BYTES:
            msg = (
                f"Resource '{normalized}' size {len(raw_bytes)} exceeds "
                f"maximum {MAX_SKILL_RESOURCE_BYTES} bytes."
            )
            raise ValueError(msg)
        try:
            content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = f"Resource '{normalized}' is not valid UTF-8 text."
            raise ValueError(msg) from exc
        return SkillResourceContent(
            skill_name=skill_name,
            relative_path=normalized,
            content=content,
        )
