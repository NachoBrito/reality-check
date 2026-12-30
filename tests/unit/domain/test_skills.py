"""Offline unit tests for Agent Skills domain validation and containment rules."""

import pytest

from reality_check.domain.skills import (
    MAX_SKILL_COMPATIBILITY_LEN,
    MAX_SKILL_DESCRIPTION_LEN,
    MAX_SKILL_NAME_LEN,
    MAX_SKILL_RESOURCE_BYTES,
    AgentSkillDocument,
    AgentSkillMetadata,
    SkillDiscoveryWarning,
    SkillResourceContent,
    format_skills_catalog_prompt,
    validate_skill_name,
    validate_skill_resource_path,
)


def test_skill_name_and_metadata_validation() -> None:
    validate_skill_name("domain-explorer", "domain-explorer")
    meta = AgentSkillMetadata(
        name="domain-explorer",
        description="Explore domain entities.",
        license="MIT",
        compatibility="reality-check >= 0.1",
        metadata=(("author", "team"), ("version", "1.0")),
        allowed_tools=("kg_get_overview", "kg_search_nodes"),
    )
    assert meta.allowed_tools == ("kg_get_overview", "kg_search_nodes")

    for bad_name in (
        "",
        "UpperCase",
        "-leading",
        "trailing-",
        "double--hyphen",
        "a" * (MAX_SKILL_NAME_LEN + 1),
    ):
        with pytest.raises(ValueError, match="Invalid skill name"):
            validate_skill_name(bad_name, bad_name)

    with pytest.raises(ValueError, match="parent directory"):
        validate_skill_name("my-skill", "other-dir")

    with pytest.raises(ValueError, match="description"):
        AgentSkillMetadata(name="ok", description="   ")
    with pytest.raises(ValueError, match="description"):
        AgentSkillMetadata(name="ok", description="x" * (MAX_SKILL_DESCRIPTION_LEN + 1))
    with pytest.raises(ValueError, match="compatibility"):
        AgentSkillMetadata(
            name="ok",
            description="desc",
            compatibility="x" * (MAX_SKILL_COMPATIBILITY_LEN + 1),
        )
    with pytest.raises(ValueError, match="unique and sorted"):
        AgentSkillMetadata(
            name="ok",
            description="desc",
            metadata=(("z", "1"), ("a", "2")),
        )


def test_skill_resource_path_containment_and_document_invariants() -> None:
    assert validate_skill_resource_path("references/checklist.md") == "references/checklist.md"
    assert validate_skill_resource_path("assets/sub/template.txt") == "assets/sub/template.txt"

    for bad_path in (
        "",
        "   ",
        "/etc/passwd",
        "references\\win.md",
        "references/../secret.txt",
        "references/./secret.txt",
        "scripts/run.sh",
        "SKILL.md",
        "references",
        "references/bad\x00.txt",
    ):
        with pytest.raises(ValueError, match="path"):
            validate_skill_resource_path(bad_path)

    meta = AgentSkillMetadata(name="domain-explorer", description="Desc")
    doc = AgentSkillDocument(
        metadata=meta,
        instructions="# Steps",
        available_resources=("assets/a.txt", "references/b.md"),
    )
    assert doc.available_resources == ("assets/a.txt", "references/b.md")
    with pytest.raises(ValueError, match="deduplicated and sorted"):
        AgentSkillDocument(
            metadata=meta,
            instructions="# Steps",
            available_resources=("references/b.md", "assets/a.txt"),
        )

    res = SkillResourceContent(
        skill_name="domain-explorer",
        relative_path="references/b.md",
        content="ok",
    )
    assert res.content == "ok"
    with pytest.raises(ValueError, match="exceeds max"):
        SkillResourceContent(
            skill_name="domain-explorer",
            relative_path="references/b.md",
            content="x" * (MAX_SKILL_RESOURCE_BYTES + 1),
        )

    warn = SkillDiscoveryWarning(skill_dir="bad", reason="missing SKILL.md")
    assert warn.skill_dir == "bad"
    with pytest.raises(ValueError, match="non-empty"):
        SkillDiscoveryWarning(skill_dir=" ", reason="x")


def test_format_skills_catalog_prompt_includes_only_names_and_descriptions() -> None:
    assert format_skills_catalog_prompt(()) == ""
    catalog = format_skills_catalog_prompt(
        (
            AgentSkillMetadata(name="zeta-skill", description="Zeta desc"),
            AgentSkillMetadata(name="alpha-skill", description="Alpha desc"),
        )
    )
    assert catalog.index("alpha-skill") < catalog.index("zeta-skill")
    assert "Alpha desc" in catalog
    assert "Call `activate_skill` first on every task that matches a listed skill." in catalog
    assert (
        "Never call `read_skill_resource` for paths outside `references/` or `assets/`." in catalog
    )

    with pytest.raises(ValueError, match="skill_name"):
        SkillResourceContent(skill_name=" ", relative_path="references/a.md", content="ok")
    with pytest.raises(ValueError, match=r"Invalid AgentSkillMetadata\.name"):
        AgentSkillMetadata(name="BadName", description="desc")
    # Exact max boundary accepted
    max_meta = AgentSkillMetadata(
        name="a" * MAX_SKILL_NAME_LEN,
        description="d" * MAX_SKILL_DESCRIPTION_LEN,
        compatibility="c" * MAX_SKILL_COMPATIBILITY_LEN,
    )
    assert len(max_meta.name) == MAX_SKILL_NAME_LEN
