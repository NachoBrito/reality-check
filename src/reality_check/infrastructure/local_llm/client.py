"""Bounded stdlib HTTP JSON client for opt-in OpenAI-compatible local model servers."""

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator

type JsonTransport = Callable[[str, dict[str, object], float], dict[str, object]]
type StreamTransport = Callable[[str, dict[str, object], float], tuple[str, Iterable[str]]]


class LocalLlmClientError(RuntimeError):
    """Raised on local model server network, timeout, HTTP, or JSON response errors."""


class LocalLlmTimeoutError(LocalLlmClientError):
    """Raised when a local model server request exceeds the configured timeout."""


def extract_chat_choice_content(response: dict[str, object]) -> str:
    """Extract choices[0].message.content from an OpenAI-compatible chat completion response."""
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        msg = "Local /v1/chat/completions response missing non-empty 'choices' list."
        raise LocalLlmClientError(msg)
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        msg = "Local /v1/chat/completions response missing 'choices[0].message.content' string."
        raise LocalLlmClientError(msg)
    return content


def _validate_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        msg = f"Invalid local model server URL '{base_url}'; expected http(s)://host[:port]."
        raise ValueError(msg)
    return base_url.strip().rstrip("/")


def _default_transport(
    url: str,
    payload: dict[str, object],
    timeout_seconds: float,
) -> dict[str, object]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310 - scheme validated as http/https in _validate_base_url
        url=url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:  # noqa: S310 - scheme validated as http/https
            raw = resp.read().decode("utf-8")
    except TimeoutError as exc:
        msg = f"Local model server request to '{url}' timed out after {timeout_seconds}s: {exc}"
        raise LocalLlmTimeoutError(msg) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            msg = (
                f"Local model server request to '{url}' timed out after {timeout_seconds}s: "
                f"{exc.reason}"
            )
            raise LocalLlmTimeoutError(msg) from exc
        msg = f"Local model server request to '{url}' failed: {exc}"
        raise LocalLlmClientError(msg) from exc
    except OSError as exc:
        msg = f"Local model server request to '{url}' failed: {exc}"
        raise LocalLlmClientError(msg) from exc

    try:
        decoded: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        msg = f"Local model server response from '{url}' was not valid JSON: {exc}"
        raise LocalLlmClientError(msg) from exc

    if not isinstance(decoded, dict):
        msg = f"Local model server response from '{url}' must be a JSON object."
        raise LocalLlmClientError(msg)
    return {str(k): v for k, v in decoded.items()}


def _default_stream_transport(
    url: str,
    payload: dict[str, object],
    timeout_seconds: float,
) -> tuple[str, Iterable[str]]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310 - scheme validated as http/https in _validate_base_url
        url=url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json",
        },
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout_seconds)  # noqa: S310 - scheme validated as http/https
    except TimeoutError as exc:
        msg = f"Local model server request to '{url}' timed out after {timeout_seconds}s: {exc}"
        raise LocalLlmTimeoutError(msg) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            msg = (
                f"Local model server request to '{url}' timed out after {timeout_seconds}s: "
                f"{exc.reason}"
            )
            raise LocalLlmTimeoutError(msg) from exc
        msg = f"Local model server request to '{url}' failed: {exc}"
        raise LocalLlmClientError(msg) from exc
    except OSError as exc:
        msg = f"Local model server request to '{url}' failed: {exc}"
        raise LocalLlmClientError(msg) from exc

    content_type = str(resp.headers.get("Content-Type", ""))

    def _iter_lines() -> Iterator[str]:
        try:
            with resp:
                for raw_line in resp:
                    yield raw_line.decode("utf-8", errors="replace")
        except TimeoutError as exc:
            msg = (
                f"Local model server stream from '{url}' timed out after {timeout_seconds}s: {exc}"
            )
            raise LocalLlmTimeoutError(msg) from exc
        except OSError as exc:
            msg = f"Local model server stream from '{url}' failed: {exc}"
            raise LocalLlmClientError(msg) from exc

    return content_type, _iter_lines()


class LocalLlmClient:
    """Thin bounded HTTP client for OpenAI-compatible local model servers (e.g., llama.cpp)."""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout_seconds: float = 120.0,
        transport: JsonTransport | None = None,
        stream_transport: StreamTransport | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            msg = "timeout_seconds must be positive"
            raise ValueError(msg)
        self._base_url = _validate_base_url(base_url)
        self._timeout_seconds = timeout_seconds
        self._transport = transport or _default_transport
        self._stream_transport = stream_transport or _default_stream_transport

    def post_json(self, path: str, payload: dict[str, object]) -> dict[str, object]:
        normalized = path if path.startswith("/") else f"/{path}"
        return self._transport(f"{self._base_url}{normalized}", payload, self._timeout_seconds)

    def post_sse_lines(
        self,
        path: str,
        payload: dict[str, object],
    ) -> tuple[str, Iterable[str]]:
        normalized = path if path.startswith("/") else f"/{path}"
        return self._stream_transport(
            f"{self._base_url}{normalized}",
            payload,
            self._timeout_seconds,
        )
