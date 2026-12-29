"""Application layer Protocol ports and typed transfer containers."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from reality_check.domain.assessment import (
    LlmAssessmentDraft,
    RequirementInput,
    RetrievedGraphContext,
)
from reality_check.domain.chat import ChatErrorCode, ChatMessage, ChatToolCall
from reality_check.domain.edges import CandidateLink, CrossLayerKey, GraphEdge
from reality_check.domain.enums import ArtifactKind, EdgeType, NodeType
from reality_check.domain.mcp import McpToolCallResult, McpToolDefinition
from reality_check.domain.nodes import (
    Attribute,
    DomainEntity,
    Endpoint,
    GraphNode,
    SchemaDTO,
    SchemaProperty,
    UIComponent,
)
from reality_check.domain.query import (
    AliasMatch,
    StoredEmbedding,
    TraversalQuery,
    TraversalResult,
)
from reality_check.domain.report import (
    DeprecatedEndpointSummary,
    MutationCounts,
    UnmappedSummary,
    ValidationIssue,
)
from reality_check.domain.skills import (
    AgentSkillDocument,
    AgentSkillMetadata,
    SkillResourceContent,
)
from reality_check.domain.validation import PendingEdge, PendingNode, ReferenceIndex


@dataclass(frozen=True, slots=True)
class ArtifactSource:
    """Raw artifact text loaded at the boundary for parsing."""

    kind: ArtifactKind
    source_path: str
    raw_text: str


@dataclass(frozen=True, slots=True)
class ParseOutcome:
    """Typed parser output prior to batch-level cross-artifact validation."""

    nodes: tuple[PendingNode, ...] = ()
    edges: tuple[PendingEdge, ...] = ()
    service_endpoints: tuple[tuple[str, tuple[str, ...]], ...] = ()
    warnings: tuple[ValidationIssue, ...] = ()
    errors: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidatedBatch:
    """Validated, deduplicated nodes and edges ready for atomic persistence."""

    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    service_endpoints: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True, slots=True)
class PersistenceDelta:
    """Exact counts returned from an atomic batch write."""

    node_counts: tuple[tuple[NodeType, MutationCounts], ...]
    edge_counts: tuple[tuple[EdgeType, MutationCounts], ...]
    verified_created: int
    verified_updated: int
    deprecated_endpoints: tuple[DeprecatedEndpointSummary, ...]


@dataclass(frozen=True, slots=True)
class InferredMutationCounts:
    """Exact counts returned from idempotent Stage 2 link persistence."""

    created: int
    updated: int
    unchanged: int
    by_type: tuple[tuple[EdgeType, MutationCounts], ...]


@dataclass(frozen=True, slots=True)
class LinkingContext:
    """Bounded domain + unmapped technical context passed to Stage 2 link inference."""

    domain_entities: tuple[DomainEntity, ...]
    attributes: tuple[Attribute, ...]
    unmapped_dtos: tuple[SchemaDTO, ...]
    unmapped_properties: tuple[SchemaProperty, ...]
    unmapped_endpoints: tuple[Endpoint, ...]
    unmapped_ui_components: tuple[UIComponent, ...]
    max_items: int = 50


class ArtifactParser(Protocol):
    @property
    def artifact_kind(self) -> ArtifactKind: ...

    def parse(self, source: ArtifactSource) -> ParseOutcome: ...


class SourceReader(Protocol):
    def read_text(self, path: str) -> str: ...


class GraphReadRepository(Protocol):
    """Read-only subset of knowledge-graph storage used by GraphRAG web services."""

    def load_all_nodes_and_edges(
        self,
    ) -> tuple[tuple[GraphNode, ...], tuple[GraphEdge, ...]]: ...

    def get_node(self, node_id: str) -> GraphNode | None: ...

    def find_aliases(self, term: str, context: str | None = None) -> tuple[AliasMatch, ...]: ...

    def traverse(self, query: TraversalQuery) -> TraversalResult: ...

    def load_embeddings(
        self,
        node_types: tuple[NodeType, ...],
        include_deprecated: bool = False,
    ) -> tuple[StoredEmbedding, ...]: ...


class KnowledgeGraphRepository(Protocol):
    def load_reference_index(self) -> ReferenceIndex: ...

    def load_verified_cross_layer_keys(self) -> frozenset[CrossLayerKey]: ...

    def apply_ingestion_batch(self, batch: ValidatedBatch) -> PersistenceDelta: ...

    def apply_inferred_links(self, links: tuple[GraphEdge, ...]) -> InferredMutationCounts: ...

    def list_unmapped_artifacts(self) -> UnmappedSummary: ...

    def load_unmapped_linking_context(self, max_items: int = 50) -> LinkingContext: ...

    def get_node(self, node_id: str) -> GraphNode | None: ...

    def find_aliases(self, term: str, context: str | None = None) -> tuple[AliasMatch, ...]: ...

    def traverse(self, query: TraversalQuery) -> TraversalResult: ...

    def load_embeddings(
        self,
        node_types: tuple[NodeType, ...],
        include_deprecated: bool = False,
    ) -> tuple[StoredEmbedding, ...]: ...


class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def embed_texts(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]: ...


class LinkInferenceProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def propose_links(self, context: LinkingContext) -> tuple[CandidateLink, ...]: ...


class AssessmentProviderErrorCode(StrEnum):
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_INVALID_RESPONSE = "LLM_INVALID_RESPONSE"


class AssessmentProviderError(RuntimeError):
    """Typed application-layer error raised by LLM or embedding boundary adapters."""

    def __init__(self, code: AssessmentProviderErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


class RequirementAssessmentLlmProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def assess_requirement(
        self,
        requirement: RequirementInput,
        graph_context: RetrievedGraphContext | None,
    ) -> LlmAssessmentDraft: ...


class McpServerClient(Protocol):
    """Uniform read/invoke port for built-in Knowledge Graph and external MCP servers."""

    @property
    def server_id(self) -> str: ...

    def list_tools(self) -> tuple[McpToolDefinition, ...]: ...

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult: ...


@dataclass(frozen=True, slots=True)
class ChatModelTurnResult:
    """One streamed LLM step outcome: accumulated text plus any requested tool calls."""

    text: str
    tool_calls: tuple[ChatToolCall, ...] = ()
    finish_reason: str = "stop"


class AgentChatError(RuntimeError):
    """Typed application-layer error raised by chat LLM adapters or agent loop guards."""

    def __init__(self, code: ChatErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


class AgentChatLlmProvider(Protocol):
    """Streaming + tool-calling language model port for the agentic chat harness."""

    @property
    def model_name(self) -> str: ...

    def stream_completion(
        self,
        messages: tuple[ChatMessage, ...],
        tools: tuple[McpToolDefinition, ...],
        on_text_delta: Callable[[str], None],
        is_cancelled: Callable[[], bool],
    ) -> ChatModelTurnResult: ...


class SkillRepository(Protocol):
    """Read-only progressive disclosure port for Agent Skills directories."""

    def list_skills(self) -> tuple[AgentSkillMetadata, ...]: ...

    def load_skill(self, name: str) -> AgentSkillDocument | None: ...

    def read_resource(self, skill_name: str, relative_path: str) -> SkillResourceContent: ...
