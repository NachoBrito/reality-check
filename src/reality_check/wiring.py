"""Top-level composition root wiring concrete infrastructure into application and API."""

from types import TracebackType
from typing import Self

from reality_check.api.cli import ProviderSettings
from reality_check.api.library import KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions, IngestionService
from reality_check.application.ports import ArtifactParser, EmbeddingProvider, LinkInferenceProvider
from reality_check.application.query_service import QueryService
from reality_check.domain.enums import ArtifactKind
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository
from reality_check.infrastructure.parsers.domain_model_parser import DomainModelParser
from reality_check.infrastructure.parsers.loader import LocalFileReader
from reality_check.infrastructure.parsers.openapi_parser import OpenAPIParser
from reality_check.infrastructure.parsers.standard_vocab_parser import StandardVocabParser
from reality_check.infrastructure.parsers.ui_catalog_parser import UICatalogParser


def build_default_parsers() -> dict[ArtifactKind, ArtifactParser]:
    return {
        ArtifactKind.DOMAIN_MODEL: DomainModelParser(),
        ArtifactKind.STANDARD_VOCAB: StandardVocabParser(),
        ArtifactKind.OPENAPI: OpenAPIParser(),
        ArtifactKind.UI_CATALOG: UICatalogParser(),
    }


def build_ingestion_options(settings: ProviderSettings | None = None) -> IngestionOptions:
    """Lazily import local_llm adapters ONLY when embeddings or Stage 2 are explicitly enabled."""
    if settings is None or (not settings.enable_embeddings and not settings.enable_stage2):
        return IngestionOptions()

    from reality_check.infrastructure.local_llm.client import LocalLlmClient  # noqa: PLC0415
    from reality_check.infrastructure.local_llm.embedding_adapter import (  # noqa: PLC0415
        OpenAICompatibleEmbeddingAdapter,
    )
    from reality_check.infrastructure.local_llm.linking_adapter import (  # noqa: PLC0415
        OpenAICompatibleLinkInferenceAdapter,
    )

    embed_base = settings.embedding_url or settings.provider_url
    llm_base = settings.llm_url or settings.provider_url
    embedder: EmbeddingProvider | None = (
        OpenAICompatibleEmbeddingAdapter(
            LocalLlmClient(base_url=embed_base, timeout_seconds=settings.provider_timeout),
            model_name=settings.embedding_model,
        )
        if settings.enable_embeddings
        else None
    )
    linker: LinkInferenceProvider | None = (
        OpenAICompatibleLinkInferenceAdapter(
            LocalLlmClient(base_url=llm_base, timeout_seconds=settings.provider_timeout),
            model_name=settings.llm_model,
        )
        if settings.enable_stage2
        else None
    )
    return IngestionOptions(embedding_provider=embedder, link_inference_provider=linker)


class WiredKnowledgeGraphSession:
    """Owns the LadybugDB repository handle and exposes a wired KnowledgeGraphClient."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._repository = LadybugGraphRepository(db_path=db_path)
        self._ingestion_service = IngestionService(
            repository=self._repository,
            parsers=build_default_parsers(),
        )
        self._query_service = QueryService(repository=self._repository)
        self._client = KnowledgeGraphClient(
            ingestion_service=self._ingestion_service,
            query_service=self._query_service,
            source_reader=LocalFileReader(),
        )

    @property
    def client(self) -> KnowledgeGraphClient:
        return self._client

    def close(self) -> None:
        self._repository.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_val, exc_tb)
        self.close()


def create_knowledge_graph_session(db_path: str = ":memory:") -> WiredKnowledgeGraphSession:
    """Public composition root for downstream programmatic callers (and future MCP tools)."""
    return WiredKnowledgeGraphSession(db_path=db_path)
