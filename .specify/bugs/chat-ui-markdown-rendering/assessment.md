# Bug Assessment: Chat UI Displays Raw Markdown Instead of Rendered HTML

- **Slug**: chat-ui-markdown-rendering
- **Created**: 2026-12-29
- **Source**: pasted text
- **Verdict**: valid
- **Severity**: medium

## Report (verbatim or summarized)

> when I send messages to the agent via the chat window in the html view, markdown is not properly parsed, and is shown as raw text instead. Both input and output messages should be properly rendered as html when markdown is used

## Symptom

Both user messages sent through the HTML chat view (`GET /` and `GET /chat`) and streaming assistant responses from `/api/ws/chat` render as plain raw text (showing literal `**bold**`, `# Heading`, `` `code` ``, fenced code blocks, and bullet markers) instead of formatted HTML. Expected behavior is that Markdown in both user input bubbles and incrementally streaming assistant output bubbles renders cleanly as formatted HTML while preserving XSS safety and zero external frontend dependencies.

## Reproduction

1. Run `uv run reality-check serve --db ./database/reality-check.lbdb --host 127.0.0.1 --port 8000 --provider-url http://localhost:8080 --llm-model default`.
2. Open `http://127.0.0.1:8000/` in a web browser.
3. Send a message containing Markdown syntax (for example `**Cart** and \`getCart\``) or receive an assistant response containing Markdown headings, lists, bold text, inline code, or fenced code blocks.
4. Observe that raw Markdown characters (`**`, `` ` ``, `#`, `-`, ```` ``` ````) appear verbatim in both user and assistant bubbles.

## Suspected Code Paths

- `src/reality_check/api/chat_ui.py:173-182` — `appendMessage()` sets `body.textContent = initialText`, displaying user messages strictly as raw text without Markdown parsing.
- `src/reality_check/api/chat_ui.py:213-220` — The WebSocket `delta` event handler appends streamed chunks via `activeBody.textContent += payload.text`, displaying assistant responses strictly as raw text.
- `src/reality_check/api/chat_ui.py:66-85` — `.msg` uses `white-space: pre-wrap;` and lacks CSS styles for rendered Markdown elements (`h1`–`h6`, `p`, `ul`, `ol`, `pre`, `code`, `blockquote`, `a`, `table`, `hr`).
- `tests/integration/api/test_websocket_chat.py:143-155` — Verifies `"textContent" in html`, `"innerHTML" not in html`, and zero external CDN `<script src=>` / `<link>` tags, which constrains any Markdown renderer to stay self-contained and XSS-safe without `innerHTML`.

## Root Cause Hypothesis

**Confidence: high.** The initial basic HTML chat UI in `src/reality_check/api/chat_ui.py` intentionally wrote all user and assistant message text directly into `body.textContent` to prevent XSS injection (`FR-020`), without implementing any Markdown-to-DOM parser. As a result, Markdown formatting emitted by the LLM (and typed by users) is never parsed into structured HTML elements.

## Proposed Remediation

**Preferred**: Add a compact, self-contained, pure-DOM Markdown renderer (`renderMarkdown(text)`) inside `src/reality_check/api/chat_ui.py` that constructs a `DocumentFragment` strictly using `document.createElement(...)`, `document.createTextNode(...)`, and `textContent` (zero `innerHTML`, zero external CDN scripts, zero frontend build toolchain):

- Support standard block elements: headings (`#`–`######`), fenced code blocks (```` ``` ````), unordered/ordered lists (`-`, `*`, `1.`), blockquotes (`>`), horizontal rules (`---`), pipe tables, and paragraphs (preserving line breaks cleanly).
- Support standard inline elements: inline code (`` `...` ``), bold (`**...**` / `__...__`), italic (`*...*` / `_..._`), strikethrough (`~~...~~`), and links (`[label](url)` restricted strictly to `http://` and `https://` URLs with `rel="noopener noreferrer"` and `target="_blank"`, falling back to plain text for `javascript:` or other schemes).
- Render user messages via `body.replaceChildren(renderMarkdown(initialText))` in `appendMessage()`.
- Track accumulated raw assistant text in `activeRawText` during a streaming turn, appending each `delta.text` to `activeRawText` and re-rendering `activeBody.replaceChildren(renderMarkdown(activeRawText))` as chunks arrive (and once on `done`).
- Add clean inline CSS rules for rendered Markdown elements inside `.msg` (removing blanket `white-space: pre-wrap` from `.msg` and applying it only where appropriate such as `<pre><code>`).

**Alternatives**:
- *Server-side Markdown-to-HTML rendering over `/api/ws/chat`*: Would break the streaming plain-text `delta` protocol contract (`contracts/websocket-chat.md`), prevent non-HTML WebSocket clients from receiving clean Markdown text, and require sending HTML fragments over WebSocket.
- *Third-party JS library (e.g. `marked` + `DOMPurify`) via CDN or npm*: Violates Constitution Principle 8 (no frontend runtime/build toolchain) and offline self-contained HTML requirement (`FR-018`).

**Files likely to change**:
- `src/reality_check/api/chat_ui.py`
- `tests/integration/api/test_websocket_chat.py`
- `docs/guides/agentic-harness.md` (optional minor mention that Markdown renders in the HTML UI)

**Tests to add or update**:
- Add regression tests in `tests/integration/api/test_websocket_chat.py` verifying that `render_chat_html()` includes pure-DOM Markdown rendering (`renderMarkdown`, `replaceChildren`, `http:`/`https:` link validation, block + inline element creation), preserves `"innerHTML" not in html` and zero external CDN assets, and renders Markdown safely (if a JS runtime or DOM check is unavailable offline, verify the parser structure and pure-DOM invariants; if `node` is present or via pure contract assertions, verify exact Markdown-to-DOM output and XSS blocking).

## Risks & Considerations

- **XSS safety (`FR-020`)**: Because the renderer builds DOM nodes solely through `createElement` + `textContent` / `createTextNode` and explicitly allowlists only `http:`/`https:` link schemes (rejecting `javascript:`, `data:`, `vbscript:`), raw HTML tags (`<script>`, `<img onerror=...>`) inside user or LLM messages are automatically rendered safely as inert text.
- **Partial Markdown mid-stream**: Streaming chunks can temporarily contain an unclosed fence (```` ``` ````) or unclosed `**`; the parser must handle unclosed fences and inline markers gracefully without throwing exceptions or losing text, then finalize cleanly as remaining chunks arrive.
- **Line-length lint (`E501 <= 100`)**: Keep all CSS and JS lines inside `src/reality_check/api/chat_ui.py` within the repository's 100-character limit so `ruff check` stays clean.

## Open Questions

None.
