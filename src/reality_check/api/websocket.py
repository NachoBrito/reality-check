"""Zero-dependency RFC 6455 WebSocket codec and bounded /api/ws/chat session handler."""

import base64
import hashlib
import logging
import socket
import struct
import threading
import uuid
from collections.abc import Callable, Mapping

from reality_check.api.chat_serializers import (
    delta_event_to_json,
    done_event_to_json,
    error_event_to_json,
    parse_chat_client_message,
)
from reality_check.application.agent_service import AgentChatService
from reality_check.application.ports import AgentChatError
from reality_check.domain.chat import (
    MAX_WS_MESSAGE_BYTES,
    ChatErrorCode,
    ChatMessage,
    UserChatPrompt,
)

_LOGGER = logging.getLogger("reality_check")

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OPCODE_CONTINUATION = 0x0
OPCODE_TEXT = 0x1
OPCODE_BINARY = 0x2
OPCODE_CLOSE = 0x8
OPCODE_PING = 0x9
OPCODE_PONG = 0xA
CLOSE_NORMAL = 1000
CLOSE_PROTOCOL_ERROR = 1002
CLOSE_MESSAGE_TOO_BIG = 1009
_EXTENDED_LEN_16 = 126
_EXTENDED_LEN_64 = 127
_MAX_16BIT_LEN = 65_535


class WebSocketProtocolError(RuntimeError):
    """Raised on RFC 6455 framing violations carrying a close status code."""

    def __init__(self, close_code: int, message: str) -> None:
        super().__init__(message)
        self.close_code = close_code


def compute_accept_key(client_key: str) -> str:
    """Compute Sec-WebSocket-Accept per RFC 6455 Section 1.3."""
    digest = hashlib.sha1(  # noqa: S324 - RFC 6455 mandates SHA-1 for WebSocket handshake
        f"{client_key.strip()}{_WS_GUID}".encode("ascii")
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def validate_websocket_upgrade(headers: Mapping[str, str]) -> str:
    """Validate RFC 6455 upgrade headers and return Sec-WebSocket-Accept value."""
    lowered = {key.casefold(): value for key, value in headers.items()}
    upgrade = lowered.get("upgrade", "").casefold()
    connection_tokens = {
        tok.strip().casefold() for tok in lowered.get("connection", "").split(",") if tok.strip()
    }
    version = lowered.get("sec-websocket-version", "").strip()
    key = lowered.get("sec-websocket-key", "").strip()
    if upgrade != "websocket" or "upgrade" not in connection_tokens:
        msg = "Missing Upgrade: websocket / Connection: Upgrade headers."
        raise ValueError(msg)
    if version != "13" or not key:
        msg = "Require Sec-WebSocket-Version: 13 and non-empty Sec-WebSocket-Key."
        raise ValueError(msg)
    return compute_accept_key(key)


def encode_ws_frame(opcode: int, payload: bytes, *, masked: bool = False) -> bytes:
    """Encode a single FIN=1 RFC 6455 frame (unmasked server-to-client by default)."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    mask_bit = 0x80 if masked else 0x00
    if length < _EXTENDED_LEN_16:
        header.append(mask_bit | length)
    elif length <= _MAX_16BIT_LEN:
        header.append(mask_bit | _EXTENDED_LEN_16)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | _EXTENDED_LEN_64)
        header.extend(struct.pack("!Q", length))

    if not masked:
        return bytes(header) + payload

    mask_key = b"\x37\xfa\x21\x3d"
    masked_payload = bytes(byte ^ mask_key[idx % 4] for idx, byte in enumerate(payload))
    return bytes(header) + mask_key + masked_payload


def decode_ws_frame(
    read_exact: Callable[[int], bytes],
    max_payload_bytes: int,
    *,
    require_masked: bool = True,
) -> tuple[bool, int, bytes]:
    """Decode one RFC 6455 frame from a byte reader with strict masking and size bounds."""
    first_two = read_exact(2)
    fin = bool(first_two[0] & 0x80)
    opcode = first_two[0] & 0x0F
    is_masked = bool(first_two[1] & 0x80)
    length = first_two[1] & 0x7F

    if require_masked and not is_masked:
        msg = "Client WebSocket frames must be masked."
        raise WebSocketProtocolError(CLOSE_PROTOCOL_ERROR, msg)

    if length == _EXTENDED_LEN_16:
        length = int(struct.unpack("!H", read_exact(2))[0])
    elif length == _EXTENDED_LEN_64:
        length = int(struct.unpack("!Q", read_exact(8))[0])

    if length > max_payload_bytes:
        msg = f"WebSocket frame length {length} exceeds maximum {max_payload_bytes} bytes."
        raise WebSocketProtocolError(CLOSE_MESSAGE_TOO_BIG, msg)

    mask_key = read_exact(4) if is_masked else b""
    payload = read_exact(length) if length else b""
    if is_masked and payload:
        payload = bytes(byte ^ mask_key[idx % 4] for idx, byte in enumerate(payload))
    return fin, opcode, payload


class WebSocketConnection:
    """Thread-safe RFC 6455 connection wrapper over a connected TCP socket."""

    def __init__(
        self,
        sock: socket.socket,
        max_message_bytes: int = MAX_WS_MESSAGE_BYTES,
    ) -> None:
        self._sock = sock
        self._max_message_bytes = max_message_bytes
        self._send_lock = threading.Lock()
        self._closed = False

    def _read_exact(self, count: int) -> bytes:
        buf = bytearray()
        while len(buf) < count:
            chunk = self._sock.recv(count - len(buf))
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        return bytes(buf)

    def send_text(self, text: str) -> None:
        frame = encode_ws_frame(OPCODE_TEXT, text.encode("utf-8"))
        with self._send_lock:
            if not self._closed:
                self._sock.sendall(frame)

    def send_pong(self, payload: bytes) -> None:
        frame = encode_ws_frame(OPCODE_PONG, payload[:125])
        with self._send_lock:
            if not self._closed:
                self._sock.sendall(frame)

    def send_close(self, code: int = CLOSE_NORMAL) -> None:
        payload = struct.pack("!H", code)
        frame = encode_ws_frame(OPCODE_CLOSE, payload)
        with self._send_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._sock.sendall(frame)
            except OSError:
                return

    @staticmethod
    def _resolve_data_opcode(opcode: int, message_opcode: int | None) -> int:
        if opcode == OPCODE_CONTINUATION:
            if message_opcode is None:
                msg = "Unexpected continuation frame."
                raise WebSocketProtocolError(CLOSE_PROTOCOL_ERROR, msg)
            return message_opcode
        if message_opcode is not None:
            msg = "Interleaved non-control frame during fragmentation."
            raise WebSocketProtocolError(CLOSE_PROTOCOL_ERROR, msg)
        return opcode

    def read_message(self) -> tuple[int, bytes] | None:
        """Read next complete text/binary message, handling control frames transparently."""
        fragments: list[bytes] = []
        message_opcode: int | None = None
        total_size = 0

        while True:
            try:
                fin, opcode, payload = decode_ws_frame(
                    self._read_exact,
                    self._max_message_bytes,
                )
            except EOFError, OSError:
                return None

            if opcode == OPCODE_CLOSE:
                self.send_close(CLOSE_NORMAL)
                return None
            if opcode == OPCODE_PING:
                self.send_pong(payload)
                continue
            if opcode == OPCODE_PONG:
                continue

            message_opcode = self._resolve_data_opcode(opcode, message_opcode)
            total_size += len(payload)
            if total_size > self._max_message_bytes:
                msg = f"WebSocket message exceeds maximum {self._max_message_bytes} bytes."
                raise WebSocketProtocolError(CLOSE_MESSAGE_TOO_BIG, msg)
            fragments.append(payload)
            if fin:
                return message_opcode, b"".join(fragments)


class WebSocketChatSession:
    """Manages one /api/ws/chat connection with single-turn concurrency & cancellation."""

    def __init__(
        self,
        connection: WebSocketConnection,
        chat_service: AgentChatService,
        max_message_bytes: int = MAX_WS_MESSAGE_BYTES,
    ) -> None:
        self._conn = connection
        self._chat = chat_service
        self._max_message_bytes = max_message_bytes
        self._session_id = f"ws-{uuid.uuid4()}"
        self._state_lock = threading.Lock()
        self._history: tuple[ChatMessage, ...] = ()
        self._turn_active = False
        self._cancel_event = threading.Event()
        self._worker: threading.Thread | None = None

    def serve(self) -> None:
        """Read incoming frames until disconnect, streaming turns on a dedicated worker."""
        _LOGGER.info("event=ws_connected session_id=%s", self._session_id)
        try:
            while True:
                try:
                    incoming = self._conn.read_message()
                except WebSocketProtocolError as exc:
                    self._conn.send_close(exc.close_code)
                    break
                if incoming is None:
                    break
                opcode, payload = incoming
                self._handle_incoming_message(opcode, payload)
        finally:
            self._cancel_event.set()
            worker = self._worker
            if worker is not None and worker.is_alive():
                worker.join(timeout=2.0)
            _LOGGER.info("event=ws_disconnected session_id=%s", self._session_id)

    def _safe_send(self, text: str) -> None:
        try:
            self._conn.send_text(text)
        except OSError:
            self._cancel_event.set()

    def _handle_incoming_message(self, opcode: int, payload: bytes) -> None:
        if opcode != OPCODE_TEXT:
            self._safe_send(
                error_event_to_json(
                    f"turn-{uuid.uuid4()}",
                    ChatErrorCode.INVALID_MESSAGE,
                    "Binary WebSocket frames are not supported; send UTF-8 JSON text.",
                )
            )
            return

        try:
            raw_text = payload.decode("utf-8")
            prompt = parse_chat_client_message(raw_text, max_bytes=self._max_message_bytes)
        except UnicodeDecodeError:
            self._safe_send(
                error_event_to_json(
                    f"turn-{uuid.uuid4()}",
                    ChatErrorCode.INVALID_MESSAGE,
                    "Chat frame must be valid UTF-8.",
                )
            )
            return
        except AgentChatError as exc:
            self._safe_send(error_event_to_json(f"turn-{uuid.uuid4()}", exc.code, str(exc)))
            return

        with self._state_lock:
            if self._turn_active:
                self._safe_send(
                    error_event_to_json(
                        prompt.turn_id,
                        ChatErrorCode.TURN_IN_PROGRESS,
                        "A response is already streaming; wait for completion before sending.",
                    )
                )
                return
            self._turn_active = True
            history_snapshot = self._history

        worker = threading.Thread(
            target=self._run_turn_worker,
            args=(prompt, history_snapshot),
            daemon=True,
        )
        self._worker = worker
        worker.start()

    def _run_turn_worker(
        self,
        prompt: UserChatPrompt,
        history_snapshot: tuple[ChatMessage, ...],
    ) -> None:
        try:
            outcome = self._chat.run_turn(
                prompt=prompt,
                history=history_snapshot,
                on_text_delta=lambda chunk: self._safe_send(
                    delta_event_to_json(prompt.turn_id, chunk)
                ),
                is_cancelled=self._cancel_event.is_set,
            )
            if not self._cancel_event.is_set():
                with self._state_lock:
                    self._history = outcome.updated_history
                self._safe_send(done_event_to_json(outcome))
        except AgentChatError as exc:
            if not self._cancel_event.is_set():
                self._safe_send(error_event_to_json(prompt.turn_id, exc.code, str(exc)))
        except Exception:
            _LOGGER.exception(
                "event=ws_internal_error session_id=%s turn_id=%s",
                self._session_id,
                prompt.turn_id,
            )
            if not self._cancel_event.is_set():
                self._safe_send(
                    error_event_to_json(
                        prompt.turn_id,
                        ChatErrorCode.INTERNAL_ERROR,
                        "Internal server error.",
                    )
                )
        finally:
            with self._state_lock:
                self._turn_active = False
