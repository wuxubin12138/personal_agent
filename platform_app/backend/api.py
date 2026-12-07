# coding: utf-8
# @Author: wuxubin
"""HTTP transport for the local Web workspace."""

import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .service import WorkspaceError


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
STATIC_ASSETS = {
    "/": (FRONTEND_DIR / "index.html", "text/html; charset=utf-8"),
    "/assets/workspace.css": (FRONTEND_DIR / "static" / "workspace.css", "text/css; charset=utf-8"),
    "/assets/workspace.js": (FRONTEND_DIR / "static" / "workspace.js", "text/javascript; charset=utf-8"),
}
POST_ROUTES = frozenset({
    "/api/chat", "/api/sessions", "/api/model", "/api/approvals", "/api/mcp/tools",
    "/api/mcp/servers", "/api/skills",
})
ERROR_STATUSES = {"invalid": 400, "forbidden": 403, "not_found": 404, "conflict": 409, "upstream": 502}
MAX_JSON_BYTES = 8192
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # Socket read deadline, independent of the provider's model timeout.

    def send_body(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.send_body(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def allowed_request(self, *, writing=False):
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host") != [host]:
            return False
        if writing:
            origin = self.headers.get_all("Origin", [])
            return (origin in ([], [f"http://{host}"])
                    and self.headers.get_all("X-Agent-Request") == ["1"])
        return True

    def do_GET(self):
        if not self.allowed_request():
            self.send_json(403, {"error": "forbidden"})
            return

        service = self.server.service
        try:
            if self.path == "/api/model":
                self.send_json(200, service.get_model())
            elif self.path == "/api/mcp/servers":
                self.send_json(200, service.list_mcp_servers())
            elif self.path == "/api/skills":
                self.send_json(200, service.get_skills())
            elif self.path == "/api/sessions":
                self.send_json(200, service.list_sessions())
            elif self.path.startswith("/api/sessions/"):
                session_id = self.path.removeprefix("/api/sessions/")
                self.send_json(200, service.get_session(session_id))
            elif self.path in STATIC_ASSETS:
                path, mime = STATIC_ASSETS[self.path]
                try:
                    contents = path.read_bytes()
                except FileNotFoundError:
                    self.send_json(404, {"error": "not_found"})
                else:
                    self.send_body(200, contents, mime)
            else:
                self.send_json(404, {"error": "not_found"})
        except WorkspaceError as error:
            self.send_json(ERROR_STATUSES[error.code], {"error": str(error)})

    def do_POST(self):
        if not self.allowed_request(writing=True):
            self.send_json(403, {"error": "forbidden"})
            return
        if self.path not in POST_ROUTES:
            self.send_json(404, {"error": "not_found"})
            return

        service = self.server.service
        if self.path == "/api/sessions":
            self.send_json(201, service.new_session())
            return
        try:
            data = self.read_json()
        except ValueError as error:
            message = {"/api/chat": "invalid_prompt", "/api/approvals": "审批请求格式有误。"}
            self.send_json(400, {"error": message.get(self.path, str(error))})
            return

        try:
            if self.path == "/api/model":
                payload = service.update_model(data)
            elif self.path == "/api/mcp/servers":
                payload = service.register_mcp_server(data.get("name"), data.get("module"))
            elif self.path == "/api/mcp/tools":
                payload = service.list_mcp_tools(data.get("server", "inventory"))
            elif self.path == "/api/skills":
                payload = service.update_skill(data)
            elif self.path == "/api/approvals":
                payload = service.decide_approval(data.get("session_id"), data.get("request_id"), data.get("approved"))
            else:
                payload = service.chat(data.get("prompt"), data.get("session_id"))
        except WorkspaceError as error:
            self.send_json(ERROR_STATUSES[error.code], {"error": str(error)})
            return
        self.send_json(202 if "pending" in payload else 200, payload)

    def read_json(self):
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
            raise ValueError("请求大小有误。")
        try:
            length = int(lengths[0])
        except ValueError:
            raise ValueError("请求大小有误。") from None
        if not 0 < length <= MAX_JSON_BYTES:
            raise ValueError("请求大小有误。")
        if self.headers.get_content_type() != "application/json":
            raise ValueError("请求应包含 JSON 对象。")
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError("请求大小有误。")
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            raise ValueError("请求应包含 JSON 对象。") from None
        if not isinstance(data, dict):
            raise ValueError("请求应包含 JSON 对象。")
        return data
