# CLI Contract: `reality-check serve`

**Feature**: `002-graph-rag-harness` | **Spec**: [spec.md](../spec.md)

## Command Synopsis

```bash
reality-check serve --db <PATH> [OPTIONS]
```

## Arguments & Defaults

| Flag | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `--db` | `str` | **Yes** | — | Filesystem path to an existing, initialized local knowledge graph database (`.lbdb`). |
| `--host` | `str` | No | `127.0.0.1` | Bind host address for the HTTP server. |
| `--port` | `int` | No | `8000` | Bind TCP port (`0`–`65535`; `0` selects an ephemeral port). |
| `--provider-url` | `str` | No | `http://localhost:8080` | Base URL for OpenAI-compatible language model (and default embedding) server. |
| `--llm-url` | `str` | No | `None` (uses `--provider-url`) | Override base URL for `/v1/chat/completions`. |
| `--embedding-url` | `str` | No | `None` (uses `--provider-url`) | Override base URL for `/v1/embeddings` (used only when `--enable-embeddings` is set). |
| `--llm-model` | `str` | No | `default` | Model identifier sent to `/v1/chat/completions`. |
| `--embedding-model` | `str` | No | `default` | Model identifier sent to `/v1/embeddings`. |
| `--enable-embeddings` | flag | No | `False` | Enable optional vector similarity seed matching alongside deterministic lexical/alias matching when the graph has stored embeddings. |
| `--provider-timeout` | `float` | No | `120.0` | Timeout in seconds for language model and embedding HTTP calls (must be `> 0`). |

## Startup Validation & Fail-Fast Behavior

Before binding any TCP socket:
1. Validate CLI arguments (`--db` provided and non-empty, `0 <= --port <= 65535`, `--provider-timeout > 0`, valid `http(s)://` provider URLs).
2. Verify `--db` points to an existing readable filesystem path (rejecting `:memory:`, directories where a database file is expected if invalid, or missing paths).
3. Open LadybugDB in strictly read-only mode (`read_only=True`) and verify `KgMeta.schema_version` matches the expected schema version (`"1"`).
4. On any validation or database startup failure:
   - Log a structured error event to `stderr` naming the exact path and failure reason.
   - Exit immediately with a non-zero exit code (`2` for CLI/validation errors, `3` for database/runtime errors) without binding a port.

## Exit Codes

| Code | Constant | Meaning |
| --- | --- | --- |
| `0` | `EXIT_SUCCESS` | Server ran and shut down cleanly (e.g., `KeyboardInterrupt` / `SIGTERM`). |
| `2` | `EXIT_VALIDATION_ERROR` | Invalid CLI flags, missing `--db`, invalid port/timeout/URL. |
| `3` | `EXIT_RUNTIME_ERROR` | Missing, unreadable, corrupted, or uninitialized `--db` database, or socket bind error. |

## Structured Observability (`stderr`)

All diagnostic logs emit via stdlib `logging.getLogger("reality_check")` to `stderr`:
- **Startup event**: `event=server_started db_path=... host=... port=... llm_model=... embeddings_enabled=...`
- **Per-request event**: `event=http_request request_id=... method=... path=... use_rag=... evidence_nodes=... evidence_edges=... status=... duration_ms=...`
- **Startup/runtime error event**: `event=server_error error_code=... detail=...`

## Startup Isolation (Constitution Principle 6)

Running `reality-check ingest ...` MUST NOT import `reality_check.api.http_server` or `reality_check.infrastructure.local_llm.*` (unless `--enable-embeddings` or `--enable-stage2` is passed).
