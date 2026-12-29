"""Domain enumerations for the local knowledge graph schema."""

from enum import StrEnum


class NodeType(StrEnum):
    DOMAIN_ENTITY = "DomainEntity"
    ATTRIBUTE = "Attribute"
    TERM_ALIAS = "TermAlias"
    BUSINESS_RULE = "BusinessRule"
    STANDARD_CONCEPT = "StandardConcept"
    SERVICE = "Service"
    ENDPOINT = "Endpoint"
    SCHEMA_DTO = "SchemaDTO"
    SCHEMA_PROPERTY = "SchemaProperty"
    UI_COMPONENT = "UIComponent"


class GraphPlane(StrEnum):
    DOMAIN = "domain"
    TECHNICAL = "technical"


DOMAIN_PLANE_NODE_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.DOMAIN_ENTITY,
        NodeType.ATTRIBUTE,
        NodeType.TERM_ALIAS,
        NodeType.BUSINESS_RULE,
        NodeType.STANDARD_CONCEPT,
    }
)


SEARCHABLE_NODE_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.DOMAIN_ENTITY,
        NodeType.TERM_ALIAS,
        NodeType.ENDPOINT,
        NodeType.UI_COMPONENT,
    }
)


class EdgeType(StrEnum):
    REFERS_TO = "REFERS_TO"
    RELATES_TO = "RELATES_TO"
    HAS_ATTRIBUTE = "HAS_ATTRIBUTE"
    MAPPED_TO_STANDARD = "MAPPED_TO_STANDARD"
    APPLIES_TO = "APPLIES_TO"
    SUBCLASS_OF = "SUBCLASS_OF"
    EXPOSES = "EXPOSES"
    ACCEPTS = "ACCEPTS"
    RETURNS = "RETURNS"
    HAS_PROPERTY = "HAS_PROPERTY"
    IMPLEMENTS = "IMPLEMENTS"
    MAPS_TO = "MAPS_TO"
    READS = "READS"
    WRITES = "WRITES"
    RENDERS = "RENDERS"
    CONSUMES = "CONSUMES"


CROSS_LAYER_EDGE_TYPES: frozenset[EdgeType] = frozenset(
    {
        EdgeType.IMPLEMENTS,
        EdgeType.MAPS_TO,
        EdgeType.READS,
        EdgeType.WRITES,
        EdgeType.RENDERS,
        EdgeType.CONSUMES,
    }
)

STAGE2_ALLOWED_EDGE_TYPES: frozenset[EdgeType] = frozenset(
    {
        EdgeType.IMPLEMENTS,
        EdgeType.MAPS_TO,
        EdgeType.READS,
        EdgeType.WRITES,
        EdgeType.RENDERS,
    }
)


class LifecycleStatus(StrEnum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class SchemaKind(StrEnum):
    REQUEST = "request"
    RESPONSE = "response"
    SHARED = "shared"


class RuleSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class ArtifactKind(StrEnum):
    DOMAIN_MODEL = "domain_model"
    OPENAPI = "openapi"
    UI_CATALOG = "ui_catalog"
    STANDARD_VOCAB = "standard_vocab"


class TraversalDirection(StrEnum):
    OUTGOING = "outgoing"
    INCOMING = "incoming"
    BOTH = "both"


class CoverageLevel(StrEnum):
    FULL = "full"
    PARTIAL = "partial"
