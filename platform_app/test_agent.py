import json
import sys
import unittest
from unittest.mock import patch

from platform_app.__main__ import main
from platform_app.backend.agent import create_agent
from runtime_core import ScriptedModel, ToolCall, Turn


class TerminalAgentTests(unittest.TestCase):
    def test_live_cli_allows_an_explicit_model_timeout(self):
        with (patch.object(sys, "argv", ["platform_app", "--live", "--model-timeout", "150"]),
              patch("platform_app.__main__.configured_model") as configured,
              patch("builtins.input", return_value="/exit")):
            main()
        configured.assert_called_once_with(timeout=150)

    def test_calculator_accepts_different_expressions_from_user_input(self):
        for request, expected in (("请计算 2 + 3 * 4", "14"), ("计算 (18 + 6) / 3", "8.0")):
            with self.subTest(request=request):
                self.assertEqual(create_agent().run(request), f"结果是 {expected}。")

    def test_second_model_turn_receives_the_actual_tool_observation(self):
        def follow_up(messages):
            self.assertEqual(messages[-1]["tool_call_id"], "test-call")
            self.assertEqual(json.loads(messages[-1]["content"]), {"ok": True, "value": 7})
            return Turn("工具返回了 7。")

        call = ToolCall("test-call", "calculate", '{"expression":"10 - 3"}')
        model = ScriptedModel([Turn(calls=(call,)), follow_up])
        self.assertEqual(create_agent(model).run("计算 10 - 3"), "工具返回了 7。")

    def test_offline_mode_explains_its_available_input(self):
        self.assertIn("请计算", create_agent().run("你好"))
