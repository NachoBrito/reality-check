# Bug Assessment: Browser WebSocket Handshake Rejected Due to Incorrect RFC 6455 GUID

- **Slug**: websocket-handshake-error
- **Created**: 2026-12-29
- **Source**: pasted text
- **Verdict**: valid
- **Severity**: high

## Report (verbatim or summarized)

> When I run the web server I see a "websocket connection error" in the html ui, and this in the console:
>
> ```text
> nacho@nachobrito:~/github/reality-check$ uv run reality-check serve --db ./database/reality-check.lbdb --host 127.0.0.1 --port 8000 --provider-url http://localhost:8080 --llm-model defaultlt
> INFO reality_check event=server_started db_path=./database/reality-check.lbdb host=127.0.0.1 port=8000 llm_model=defaultlt embeddings_enabled=False skills_loaded=1 mcp_servers=1
> INFO reality_check event=http_request request_id=req-ecd8bc7d-976b-4216-94db-8945c752a984 method=GET path=/js/chunk-vendors.dd88c9cf.js use_rag=n/a evidence_nodes=0 evidence_edges=0 status=404 duration_ms=0
> INFO reality_check event=http_request request_id=req-a805f84f-e535-4090-b3b0-11a1a8e1e55c method=GET path=/ use_rag=n/a evidence_nodes=0 evidence_edges=0 status=200 duration_ms=0
> INFO reality_check event=ws_connected session_id=ws-21dc96de-4425-4092-9fcb-da842beb5be9
> INFO reality_check event=ws_disconnected session_id=ws-21dc96de-4425-4092-9fcb-da842beb5be9
> INFO reality_check event=http_request request_id=req-2779c72a-92ff-487f-9798-c7d714e694bb method=GET path=/favicon.ico use_rag=n/a evidence_nodes=0 evidence_edges=0 status=404 duration_ms=0
> INFO reality_check event=http_request request_id=req-f523dd76-6b1d-48ef-8678-5af396d4c162 method=GET path=/ use_rag=n/a evidence_nodes=0 evidence_edges=0 status=200 duration_ms=0
> INFO reality_check event=http_request request_id=req-cc475475-e527-49aa-85fc-29436789cde9 method=GET path=/favicon.ico use_rag=n/a evidence_nodes=0 evidence_edges=0 status=404 duration_ms=0
> INFO reality_check event=ws_connected session_id=ws-e3855e6b-71db-4a0f-aeaf-83e45adc9813
> INFO reality_check event=ws_disconnected session_id=ws-e3855e6b-71db-4a0f-aeaf-83e45adc9813
> INFO reality_check event=ws_connected session_id=ws-57399ad5-a1ff-4c55-bf88-7a74852b9cff
> INFO reality_check event=ws_disconnected session_id=ws-57399ad5-a1ff-4c55-bf88-7a74852b9cff
> ```

## Symptom

When opening the basic HTML chat interface (`GET /`) in a real web browser, the browser attempts to open a WebSocket connection to `ws://127.0.0.1:8000/api/ws/chat`, immediately fires the `error` and `close` events (`"WebSocket connection error."` in the UI banner, status badge `Disconnected`), and the server logs `event=ws_connected` immediately followed by `event=ws_disconnected`. Expected behavior is that the browser accepts the `101 Switching Protocols` handshake, transitions the UI status badge to `Connected`, and keeps the WebSocket open for interactive chat.

## Reproduction

1. Run `uv run reality-check serve --db ./database/reality-check.lbdb --host 127.0.0.1 --port 8000 --provider-url http://localhost:8080 --llm-model default`.
2. Open `http://127.0.0.1:8000/` in any standards-compliant browser (Chrome, Firefox, Safari) or compute the RFC 6455 `Sec-WebSocket-Accept` value for the RFC 6455 Section 1.3 test vector `Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==`.
3. Observe that the server responds with `Sec-WebSocket-Accept: zwyTx0yauWdPH4OgbVm4jwLzy7o=` instead of the RFC 6455 required value `s3pPLMBiTxaQ9kYGzzhZRbK+xOo=`, causing the browser to abort the WebSocket handshake immediately and display `"WebSocket connection error."`.

## Suspected Code Paths

- `src/reality_check/api/websocket.py:28` — Defines `_WS_GUID = "256EAFA5-E914-47DA-95CA-C5AB0DC85B11"` with a single-character typo (`256...` instead of RFC 6455's mandatory `258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).
- `src/reality_check/api/websocket.py:53-57` — `compute_accept_key()` hashes `f"{client_key.strip()}{_WS_GUID}"`, producing an invalid `Sec-WebSocket-Accept` digest for every client key.
- `tests/integration/api/test_websocket_chat.py:72` — `_ws_connect()` checked `assert compute_accept_key(key) in header_text` by calling the production helper itself instead of asserting against the canonical RFC 6455 Section 1.3 test vector literal `"s3pPLMBiTxaQ9kYGzzhZRbK+xOo="`, masking the typo.
- `specs/003-agentic-harness/contracts/websocket-chat.md:18` — Contract documentation carries the same `"256EAFA5-..."` typo.

## Root Cause Hypothesis

**Confidence: high.** RFC 6455 Section 1.3 defines the globally unique WebSocket handshake magic string as `258EAFA5-E914-47DA-95CA-C5AB0DC85B11`. In `src/reality_check/api/websocket.py:28`, `_WS_GUID` was mistyped as `256EAFA5-E914-47DA-95CA-C5AB0DC85B11` (`6` instead of `8`). When the server accepts the upgrade request in `http_server.py:_try_websocket_upgrade`, it writes `101 Switching Protocols` with the wrong `Sec-WebSocket-Accept` header and enters `WebSocketChatSession.serve()` (logging `event=ws_connected`). The browser strictly verifies `Sec-WebSocket-Accept` per RFC 6455 Section 4.1, rejects the mismatch, emits the `error` event (`"WebSocket connection error."`), and closes the TCP socket—causing `read_message()` to see immediate EOF and log `event=ws_disconnected`.

## Proposed Remediation

**Preferred**: Fix `_WS_GUID` in `src/reality_check/api/websocket.py` to `"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"`, update the contract doc typo in `specs/003-agentic-harness/contracts/websocket-chat.md`, and lock the fix with a regression test asserting the exact RFC 6455 Section 1.3 test vector (`compute_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="`) both in unit/codec checks and in `_ws_connect()` inside `tests/integration/api/test_websocket_chat.py`.

**Files likely to change**:
- `src/reality_check/api/websocket.py`
- `tests/integration/api/test_websocket_chat.py`
- `specs/003-agentic-harness/contracts/websocket-chat.md`

**Tests to add or update**:
- Add a failing-first regression test verifying `compute_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="` (RFC 6455 Section 1.3 literal vector).
- Update `_ws_connect()` in `tests/integration/api/test_websocket_chat.py` to assert the hardcoded literal `"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo="` rather than calling `compute_accept_key(key)`.

## Risks & Considerations

- **Zero API breakage**: Fixing `_WS_GUID` restores strict RFC 6455 compliance and immediately enables all standard browsers and WebSocket clients.
- **Secondary observation (not causing this failure)**: `http_server.py:_try_websocket_upgrade` reads subsequent WebSocket frames from `handler.connection` while HTTP headers were read through `handler.rfile` (which uses buffered reads in `StreamRequestHandler`). Standard browsers wait for `101 Switching Protocols` before sending WebSocket frames so `rfile` is empty, making this low-risk today, though draining any buffered `rfile` bytes first would also harden against pipelined non-browser clients.
- **Unrelated console notes**: The `404` logs for `/favicon.ico` and `/js/chunk-vendors.dd88c9cf.js` are benign (browser favicon request and stale cached asset request from another app previously served on `localhost:8000`). Also note `--llm-model defaultlt` in the command looks like a typo for `default` when sending actual chat prompts later.

## Open Questions

None. Root cause is verified directly against RFC 6455 Section 1.3.
