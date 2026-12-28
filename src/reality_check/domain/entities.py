from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EntityNode:
    """A normalized knowledge-graph entity."""

    entity_id: str
    name: str
    entity_type: str

    def __post_init__(self) -> None:
        if not self.entity_id.strip():
            msg = "entity_id must not be empty"
            raise ValueError(msg)
        if not self.name.strip():
            msg = "name must not be empty"
            raise ValueError(msg)
