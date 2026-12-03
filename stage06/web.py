import hmac
import json
import secrets
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .runtime import DecisionConflict, Store


LABELS = {"pending": "待审批", "finished": "已完成", "denied": "已拒绝"}

STYLE = """
* {box-sizing: border-box}
body {margin: 0; background: #eff4f0; color: #23382c; font: 1rem/1.55 system-ui, sans-serif}
main {width: min(66rem, 100%); margin: auto; padding: clamp(1rem, 4vw, 3rem)}
h1, h2, h3, p {margin: 0 0 .75rem}
h1 {font-size: clamp(1.7rem, 4vw, 2.6rem); letter-spacing: -.025em}
section, nav {padding: 1.25rem; margin: 1rem 0; background: white; border-radius: .75rem}
label, input[name=prompt] {display: block; width: 100%; margin-bottom: .55rem}
input[name=prompt] {padding: .65rem .75rem; border: 1px solid #778d7f; border-radius: .375rem; font: inherit}
button {padding: .55rem 1.1rem; color: white; background: #21553d; border: 1px solid #21553d;
        border-radius: .375rem; font: inherit; cursor: pointer}
button[value=deny] {background: white; color: #234b36}
a {color: #155938}
:focus-visible {outline: 2px solid #146c44; outline-offset: 3px}
li, pre {overflow-wrap: anywhere}
pre {white-space: pre-wrap; background: #f3f6f3; padding: .75rem; border-radius: .375rem}
.columns {display: grid; gap: 1rem; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr)}
@media (max-width: 48rem) {.columns {display: block}}
"""


def _render(store: Store, session_id: str | None, token: str):
    token_field = f'<input type="hidden" name="token" value="{escape(token, quote=True)}">'
    links = "".join(
        f'<li><a href="/?session={item["session_id"]}"><code>{item["session_id"][:8]}</code></a> '
        f'{LABELS[item["status"]]}</li>' for item in store.list_sessions()
    )
    history = f"<ul>{links}</ul>" if links else "<p>还没有会话。</p>"
    current = ""
    if session_id:
        session = store.snapshot(session_id)
        if session is None:
            return None
        approval = ""
        if session["status"] == "pending":
            approval = f"""
                <h3>审批保存备忘</h3>
                <pre>{escape(session['draft'])}</pre>
                <form method="post" action="/resolve">
                    {token_field}
                    <input type="hidden" name="session_id" value="{session['session_id']}">
                    <input type="hidden" name="call_id" value="{session['call_id']}">
                    <button name="decision" value="approve">批准</button>
                    <button name="decision" value="deny">拒绝</button>
                </form>"""
        note = "" if session["note"] is None else f"<h3>已保存备忘</h3><pre>{escape(session['note'])}</pre>"
        messages = "".join(
            f'<li><strong>{escape(item["role"])}</strong> {escape(item["content"])}</li>'
            for item in session["messages"]
        )
        trace = escape(json.dumps(session["events"], ensure_ascii=False, indent=2))
        current = f"""<section aria-label="会话详情">
            <h2>会话 {session['session_id'][:8]} · {LABELS[session['status']]}</h2>
            {approval}{note}<h3>会话消息</h3><ol>{messages}</ol>
            <details><summary>结构化审计轨迹</summary><pre>{trace}</pre></details>
        </section>"""
    return f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>本地 Agent 审批与审计</title><style>{STYLE}</style>
<main>
  <h1>本地 Agent 审批与审计</h1>
  <section aria-label="新建会话">
    <form method="post" action="/start">
      {token_field}<label for="prompt">任务</label>
      <input id="prompt" name="prompt" maxlength="500" required
             placeholder="例如：根据审计资料写一条备忘">
      <button>开始任务</button>
    </form>
  </section>
  <div class="columns">
    <nav aria-label="最近会话"><h2>最近会话</h2>{history}</nav>{current}
  </div>
</main></html>"""


def create_server(store: Store, port: int = 8765) -> ThreadingHTTPServer:
    token = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # The teaching audit trail lives in SQLite.

        def _trusted_host(self):
            address = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") == [address]:
                return True
            self.send_error(HTTPStatus.FORBIDDEN)
            return False

        def do_GET(self):
            if not self._trusted_host():
                return
            try:
                target = urlsplit(self.path)
                query = parse_qs(target.query, max_num_fields=1)
            except ValueError:
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            if target.path != "/":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            session_id = query.get("session", [None])[0]
            page = _render(store, session_id, token)
            if page is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            body = page.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                             "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if not self._trusted_host():
                return
            if self.path not in ("/start", "/resolve"):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                    return
                fields = parse_qs(self.rfile.read(length).decode("utf-8"),
                                  max_num_fields=4, strict_parsing=True, errors="strict")
                if any(len(values) != 1 for values in fields.values()):
                    raise ValueError("Duplicate form field")
                form = {key: values[0] for key, values in fields.items()}
                if not hmac.compare_digest(form.get("token", "").encode(), token.encode()):
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return
                if self.path == "/start":
                    session_id = store.start(form["prompt"])
                else:
                    session_id = form["session_id"]
                    store.resolve(session_id, form["call_id"], form["decision"])
            except (KeyError, ValueError):
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            except DecisionConflict:
                self.send_error(HTTPStatus.CONFLICT)
                return
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", f"/?session={session_id}")
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
