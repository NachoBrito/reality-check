# Bug Fix: Browser WebSocket Handshake Rejected Due to Incorrect RFC 6455 GUID

- **Slug**: websocket-handshake-error
- **Fixed**: 2026-12-29
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

Fixed the single-character typo in `_WS_GUID` (`256EAFA5-...` → `258EAFA5-E914-47DA-95CA-C5AB0DC85B11`) so `compute_accept_key()` produces the exact RFC 6455 Section 1.3 `Sec-WebSocket-Accept` handshake value expected by all browsers, and locked the behavior with a failing-first regression test asserting the canonical RFC 6455 test vector literal.

## Changes

| File | Change | Notes |
| --- | --- | --- |
| `src/reality_check/api/websocket.py` | modified | Corrected `_WS_GUID` from `256EAFA5-...` to RFC 6455 `258EAFA5-E914-47DA-95CA-C5AB0DC85B11`. |
| `tests/integration/api/test_websocket_chat.py` | modified | Added `test_compute_accept_key_matches_rfc6455_section_1_3_test_vector` and updated `_ws_connect()` to assert the literal RFC 6455 `Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=` header. |
| `specs/003-agentic-harness/contracts/websocket-chat.md` | modified | Fixed the same `256EAFA5` → `258EAFA5` GUID typo in the handshake contract doc. |

## Diff Highlights

```python
# src/reality_check/api/websocket.py
-_WS_GUID = "256EAFA5-E914-47DA-95CA-C5AB0DC85B11"
+_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
```

```python
# tests/integration/api/test_websocket_chat.py
def test_compute_accept_key_matches_rfc6455_section_1_3_test_vector() -> None:
    assert compute_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
```

## Tests Added or Updated

- `tests/integration/api/test_websocket_chat.py::test_compute_accept_key_matches_rfc6455_section_1_3_test_vector` — Pins `compute_accept_key()` to the RFC 6455 Section 1.3 literal test vector (`dGhlIHNhbXBsZSBub25jZQ==` → `s3pPLMBiTxaQ9kYGzzhZRbK+xOo=`); verified failing before the fix and passing after.
- `tests/integration/api/test_websocket_chat.py::_ws_connect` — Asserts the literal `Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=` response header during live loopback WebSocket handshake tests rather than calling `compute_accept_key()`.

## Local Verification

- Failing regression test before fix: `uv run pytest tests/integration/api/test_websocket_chat.py::test_compute_accept_key_matches_rfc6455_section_1_3_test_vector -o addopts=""` → FAILED as expected (`'zwyTx0yauWdPH4OgbVm4jwLzy7o=' != 's3pPLMBiTxaQ9kYGzzhZRbK+xOo='`).
- Full verification after fix:
  - `uv run ruff format --check .` → PASS (134 files)
  - `uv run ruff check .` → PASS
  - `uv run mypy src tests` → PASS (92 source files, 0 errors)
  - `uv run lint-imports` → PASS (4/4 contracts kept)
  - `uv run vulture` → PASS
  - `uv run pylint --disable=all --enable=duplicate-code src` → PASS (10.00/10)
  - `uv run pytest` → PASS (193 passed, 87.45% branch coverage)

## Deviations from Assessment

None. All changes matched the preferred remediation in `./assessment.md`.

## Follow-ups

- Re-test live in your browser on `http://127.0.0.1:8000/` (and note `--llm-model default` rather than `defaultlt` when sending chat prompts) or run `/speckit-bug-test slug=websocket-handshake-error`.
