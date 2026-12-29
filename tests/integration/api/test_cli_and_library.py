"""Offline unit tests for thin CLI adapter and KnowledgeGraphClient facade."""

import io
import json

from reality_check.api.cli import (
    EXIT_RUNTIME_ERROR,
    EXIT_SUCCESS,
    EXIT_VALIDATION_ERROR,
    parse_cli_args,
    run_cli,
)
from reality_check.api.library import ArtifactFileSpec, IngestionRequest, KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions, IngestionService
from reality_check.application.ports import ParseOutcome
from reality_check.application.query_service import QueryService
from reality_check.domain.enums import ArtifactKind
from reality_check.domain.nodes import DomainEntity, make_domain_entity_id
from reality_check.domain.validation import PendingNode
from tests.unit.application.fakes import FakeArtifactParser, InMemoryKnowledgeGraphRepository


class _FakeSourceReader:
    def __init__(self, files: dict[str, str]) -> None:
        self._files = files

    def read_text(self, path: str) -> str:
        if path not in self._files:
            msg = f"missing {path}"
            raise FileNotFoundError(msg)
        return self._files[path]


def _make_client(files: dict[str, str]) -> KnowledgeGraphClient:
    repo = InMemoryKnowledgeGraphRepository()
    pid = make_domain_entity_id("Product")
    outcome = ParseOutcome(
        nodes=(PendingNode(DomainEntity(pid, pid, "Product", "Item", "Catalog"), "d.yaml", "e[0]"),)
    )
    ingestion = IngestionService(
        repo, {ArtifactKind.DOMAIN_MODEL: FakeArtifactParser(ArtifactKind.DOMAIN_MODEL, outcome)}
    )
    return KnowledgeGraphClient(ingestion, QueryService(repo), _FakeSourceReader(files))


def test_parse_cli_args_collects_repeatable_sources_and_flags() -> None:
    opts = parse_cli_args(
        [
            "ingest",
            "--db",
            "graph.lbdb",
            "--domain",
            "a.yaml",
            "--domain",
            "b.yaml",
            "--enable-embeddings",
            "--enable-stage2",
            "--provider-url",
            "http://127.0.0.1:8080",
            "--embedding-url",
            "http://127.0.0.1:8081",
            "--llm-url",
            "http://127.0.0.1:8082",
        ]
    )
    assert opts.db_path == "graph.lbdb"
    assert len(opts.files) == 2
    assert opts.provider.enable_embeddings is True
    assert opts.provider.enable_stage2 is True
    assert opts.provider.provider_url == "http://127.0.0.1:8080"
    assert opts.provider.embedding_url == "http://127.0.0.1:8081"
    assert opts.provider.llm_url == "http://127.0.0.1:8082"
    assert opts.provider.provider_timeout == 120.0

    custom_timeout = parse_cli_args(["ingest", "--db", "graph.lbdb", "--provider-timeout", "240"])
    assert custom_timeout.provider.provider_timeout == 240.0
    custom_timeout = parse_cli_args(
        ["ingest", "--db", "graph.lbdb", "--provider-timeout", "240"]
    )
    assert custom_timeout.provider.provider_timeout == 240.0


def test_run_cli_emits_json_and_deterministic_exit_codes() -> None:
    client = _make_client({"d.yaml": "entities: []"})
    buf = io.StringIO()
    code = run_cli(
        ["ingest", "--db", ":memory:", "--domain", "d.yaml"],
        session_runner=lambda _opts, cb: cb(client, IngestionOptions()),
        stdout=buf,
    )
    assert code == EXIT_SUCCESS
    payload = json.loads(buf.getvalue())
    assert payload["schema_version"] == "1.0"
    assert payload["status"] == "success"
    assert payload["nodes"]["total_created"] == 1

    # Missing file -> IO_ERROR -> exit code 3
    err_buf = io.StringIO()
    io_code = run_cli(
        ["ingest", "--db", ":memory:", "--domain", "missing.yaml"],
        session_runner=lambda _opts, cb: cb(client, IngestionOptions()),
        stdout=err_buf,
    )
    assert io_code == EXIT_RUNTIME_ERROR
    assert json.loads(err_buf.getvalue())["errors"][0]["code"] == "IO_ERROR"

    # No sources -> validation error -> exit code 2
    val_buf = io.StringIO()
    val_code = run_cli(
        ["ingest", "--db", ":memory:"],
        session_runner=lambda _opts, cb: cb(client, IngestionOptions()),
        stdout=val_buf,
    )
    assert val_code == EXIT_VALIDATION_ERROR

    # Missing required --db flag -> argparse exits with 2
    assert run_cli(["ingest"], session_runner=lambda _opts, cb: cb(client, IngestionOptions())) == 2


def test_client_query_methods_delegate_cleanly() -> None:
    client = _make_client({"d.yaml": "ok"})
    report = client.ingest(
        IngestionRequest((ArtifactFileSpec(ArtifactKind.DOMAIN_MODEL, "d.yaml"),))
    )
    assert report.status == "success"
    assert client.get_node("entity:Product") is not None
    assert client.resolve_term_alias("sku") == ()
