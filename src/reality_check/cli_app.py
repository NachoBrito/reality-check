"""Top-level CLI entry point wiring logging, LadybugDB, parsers, and opt-in local LLM."""

import logging
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from reality_check.api.cli import CliRunOptions, run_cli
from reality_check.api.library import KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions
from reality_check.domain.report import IngestionReport
from reality_check.wiring import (
    build_ingestion_options,
    create_knowledge_graph_session,
)


def _configure_logging(stderr: TextIO | None = None) -> None:
    stream = stderr or sys.stderr
    logger = logging.getLogger("reality_check")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)


def _execute_in_session(
    opts: CliRunOptions,
    callback: Callable[[KnowledgeGraphClient, IngestionOptions], IngestionReport],
) -> IngestionReport:
    ingestion_options = build_ingestion_options(opts.provider)
    with create_knowledge_graph_session(db_path=opts.db_path) as session:
        return callback(session.client, ingestion_options)


def run_app(
    argv: Sequence[str],
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute the knowledge-graph CLI with clean LadybugDB session teardown."""
    _configure_logging(stderr)
    return run_cli(argv=argv, session_runner=_execute_in_session, stdout=stdout)


def main(argv: Sequence[str] | None = None) -> int:
    return run_app(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
