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


type SessionRunner = Callable[
    [CliRunOptions, Callable[[KnowledgeGraphClient, IngestionOptions], IngestionReport]],
    IngestionReport,
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reality-check",
        description="Local knowledge graph ingestion CLI.",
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
    ingest.add_argument("--enable-embeddings", action="store_true", default=False)
    ingest.add_argument("--enable-stage2", action="store_true", default=False)
    ingest.add_argument("--provider-url", default="http://localhost:8080")
    ingest.add_argument("--embedding-url", default=None)
    ingest.add_argument("--llm-url", default=None)
    ingest.add_argument("--embedding-model", default="default")
    ingest.add_argument("--llm-model", default="default")
    ingest.add_argument("--provider-timeout", type=float, default=120.0)
    return parser


def parse_cli_args(argv: Sequence[str]) -> CliRunOptions:
    ns = build_parser().parse_args(list(argv))
    files: list[ArtifactFileSpec] = []
    files.extend(ArtifactFileSpec(ArtifactKind.STANDARD_VOCAB, p) for p in ns.standard_vocab)
    files.extend(ArtifactFileSpec(ArtifactKind.DOMAIN_MODEL, p) for p in ns.domain)
    files.extend(ArtifactFileSpec(ArtifactKind.OPENAPI, p) for p in ns.openapi)
    files.extend(ArtifactFileSpec(ArtifactKind.UI_CATALOG, p) for p in ns.ui_catalog)
    return CliRunOptions(
        db_path=str(ns.db),
        files=tuple(files),
        provider=ProviderSettings(
            enable_embeddings=bool(ns.enable_embeddings),
            enable_stage2=bool(ns.enable_stage2),
            provider_url=str(ns.provider_url),
            embedding_url=str(ns.embedding_url) if ns.embedding_url is not None else None,
            llm_url=str(ns.llm_url) if ns.llm_url is not None else None,
            embedding_model=str(ns.embedding_model),
            llm_model=str(ns.llm_model),
            provider_timeout=float(ns.provider_timeout),
        ),
    )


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
