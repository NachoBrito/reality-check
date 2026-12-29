"""Top-level composition root wiring concrete infrastructure into application and API."""

from types import TracebackType
from typing import TYPE_CHECKING, Self

from reality_check.api.cli import ProviderSettings, ServeRunOptions
from reality_check.api.library import KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions, IngestionService
from reality_check.application.ports import (
    ArtifactParser,
    EmbeddingProvider,
    LinkInferenceProvider,
    RequirementAssessmentLlmProvider,
)

if TYPE_CHECKING:
    from http.server import ThreadingHTTPServer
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


class WiredGraphRagServerSession:
    """Owns a read-only LadybugDB handle and bound stdlib ThreadingHTTPServer."""

    def __init__(
        self,
        repository: LadybugGraphRepository,
        server: ThreadingHTTPServer,
    ) -> None:
        self._repository = repository
        self._server = server

    @property
    def bound_port(self) -> int:
        return int(self._server.server_address[1])

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def shutdown(self) -> None:
        self._server.shutdown()

    def close(self) -> None:
        self._server.server_close()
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


def create_graph_rag_server_session(
    opts: ServeRunOptions,
    *,
    llm_provider: RequirementAssessmentLlmProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> WiredGraphRagServerSession:
    """Lazily wire read-only LadybugDB, LLM/embedding adapters, and HTTP server."""
    from reality_check.api.http_server import (  # noqa: PLC0415
        GraphRagHttpApplication,
        create_http_server,
    )
    from reality_check.application.assessment_service import (  # noqa: PLC0415
        KnowledgeGraphSnapshotService,
        RequirementAssessmentService,
    )
    from reality_check.infrastructure.local_llm.assessment_adapter import (  # noqa: PLC0415
        OpenAICompatibleAssessmentAdapter,
    )
    from reality_check.infrastructure.local_llm.client import LocalLlmClient  # noqa: PLC0415
    from reality_check.infrastructure.local_llm.embedding_adapter import (  # noqa: PLC0415
        OpenAICompatibleEmbeddingAdapter,
    )

    repository = LadybugGraphRepository(db_path=opts.db_path, read_only=True)
    try:
        llm = llm_provider
        if llm is None:
            llm_base = opts.provider.llm_url or opts.provider.provider_url
            llm = OpenAICompatibleAssessmentAdapter(
                LocalLlmClient(
                    base_url=llm_base,
                    timeout_seconds=opts.provider.provider_timeout,
                ),
                model_name=opts.provider.llm_model,
            )

        embedder = embedding_provider
        if embedder is None and opts.provider.enable_embeddings:
            embed_base = opts.provider.embedding_url or opts.provider.provider_url
            embedder = OpenAICompatibleEmbeddingAdapter(
                LocalLlmClient(
                    base_url=embed_base,
                    timeout_seconds=opts.provider.provider_timeout,
                ),
                model_name=opts.provider.embedding_model,
            )

        snapshot_service = KnowledgeGraphSnapshotService(repository=repository)
        assessment_service = RequirementAssessmentService(
            repository=repository,
            llm_provider=llm,
            embedding_provider=embedder,
        )
        app = GraphRagHttpApplication(
            snapshot_service=snapshot_service,
            assessment_service=assessment_service,
        )
        server = create_http_server(opts.host, opts.port, app)
    except Exception:
        repository.close()
        raise
    return WiredGraphRagServerSession(repository=repository, server=server)
