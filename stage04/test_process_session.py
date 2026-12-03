import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stage04.session import dispatch, run_session


class ProcessSessionTests(unittest.TestCase):
    def test_each_process_uses_a_fresh_copy_of_the_template(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "template"
            template.mkdir()
            (template / "welcome.txt").write_text("课堂模板", encoding="utf-8")
            task_dir = root / "tasks"
            task_dir.mkdir()
            audit = root / "audit.jsonl"
            with patch.dict(os.environ, {"AGENT_API_KEY": "secret-test-value"}):
                first = run_session("实验 A", audit, template, task_dir)
                second = run_session("实验 B", audit, template, task_dir)

            self.assertEqual(first["result"], "实验 A | 课堂模板 | 宿主课程说明")
            self.assertEqual(second["result"], "实验 B | 课堂模板 | 宿主课程说明")
            self.assertNotEqual(first["session_id"], second["session_id"])
            self.assertFalse(first["model_key_present"])
            self.assertFalse(second["model_key_present"])
            self.assertEqual(list(task_dir.iterdir()), [])
            self.assertEqual((template / "welcome.txt").read_text(encoding="utf-8"), "课堂模板")
            rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["event"] for r in rows if r["session_id"] == first["session_id"]],
                             ["session_started", "tool_requested", "tool_result", "session_finished"])
            self.assertNotIn("secret-test-value", audit.read_text(encoding="utf-8"))

    def test_timeout_still_cleans_up_the_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audit = root / "audit.jsonl"
            tasks = root / "tasks"
            tasks.mkdir()
            with self.assertRaises(TimeoutError):
                run_session("超时实验", audit, workspace_parent=tasks, timeout=0.001)
            self.assertEqual(list(tasks.iterdir()), [])
            self.assertIn('"status": "timeout"', audit.read_text(encoding="utf-8"))

    def test_gateway_rejects_unknown_tools_and_unexpected_arguments(self):
        for request in (
            {"tool": "delete", "arguments": {}},
            {"tool": "read_course_note", "arguments": {"path": "outside.txt"}},
        ):
            with self.subTest(request=request):
                self.assertFalse(dispatch(request)["ok"])


if __name__ == "__main__":
    unittest.main()
