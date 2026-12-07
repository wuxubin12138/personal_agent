import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from platform_app.backend.session_store import SessionStore
from platform_app.web import create_server


class WebModelTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.database = root / "chat.sqlite3"
        audit = patch("platform_app.backend.airlock.AUDIT_PATH", root / "audit.jsonl")
        audit.start()
        self.addCleanup(audit.stop)
        self.app = self.serve(create_server(SessionStore(self.database), port=0))

    def serve(self, server):
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()

        def close():
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(close)
        return server

    def request(self, method, path, data=None, *, same_origin=True, timeout=5):
        with_headers = {"X-Agent-Request": "1", "Content-Type": "application/json"}
        if not same_origin:
            with_headers["Origin"] = "https://foreign.invalid"
        connection = HTTPConnection("127.0.0.1", self.app.server_port, timeout=timeout)
        try:
            connection.request(method, path, json.dumps(data) if data is not None else None, with_headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_workspace_serves_page_and_same_origin_assets(self):
        assets = (
            ("/", "text/html", b"/assets/workspace.js"),
            ("/assets/workspace.js", "text/javascript", b'"/api/chat"'),
            ("/assets/workspace.css", "text/css", b".composer"),
        )
        with closing(HTTPConnection("127.0.0.1", self.app.server_port, timeout=5)) as connection:
            for url, content_type, marker in assets:
                with self.subTest(url=url):
                    connection.request("GET", url)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get_content_type(), content_type)
                    self.assertIn(marker, response.read())

    def test_mcp_registration_lists_aliases_without_starting_a_server(self):
        registry = self.database.parent / "servers.toml"
        payload = {"name": "inventory-lab", "module": "stage07.mcp_server"}
        with (patch("platform_app.backend.mcp.client.CONFIG_PATH", registry),
              patch("platform_app.backend.mcp.client.open_mcp_session",
                    side_effect=AssertionError("Listing and saving must not start MCP"))):
            self.assertEqual(self.request("GET", "/api/mcp/servers"), (200, {"servers": []}))
            self.assertEqual(self.request("POST", "/api/mcp/servers", payload, same_origin=False)[0], 403)
            self.assertEqual(self.request("POST", "/api/mcp/servers", {**payload, "module": "unknown"})[0], 400)
            self.assertEqual(self.request("POST", "/api/mcp/servers", payload),
                             (200, {"servers": ["inventory-lab"]}))
            self.assertEqual(self.request("GET", "/api/mcp/servers"), (200, {"servers": ["inventory-lab"]}))

    @unittest.skipUnless(find_spec("mcp"), "optional MCP SDK is unavailable")
    def test_registered_alias_discovery_and_offline_skill_run_through_real_mcp(self):
        registry = self.database.parent / "servers.toml"
        skills = self.database.parent / "skills"
        registry.write_text('[servers.inventory]\nmodule = "stage07.mcp_server"\n', encoding="utf-8")
        authored = {"name": "stock-check", "description": "核对总库存", "heading": "课后核对",
                    "instructions": "调用库存工具，将总数以件为单位呈现。"}
        prompt = '/skill stock-check [["笔记本", 7], ["铅笔", 2]]'
        with (patch("platform_app.backend.mcp.client.CONFIG_PATH", registry),
              patch("platform_app.backend.skills.SKILLS_ROOT", skills)):
            status, _ = self.request("POST", "/api/mcp/servers",
                                     {"name": "exercise", "module": "stage07.mcp_server"})
            self.assertEqual(status, 200)
            self.assertEqual(self.request("POST", "/api/mcp/tools", {"server": "missing"})[0], 400)
            self.assertEqual(self.request("POST", "/api/mcp/tools", {"server": "exercise"}, timeout=20),
                             (200, {"server": "exercise", "tools": ["inventory_total"]}))
            self.assertEqual(self.request("POST", "/api/skills", authored, same_origin=False)[0], 403)
            status, body = self.request("POST", "/api/skills", authored)
            self.assertEqual(status, 200)
            self.assertIn({"name": "stock-check", "description": "核对总库存", "tool": "inventory_total"}, body["skills"])
            self.assertEqual(self.request("GET", "/api/skills"), (200, body))
            session = self.request("POST", "/api/sessions")[1]["session_id"]
            self.assertEqual(self.request("POST", "/api/chat", {"session_id": session, "prompt": prompt}, timeout=20),
                             (200, {"answer": "课后核对\n库存合计 9 件。"}))
            self.assertEqual(self.request("GET", f"/api/sessions/{session}")[1]["turns"][-1]["prompt"], prompt)
        from platform_app.backend.airlock import AUDIT_PATH

        rows = [json.loads(line) for line in AUDIT_PATH.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["event"], row["tool"]) for row in rows],
                         [("action", "inventory_total"), ("observation", "inventory_total")])
        self.assertTrue(rows[-1]["ok"])
        self.assertIn("调用库存工具", (skills / "stock-check" / "SKILL.md").read_text(encoding="utf-8"))

    def test_browser_requires_one_approval_for_the_original_session(self):
        session = self.request("POST", "/api/sessions", {})[1]["session_id"]
        other = self.request("POST", "/api/sessions", {})[1]["session_id"]
        chat = {"session_id": session, "prompt": "打开百度"}

        with patch("platform_app.backend.agent.webbrowser.open", return_value=True) as launch:
            status, body = self.request("POST", "/api/chat", chat)
            self.assertEqual(status, 202)
            self.assertEqual(body["pending"]["target_url"], "https://www.baidu.com/")
            request_id = body["pending"]["request_id"]
            approval = {"session_id": session, "request_id": request_id, "approved": True}
            self.assertEqual(self.request("GET", f"/api/sessions/{session}")[1]["pending"], body["pending"])
            self.assertIsNone(self.request("GET", f"/api/sessions/{other}")[1].get("pending"))
            self.assertEqual(self.request("POST", "/api/chat", chat)[0], 409)
            self.assertEqual(self.request("POST", "/api/approvals", {**approval, "session_id": other})[0], 409)
            self.assertEqual(self.request("POST", "/api/approvals", approval, same_origin=False)[0], 403)
            launch.assert_not_called()
            self.assertEqual(self.request("POST", "/api/approvals", approval),
                             (200, {"answer": "已请求默认浏览器打开百度。"}))
            self.assertEqual(self.request("POST", "/api/approvals", approval)[0], 409)
            launch.assert_called_once_with("https://www.baidu.com/", new=2)

        history = self.request("GET", f"/api/sessions/{session}")[1]
        self.assertIsNone(history.get("pending"))
        self.assertEqual(history["turns"], [{"prompt": "打开百度", "answer": "已请求默认浏览器打开百度。"}])

    def test_denied_browser_approval_records_a_result_without_launching(self):
        session = self.request("POST", "/api/sessions", {})[1]["session_id"]
        config = {"mode": "live", "base_url": "https://unused.invalid/v1", "model": "offline-approval-test"}
        self.assertEqual(self.request("POST", "/api/model", config)[0], 200)
        with (patch("platform_app.backend.agent.webbrowser.open") as launch,
              patch("builtins.input", side_effect=AssertionError("Unexpected terminal approval"))):
            status, body = self.request("POST", "/api/chat", {"session_id": session, "prompt": "请打开百度。"})
            self.assertEqual(status, 202)
            request_id = body["pending"]["request_id"]
            self.assertEqual(self.request("POST", "/api/approvals", {"session_id": session, "request_id": request_id,
                                                                    "approved": False}),
                             (200, {"answer": "已拒绝打开百度。"}))
            launch.assert_not_called()

        from platform_app.backend.airlock import AUDIT_PATH

        rows = [json.loads(line) for line in AUDIT_PATH.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["event"] for row in rows], ["action", "approval", "observation"])
        self.assertEqual({row["request_id"] for row in rows}, {request_id})
        self.assertEqual({row["session_id"] for row in rows}, {session})
        self.assertFalse(rows[1]["allowed"])
        self.assertEqual(rows[2]["error"], "rejected")

    def test_live_mode_reuses_calculator_and_does_not_return_the_key(self):
        received = []

        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((self.path, self.headers.get("Authorization"), request))
                if len(received) == 1:
                    message = {"tool_calls": [{"id": "calc-web", "type": "function", "function": {
                        "name": "calculate", "arguments": '{"expression":"6*7"}',
                    }}]}
                else:
                    message = {"content": "模型收到 42。"}
                body = json.dumps({"choices": [{"message": message}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        provider = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), Provider))
        options = {"mode": "live", "base_url": f"http://127.0.0.1:{provider.server_port}/v1", "model": "example"}
        status, settings = self.request("POST", "/api/model", {**options, "api_key": "test-model-key"})
        self.assertEqual((status, settings), (200, {**options, "has_key": True}))
        self.assertEqual(self.request("GET", "/api/model"), (200, settings))

        session_id = self.request("POST", "/api/sessions", {})[1]["session_id"]
        self.assertEqual(self.request("POST", "/api/chat", {"session_id": session_id, "prompt": "算 6*7"}),
                         (200, {"answer": "模型收到 42。"}))
        self.assertEqual(self.request("GET", f"/api/sessions/{session_id}"),
                         (200, {"turns": [{"prompt": "算 6*7", "answer": "模型收到 42。"}]}))
        self.assertEqual(received[0][0:2], ("/v1/chat/completions", "Bearer test-model-key"))
        self.assertEqual([tool["function"]["name"] for tool in received[0][2]["tools"]], ["calculate", "inventory_total"])
        self.assertEqual(json.loads(received[1][2]["messages"][-1]["content"])["value"], 42)

    def test_new_endpoint_does_not_inherit_the_old_key(self):
        initial = {"mode": "live", "base_url": "https://first.invalid/v1", "model": "test", "api_key": "first-key"}
        self.assertTrue(self.request("POST", "/api/model", initial)[1]["has_key"])
        changed = {"mode": "live", "base_url": "https://second.invalid/v1", "model": "test"}
        self.assertFalse(self.request("POST", "/api/model", changed)[1]["has_key"])

    def test_live_history_uses_only_completed_turns_from_the_same_session(self):
        incoming = []

        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                incoming.append(data["messages"])
                body = json.dumps({"choices": [{"message": {"content": "已记录。"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        provider = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), Provider))
        config = {"mode": "live", "base_url": f"http://127.0.0.1:{provider.server_port}/v1", "model": "history"}
        self.assertEqual(self.request("POST", "/api/model", config)[0], 200)
        sessions = [self.request("POST", "/api/sessions", {})[1]["session_id"] for _ in range(2)]
        for session_id, prompt in ((sessions[0], "我的颜色是蓝色"), (sessions[1], "我的颜色是红色"), (sessions[0], "我说了什么颜色？")):
            self.assertEqual(self.request("POST", "/api/chat", {"session_id": session_id, "prompt": prompt})[0], 200)

        self.assertEqual(incoming[1], [{"role": "user", "content": "我的颜色是红色"}])
        self.assertEqual(incoming[2], [
            {"role": "user", "content": "我的颜色是蓝色"},
            {"role": "assistant", "content": "已记录。"},
            {"role": "user", "content": "我说了什么颜色？"},
        ])

    def test_session_titles_are_derived_from_the_first_prompt_without_a_migration(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("INSERT INTO sessions (id) VALUES (?)", ("older-session",))
            db.executemany("INSERT INTO turns (session_id, prompt, answer) VALUES (?, ?, ?)", [
                ("older-session", "  旧会话\n第一句  ", "旧回答"),
                ("older-session", "新的追问", "新回答"),
            ])
        new_session = self.request("POST", "/api/sessions", {})[1]["session_id"]
        status, payload = self.request("GET", "/api/sessions")
        self.assertEqual(status, 200)
        self.assertEqual(payload["sessions"], [new_session, "older-session"])
        self.assertEqual(payload["titles"], {new_session: "新会话", "older-session": "旧会话 第一句"})

    def test_foreign_origin_and_invalid_config_leave_offline_mode_usable(self):
        options = {"mode": "live", "base_url": "https://provider.invalid/v1", "model": "test"}
        self.assertEqual(self.request("POST", "/api/model", options, same_origin=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/model", {**options, "base_url": "http://provider.invalid/v1"})[0], 400)
        self.assertEqual(self.request("GET", "/api/model")[1]["mode"], "offline")
        self.assertEqual(self.request("POST", "/api/chat", {"prompt": "请计算10-3"}), (200, {"answer": "结果是 7。"}))
