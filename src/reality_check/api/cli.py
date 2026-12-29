"""Thin argparse CLI adapter for deterministic knowledge-graph ingestion."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from reality_check.api.library import ArtifactFileSpec, IngestionRequest, KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions
from reality_check.domain.enums import ArtifactKind
from reality_check.domain.report import IngestionReport, ValidationIssue

EXIT_SUCCESS = 0
EXIT_VALIDATION_ERROR = 2
EXIT_RUNTIME_ERROR = 3

RUNTIME_ERROR_CODES: frozenset[str] = frozenset({"IO_ERROR", "PROVIDER_ERROR", "STORAGE_ERROR"})


@dataclass(frozen=True, slots=True)
class ProviderSettings:
    enable_embeddings: bool = False
    enable_stage2: bool = False
    provider_url: str = "http://localhost:8080"
    embedding_url: str | None = None
    llm_url: str | None = None
    embedding_model: str = "default"
    llm_model: str = "default"
    provider_timeout: float = 120.0


@dataclass(frozen=True, slots=True)
class CliRunOptions:
    db_path: str
    files: tuple[ArtifactFileSpec, ...]
    provider: ProviderSettings = ProviderSettings()


@dataclass(frozen=True, slots=True)
class ServeRunOptions:
    db_path: str
    host: str = "127.0.0.1"
    port: int = 8000
    provider: ProviderSettings = ProviderSettings()
    skills_dir: str | None = None
    mcp_config: str | None = None

    def __post_init__(self) -> None:
        if not self.db_path.strip():
            msg = "--db must not be empty"
            raise ValueError(msg)
        if not (0 <= self.port <= 65535):  # noqa: PLR2004 - TCP port range
            msg = f"--port must be between 0 and 65535 (got {self.port})"
            raise ValueError(msg)
        if self.provider.provider_timeout <= 0:
            msg = "--provider-timeout must be positive"
            raise ValueError(msg)
        if self.skills_dir is not None and not self.skills_dir.strip():
            msg = "--skills-dir must not be empty when provided"
            raise ValueError(msg)
        if self.mcp_config is not None and not self.mcp_config.strip():
            msg = "--mcp-config must not be empty when provided"
            raise ValueError(msg)


type ParsedCliCommand = CliRunOptions | ServeRunOptions


type SessionRunner = Callable[
    [CliRunOptions, Callable[[KnowledgeGraphClient, IngestionOptions], IngestionReport]],
    IngestionReport,
]


def _add_shared_provider_args(
    subparser: argparse.ArgumentParser,
    *,
    include_stage2: bool,
) -> None:
    subparser.add_argument("--enable-embeddings", action="store_true", default=False)
    if include_stage2:
        subparser.add_argument("--enable-stage2", action="store_true", default=False)
    subparser.add_argument("--provider-url", default="http://localhost:8080")
    subparser.add_argument("--embedding-url", default=None)
    subparser.add_argument("--llm-url", default=None)
    subparser.add_argument("--embedding-model", default="default")
    subparser.add_argument("--llm-model", default="default")
    subparser.add_argument("--provider-timeout", type=float, default=120.0)


def _extract_provider_settings(ns: argparse.Namespace) -> ProviderSettings:
    return ProviderSettings(
        enable_embeddings=bool(ns.enable_embeddings),
        enable_stage2=bool(getattr(ns, "enable_stage2", False)),
        provider_url=str(ns.provider_url),
        embedding_url=str(ns.embedding_url) if ns.embedding_url is not None else None,
        llm_url=str(ns.llm_url) if ns.llm_url is not None else None,
        embedding_model=str(ns.embedding_model),
        llm_model=str(ns.llm_model),
        provider_timeout=float(ns.provider_timeout),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reality-check",
        description="Local knowledge graph ingestion and GraphRAG assessment CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    ingest = subparsers.add_parser("ingest", help="Ingest heterogeneous artifacts into the graph.")
    ingest.add_argument("--db", required=True, help="Path to local LadybugDB database (.lbdb).")
    ingest.add_argument("--domain", action="append", default=[], help="Domain Model YAML/JSON.")
    ingest.add_argument("--openapi", action="append", default=[], help="OpenAPI 3.0/3.1 YAML/JSON.")
    ingest.add_argument("--ui-catalog", action="append", default=[], help="UI Catalog JSON/YAML.")
    ingest.add_argument(
        "--standard-vocab",
        action="append",
        default=[],
        help="Standard Vocabulary JSON/JSON-LD.",
    )
    _add_shared_provider_args(ingest, include_stage2=True)

    serve = subparsers.add_parser(
        "serve",
        help="Run the local read-only GraphRAG requirement assessment REST server.",
    )
    serve.add_argument("--db", required=True, help="Path to existing local database (.lbdb).")
    serve.add_argument("--host", default="127.0.0.1", help="HTTP server bind host.")
    serve.add_argument("--port", type=int, default=8000, help="HTTP server bind port.")
    serve.add_argument(
        "--skills-dir",
        default=None,
        help="Directory of Agent Skills (defaults to built-in package skills/).",
    )
    serve.add_argument(
        "--mcp-config",
        default=None,
        help="Optional JSON config file for external Streamable HTTP MCP servers.",
    )
    _add_shared_provider_args(serve, include_stage2=False)
    return parser


def parse_command_args(argv: Sequence[str]) -> ParsedCliCommand:
    ns = build_parser().parse_args(list(argv))
    provider = _extract_provider_settings(ns)
    if ns.command == "serve":
        return ServeRunOptions(
            db_path=str(ns.db),
            host=str(ns.host),
            port=int(ns.port),
            provider=provider,
            skills_dir=str(ns.skills_dir) if ns.skills_dir is not None else None,
            mcp_config=str(ns.mcp_config) if ns.mcp_config is not None else None,
        )
    files: list[ArtifactFileSpec] = []
    files.extend(ArtifactFileSpec(ArtifactKind.STANDARD_VOCAB, p) for p in ns.standard_vocab)
    files.extend(ArtifactFileSpec(ArtifactKind.DOMAIN_MODEL, p) for p in ns.domain)
    files.extend(ArtifactFileSpec(ArtifactKind.OPENAPI, p) for p in ns.openapi)
    files.extend(ArtifactFileSpec(ArtifactKind.UI_CATALOG, p) for p in ns.ui_catalog)
    return CliRunOptions(
        db_path=str(ns.db),
        files=tuple(files),
        provider=provider,
    )


def parse_cli_args(argv: Sequence[str]) -> CliRunOptions:
    parsed = parse_command_args(argv)
    if not isinstance(parsed, CliRunOptions):
        msg = "Expected 'ingest' command arguments."
        raise TypeError(msg)
    return parsed


def report_to_dict(report: IngestionReport) -> dict[str, object]:
    return {
        "schema_version": report.schema_version,
        "run_id": report.run_id,
        "status": report.status,
        "duration_ms": report.duration_ms,
        "sources": [{"kind": s.kind.value, "path": s.path} for s in report.sources],
        "nodes": {
            "total_created": report.nodes.total_created,
            "total_updated": report.nodes.total_updated,
            "total_unchanged": report.nodes.total_unchanged,
            "by_type": {
                nt.value: {
                    "created": counts.created,
                    "updated": counts.updated,
                    "unchanged": counts.unchanged,
                }
                for nt, counts in report.nodes.by_type
            },
        },
        "edges": {
            "total_created": report.edges.total_created,
            "total_updated": report.edges.total_updated,
            "total_unchanged": report.edges.total_unchanged,
            "verified_created": report.edges.verified_created,
            "verified_updated": report.edges.verified_updated,
            "inferred_created": report.edges.inferred_created,
            "inferred_updated": report.edges.inferred_updated,
            "by_type": {
                et.value: {
                    "created": counts.created,
                    "updated": counts.updated,
                    "unchanged": counts.unchanged,
                }
                for et, counts in report.edges.by_type
            },
        },
        "embeddings": {
            "enabled": report.embeddings.enabled,
            "generated": report.embeddings.generated,
        },
        "deprecated_endpoints": [
            {
                "node_id": dep.node_id,
                "service_name": dep.service_name,
                "operation_id": dep.operation_id,
            }
            for dep in report.deprecated_endpoints
        ],
        "unmapped": {
            "domain_entities": list(report.unmapped.domain_entities),
            "endpoints": list(report.unmapped.endpoints),
            "schema_dtos": list(report.unmapped.schema_dtos),
            "schema_properties": list(report.unmapped.schema_properties),
            "ui_components": list(report.unmapped.ui_components),
        },
        "inferred_links_pending_review": [
            {
                "edge_id": link.edge_id,
                "edge_type": link.edge_type.value,
                "source_id": link.source_id,
                "target_id": link.target_id,
                "confidence": link.confidence,
                "verified": link.verified,
            }
            for link in report.inferred_links_pending_review
        ],
        "warnings": [_issue_to_dict(w) for w in report.warnings],
        "errors": [_issue_to_dict(e) for e in report.errors],
    }


def _issue_to_dict(issue: ValidationIssue) -> dict[str, str]:
    return {
        "code": issue.code,
        "file": issue.file,
        "location": issue.location,
        "message": issue.message,
    }


def determine_exit_code(report: IngestionReport) -> int:
    if report.status == "success":
        return EXIT_SUCCESS
    if any(err.code in RUNTIME_ERROR_CODES for err in report.errors):
        return EXIT_RUNTIME_ERROR
    return EXIT_VALIDATION_ERROR


def run_cli(
    argv: Sequence[str],
    session_runner: SessionRunner,
    stdout: TextIO | None = None,
) -> int:
    out_stream = stdout or sys.stdout
    try:
        cli_opts = parse_cli_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_VALIDATION_ERROR

    report = session_runner(
        cli_opts,
        lambda client, opts: client.ingest(IngestionRequest(files=cli_opts.files, options=opts)),
    )
    out_stream.write(json.dumps(report_to_dict(report), indent=2, sort_keys=False) + "\n")
    return determine_exit_code(report)
