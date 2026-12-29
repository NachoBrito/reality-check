"""Top-level CLI entry point wiring logging, LadybugDB, parsers, HTTP server, and local LLM."""

import logging
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from reality_check.api.cli import (
    EXIT_RUNTIME_ERROR,
    EXIT_SUCCESS,
    EXIT_VALIDATION_ERROR,
    CliRunOptions,
    ServeRunOptions,
    parse_command_args,
    run_cli,
)
from reality_check.api.library import KnowledgeGraphClient
from reality_check.application.ingestion_service import IngestionOptions
from reality_check.domain.report import IngestionReport
from reality_check.wiring import (
    build_ingestion_options,
    create_graph_rag_server_session,
    create_knowledge_graph_session,
)

_LOGGER = logging.getLogger("reality_check")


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


def _run_serve(opts: ServeRunOptions) -> int:
    try:
        with create_graph_rag_server_session(opts) as session:
            _LOGGER.info(
                "event=server_started db_path=%s host=%s port=%d llm_model=%s "
                "embeddings_enabled=%s skills_loaded=%d mcp_servers=%d",
                opts.db_path,
                opts.host,
                session.bound_port,
                opts.provider.llm_model,
                opts.provider.enable_embeddings,
                session.skills_loaded,
                session.mcp_servers,
            )
            try:
                session.serve_forever()
            except KeyboardInterrupt:
                return EXIT_SUCCESS
            return EXIT_SUCCESS
    except ValueError, TypeError:
        _LOGGER.exception("event=server_error error_code=VALIDATION_ERROR")
        return EXIT_VALIDATION_ERROR
    except FileNotFoundError, OSError, RuntimeError:
        _LOGGER.exception("event=server_error error_code=RUNTIME_ERROR")
        return EXIT_RUNTIME_ERROR


def run_app(
    argv: Sequence[str],
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute the knowledge-graph ingestion or GraphRAG web server CLI."""
    _configure_logging(stderr)
    try:
        parsed = parse_command_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_VALIDATION_ERROR
    except ValueError:
        _LOGGER.exception("event=server_error error_code=VALIDATION_ERROR")
        return EXIT_VALIDATION_ERROR

    if isinstance(parsed, ServeRunOptions):
        return _run_serve(parsed)
    return run_cli(argv=argv, session_runner=_execute_in_session, stdout=stdout)


def main(argv: Sequence[str] | None = None) -> int:
    return run_app(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
