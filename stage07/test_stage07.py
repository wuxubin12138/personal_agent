import asyncio
import importlib.util
import unittest

from stage07.runtime import DEFAULT_ITEMS, InventoryPlan, execute_plan, run_review, verify_report


class ReviewTests(unittest.TestCase):
    def test_verifier_requires_a_complete_and_accurate_report(self):
        self.assertEqual(verify_report({"item_count": 3, "total": 12, "unit": "件"}, DEFAULT_ITEMS), [])
        self.assertIn("unit", verify_report({"item_count": 3, "total": 12}, DEFAULT_ITEMS))
        self.assertIn("total", verify_report({"item_count": 3, "total": 11, "unit": "件"}, DEFAULT_ITEMS))

    def test_review_repairs_one_known_issue_and_rechecks(self):
        result = run_review()
        self.assertEqual(result.status, "accepted")
        self.assertEqual(result.report, {"item_count": 3, "total": 12, "unit": "件"})
        self.assertEqual(result.repairs, 1)
        self.assertEqual([event["kind"] for event in result.events], [
            "plan_summary", "action", "observation", "verification", "revision", "verification",
        ])
        self.assertEqual(result.events[1]["call_id"], result.events[2]["call_id"])

    def test_zero_repair_budget_preserves_failed_verification(self):
        result = run_review(max_repairs=0)
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.repairs, 0)
        self.assertNotIn("unit", result.report)

    def test_unrecognized_failure_is_not_auto_repaired(self):
        result = run_review(total_tool=lambda items: 100)
        self.assertEqual(result.status, "needs_review")
        self.assertEqual(result.repairs, 0)
        self.assertEqual(result.report["total"], 100)

    def test_report_input_has_a_bounded_integer_schema(self):
        with self.assertRaises(ValueError):
            run_review(items=(("invalid", True),))

    def test_executor_rejects_a_plan_for_an_unregistered_tool(self):
        plan = InventoryPlan(summary="Unexpected plan", tool="unregistered")
        with self.assertRaises(PermissionError):
            execute_plan(plan, DEFAULT_ITEMS)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK is unavailable")
class MCPTests(unittest.TestCase):
    def test_stdio_roundtrip_uses_the_fixed_inventory_tool(self):
        from stage07.mcp_client import fetch_total

        self.assertEqual(asyncio.run(fetch_total((("笔记本", 7), ("铅笔", 2)))), 9)
