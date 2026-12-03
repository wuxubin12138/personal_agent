"""本地 HTTP 实验站和受限转发代理。"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4


LOOPBACK = "127.0.0.1"
MAX_BODY_BYTES = 64 * 1024


@dataclass(frozen=True)
class NetworkPolicy:
    origins: frozenset[str]
    denied_domains: frozenset[str] = frozenset()

    def check(self, url: str, method: str) -> str | None:
        if method not in {"GET", "HEAD"}:
            return "method-denied"
        if "\\" in url or any(character.isspace() or ord(character) < 32 for character in url):
            return "invalid-url"
        try:
            parts = urlsplit(url)
            hostname, port = parts.hostname, parts.port
        except ValueError:
            return "invalid-url"
        if parts.scheme != "http" or not hostname or parts.username is not None:
            return "invalid-url"
        domain = hostname.rstrip(".")
        if any(domain == base or domain.endswith(f".{base}") for base in self.denied_domains):
            return "domain-denied"
        origin = f"http://{hostname}"
        if port not in (None, 80):
            origin = f"{origin}:{port}"
        if origin not in self.origins:
            return "origin-denied"
        return None


class LocalHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, format, *args):
        # 实验事件走结构化记录，HTTP 服务器不额外输出访问日志。
        pass

    def respond(self, status, body=b"", *, headers=()):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass


@contextmanager
def _serve(handler):
    with ThreadingHTTPServer((LOOPBACK, 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


DEMO_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>本地浏览器实验</title>
<link rel="stylesheet" href="/style.css">
<script defer src="http://localhost:FIXTURE_PORT/denied.js"></script></head>
<body><main><h1>问候语预览</h1>
<label for="name">称呼</label><input id="name">
<button id="preview" type="button">预览</button>
<p id="result" aria-live="polite"></p></main>
<script>
document.querySelector('#preview').addEventListener('click', () => {
  const name = document.querySelector('#name').value;
  document.querySelector('#result').textContent = `你好，${name}！`;
});
</script></body></html>"""


def _fixture_handler(requests):
    class Fixture(LocalHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            requests.append(path)
            port = str(self.server.server_port)
            if path == "/":
                page = DEMO_PAGE.replace("FIXTURE_PORT", port)
                self.respond(200, page.encode(), headers=(("Content-Type", "text/html; charset=utf-8"),))
            elif path == "/style.css":
                self.respond(200, b"body { font: 1rem sans-serif; padding: 2rem; }", headers=(("Content-Type", "text/css"),))
            elif path == "/redirect":
                self.respond(302, headers=(("Location", f"http://localhost:{port}/denied"),))
            else:
                self.respond(404)

        do_HEAD = do_GET

    return Fixture


def _proxy_handler(fixture_address, policy, record_event):
    class Proxy(LocalHandler):
        def do_GET(self):
            decision = policy.check(self.path, self.command)
            if decision or self.headers.get("Upgrade"):
                self.deny(decision or "upgrade-denied")
                return

            # 始终连接实验站的固定套接字，不根据 URL 查 DNS 或打开任意主机端口。
            parts = urlsplit(self.path)
            target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
            connection = HTTPConnection(*fixture_address, timeout=3)
            try:
                connection.request(self.command, target)
                upstream = connection.getresponse()
                content = upstream.read(MAX_BODY_BYTES + 1)
                if len(content) > MAX_BODY_BYTES:
                    raise ValueError("Fixture response too large")
                status = upstream.status
                headers = tuple(
                    (name, value) for name, value in upstream.getheaders()
                    if name.lower() in {"content-type", "location"}
                )
            except (HTTPException, OSError, ValueError):
                self.record("upstream-error", 502)
                self.respond(502)
                return
            finally:
                connection.close()

            # 302 原样交还浏览器，浏览器的下一跳仍需重新经过代理。
            self.record("allow", status)
            self.respond(status, content, headers=headers)

        do_HEAD = do_GET

        def do_CONNECT(self):
            self.deny("method-denied")

        do_POST = do_CONNECT

        def deny(self, reason):
            self.record(reason, 403)
            self.respond(403)

        def record(self, decision, status):
            record_event("proxy", method=self.command, decision=decision, status=status)

    return Proxy


@dataclass
class DemoNetwork:
    origin: str
    proxy_address: tuple[str, int]
    policy: NetworkPolicy
    fixture_requests: list[str]
    events: list[dict]
    record_event: Callable[..., None]


@contextmanager
def demo_network():
    requests, events = [], []
    session_id = uuid4().hex

    def record_event(layer, **details):
        events.append({"timestamp": datetime.now(timezone.utc).isoformat(), "session_id": session_id,
                       "layer": layer, **details})

    with _serve(_fixture_handler(requests)) as fixture_address:
        origin = f"http://{fixture_address[0]}:{fixture_address[1]}"
        policy = NetworkPolicy(frozenset({origin}), frozenset({"localhost"}))
        with _serve(_proxy_handler(fixture_address, policy, record_event)) as proxy_address:
            yield DemoNetwork(origin, proxy_address, policy, requests, events, record_event)
