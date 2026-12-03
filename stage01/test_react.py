import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from runtime_core import ChatCompletionsModel, Harness, ScriptedModel, ToolCall, Turn
from stage01.__main__ import calculate, demo_model, tools


class ReactTests(unittest.TestCase):
    def test_invalid_api_key_error_excludes_secret_material(self):
        with self.assertRaises(ValueError) as failure:
            ChatCompletionsModel("http://127.0.0.1:1/v1", "local", "synthetic\nsecret").complete([], [])
        self.assertNotIn("synthetic", str(failure.exception))
        self.assertNotIn("secret", str(failure.exception))

    def test_truncated_model_response_is_reported_as_transport_failure(self):
        class Endpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.wfile.write(b"5\r\na")

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                model = ChatCompletionsModel(f"http://127.0.0.1:{server.server_port}/v1", "local")
                with self.assertRaisesRegex(RuntimeError, "model endpoint unavailable"):
                    model.complete([], [])
            finally:
                server.shutdown()
                thread.join()

    def test_tool_result_is_returned_to_the_model(self):
        self.assertEqual(Harness(demo_model(), tools()).run("calculate"), "结果是 14。")

    def test_invalid_calls_are_observations_not_executions(self):
        def check(messages):
            observations = [json.loads(msg["content"]) for msg in messages if msg["role"] == "tool"]
            self.assertEqual([item["error"] for item in observations], ["unknown_tool", "invalid_arguments"])
            return Turn("done")

        calls = (ToolCall("a", "other", "{}"), ToolCall("b", "calculate", '{"expression": 42}'))
        self.assertEqual(Harness(ScriptedModel([Turn(calls=calls), check]), tools()).run("run"), "done")

    def test_loop_has_a_step_budget(self):
        call = ToolCall("a", "calculate", '{"expression": "1+1"}')
        model = ScriptedModel([Turn(calls=(call,))])
        with self.assertRaisesRegex(RuntimeError, "step budget"):
            Harness(model, tools(), max_steps=1).run("run")

    def test_calculator_only_accepts_bounded_arithmetic(self):
        self.assertEqual(calculate("-(2 + 3) ** 2 + 9 // 2"), -21)
        for expression in ("min(1, 2)", "2**9999", "1/0", "1e999", "True"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                calculate(expression)

    def test_compatible_endpoint_round_trip(self):
        received = []

        class Endpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((self.path, self.headers.get("Authorization"), data))
                if len(received) == 1:
                    message = {"content": None, "tool_calls": [{"id": "call_lesson", "type": "function",
                        "function": {"name": "calculate", "arguments": '{"expression": "2+3"}'}}]}
                else:
                    message = {"content": "API final answer"}
                body = json.dumps({"choices": [{"message": message}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                model = ChatCompletionsModel(f"http://127.0.0.1:{server.server_port}/v1", "local", "lesson-key")
                self.assertEqual(Harness(model, tools()).run("2+3"), "API final answer")
            finally:
                server.shutdown()
                thread.join()

        path, auth, first = received[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(auth, "Bearer lesson-key")
        self.assertEqual(first["tools"][0]["function"]["name"], "calculate")
        self.assertEqual(received[1][2]["messages"][-1]["tool_call_id"], "call_lesson")
        self.assertEqual(json.loads(received[1][2]["messages"][-1]["content"])["value"], 5)
