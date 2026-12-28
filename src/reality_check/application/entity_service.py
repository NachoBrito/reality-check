from reality_check.domain.entities import EntityNode


class EntityService:
    """Use cases for creating and validating knowledge-graph entities."""

    def register_entity(self, entity_id: str, name: str, entity_type: str) -> EntityNode:
        return EntityNode(
            entity_id=entity_id.strip(),
            name=name.strip(),
            entity_type=entity_type.strip().upper(),
        )
