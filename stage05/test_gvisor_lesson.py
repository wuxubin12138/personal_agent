import json
import os
import subprocess
import sys
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from stage05.gateway import compatible_model, exchange, run_demo, sandbox_command
from stage05.worker import MAX_FRAME, read_frame, write_frame


class SandboxLessonTests(unittest.TestCase):
    def test_protocol_round_trip_completes_a_model_tool_model_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            audit = Path(directory) / "audit.jsonl"
            with patch.dict(os.environ, {"AGENT_API_KEY": "secret-test-value"}):
                result = run_demo("读取课程说明", audit)
            self.assertEqual(result["answer"], "课程说明：沙箱通过宿主网关读取课程说明。")
            self.assertFalse(result["model_key_present"])
            rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["method"] for r in rows if r["event"] == "rpc_result"],
                             ["model.complete", "tool.invoke", "model.complete"])
            self.assertNotIn("secret-test-value", audit.read_text(encoding="utf-8"))

    def test_rejects_unknown_methods_and_extra_tool_authority(self):
        cases = [
            {"method": "network.forward", "params": {}},
            {"method": "tool.invoke", "params": {"name": "delete", "arguments": {}}},
            {"method": "tool.invoke", "params": {"name": "read_course_note", "arguments": {"path": "outside.txt"}}},
        ]
        for request in cases:
            with self.subTest(request=request):
                model_calls = []
                self.assert_unauthorized_exchange([{"id": 1, **request}], model_calls)
                self.assertEqual(model_calls, [])

    def test_guest_supplied_task_and_observation_are_rejected(self):
        fake_initial = {"id": 1, "method": "model.complete", "params": {
            "messages": [{"role": "user", "content": "guest task"}],
        }}
        fake_observation = {"id": 3, "method": "model.complete", "params": {
            "messages": [{"role": "user", "content": "operator task"}, {
                "role": "assistant", "tool_call": {
                    "call_id": "lesson-note", "name": "read_course_note", "arguments": {},
                },
            }, {"role": "tool", "content": "guest observation"}],
        }}
        for requests, expected_calls in (
            ([fake_initial], []),
            ([{"id": 1, "method": "model.complete", "params": {}},
              {"id": 2, "method": "tool.invoke", "params": {"name": "read_course_note", "arguments": {}}},
              fake_observation], [[{"role": "user", "content": "operator task"}]]),
        ):
            with self.subTest(requests=requests):
                model_calls = []
                self.assert_unauthorized_exchange(requests, model_calls)
                self.assertEqual(model_calls, expected_calls)

    def assert_unauthorized_exchange(self, requests, model_calls):
        class WorkerPipes:
            stdin = BytesIO()
            stdout = BytesIO()

            def poll(self):
                return 0

            def wait(self, timeout=None):
                return 0

        worker = WorkerPipes()
        for request in requests:
            write_frame(worker.stdout, request)
        worker.stdout.seek(0)
        audit_entries = []

        def audit(event, **fields):
            audit_entries.append({"event": event, **fields})

        def model(history):
            model_calls.append(list(history))
            return {"tool_call": {"call_id": "lesson-note", "name": "read_course_note", "arguments": {}}}

        with self.assertRaises(ValueError):
            exchange(worker, "operator task", audit, 2, model)
        self.assertEqual(audit_entries[-1]["decision"], "deny")

    def test_rejects_unterminated_and_oversized_frames(self):
        for data in (b'{"method":"model.complete"}', b" " * MAX_FRAME + b"\n"):
            with self.subTest(length=len(data)):
                with self.assertRaises(ValueError):
                    read_frame(BytesIO(data))

    def test_protocol_returns_model_answers_with_multibyte_characters(self):
        answer = "🧪" * 2048
        with tempfile.TemporaryDirectory() as directory:
            result = run_demo("读取课程说明", Path(directory) / "audit.jsonl",
                              model=lambda _history: {"answer": answer})
        self.assertEqual(result["answer"], answer)

    def test_live_command_explicitly_requests_gvisor_and_isolation(self):
        command = sandbox_command("agent-course-example", "agent-course-stage05")
        self.assertEqual(command[:2], ["docker", "create"])
        for flag in ("--runtime=runsc", "--network=none", "--read-only", "--cap-drop=ALL",
                     "--cpus=0.5", "--memory=128m", "--pids-limit=32", "--rm"):
            self.assertIn(flag, command)
        self.assertNotIn("--privileged", command)
        self.assertFalse(any(arg.startswith("--volume") or arg.startswith("--env") for arg in command))

    def test_docker_creates_then_starts_and_cleans_by_confirmed_id(self):
        commands = []
        container_id = "a" * 64
        launch = subprocess.Popen
        script = Path(__file__).with_name("worker.py").resolve()

        def docker_run(command, **_options):
            commands.append(command)
            outputs = {"info": b'{"runsc": {}}', "create": (container_id + "\n").encode("ascii")}
            return subprocess.CompletedProcess(command, 0, outputs.get(command[1], b""), b"")

        with tempfile.TemporaryDirectory() as directory:
            def docker_start(command, **options):
                commands.append(command)
                env = {"SystemRoot": os.environ["SystemRoot"]} if "SystemRoot" in os.environ else {}
                return launch([sys.executable, "-I", str(script)], cwd=directory, env=env, **options)

            with patch("stage05.gateway.subprocess.run", side_effect=docker_run), patch(
                "stage05.gateway.subprocess.Popen", side_effect=docker_start,
            ):
                result = run_demo("读取课程说明", Path(directory) / "audit.jsonl", live=True)
        self.assertEqual(result["answer"], "课程说明：沙箱通过宿主网关读取课程说明。")
        self.assertEqual([command[1] for command in commands], ["info", "image", "create", "start", "rm"])
        self.assertEqual(commands[-2], ["docker", "start", "-ai", container_id])
        self.assertEqual(commands[-1], ["docker", "rm", "-f", container_id])

    def test_creation_timeout_cleans_by_name_and_keeps_both_errors(self):
        commands = []

        def docker_run(command, **_options):
            commands.append(command)
            if command[1] == "create":
                raise subprocess.TimeoutExpired(command, 8)
            if command[1] == "rm":
                return subprocess.CompletedProcess(command, 1, b"", b"daemon disconnected")
            return subprocess.CompletedProcess(command, 0, b'{"runsc": {}}', b"")

        with tempfile.TemporaryDirectory() as directory:
            audit = Path(directory) / "audit.jsonl"
            with patch("stage05.gateway.subprocess.run", side_effect=docker_run):
                with self.assertRaisesRegex(TimeoutError, "创建容器超时") as raised:
                    run_demo("读取课程说明", audit, live=True)
            rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[-1]["status"], "timeout")
        self.assertEqual([command[1] for command in commands], ["info", "image", "create", "rm"])
        name = commands[-2][commands[-2].index("--name") + 1]
        self.assertEqual(commands[-1], ["docker", "rm", "-f", name])
        self.assertIn(f"无法确认实验容器 {name} 已清理", raised.exception.__notes__[0])

    def test_compatible_api_credentials_stay_with_the_host_gateway(self):
        requests = []

        class ModelEndpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers["Authorization"], body))
                if len(body["messages"]) == 1:
                    message = {"tool_calls": [{"id": "client-note", "type": "function", "function": {
                        "name": "read_course_note", "arguments": "{}",
                    }}]}
                else:
                    message = {"content": "代理已完成课程任务"}
                raw = json.dumps({"choices": [{"message": message}]}).encode("ascii")
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, _format, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), ModelEndpoint) as server:
            service = Thread(target=server.serve_forever, daemon=True)
            service.start()
            try:
                with tempfile.TemporaryDirectory() as directory:
                    audit = Path(directory) / "audit.jsonl"
                    with patch.dict(os.environ, {"AGENT_API_KEY": "host-api-fixture"}):
                        model = compatible_model(f"http://127.0.0.1:{server.server_port}/v1", "fixture")
                        result = run_demo("读取课程说明", audit, model=model)
                    self.assertEqual(result["answer"], "代理已完成课程任务")
                    self.assertFalse(result["model_key_present"])
                    self.assertNotIn("host-api-fixture", audit.read_text(encoding="utf-8"))
            finally:
                server.shutdown()
                service.join()

        self.assertEqual([row[0] for row in requests], ["/v1/chat/completions"] * 2)
        self.assertEqual([row[1] for row in requests], ["Bearer host-api-fixture"] * 2)
        self.assertEqual(requests[1][2]["messages"][-1]["tool_call_id"], "client-note")
        self.assertIn("沙箱通过宿主网关读取课程说明。", requests[1][2]["messages"][-1]["content"])


if __name__ == "__main__":
    unittest.main()
