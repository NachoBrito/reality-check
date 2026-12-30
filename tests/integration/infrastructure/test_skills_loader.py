"""Offline integration tests for FilesystemSkillRepository containment and validation."""

import logging
from pathlib import Path

import pytest

from reality_check.domain.skills import MAX_SKILL_RESOURCE_BYTES
from reality_check.infrastructure.skills.filesystem_loader import FilesystemSkillRepository


def test_filesystem_skill_repository_discovers_valid_skips_malformed_and_blocks_escapes(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="reality_check")
    skills_root = tmp_path / "skills"
    skills_root.mkdir()

    # Valid skill with references/, assets/, scripts/, and an escaping symlink
    valid = skills_root / "domain-explorer"
    (valid / "references").mkdir(parents=True)
    (valid / "assets").mkdir()
    (valid / "scripts").mkdir()
    (valid / "SKILL.md").write_text(
        "---\n"
        "name: domain-explorer\n"
        "description: Inspect domain concepts and deprecated endpoints.\n"
        "license: MIT\n"
        "metadata:\n"
        "  author: rc-team\n"
        "allowed-tools: kg_get_overview kg_search_nodes\n"
        "---\n\n"
        "# Instructions\nUse kg_get_overview first.\n",
        encoding="utf-8",
    )
    (valid / "references" / "checklist.md").write_text("Check deprecated flags.", encoding="utf-8")
    (valid / "assets" / "template.txt").write_text("Template body", encoding="utf-8")
    (valid / "scripts" / "run.sh").write_text("echo nope", encoding="utf-8")
    outside_secret = tmp_path / "outside.txt"
    outside_secret.write_text("SECRET", encoding="utf-8")
    (valid / "references" / "escape.md").symlink_to(outside_secret)
    (valid / "references" / "huge.txt").write_text(
        "A" * (MAX_SKILL_RESOURCE_BYTES + 10),
        encoding="utf-8",
    )

    # Malformed skill: name mismatch
    bad_mismatch = skills_root / "wrong-folder"
    bad_mismatch.mkdir()
    (bad_mismatch / "SKILL.md").write_text(
        "---\nname: other-name\ndescription: mismatch\n---\nbody\n",
        encoding="utf-8",
    )

    # Malformed skill: missing SKILL.md
    (skills_root / "empty-skill").mkdir()

    repo = FilesystemSkillRepository(str(skills_root))
    listed = repo.list_skills()
    assert [s.name for s in listed] == ["domain-explorer"]
    assert listed[0].allowed_tools == ("kg_get_overview", "kg_search_nodes")
    assert len(repo.warnings) == 2
    assert any("event=skill_validation_warning" in r.message for r in caplog.records)

    doc = repo.load_skill("domain-explorer")
    assert doc is not None
    assert "Use kg_get_overview first." in doc.instructions
    assert "references/checklist.md" in doc.available_resources
    assert "assets/template.txt" in doc.available_resources
    assert all(not p.startswith("scripts/") for p in doc.available_resources)
    assert "references/escape.md" not in doc.available_resources

    ref = repo.read_resource("domain-explorer", "references/checklist.md")
    assert ref.content == "Check deprecated flags."

    with pytest.raises(ValueError, match="not permitted"):
        repo.read_resource("domain-explorer", "scripts/run.sh")
    with pytest.raises(ValueError, match="escapes skill directory"):
        repo.read_resource("domain-explorer", "references/escape.md")
    with pytest.raises(ValueError, match="exceeds maximum"):
        repo.read_resource("domain-explorer", "references/huge.txt")
    with pytest.raises(ValueError, match="clean relative path"):
        repo.read_resource("domain-explorer", "references/../SKILL.md")


def test_filesystem_skill_repository_fails_fast_on_missing_or_file_path(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        FilesystemSkillRepository(str(tmp_path / "missing"))
    not_dir = tmp_path / "file.txt"
    not_dir.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="not a directory"):
        FilesystemSkillRepository(str(not_dir))


def test_bundled_domain_explorer_skill_and_checklist_load_cleanly() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    skills_dir = repo_root / "src" / "reality_check" / "skills"
    repo = FilesystemSkillRepository(str(skills_dir))
    assert repo.warnings == ()

    doc = repo.load_skill("domain-explorer")
    assert doc is not None
    assert "references/checklist.md" in doc.available_resources
    assert "unlock the knowledge graph tools" in doc.instructions
    assert "Never answer before you unlock and call the required knowledge graph tools." in (
        doc.instructions
    )
    assert "Skip `kg_get_overview`" in doc.instructions
    assert "instead of `kg_get_node`" in doc.instructions
    assert (
        "If the prompt writes an uppercase acronym tag verbatim (`PRD`, `ERP`, or `CRM`), "
        "pass that exact tag as `context`." in doc.instructions
    )
    assert "Otherwise, omit `context`." in doc.instructions
    assert "call `kg_search_nodes` instead of `kg_resolve_alias`" in doc.instructions
    assert "Never pass generic words such as `business`, `glossary`, or `entity`." in (
        doc.instructions
    )
    assert (
        "If `kg_resolve_alias` returns zero matches, call `kg_search_nodes` only if you "
        "did not already search that term in this turn." in doc.instructions
    )
    assert "standard concepts" in doc.instructions
    assert (
        "Pass every resolved entity ID from all alias calls together in one `start_node_ids` list."
        in doc.instructions
    )
    assert "Never infer attributes or UI components from an entity description." in doc.instructions
    assert "without an `entity:` prefix" in doc.instructions
    assert "call `kg_search_nodes` for every named item before `kg_traverse_neighborhood`" in (
        doc.instructions
    )
    assert "Never report an unsearched item as absent." in doc.instructions
    assert (
        "For cross-layer entity queries, omit `node_types` so `kg_search_nodes` "
        "returns the `DomainEntity` seed ID." in doc.instructions
    )
    assert "Set `node_types` only if the user asks for one specific node type." in doc.instructions
    assert "description says unmapped" in doc.instructions
    assert 'Keep `direction` set to `"both"`' in doc.instructions
    assert "Do not set `edge_types` for entity mapping or cross-layer queries." in doc.instructions
    assert "Keep `verified_only` set to `false` when the user asks which links are verified" in (
        doc.instructions
    )
    assert (
        "Keep `include_deprecated` set to `true` when the user asks which endpoints are deprecated."
        in doc.instructions
    )
    assert "service outage" in doc.instructions
    assert (
        "Do not guess entities, endpoints, rules, deprecation flags, or confidence scores."
        in doc.instructions
    )
    assert "Batch multiple seed IDs" in doc.instructions

    checklist = repo.read_resource("domain-explorer", "references/checklist.md")
    assert "If a tool reports a service outage, report unavailability only." in checklist.content
    assert "Write zero entities, endpoints, rules, statuses, or confidence numbers." in (
        checklist.content
    )
    assert "even when zero technical artifacts exist" in checklist.content
    assert "both verified (`verified: true`) and inferred (`verified: false`)" in checklist.content
    assert "exact `confidence` decimal from tool outputs for every alias match" in checklist.content
    assert "every inferred cross-layer edge (`verified: false`)" in checklist.content
    assert "0.98" not in checklist.content
    assert "list any returned active endpoints for that entity as contrast" in checklist.content
    assert "omit those excluded artifacts" in checklist.content
    assert "strictly a tool edge with `verified: false`" in checklist.content
    assert "Never guess endpoints, schemas, rules, or UI components from domain logic." in (
        checklist.content
    )
    assert "Search every named entity or artifact before you report it as absent" in (
        checklist.content
    )
    assert "tracking_number" in checklist.content
    assert "hypothetical or example URL paths" in checklist.content
