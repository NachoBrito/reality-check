import pytest

from graphrag.application.entity_service import EntityService
from graphrag.domain.entities import EntityNode


def test_register_entity_normalizes_fields() -> None:
    service = EntityService()

    entity = service.register_entity(
        entity_id="  ent-1  ",
        name="  GraphRAG  ",
        entity_type="  system ",
    )

    assert entity == EntityNode(entity_id="ent-1", name="GraphRAG", entity_type="SYSTEM")


@pytest.mark.parametrize(
    ("entity_id", "name", "expected_error"),
    [
        ("   ", "GraphRAG", "entity_id must not be empty"),
        ("ent-1", "   ", "name must not be empty"),
    ],
)
def test_register_entity_rejects_blank_required_fields(
    entity_id: str,
    name: str,
    expected_error: str,
) -> None:
    service = EntityService()

    with pytest.raises(ValueError, match=f"^{expected_error}$"):
        service.register_entity(entity_id=entity_id, name=name, entity_type="concept")
