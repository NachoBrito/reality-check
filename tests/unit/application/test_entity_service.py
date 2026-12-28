import pytest

from reality_check.application.entity_service import EntityService
from reality_check.domain.entities import EntityNode


def test_register_entity_normalizes_fields() -> None:
    service = EntityService()

    entity = service.register_entity(
        entity_id="  ent-1  ",
        name="  Reality Check  ",
        entity_type="  system ",
    )

    assert entity == EntityNode(entity_id="ent-1", name="Reality Check", entity_type="SYSTEM")


@pytest.mark.parametrize(
    ("entity_id", "name", "expected_error"),
    [
        ("   ", "Reality Check", "entity_id must not be empty"),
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
