"""Immutable knowledge-graph node value objects and deterministic ID builders."""

import math
import re
from dataclasses import dataclass

from reality_check.domain.enums import LifecycleStatus, NodeType, RuleSeverity, SchemaKind

VALID_HTTP_METHODS: frozenset[str] = frozenset(
    {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
)


def _require_non_empty(value: str, field_name: str) -> None:
    if not value.strip():
        msg = f"{field_name} must not be empty"
        raise ValueError(msg)


def _validate_embedding(embedding: tuple[float, ...] | None, field_name: str) -> None:
    if embedding is None:
        return
    if not embedding:
        msg = f"{field_name} must not be empty when provided"
        raise ValueError(msg)
    if not all(math.isfinite(val) for val in embedding):
        msg = f"{field_name} must contain only finite floats"
        raise ValueError(msg)


def normalize_term(term: str) -> str:
    """Return canonical lowercase, whitespace-collapsed key for a term alias."""
    _require_non_empty(term, "term")
    return " ".join(term.strip().casefold().split())


def derive_operation_id(method: str, path: str) -> str:
    """Deterministically derive an OpenAPI operation_id when omitted."""
    _require_non_empty(method, "method")
    _require_non_empty(path, "path")
    sanitized = re.sub(r"[^a-z0-9]+", "_", path.lower()).strip("_") or "root"
    return f"{method.strip().lower()}_{sanitized}"


def make_domain_entity_id(canonical_name: str) -> str:
    _require_non_empty(canonical_name, "canonical_name")
    return f"entity:{canonical_name.strip()}"


def make_attribute_id(entity_canonical_name: str, name: str) -> str:
    _require_non_empty(entity_canonical_name, "entity_canonical_name")
    _require_non_empty(name, "name")
    return f"attr:{entity_canonical_name.strip()}:{name.strip()}"


def make_term_alias_id(term: str, context: str) -> str:
    _require_non_empty(context, "context")
    return f"alias:{context.strip()}:{normalize_term(term)}"


def make_business_rule_id(rule_id: str) -> str:
    _require_non_empty(rule_id, "rule_id")
    return f"rule:{rule_id.strip()}"


def make_standard_concept_id(vocabulary: str, concept_id: str) -> str:
    _require_non_empty(vocabulary, "vocabulary")
    _require_non_empty(concept_id, "concept_id")
    return f"std:{vocabulary.strip()}:{concept_id.strip()}"


def make_service_id(name: str) -> str:
    _require_non_empty(name, "name")
    return f"service:{name.strip()}"


def make_endpoint_id(service_name: str, operation_id: str) -> str:
    _require_non_empty(service_name, "service_name")
    _require_non_empty(operation_id, "operation_id")
    return f"endpoint:{service_name.strip()}:{operation_id.strip()}"


def make_schema_dto_id(service_name: str, schema_type: SchemaKind, name: str) -> str:
    _require_non_empty(service_name, "service_name")
    _require_non_empty(name, "name")
    return f"dto:{service_name.strip()}:{schema_type.value}:{name.strip()}"


def make_schema_property_id(
    service_name: str,
    schema_type: SchemaKind,
    dto_name: str,
    name: str,
) -> str:
    _require_non_empty(service_name, "service_name")
    _require_non_empty(dto_name, "dto_name")
    _require_non_empty(name, "name")
    return f"prop:{service_name.strip()}:{schema_type.value}:{dto_name.strip()}:{name.strip()}"


def make_ui_component_id(library_path: str, component_name: str) -> str:
    _require_non_empty(library_path, "library_path")
    _require_non_empty(component_name, "component_name")
    return f"ui:{library_path.strip()}:{component_name.strip()}"


@dataclass(frozen=True, slots=True)
class DomainEntity:
    node_id: str
    entity_id: str
    canonical_name: str
    description: str
    bounded_context: str
    embedding: tuple[float, ...] | None = None
    embedding_model: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "DomainEntity.node_id")
        _require_non_empty(self.entity_id, "DomainEntity.entity_id")
        _require_non_empty(self.canonical_name, "DomainEntity.canonical_name")
        _require_non_empty(self.bounded_context, "DomainEntity.bounded_context")
        _validate_embedding(self.embedding, "DomainEntity.embedding")

    @property
    def node_type(self) -> NodeType:
        return NodeType.DOMAIN_ENTITY

    def searchable_text(self) -> str:
        return f"{self.canonical_name} ({self.bounded_context}): {self.description}".strip()


@dataclass(frozen=True, slots=True)
class Attribute:
    node_id: str
    attribute_id: str
    entity_canonical_name: str
    name: str
    data_type: str
    required: bool
    description: str

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "Attribute.node_id")
        _require_non_empty(self.attribute_id, "Attribute.attribute_id")
        _require_non_empty(self.entity_canonical_name, "Attribute.entity_canonical_name")
        _require_non_empty(self.name, "Attribute.name")
        _require_non_empty(self.data_type, "Attribute.data_type")

    @property
    def node_type(self) -> NodeType:
        return NodeType.ATTRIBUTE


@dataclass(frozen=True, slots=True)
class TermAlias:
    node_id: str
    term: str
    context: str
    source: str
    embedding: tuple[float, ...] | None = None
    embedding_model: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "TermAlias.node_id")
        _require_non_empty(self.term, "TermAlias.term")
        _require_non_empty(self.context, "TermAlias.context")
        _validate_embedding(self.embedding, "TermAlias.embedding")

    @property
    def node_type(self) -> NodeType:
        return NodeType.TERM_ALIAS

    def searchable_text(self) -> str:
        return f"{self.term} [{self.context}] {self.source}".strip()


@dataclass(frozen=True, slots=True)
class BusinessRule:
    node_id: str
    rule_id: str
    description: str
    severity: RuleSeverity

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "BusinessRule.node_id")
        _require_non_empty(self.rule_id, "BusinessRule.rule_id")
        _require_non_empty(self.description, "BusinessRule.description")

    @property
    def node_type(self) -> NodeType:
        return NodeType.BUSINESS_RULE


@dataclass(frozen=True, slots=True)
class StandardConcept:
    node_id: str
    concept_id: str
    vocabulary: str
    type_name: str
    version: str
    description: str

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "StandardConcept.node_id")
        _require_non_empty(self.concept_id, "StandardConcept.concept_id")
        _require_non_empty(self.vocabulary, "StandardConcept.vocabulary")
        _require_non_empty(self.type_name, "StandardConcept.type_name")

    @property
    def node_type(self) -> NodeType:
        return NodeType.STANDARD_CONCEPT


@dataclass(frozen=True, slots=True)
class Service:
    node_id: str
    name: str
    version: str
    base_url: str
    owner_team: str
    status: LifecycleStatus = LifecycleStatus.ACTIVE

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "Service.node_id")
        _require_non_empty(self.name, "Service.name")
        _require_non_empty(self.version, "Service.version")

    @property
    def node_type(self) -> NodeType:
        return NodeType.SERVICE


@dataclass(frozen=True, slots=True)
class Endpoint:
    node_id: str
    service_name: str
    operation_id: str
    method: str
    path: str
    summary: str
    description: str
    status: LifecycleStatus = LifecycleStatus.ACTIVE
    embedding: tuple[float, ...] | None = None
    embedding_model: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "Endpoint.node_id")
        _require_non_empty(self.service_name, "Endpoint.service_name")
        _require_non_empty(self.operation_id, "Endpoint.operation_id")
        if self.method not in VALID_HTTP_METHODS:
            msg = f"Endpoint.method '{self.method}' must be an uppercase HTTP verb"
            raise ValueError(msg)
        if not self.path.startswith("/"):
            msg = f"Endpoint.path '{self.path}' must start with '/'"
            raise ValueError(msg)
        _validate_embedding(self.embedding, "Endpoint.embedding")

    @property
    def node_type(self) -> NodeType:
        return NodeType.ENDPOINT

    def searchable_text(self) -> str:
        return (
            f"{self.service_name} {self.operation_id} {self.method} {self.path} "
            f"{self.summary} {self.description}"
        ).strip()


@dataclass(frozen=True, slots=True)
class SchemaDTO:
    node_id: str
    service_name: str
    name: str
    schema_type: SchemaKind
    json_schema: str

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "SchemaDTO.node_id")
        _require_non_empty(self.service_name, "SchemaDTO.service_name")
        _require_non_empty(self.name, "SchemaDTO.name")
        _require_non_empty(self.json_schema, "SchemaDTO.json_schema")

    @property
    def node_type(self) -> NodeType:
        return NodeType.SCHEMA_DTO


@dataclass(frozen=True, slots=True)
class SchemaProperty:
    node_id: str
    schema_dto_id: str
    name: str
    prop_type: str
    required: bool
    enum_values: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "SchemaProperty.node_id")
        _require_non_empty(self.schema_dto_id, "SchemaProperty.schema_dto_id")
        _require_non_empty(self.name, "SchemaProperty.name")
        _require_non_empty(self.prop_type, "SchemaProperty.prop_type")

    @property
    def node_type(self) -> NodeType:
        return NodeType.SCHEMA_PROPERTY


@dataclass(frozen=True, slots=True)
class UIComponent:
    node_id: str
    component_name: str
    library_path: str
    description: str
    props_schema: str
    embedding: tuple[float, ...] | None = None
    embedding_model: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.node_id, "UIComponent.node_id")
        _require_non_empty(self.component_name, "UIComponent.component_name")
        _require_non_empty(self.library_path, "UIComponent.library_path")
        _require_non_empty(self.props_schema, "UIComponent.props_schema")
        _validate_embedding(self.embedding, "UIComponent.embedding")

    @property
    def node_type(self) -> NodeType:
        return NodeType.UI_COMPONENT

    def searchable_text(self) -> str:
        return f"{self.component_name} ({self.library_path}): {self.description}".strip()


type SearchableNode = DomainEntity | TermAlias | Endpoint | UIComponent

type GraphNode = (
    DomainEntity
    | Attribute
    | TermAlias
    | BusinessRule
    | StandardConcept
    | Service
    | Endpoint
    | SchemaDTO
    | SchemaProperty
    | UIComponent
)
