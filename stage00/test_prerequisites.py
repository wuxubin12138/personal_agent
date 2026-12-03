import unittest

from stage00.__main__ import exercise


class PrerequisiteTests(unittest.IsolatedAsyncioTestCase):
    async def test_context_releases_workspace_and_preserves_protocol_order(self):
        trace, cleaned = await exercise()
        self.assertEqual([item["role"] for item in trace], ["user", "assistant", "tool"])
        self.assertEqual(trace[1]["tool_calls"][0]["id"], trace[2]["tool_call_id"])
        self.assertTrue(cleaned)
