"""Self-contained basic HTML5 streaming chat interface (zero frontend build toolchain)."""

_CHAT_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Reality Check Chat</title>
  <style>
    :root {
      color-scheme: light dark;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    body {
      margin: 0;
      display: flex;
      flex-direction: column;
      height: 100vh;
      background: #0f172a;
      color: #e2e8f0;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0.75rem 1.25rem;
      background: #1e293b;
      border-bottom: 1px solid #334155;
    }
    header h1 {
      margin: 0;
      font-size: 1rem;
      font-weight: 600;
    }
    .status-group {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      font-size: 0.85rem;
    }
    .badge {
      padding: 0.2rem 0.6rem;
      border-radius: 999px;
      background: #334155;
      color: #f8fafc;
    }
    .badge[data-state="connected"] { background: #166534; }
    .badge[data-state="streaming"] { background: #1d4ed8; }
    .badge[data-state="disconnected"] { background: #991b1b; }
    #error-banner {
      display: none;
      padding: 0.6rem 1.25rem;
      background: #7f1d1d;
      color: #fecaca;
      font-size: 0.875rem;
    }
    #transcript {
      flex: 1;
      overflow-y: auto;
      padding: 1rem 1.25rem;
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
    }
    .msg {
      max-width: 48rem;
      padding: 0.75rem 1rem;
      border-radius: 0.5rem;
      word-break: break-word;
      line-height: 1.55;
    }
    .msg.user {
      align-self: flex-end;
      background: #2563eb;
      color: #ffffff;
    }
    .msg.assistant {
      align-self: flex-start;
      background: #1e293b;
      border: 1px solid #334155;
    }
    .msg h1, .msg h2, .msg h3, .msg h4, .msg h5, .msg h6 {
      margin: 0.55rem 0 0.35rem;
      line-height: 1.3;
    }
    .msg h1 { font-size: 1.25rem; }
    .msg h2 { font-size: 1.12rem; }
    .msg h3 { font-size: 1.02rem; }
    .msg p { margin: 0.35rem 0; }
    .msg > div > :first-child { margin-top: 0; }
    .msg > div > :last-child { margin-bottom: 0; }
    .msg ul, .msg ol {
      margin: 0.35rem 0;
      padding-left: 1.4rem;
    }
    .msg li { margin: 0.15rem 0; }
    .msg code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.88em;
      padding: 0.1rem 0.35rem;
      border-radius: 0.25rem;
      background: rgba(15, 23, 42, 0.55);
    }
    .msg.user code {
      background: rgba(15, 23, 42, 0.3);
    }
    .msg pre {
      margin: 0.5rem 0;
      padding: 0.7rem 0.85rem;
      border-radius: 0.375rem;
      background: #0b1120;
      border: 1px solid #334155;
      overflow-x: auto;
      white-space: pre;
    }
    .msg pre code {
      padding: 0;
      background: transparent;
      font-size: 0.85rem;
    }
    .msg blockquote {
      margin: 0.45rem 0;
      padding: 0.2rem 0.75rem;
      border-left: 3px solid #64748b;
      color: #cbd5e1;
    }
    .msg.user blockquote {
      border-left-color: #bfdbfe;
      color: #eff6ff;
    }
    .msg hr {
      border: none;
      border-top: 1px solid #475569;
      margin: 0.65rem 0;
    }
    .msg a {
      color: #93c5fd;
      text-decoration: underline;
    }
    .msg.user a { color: #dbeafe; }
    .msg table {
      border-collapse: collapse;
      margin: 0.5rem 0;
      width: 100%;
      font-size: 0.9rem;
    }
    .msg th, .msg td {
      border: 1px solid #475569;
      padding: 0.35rem 0.55rem;
      text-align: left;
    }
    .msg th {
      background: rgba(15, 23, 42, 0.5);
    }
    .evidence {
      margin-top: 0.5rem;
      font-size: 0.75rem;
      color: #94a3b8;
    }
    form {
      display: flex;
      gap: 0.5rem;
      padding: 0.75rem 1.25rem;
      background: #1e293b;
      border-top: 1px solid #334155;
    }
    textarea {
      flex: 1;
      resize: none;
      min-height: 2.5rem;
      max-height: 8rem;
      padding: 0.5rem 0.75rem;
      border-radius: 0.375rem;
      border: 1px solid #475569;
      background: #0f172a;
      color: #f8fafc;
      font: inherit;
    }
    button {
      padding: 0.5rem 1rem;
      border: none;
      border-radius: 0.375rem;
      background: #2563eb;
      color: #ffffff;
      font-weight: 600;
      cursor: pointer;
    }
    button:disabled {
      opacity: 0.5;
      cursor: not-allowed;
    }
    #reconnect-btn {
      display: none;
      background: #475569;
      padding: 0.25rem 0.65rem;
      font-size: 0.8rem;
    }
  </style>
</head>
<body>
  <header>
    <h1>Reality Check — Knowledge Graph Chat</h1>
    <div class="status-group">
      <span id="status-badge" class="badge" data-state="connecting">Connecting</span>
      <button id="reconnect-btn" type="button">Reconnect</button>
    </div>
  </header>
  <div id="error-banner" role="alert"></div>
  <main id="transcript" aria-live="polite"></main>
  <form id="chat-form">
    <textarea
      id="message-input"
      rows="2"
      placeholder="Ask about entities, rules, or endpoints..."
    ></textarea>
    <button id="send-btn" type="submit" disabled>Send</button>
  </form>
  <script>
    (function () {
      const transcript = document.getElementById("transcript");
      const form = document.getElementById("chat-form");
      const input = document.getElementById("message-input");
      const sendBtn = document.getElementById("send-btn");
      const statusBadge = document.getElementById("status-badge");
      const reconnectBtn = document.getElementById("reconnect-btn");
      const errorBanner = document.getElementById("error-banner");

      let ws = null;
      let streaming = false;
      let activeBubble = null;
      let activeBody = null;
      let activeRawText = "";

      function isSafeUrl(url) {
        const trimmed = (url || "").trim();
        return trimmed.startsWith("https://") || trimmed.startsWith("http://");
      }

      function appendInline(parent, text) {
        const tokenRe = new RegExp(
          "(`[^`\\n]+`)" +
          "|(\\[[^\\]\\n]+\\]\\([^)\\s]+\\))" +
          "|(\\*\\*[^*\\n]+\\*\\*|__[^_\\n]+__)" +
          "|(~~[^~\\n]+~~)" +
          "|(\\*[^*\\n]+\\*|_[^_\\n]+_)",
          "g"
        );
        let lastIndex = 0;
        let match;
        while ((match = tokenRe.exec(text)) !== null) {
          if (match.index > lastIndex) {
            parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
          }
          const raw = match[0];
          if (match[1]) {
            const code = document.createElement("code");
            code.textContent = raw.slice(1, -1);
            parent.appendChild(code);
          } else if (match[2]) {
            const sep = raw.indexOf("](");
            const label = raw.slice(1, sep);
            const href = raw.slice(sep + 2, -1);
            if (isSafeUrl(href)) {
              const link = document.createElement("a");
              link.href = href;
              link.target = "_blank";
              link.rel = "noopener noreferrer";
              appendInline(link, label);
              parent.appendChild(link);
            } else {
              parent.appendChild(document.createTextNode(raw));
            }
          } else if (match[3]) {
            const strong = document.createElement("strong");
            appendInline(strong, raw.slice(2, -2));
            parent.appendChild(strong);
          } else if (match[4]) {
            const del = document.createElement("del");
            appendInline(del, raw.slice(2, -2));
            parent.appendChild(del);
          } else if (match[5]) {
            const em = document.createElement("em");
            appendInline(em, raw.slice(1, -1));
            parent.appendChild(em);
          }
          lastIndex = tokenRe.lastIndex;
        }
        if (lastIndex < text.length) {
          parent.appendChild(document.createTextNode(text.slice(lastIndex)));
        }
      }

      function splitTableRow(line) {
        let trimmed = line.trim();
        if (trimmed.startsWith("|")) { trimmed = trimmed.slice(1); }
        if (trimmed.endsWith("|")) { trimmed = trimmed.slice(0, -1); }
        return trimmed.split("|").map(function (cell) { return cell.trim(); });
      }

      function isTableSeparator(line) {
        const trimmed = line.trim();
        return /^\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$/.test(trimmed);
      }

      function isBlockStart(lines, idx) {
        const line = lines[idx];
        if (/^\s*```/.test(line)) { return true; }
        if (/^\s*(\*{3,}|-{3,}|_{3,})\s*$/.test(line)) { return true; }
        if (/^(#{1,6})\s+/.test(line)) { return true; }
        if (/^\s*>\s?/.test(line)) { return true; }
        if (/^\s*[-*+]\s+/.test(line)) { return true; }
        if (/^\s*\d+\.\s+/.test(line)) { return true; }
        if (idx + 1 < lines.length && line.includes("|") && isTableSeparator(lines[idx + 1])) {
          return true;
        }
        return false;
      }

      function renderMarkdown(rawText) {
        const frag = document.createDocumentFragment();
        const lines = (rawText || "").split(/\r?\n/);
        let i = 0;

        while (i < lines.length) {
          const line = lines[i];
          if (!line.trim()) {
            i += 1;
            continue;
          }

          if (/^\s*```/.test(line)) {
            i += 1;
            const codeLines = [];
            while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
              codeLines.push(lines[i]);
              i += 1;
            }
            if (i < lines.length) { i += 1; }
            const pre = document.createElement("pre");
            const code = document.createElement("code");
            code.textContent = codeLines.join("\n");
            pre.appendChild(code);
            frag.appendChild(pre);
            continue;
          }

          if (/^\s*(\*{3,}|-{3,}|_{3,})\s*$/.test(line)) {
            frag.appendChild(document.createElement("hr"));
            i += 1;
            continue;
          }

          const heading = /^(#{1,6})\s+(.*)$/.exec(line);
          if (heading) {
            const h = document.createElement("h" + heading[1].length);
            appendInline(h, heading[2].trim());
            frag.appendChild(h);
            i += 1;
            continue;
          }

          if (/^\s*>\s?/.test(line)) {
            const quoteLines = [];
            while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
              quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
              i += 1;
            }
            const bq = document.createElement("blockquote");
            bq.appendChild(renderMarkdown(quoteLines.join("\n")));
            frag.appendChild(bq);
            continue;
          }

          if (i + 1 < lines.length && line.includes("|") && isTableSeparator(lines[i + 1])) {
            const table = document.createElement("table");
            const thead = document.createElement("thead");
            const headTr = document.createElement("tr");
            splitTableRow(line).forEach(function (cellText) {
              const th = document.createElement("th");
              appendInline(th, cellText);
              headTr.appendChild(th);
            });
            thead.appendChild(headTr);
            table.appendChild(thead);
            i += 2;
            const tbody = document.createElement("tbody");
            while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
              const tr = document.createElement("tr");
              splitTableRow(lines[i]).forEach(function (cellText) {
                const td = document.createElement("td");
                appendInline(td, cellText);
                tr.appendChild(td);
              });
              tbody.appendChild(tr);
              i += 1;
            }
            table.appendChild(tbody);
            frag.appendChild(table);
            continue;
          }

          if (/^\s*[-*+]\s+/.test(line)) {
            const ul = document.createElement("ul");
            while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
              const li = document.createElement("li");
              appendInline(li, lines[i].replace(/^\s*[-*+]\s+/, ""));
              ul.appendChild(li);
              i += 1;
            }
            frag.appendChild(ul);
            continue;
          }

          if (/^\s*\d+\.\s+/.test(line)) {
            const ol = document.createElement("ol");
            while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
              const li = document.createElement("li");
              appendInline(li, lines[i].replace(/^\s*\d+\.\s+/, ""));
              ol.appendChild(li);
              i += 1;
            }
            frag.appendChild(ol);
            continue;
          }

          const paraLines = [];
          while (i < lines.length && lines[i].trim() && !isBlockStart(lines, i)) {
            paraLines.push(lines[i]);
            i += 1;
          }
          const p = document.createElement("p");
          paraLines.forEach(function (pLine, idx) {
            if (idx > 0) {
              p.appendChild(document.createElement("br"));
            }
            appendInline(p, pLine);
          });
          frag.appendChild(p);
        }
        return frag;
      }

      function setStatus(state, label) {
        statusBadge.dataset.state = state;
        statusBadge.textContent = label;
        reconnectBtn.style.display = state === "disconnected" ? "inline-block" : "none";
        sendBtn.disabled = state !== "connected" || streaming;
      }

      function showError(msg) {
        errorBanner.textContent = msg;
        errorBanner.style.display = msg ? "block" : "none";
      }

      function appendMessage(role, initialText) {
        const bubble = document.createElement("div");
        bubble.className = "msg " + role;
        const body = document.createElement("div");
        if (initialText) {
          body.replaceChildren(renderMarkdown(initialText));
        }
        bubble.appendChild(body);
        transcript.appendChild(bubble);
        transcript.scrollTop = transcript.scrollHeight;
        return { bubble, body };
      }

      function finishTurn() {
        streaming = false;
        activeBubble = null;
        activeBody = null;
        activeRawText = "";
        if (ws && ws.readyState === WebSocket.OPEN) {
          setStatus("connected", "Connected");
        }
      }

      function connect() {
        showError("");
        setStatus("connecting", "Connecting");
        const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
        ws = new WebSocket(proto + "//" + window.location.host + "/api/ws/chat");

        ws.addEventListener("open", function () {
          streaming = false;
          setStatus("connected", "Connected");
        });

        ws.addEventListener("message", function (event) {
          let payload;
          try {
            payload = JSON.parse(event.data);
          } catch (_err) {
            showError("Received invalid JSON event from server.");
            return;
          }
          if (payload.type === "delta" && typeof payload.text === "string") {
            if (!activeBody) {
              const created = appendMessage("assistant", "");
              activeBubble = created.bubble;
              activeBody = created.body;
              activeRawText = "";
            }
            activeRawText += payload.text;
            activeBody.replaceChildren(renderMarkdown(activeRawText));
            transcript.scrollTop = transcript.scrollHeight;
          } else if (payload.type === "done") {
            if (activeBody && activeRawText) {
              activeBody.replaceChildren(renderMarkdown(activeRawText));
            }
            if (activeBubble && payload.graph_evidence) {
              const nodes = payload.graph_evidence.node_ids || [];
              const edges = payload.graph_evidence.edge_ids || [];
              if (nodes.length > 0 || edges.length > 0) {
                const foot = document.createElement("div");
                foot.className = "evidence";
                foot.textContent = (
                  "Graph evidence: " + nodes.length + " nodes, " + edges.length + " edges"
                );
                activeBubble.appendChild(foot);
              }
            }
            finishTurn();
          } else if (payload.type === "error") {
            const detail =
              payload.error && payload.error.message
                ? payload.error.message
                : "Chat error.";
            showError(detail);
            finishTurn();
          }
        });

        ws.addEventListener("close", function () {
          streaming = false;
          activeBubble = null;
          activeBody = null;
          activeRawText = "";
          setStatus("disconnected", "Disconnected");
        });

        ws.addEventListener("error", function () {
          showError("WebSocket connection error.");
        });
      }

      form.addEventListener("submit", function (event) {
        event.preventDefault();
        const text = input.value.trim();
        if (!text || streaming || !ws || ws.readyState !== WebSocket.OPEN) {
          return;
        }
        showError("");
        appendMessage("user", text);
        const created = appendMessage("assistant", "");
        activeBubble = created.bubble;
        activeBody = created.body;
        activeRawText = "";
        streaming = true;
        setStatus("streaming", "Streaming...");
        ws.send(JSON.stringify({ schema_version: "1.0", type: "chat", message: text }));
        input.value = "";
      });

      input.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          form.requestSubmit();
        }
      });

      reconnectBtn.addEventListener("click", connect);
      connect();
    })();
  </script>
</body>
</html>
"""


def render_chat_html() -> bytes:
    """Return the self-contained UTF-8 HTML document for the basic streaming chat UI."""
    return _CHAT_HTML.encode("utf-8")
