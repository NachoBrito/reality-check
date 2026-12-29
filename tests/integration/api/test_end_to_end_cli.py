"""End-to-end offline CLI & programmatic session integration tests."""

import io
import json
import subprocess
import sys
import time
from pathlib import Path

from reality_check.api.library import ArtifactFileSpec, IngestionRequest
from reality_check.application.ingestion_service import IngestionOptions
from reality_check.cli_app import run_app
from reality_check.domain.enums import ArtifactKind, EdgeType, LifecycleStatus, NodeType
from reality_check.domain.nodes import Endpoint
from reality_check.domain.query import HybridQuery
from reality_check.wiring import create_knowledge_graph_session
from tests.unit.application.fakes import FakeEmbeddingProvider

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES_DIR = REPO_ROOT / "examples" / "ecommerce" / "ingest"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "ecommerce"


def _full_bundle_args(db_path: str) -> list[str]:
    return [
        "ingest",
        "--db",
        db_path,
        "--standard-vocab",
        str(EXAMPLES_DIR / "schema_org_ecommerce.jsonld"),
        "--domain",
        str(EXAMPLES_DIR / "domain_model.yaml"),
        "--openapi",
        str(EXAMPLES_DIR / "orders_catalog_api.yaml"),
        "--ui-catalog",
        str(EXAMPLES_DIR / "ui_catalog.json"),
    ]


def test_end_to_end_cli_bundle_idempotency_and_deprecation(tmp_path: Path) -> None:
    db_path = str(tmp_path / "ecommerce.lbdb")
    base_args = _full_bundle_args(db_path)

    out1, err1 = io.StringIO(), io.StringIO()
    started = time.perf_counter()
    code1 = run_app(base_args, stdout=out1, stderr=err1)
    assert code1 == 0
    assert (time.perf_counter() - started) < 5.0
    report1 = json.loads(out1.getvalue())
    assert report1["schema_version"] == "1.0"
    assert report1["status"] == "success"
    assert report1["embeddings"] == {"enabled": False, "generated": 0}
    assert len(report1["nodes"]["by_type"]) == 10
    assert report1["edges"]["verified_created"] > 0
    assert "endpoint:Commerce Core API:getHealth" in report1["unmapped"]["endpoints"]
    assert "ui:@acme/ui/marketing/PromoBanner:PromoBanner" in report1["unmapped"]["ui_components"]

    # Idempotent re-run -> 0 created, 0 updated
    out2 = io.StringIO()
    assert run_app(base_args, stdout=out2, stderr=io.StringIO()) == 0
    report2 = json.loads(out2.getvalue())
    assert report2["nodes"]["total_created"] == 0
    assert report2["nodes"]["total_updated"] == 0
    assert report2["nodes"]["total_unchanged"] == report1["nodes"]["total_created"]
    assert report2["edges"]["total_created"] == 0
    assert report2["edges"]["total_updated"] == 0

    # Incremental v2 OpenAPI update -> deprecates cancelOrderLegacy
    out3 = io.StringIO()
    assert (
        run_app(
            [
                "ingest",
                "--db",
                db_path,
                "--openapi",
                str(EXAMPLES_DIR / "orders_catalog_api_v2.yaml"),
            ],
            stdout=out3,
            stderr=io.StringIO(),
        )
        == 0
    )
    report3 = json.loads(out3.getvalue())
    assert [d["operation_id"] for d in report3["deprecated_endpoints"]] == ["cancelOrderLegacy"]
    with create_knowledge_graph_session(db_path) as session:
        legacy = session.client.get_node("endpoint:Commerce Core API:cancelOrderLegacy")
        assert isinstance(legacy, Endpoint)
        assert legacy.status is LifecycleStatus.DEPRECATED
        aliases = session.client.resolve_term_alias("basket", context="PRD")
        assert len(aliases) == 1
        assert aliases[0].entity.canonical_name == "Cart"

    # Re-activating cancelOrderLegacy when v1 reappears
    assert (
        run_app(
            [
                "ingest",
                "--db",
                db_path,
                "--openapi",
                str(EXAMPLES_DIR / "orders_catalog_api.yaml"),
            ],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    with create_knowledge_graph_session(db_path) as session:
        restored = session.client.get_node("endpoint:Commerce Core API:cancelOrderLegacy")
        assert isinstance(restored, Endpoint)
        assert restored.status is LifecycleStatus.ACTIVE


def test_end_to_end_cli_fail_fast_negative_fixtures_leave_graph_unchanged(tmp_path: Path) -> None:
    db_path = str(tmp_path / "fail_fast.lbdb")
    assert run_app(_full_bundle_args(db_path), stdout=io.StringIO(), stderr=io.StringIO()) == 0

    negative_cases = [
        ("--domain", FIXTURES_DIR / "malformed_syntax.yaml"),
        ("--domain", FIXTURES_DIR / "duplicate_entity.yaml"),
        ("--openapi", FIXTURES_DIR / "invalid_unresolved_ref.yaml"),
        ("--ui-catalog", FIXTURES_DIR / "invalid_ui_missing_fields.json"),
    ]
    for flag, fixture in negative_cases:
        out_bad = io.StringIO()
        code_bad = run_app(
            ["ingest", "--db", db_path, flag, str(fixture)],
            stdout=out_bad,
            stderr=io.StringIO(),
        )
        assert code_bad == 2
        bad_report = json.loads(out_bad.getvalue())
        assert bad_report["status"] == "failed"
        assert bad_report["nodes"]["total_created"] == 0
        assert bad_report["edges"]["total_created"] == 0
        assert len(bad_report["errors"]) >= 1


def test_cli_offline_startup_does_not_import_local_llm_modules(tmp_path: Path) -> None:
    db_path = str(tmp_path / "isolation.lbdb")
    script = (
        "import io, sys; "
        "from reality_check.cli_app import run_app; "
        f"code = run_app(['ingest', '--db', {db_path!r}, "
        f"'--standard-vocab', {str(EXAMPLES_DIR / 'schema_org_ecommerce.jsonld')!r}, "
        f"'--domain', {str(EXAMPLES_DIR / 'domain_model.yaml')!r}], "
        "stdout=io.StringIO(), stderr=io.StringIO()); "
        "assert code == 0; "
        "loaded = [m for m in sys.modules if 'local_llm' in m]; "
        "assert not loaded, f'Unexpected local_llm import: {loaded}'"
    )
    proc = subprocess.run(  # noqa: S603 - fixed sys.executable startup isolation check
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_programmatic_session_hybrid_retrieval_with_embeddings(tmp_path: Path) -> None:
    db_path = str(tmp_path / "hybrid.lbdb")
    with create_knowledge_graph_session(db_path) as session:
        report = session.client.ingest(
            IngestionRequest(
                files=(
                    ArtifactFileSpec(
                        ArtifactKind.STANDARD_VOCAB,
                        str(EXAMPLES_DIR / "schema_org_ecommerce.jsonld"),
                    ),
                    ArtifactFileSpec(
                        ArtifactKind.DOMAIN_MODEL, str(EXAMPLES_DIR / "domain_model.yaml")
                    ),
                ),
                options=IngestionOptions(embedding_provider=FakeEmbeddingProvider()),
            )
        )
        assert report.status == "success"
        assert report.embeddings.enabled is True
        assert report.embeddings.generated > 0

        res = session.client.hybrid_retrieve(
            HybridQuery(
                query_vector=(10.0, 1.0, 0.5),
                seed_node_types=(NodeType.DOMAIN_ENTITY,),
                top_k=2,
                max_hops=1,
                edge_types=(EdgeType.HAS_ATTRIBUTE, EdgeType.REFERS_TO),
            )
        )
        assert len(res.seed_matches) == 2
        assert len(res.evidence_node_ids) >= 2
        assert len(res.evidence_edge_ids) >= 1
