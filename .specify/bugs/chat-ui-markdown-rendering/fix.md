# Bug Fix: Chat UI Displays Raw Markdown Instead of Rendered HTML

- **Slug**: chat-ui-markdown-rendering
- **Fixed**: 2026-12-29
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

Added a self-contained, pure-DOM Markdown renderer (`renderMarkdown` + `appendInline`) and Markdown CSS styling inside `src/reality_check/api/chat_ui.py` so both user input messages and incrementally streaming assistant replies render formatted HTML without using `innerHTML` or adding external frontend dependencies.

## Changes

| File | Change | Notes |
| --- | --- | --- |
| `src/reality_check/api/chat_ui.py` | modified | Added pure-DOM Markdown parser (headings, paragraphs, bold, italic, strikethrough, inline code, fenced code blocks including unclosed mid-stream fences, unordered/ordered lists, blockquotes, horizontal rules, pipe tables, and `http:`/`https:`-only links), updated `appendMessage()` and WebSocket `delta`/`done` handlers to render via `replaceChildren(renderMarkdown(...))` with `activeRawText`, and added Markdown element CSS rules. |
| `tests/integration/api/test_websocket_chat.py` | modified | Added failing-first regression test `test_html_ui_renders_markdown_for_user_and_assistant_without_innerhtml`. |
| `docs/guides/agentic-harness.md` | modified | Noted safe pure-DOM Markdown rendering for both user and assistant messages in the HTML UI section. |

## Diff Highlights

```javascript
// src/reality_check/api/chat_ui.py
function appendMessage(role, initialText) {
  const bubble = document.createElement("div");
  bubble.className = "msg " + role;
  const body = document.createElement("div");
  if (initialText) {
    body.replaceChildren(renderMarkdown(initialText));
  }
  ...
}
```

```javascript
// Streaming assistant delta rendering
activeRawText += payload.text;
activeBody.replaceChildren(renderMarkdown(activeRawText));
```

## Tests Added or Updated

- `tests/integration/api/test_websocket_chat.py::test_html_ui_renders_markdown_for_user_and_assistant_without_innerhtml` — Verifies pure-DOM `renderMarkdown` presence, `replaceChildren(renderMarkdown(...))` usage, `activeRawText` streaming accumulator, safe `https://` link check, Markdown CSS rules, zero `innerHTML`, and zero external CDN tags (verified failing before the fix and passing after).

## Local Verification

- Failing regression test before fix: `uv run pytest tests/integration/api/test_websocket_chat.py::test_html_ui_renders_markdown_for_user_and_assistant_without_innerhtml -o addopts=""` → FAILED as expected (`assert 'function renderMarkdown(' in html`).
- Full verification after fix:
  - `uv run ruff format --check .` → PASS (134 files)
  - `uv run ruff check .` → PASS
  - `uv run mypy src tests` → PASS (92 source files, 0 errors)
  - `uv run lint-imports` → PASS (4/4 contracts kept)
  - `uv run vulture` → PASS
  - `uv run pylint --disable=all --enable=duplicate-code src` → PASS (10.00/10)
  - `uv run pytest` → PASS (194 passed, 87.45% branch coverage)
- Manual JS verification (`node v22.22.1`):
  - `node --check` on the full embedded `<script>` → PASS (0 syntax errors).
  - Executed `renderMarkdown(...)` against headings, bold, italic, inline code, `https://` links, `javascript:` XSS link, raw `<script>` tag, unordered/ordered lists, blockquotes, pipe tables, closed code fences, and unclosed mid-stream code fences → confirmed exact top-level tags `["h1","p","ul","ol","blockquote","table","pre","pre"]`, safe link rendering, and inert text rendering for `javascript:` and `<script>` payloads.

## Deviations from Assessment

None. All changes matched the preferred remediation in `./assessment.md`.

## Follow-ups

- Restart `reality-check serve` and refresh `http://127.0.0.1:8000/` to confirm Markdown formatting live in your browser, or run `/speckit-bug-test slug=chat-ui-markdown-rendering`.
