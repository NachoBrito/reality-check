# Contract: WebSocket Chat Endpoint & Basic HTML Interface

**Feature**: `003-agentic-harness` | **Schema Version**: `1.0`

This contract defines the `/api/ws/chat` WebSocket protocol and the self-contained basic HTML chat interface served alongside existing `GET /api/knowledge-graph` and `POST /api/requirement-assessment` endpoints.

---

## 1. WebSocket Endpoint: `GET /api/ws/chat`

### Handshake (RFC 6455)

- **Method & Path**: `GET /api/ws/chat`
- **Required Request Headers**:
  - `Upgrade: websocket` (case-insensitive)
  - `Connection` containing token `Upgrade` (case-insensitive)
  - `Sec-WebSocket-Key`: valid non-empty base64 client nonce
  - `Sec-WebSocket-Version: 13`
- **Success Response**: `101 Switching Protocols` with:
  - `Upgrade: websocket`
  - `Connection: Upgrade`
  - `Sec-WebSocket-Accept: <base64(sha1(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"))>`
- **Non-Upgrade HTTP Request**: Returns `426 Upgrade Required` JSON error payload (`Upgrade: websocket` header) if `GET /api/ws/chat` lacks valid WebSocket upgrade headers; non-`GET` methods return `405 Method Not Allowed` (`Allow: GET`).

### Framing & Size Bounds

- Text frames (`opcode 0x1`, including fragmented continuation frames `0x0`) carry UTF-8 JSON payloads.
- Client-to-server frames MUST be masked per RFC 6455 §5.1 (unmasked frames close with code `1002`).
- Maximum incoming message size: **`65,536` bytes (`64 KiB`)** (oversized messages close with code `1009`).
- Control frames: server responds to `ping` (`0x9`) with `pong` (`0xA`) echoing payload, and responds to `close` (`0x8`) by cancelling any active turn and echoing a `close` frame.
- Binary frames (`opcode 0x2`) are rejected with an `error` event (`INVALID_MESSAGE`).

---

## 2. Client-to-Server Messages (`v1.0`)

### `chat` — Submit a User Message

```json
{
  "schema_version": "1.0",
  "type": "chat",
  "message": "What endpoints modify Cart and are any deprecated?",
  "turn_id": "optional-client-turn-id"
}
```

| Field | Type | Required | Validation |
| --- | --- | --- | --- |
| `schema_version` | string | No (defaults to `"1.0"`) | Must equal `"1.0"` if supplied |
| `type` | string | Yes | Must equal `"chat"` |
| `message` | string | Yes | Non-empty after trimming; `<= 8,000` chars |
| `turn_id` | string | No | If provided, non-empty string (`<= 128` chars); server generates `turn-<uuid>` when omitted |

---

## 3. Server-to-Client Events (`v1.0`)

Every server frame is a JSON object with `schema_version: "1.0"`, `type`, and `turn_id`.

### `delta` — Incremental Assistant Text Chunk

Emitted immediately as chunks arrive from the streaming language model:

```json
{
  "schema_version": "1.0",
  "type": "delta",
  "turn_id": "turn-8f3c...",
  "text": "The Cart entity is modified by "
}
```

### `done` — Turn Complete with Graph Provenance

Emitted once after all `delta` chunks for the turn have been transmitted:

```json
{
  "schema_version": "1.0",
  "type": "done",
  "turn_id": "turn-8f3c...",
  "graph_evidence": {
    "node_ids": [
      "domain_entity:Cart",
      "endpoint:cart-service:updateCart"
    ],
    "edge_ids": [
      "edge:modifies:endpoint:cart-service:updateCart->domain_entity:Cart"
    ]
  },
  "invoked_tools": [
    "kg_search_nodes",
    "kg_traverse_neighborhood"
  ],
  "activated_skills": [],
  "steps_used": 2
}
```

- Concatenating all `delta.text` values for a `turn_id` in arrival order equals the complete assistant response text.
- `graph_evidence.node_ids` and `graph_evidence.edge_ids` are always deduplicated and sorted ascending.

### `error` — Structured Turn or Validation Error

Emitted on invalid client input, overlapping turns, agent loop bounds, or provider failures without terminating the server or closing a healthy session:

```json
{
  "schema_version": "1.0",
  "type": "error",
  "turn_id": "turn-8f3c...",
  "error": {
    "code": "TURN_IN_PROGRESS",
    "message": "A response is already streaming; wait for completion before sending another message."
  }
}
```

| Error Code | Trigger |
| --- | --- |
| `INVALID_MESSAGE` | Invalid JSON, unsupported `schema_version`/`type`, empty or oversized `message`, binary frame |
| `TURN_IN_PROGRESS` | Client sent a `chat` message while a previous turn is still streaming on the same connection |
| `MAX_STEPS_EXCEEDED` | Agent exceeded `max_steps` tool-calling iterations without a final text response |
| `TURN_TIMEOUT` | Overall turn deadline exceeded |
| `LLM_UNAVAILABLE` | Configured language model endpoint unreachable or returned HTTP error |
| `LLM_TIMEOUT` | Language model request exceeded configured timeout |
| `LLM_INVALID_RESPONSE` | Language model returned malformed SSE/JSON payload |
| `INTERNAL_ERROR` | Unhandled internal error |

---

## 4. Basic HTML Chat Interface: `GET /` and `GET /chat`

- **Method & Paths**: `GET /` and `GET /chat` (other methods return `405 Method Not Allowed`, `Allow: GET`)
- **Response Headers**:
  - `Content-Type: text/html; charset=utf-8`
  - `Cache-Control: no-store`
- **Behavior**:
  - Completely self-contained HTML5 document (inline CSS + vanilla JS; zero external scripts, CDNs, or frontend build pipeline).
  - Opens WebSocket to `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/ws/chat`.
  - Provides:
    - Connection/streaming status indicator (`Connecting`, `Connected`, `Streaming...`, `Disconnected`) + `Reconnect` button when disconnected.
    - Conversation transcript listing user and assistant messages, appending `delta.text` incrementally via `textContent` (no `innerHTML` for untrusted text).
    - Subtle provenance footer on completed assistant messages when `done.graph_evidence` contains node/edge IDs.
    - Message input (`<textarea>` or `<input>`) + `Send` button disabled while a turn is streaming or disconnected.
    - Non-destructive inline error banner when an `error` event or socket failure occurs.
