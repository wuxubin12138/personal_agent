import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runtime_core import Harness, ToolCall
from stage02.__main__ import demo_model, tools
from stage02.airlock_gateway import Airlock, AuditLog, Workspace


class AirlockTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = Workspace(self.root / "workspace")
        self.toolset = {tool.name: tool for tool in tools(self.workspace)}
        self.audit = AuditLog(self.root / "audit.jsonl", "session-test")

    def call(self, gateway, name, **args):
        return gateway.dispatch(self.toolset[name], ToolCall("call-1", name, json.dumps(args)), args)

    def test_deny_and_refused_approval_preserve_file(self):
        self.workspace.write_text("note.txt", "original")
        for strategy in ("deny", "ask"):
            with self.subTest(strategy=strategy):
                gateway = Airlock({"delete_file": strategy}, self.audit, lambda request: (False, "learner"))
                self.assertFalse(self.call(gateway, "delete_file", path="note.txt")["ok"])
                self.assertEqual(self.workspace.read_text("note.txt"), "original")
        events = self.audit.read()
        self.assertEqual([event["kind"] for event in events],
                         ["action", "observation", "action", "approval", "observation"])
        self.assertEqual(events[3]["actor"], "learner")

    def test_allow_and_ask_demo_runs_through_gateway(self):
        approved = []

        def approve(request):
            approved.append(request)
            return True, "learner"

        gateway = Airlock({"write_file": "allow", "read_file": "allow", "delete_file": "ask"}, self.audit, approve)
        result = Harness(demo_model(), list(self.toolset.values()), gateway.dispatch).run("演示")
        self.assertIn("已删除", result)
        self.assertEqual(len(approved), 1)
        self.assertFalse((self.workspace.root / "lesson.txt").exists())
        self.assertNotIn("仅供演示的正文", self.audit.path.read_text(encoding="utf-8"))

    def test_workspace_rejects_outside_paths_and_linked_files(self):
        outside = self.root / "outside.txt"
        outside.write_text("untouched", encoding="utf-8")
        os.link(outside, self.workspace.root / "linked.txt")
        gateway = Airlock({"write_file": "allow"}, self.audit)
        for path in ("../outside.txt", str(outside), "note.txt:alternate", "linked.txt", "CON.txt"):
            with self.subTest(path=path):
                self.assertFalse(self.call(gateway, "write_file", path=path, text="changed")["ok"])
        self.assertEqual(outside.read_text(encoding="utf-8"), "untouched")

    def test_command_is_fixed_and_policy_is_default_deny(self):
        self.assertFalse(self.call(Airlock({}, self.audit), "run_command", task="python_version")["ok"])
        gateway = Airlock({"run_command": "allow"}, self.audit)
        self.assertIn("Python 3.", self.call(gateway, "run_command", task="python_version")["value"])
        self.assertFalse(self.call(gateway, "run_command", task="arbitrary", argv=["anything"])["ok"])

    def test_policy_must_be_outside_of_the_model_writable_workspace(self):
        policy = self.workspace.root / "policy.json"
        policy.write_text('{"delete_file":"allow"}', encoding="utf-8")
        result = subprocess.run([sys.executable, "-X", "utf8", "-m", "stage02", "--workspace", str(self.workspace.root),
                                 "--audit", str(self.audit.path), "--policy", str(policy)],
                                capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("policy file must be outside", result.stderr)

    def test_interrupting_approval_keeps_the_audit_correlated(self):
        def interrupt(request):
            raise KeyboardInterrupt

        gateway = Airlock({"delete_file": "ask"}, self.audit, interrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.call(gateway, "delete_file", path="lesson.txt")
        events = self.audit.read()
        self.assertEqual([event["kind"] for event in events], ["action", "approval", "observation"])
        self.assertEqual([event["call_id"] for event in events], ["call-1"] * 3)
        self.assertFalse(events[1]["allowed"])
        self.assertEqual(events[2]["error"], "interrupted")

    def test_audit_correlates_distinct_long_ids(self):
        gateway = Airlock({}, self.audit)
        for suffix in ("x", "y"):
            gateway.reject(ToolCall("a" * 180 + suffix, "unknown", "{}"), "unknown_tool")
        first, first_result, second, second_result = self.audit.read()
        self.assertNotEqual(first["call_id"], second["call_id"])
        self.assertEqual(first["call_id"], first_result["call_id"])
        self.assertEqual(second["call_id"], second_result["call_id"])
