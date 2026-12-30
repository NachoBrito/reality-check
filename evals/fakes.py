"""Deterministic in-memory Knowledge Graph MCP fake client for domain-explorer evaluations."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from reality_check.application.ingestion_service import IngestionService
from reality_check.application.mcp_graph_service import KnowledgeGraphMcpService
from reality_check.application.ports import ArtifactSource
from reality_check.domain.edges import CandidateLink
from reality_check.domain.enums import ArtifactKind, EdgeType
from reality_check.domain.mcp import BUILTIN_KG_SERVER_ID, McpToolCallResult, McpToolDefinition
from reality_check.domain.report import IngestionReport
from reality_check.domain.snapshot import GraphSnapshotSummary
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository
from reality_check.wiring import build_default_parsers

DEFAULT_FIXTURES_DIR: Path = (
    Path(__file__).resolve().parent.parent / "examples" / "ecommerce" / "ingest"
)
INFERRED_PROMO_SOURCE_ID = "ui:@acme/ui/marketing/PromoBanner:PromoBanner"
INFERRED_PROMO_TARGET_ID = "entity:Product"
INFERRED_PROMO_CONFIDENCE = 0.5


def _load_source(fixtures_dir: Path, filename: str, kind: ArtifactKind) -> ArtifactSource:
    file_path = fixtures_dir / filename
    return ArtifactSource(
        kind=kind,
        source_path=str(file_path),
        raw_text=file_path.read_text(encoding="utf-8"),
    )


def _require_ingestion_success(report: IngestionReport, label: str) -> None:
    if report.status != "success":
        msg = f"{label} fixture ingestion failed: {report.errors}"
        raise RuntimeError(msg)


def build_ecommerce_fixture_repository(
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> LadybugGraphRepository:
    """Build the deterministic in-memory ecommerce graph for domain-explorer evaluations."""
    repository = LadybugGraphRepository(db_path=":memory:")
    try:
        ingestion = IngestionService(repository=repository, parsers=build_default_parsers())
        initial_report = ingestion.ingest(
            (
                _load_source(
                    fixtures_dir,
                    "schema_org_ecommerce.jsonld",
                    ArtifactKind.STANDARD_VOCAB,
                ),
                _load_source(fixtures_dir, "domain_model.yaml", ArtifactKind.DOMAIN_MODEL),
                _load_source(fixtures_dir, "orders_catalog_api.yaml", ArtifactKind.OPENAPI),
                _load_source(fixtures_dir, "ui_catalog.json", ArtifactKind.UI_CATALOG),
            )
        )
        _require_ingestion_success(initial_report, "Initial")

        v2_report = ingestion.ingest(
            (_load_source(fixtures_dir, "orders_catalog_api_v2.yaml", ArtifactKind.OPENAPI),)
        )
        _require_ingestion_success(v2_report, "OpenAPI v2")

        inferred_edge = CandidateLink(
            edge_type=EdgeType.RENDERS,
            source_id=INFERRED_PROMO_SOURCE_ID,
            target_id=INFERRED_PROMO_TARGET_ID,
            confidence=INFERRED_PROMO_CONFIDENCE,
        ).to_unverified_edge()
        repository.apply_inferred_links((inferred_edge,))
    except Exception:
        repository.close()
        raise
    return repository


@dataclass
class FakeKnowledgeGraphMcpClient:
    """Deterministic McpServerClient backed by the in-memory ecommerce fixture graph."""

    fail_mode: str | None = None
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR
    call_log: list[dict[str, Any]] = field(default_factory=list)
    _repository: LadybugGraphRepository | None = field(default=None, init=False, repr=False)
    _service: KnowledgeGraphMcpService | None = field(default=None, init=False, repr=False)

    def _ensure_service(self) -> KnowledgeGraphMcpService:
        if self._service is None:
            self._repository = build_ecommerce_fixture_repository(self.fixtures_dir)
            self._service = KnowledgeGraphMcpService(repository=self._repository)
        return self._service

    def _check_faults(self) -> None:
        if self.fail_mode == "service_outage":
            msg = "Simulated knowledge graph service outage."
            raise RuntimeError(msg)

    @property
    def server_id(self) -> str:
        """Return the built-in knowledge graph MCP server identifier."""
        return BUILTIN_KG_SERVER_ID

    def list_tools(self) -> tuple[McpToolDefinition, ...]:
        """Return all built-in Knowledge Graph MCP tool definitions."""
        return self._ensure_service().list_tools()

    def call_tool(
        self,
        tool_name: str,
        arguments_json: str,
        *,
        call_id: str,
        timeout_seconds: float,
    ) -> McpToolCallResult:
        """Execute one deterministic knowledge graph tool call or inject a configured fault."""
        _ = timeout_seconds
        self.call_log.append(
            {
                "tool_name": tool_name,
                "arguments_json": arguments_json,
                "call_id": call_id,
                "fail_mode": self.fail_mode,
            }
        )
        self._check_faults()
        return self._ensure_service().call_tool(tool_name, arguments_json, call_id=call_id)

    def get_overview(self) -> GraphSnapshotSummary:
        """Return the fixture graph summary for offline verification."""
        self._check_faults()
        return self._ensure_service().get_overview()

    def close(self) -> None:
        """Release the underlying in-memory LadybugDB repository handle."""
        if self._repository is not None:
            self._repository.close()
            self._repository = None
            self._service = None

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


FakeDomainClient = FakeKnowledgeGraphMcpClient
