"""Offline integration tests for `reality-check serve --db <path>` and ingest import isolation."""

import http.client
import json
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from reality_check.api.cli import (
    EXIT_RUNTIME_ERROR,
    EXIT_VALIDATION_ERROR,
    ServeRunOptions,
    parse_command_args,
)
from reality_check.application.ports import ValidatedBatch
from reality_check.cli_app import run_app
from reality_check.domain.nodes import DomainEntity, make_domain_entity_id
from reality_check.infrastructure.ladybug_graph import LadybugGraphRepository
from reality_check.wiring import create_graph_rag_server_session
from tests.unit.application.fakes import FakeAssessmentLlmProvider


def _create_db_with_entity(db_file: Path, entity_name: str) -> str:
    path_str = str(db_file)
    eid = make_domain_entity_id(entity_name)
    with LadybugGraphRepository(path_str) as repo:
        repo.apply_ingestion_batch(
            ValidatedBatch(
                nodes=(DomainEntity(eid, entity_name.lower(), entity_name, "Desc", "Core"),),
                edges=(),
            )
        )
    return path_str


def test_parse_serve_command_args_and_validation() -> None:
    parsed = parse_command_args(
        [
            "serve",
            "--db",
            "local.lbdb",
            "--host",
            "localhost",
            "--port",
            "9000",
            "--skills-dir",
            "./skills",
            "--mcp-config",
            "./mcp.json",
            "--provider-url",
            "http://127.0.0.1:8080",
            "--llm-model",
            "qwen-local",
            "--enable-embeddings",
            "--provider-timeout",
            "45",
        ]
    )
    assert isinstance(parsed, ServeRunOptions)
    assert parsed.db_path == "local.lbdb"
    assert parsed.host == "localhost"
    assert parsed.port == 9000
    assert parsed.skills_dir == "./skills"
    assert parsed.mcp_config == "./mcp.json"
    assert parsed.provider.llm_model == "qwen-local"
    assert parsed.provider.enable_embeddings is True
    assert parsed.provider.provider_timeout == 45.0


def test_serve_switches_between_distinct_local_databases(tmp_path: Path) -> None:
    db_one = _create_db_with_entity(tmp_path / "one.lbdb", "Product")
    db_two = _create_db_with_entity(tmp_path / "two.lbdb", "Invoice")

    for db_path, expected_label in ((db_one, "Product"), (db_two, "Invoice")):
        opts = ServeRunOptions(db_path=db_path, host="127.0.0.1", port=0)
        with create_graph_rag_server_session(
            opts, llm_provider=FakeAssessmentLlmProvider()
        ) as session:
            assert session.skills_loaded >= 1
            thread = threading.Thread(target=session.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", session.bound_port, timeout=5)
                try:
                    conn.request("GET", "/api/knowledge-graph")
                    resp = conn.getresponse()
                    assert resp.status == 200
                    payload = json.loads(resp.read().decode("utf-8"))
                    assert payload["summary"]["total_nodes"] == 1
                    assert payload["nodes"][0]["label"] == expected_label
                finally:
                    conn.close()
            finally:
                session.shutdown()
                thread.join(timeout=5)


def test_serve_cli_fails_fast_on_missing_corrupt_or_invalid_args(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Missing --db -> argparse exits 2
    assert run_app(["serve"]) == EXIT_VALIDATION_ERROR

    # Invalid port -> exit 2 + server_error log
    with caplog.at_level(logging.ERROR, logger="reality_check"):
        code_port = run_app(["serve", "--db", "x.lbdb", "--port", "70000"])
    assert code_port == EXIT_VALIDATION_ERROR
    assert any(
        "event=server_error" in rec.message and "error_code=VALIDATION_ERROR" in rec.message
        for rec in caplog.records
    )

    # Missing database file -> exit 3 + server_error log before bind
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="reality_check"):
        code_missing = run_app(["serve", "--db", str(tmp_path / "does_not_exist.lbdb")])
    assert code_missing == EXIT_RUNTIME_ERROR
    assert any(
        "event=server_error" in rec.message and "error_code=RUNTIME_ERROR" in rec.message
        for rec in caplog.records
    )

    # Corrupt file -> exit 3
    corrupt = tmp_path / "corrupt.lbdb"
    corrupt.write_text("garbage", encoding="utf-8")
    assert run_app(["serve", "--db", str(corrupt)]) == EXIT_RUNTIME_ERROR

    # Invalid provider URL with valid DB -> exit 2 and DB closed cleanly
    valid_db = _create_db_with_entity(tmp_path / "ok.lbdb", "Order")
    assert (
        run_app(["serve", "--db", valid_db, "--provider-url", "ftp://invalid"])
        == EXIT_VALIDATION_ERROR
    )

    # Unsupported stdio MCP config -> exit 2 before bind
    bad_mcp = tmp_path / "stdio_mcp.json"
    bad_mcp.write_text('{"mcpServers": {"bad": {"command": "npx"}}}', encoding="utf-8")
    assert run_app(["serve", "--db", valid_db, "--mcp-config", str(bad_mcp)]) == (
        EXIT_VALIDATION_ERROR
    )

    # Missing --skills-dir -> exit 3 before bind
    assert (
        run_app(["serve", "--db", valid_db, "--skills-dir", str(tmp_path / "no-skills")])
        == EXIT_RUNTIME_ERROR
    )


def test_ingest_cli_does_not_import_http_server_or_local_llm(tmp_path: Path) -> None:
    db_path = str(tmp_path / "iso.lbdb")
    script = (
        "import sys; "
        "from reality_check.cli_app import run_app; "
        f"code = run_app(['ingest', '--db', {db_path!r}, "
        "'--domain', 'examples/ecommerce/ingest/domain_model.yaml', "
        "'--standard-vocab', 'examples/ecommerce/ingest/schema_org_ecommerce.jsonld']); "
        "assert code == 0, code; "
        "assert 'http.server' not in sys.modules; "
        "assert 'reality_check.api.http_server' not in sys.modules; "
        "assert 'reality_check.api.websocket' not in sys.modules; "
        "assert 'reality_check.api.mcp_http' not in sys.modules; "
        "assert 'reality_check.infrastructure.mcp.http_client' not in sys.modules; "
        "assert 'reality_check.infrastructure.skills.filesystem_loader' not in sys.modules; "
        "assert 'reality_check.infrastructure.local_llm.assessment_adapter' not in sys.modules; "
        "assert 'reality_check.infrastructure.local_llm.chat_adapter' not in sys.modules; "
        "assert 'reality_check.infrastructure.local_llm.client' not in sys.modules"
    )
    proc = subprocess.run(  # noqa: S603 - controlled offline python invocation
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_quickstart_ecommerce_bundle_end_to_end_read_only_and_performance(tmp_path: Path) -> None:
    db_path = str(tmp_path / "ecommerce.lbdb")
    ingest_code = run_app(
        [
            "ingest",
            "--db",
            db_path,
            "--standard-vocab",
            "examples/ecommerce/ingest/schema_org_ecommerce.jsonld",
            "--domain",
            "examples/ecommerce/ingest/domain_model.yaml",
            "--openapi",
            "examples/ecommerce/ingest/orders_catalog_api.yaml",
            "--ui-catalog",
            "examples/ecommerce/ingest/ui_catalog.json",
        ]
    )
    assert ingest_code == 0

    opts = ServeRunOptions(db_path=db_path, host="127.0.0.1", port=0)
    with create_graph_rag_server_session(opts, llm_provider=FakeAssessmentLlmProvider()) as session:
        thread = threading.Thread(target=session.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", session.bound_port, timeout=5)
            try:
                t0 = time.perf_counter()
                conn.request("GET", "/api/knowledge-graph")
                kg_resp = conn.getresponse()
                elapsed = time.perf_counter() - t0
                assert kg_resp.status == 200
                assert elapsed < 1.0
                kg_before = json.loads(kg_resp.read().decode("utf-8"))
                assert kg_before["summary"]["total_nodes"] > 0
                assert kg_before["summary"]["total_edges"] > 0

                # RAG-enabled assessment resolves aliases against the real ecommerce sample bundle
                conn.request(
                    "POST",
                    "/api/requirement-assessment",
                    body=json.dumps(
                        {
                            "description": "Allow buyers to remove an item from their basket.",
                            "user_story": "As a buyer, remove items from my basket.",
                            "acceptance_criteria": [
                                "Given a basket with items, removing an item updates total."
                            ],
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                rag_resp = conn.getresponse()
                assert rag_resp.status == 200
                rag_body = json.loads(rag_resp.read().decode("utf-8"))
                assert rag_body["rag_enabled"] is True
                assert "entity:Cart" in rag_body["graph_evidence"]["node_ids"]
                assert "entity:Product" in rag_body["graph_evidence"]["node_ids"]

                # RAG-disabled baseline returns empty graph_evidence
                conn.request(
                    "POST",
                    "/api/requirement-assessment?use_rag=false",
                    body=json.dumps({"description": "Allow buyers to remove items."}).encode(
                        "utf-8"
                    ),
                    headers={"Content-Type": "application/json"},
                )
                base_resp = conn.getresponse()
                assert base_resp.status == 200
                base_body = json.loads(base_resp.read().decode("utf-8"))
                assert base_body["rag_enabled"] is False
                assert base_body["graph_evidence"] == {"node_ids": [], "edge_ids": []}

                # Verify zero mutations occurred across all requests
                conn.request("GET", "/api/knowledge-graph")
                kg_after_resp = conn.getresponse()
                assert kg_after_resp.status == 200
                assert json.loads(kg_after_resp.read().decode("utf-8")) == kg_before
            finally:
                conn.close()
        finally:
            session.shutdown()
            thread.join(timeout=5)
