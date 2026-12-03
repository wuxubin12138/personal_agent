import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from stage06.runtime import DecisionConflict, Store
from stage06.web import create_server


class StoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "lab.sqlite3"
        self.store = Store(self.path)

    def test_pending_call_survives_restart_and_runs_only_once(self):
        session_id = self.store.start("根据审计资料写一条备忘")
        pending = self.store.snapshot(session_id)
        self.assertEqual(pending["status"], "pending")
        self.assertIsNone(pending["note"])
        self.assertEqual(pending["events"][-1]["kind"], "approval")

        restarted = Store(self.path)
        restarted.resolve(session_id, pending["call_id"], "approve")
        result = restarted.snapshot(session_id)
        self.assertIn("审计日志", result["note"])
        self.assertEqual(result["status"], "finished")
        self.assertEqual([m["role"] for m in result["messages"]],
                         ["user", "assistant", "tool", "assistant"])
        self.assertEqual([e["kind"] for e in result["events"]], [
            "plan_summary", "action", "observation", "action", "approval",
            "approval", "observation", "completion",
        ])
        self.assertTrue(all(e["session_id"] == session_id for e in result["events"]))
        self.assertEqual(result["events"][-2]["call_id"], pending["call_id"])
        self.assertEqual(result["events"][2]["details"]["source_id"], "audit")
        with self.assertRaises(DecisionConflict):
            restarted.resolve(session_id, pending["call_id"], "approve")
        self.assertEqual(restarted.snapshot(session_id), result)

    def test_rejection_is_scoped_to_its_pending_call(self):
        session_id = self.store.start("关于 Playwright 的备忘")
        pending = self.store.snapshot(session_id)
        other_session = self.store.start("关于沙箱的备忘")
        other_call = self.store.snapshot(other_session)["call_id"]
        with self.assertRaises(DecisionConflict):
            self.store.resolve(session_id, other_call, "deny")
        self.store.resolve(session_id, pending["call_id"], "deny")
        result = self.store.snapshot(session_id)
        self.assertIsNone(result["note"])
        self.assertEqual(result["status"], "denied")
        self.assertIn("Playwright", result["messages"][1]["content"])

    def test_approvals_racing_on_the_same_checkpoint_execute_once(self):
        session_id = self.store.start("审计")
        call_id = self.store.snapshot(session_id)["call_id"]
        barrier = threading.Barrier(2)
        outcomes = []

        def approve():
            barrier.wait(timeout=2)
            try:
                self.store.resolve(session_id, call_id, "approve")
            except DecisionConflict:
                outcomes.append("conflict")
            else:
                outcomes.append("finished")

        workers = [threading.Thread(target=approve) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=3)
        self.assertCountEqual(outcomes, ["finished", "conflict"])
        self.assertEqual(self.store.snapshot(session_id)["status"], "finished")


class WebTests(unittest.TestCase):
    def test_browser_form_escapes_prompt_and_checks_csrf(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "lab.sqlite3")
            with create_server(store, port=0) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}"
                    with urlopen(url, timeout=3) as response:
                        page = response.read().decode()
                    token = re.search(r'name="token" value="([a-f0-9]+)"', page)[1]
                    body = urlencode({"prompt": "审计 <script>", "token": token}).encode()
                    with urlopen(url + "/start", body, timeout=3) as response:
                        page = response.read().decode()
                        session_url = response.url
                    self.assertIn("&lt;script&gt;", page)
                    self.assertNotIn("<script>", page)
                    call_id = re.search(r'name="call_id" value="([a-f0-9]+)"', page)[1]
                    fields = {"session_id": session_url.rsplit("=", 1)[1],
                              "call_id": call_id, "decision": "approve", "token": "invalid"}
                    with self.assertRaises(HTTPError) as error:
                        urlopen(url + "/resolve", urlencode(fields).encode(), timeout=3)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
                    with self.assertRaises(HTTPError) as error:
                        urlopen(Request(url, headers={"Host": "outside.test"}), timeout=3)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
                    fields["token"] = token
                    with urlopen(url + "/resolve", urlencode(fields).encode(), timeout=3) as response:
                        self.assertIn("已完成", response.read().decode())
                finally:
                    server.shutdown()
                    worker.join(timeout=3)
