import uuid
from dataclasses import dataclass


DEFAULT_ITEMS = (("笔记本", 7), ("铅笔", 2), ("橡皮", 3))


def validate_items(items):
    if not isinstance(items, (list, tuple)) or not 1 <= len(items) <= 30:
        raise ValueError("Expected 1–30 inventory rows")
    for row in items:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError("Each inventory row must contain a label and quantity")
        label, quantity = row
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError("Inventory labels must have 1–100 characters")
        if type(quantity) is not int or not 0 <= quantity <= 1000:
            raise ValueError("Inventory quantities must be integers from 0 to 1000")


def inventory_total(items):
    validate_items(items)
    return sum(quantity for _, quantity in items)


def verify_report(report, items):
    """Check the output against input data and a fixed contract, without tool access."""
    errors = []
    count = report.get("item_count")
    total = report.get("total")
    if type(count) is not int or count != len(items):
        errors.append("item_count")
    if type(total) is not int or total != sum(quantity for _, quantity in items):
        errors.append("total")
    if report.get("unit") != "件":
        errors.append("unit")
    if set(report).difference({"item_count", "total", "unit"}):
        errors.append("unexpected_fields")
    return errors


@dataclass
class ReviewResult:
    status: str
    report: dict
    repairs: int
    events: list[dict]


@dataclass(frozen=True)
class InventoryPlan:
    summary: str
    tool: str


def plan_inventory():
    return InventoryPlan(summary="核对库存数量并输出带单位的摘要。", tool="inventory_total")


def execute_plan(plan: InventoryPlan, items, total_tool=inventory_total):
    if plan.tool != "inventory_total":
        raise PermissionError("The inventory executor permits only inventory_total")
    # Deliberate omission lets the lesson demonstrate external verification and revision.
    return {"item_count": len(items), "total": total_tool(items)}


def run_review(items=DEFAULT_ITEMS, max_repairs: int = 1, total_tool=inventory_total) -> ReviewResult:
    validate_items(items)
    # Freeze the input so a caller cannot alter the evidence during this task.
    items = tuple((label, quantity) for label, quantity in items)
    if type(max_repairs) is not int or max_repairs not in (0, 1):
        raise ValueError("Repair budget may be zero or one")

    session_id = uuid.uuid4().hex
    call_id = uuid.uuid4().hex
    plan = plan_inventory()
    events = [{"kind": "plan_summary", "session_id": session_id, "role": "planner",
               "summary": plan.summary}]
    events.append({"kind": "action", "session_id": session_id, "call_id": call_id,
                   "role": "executor", "tool": plan.tool, "policy": "allow"})
    report = execute_plan(plan, items, total_tool)
    events.append({"kind": "observation", "session_id": session_id, "call_id": call_id,
                   "role": "executor", "total": report["total"]})
    errors = verify_report(report, items)
    events.append({"kind": "verification", "session_id": session_id, "role": "verifier", "errors": errors})
    repairs = 0
    if errors == ["unit"] and max_repairs:
        report["unit"] = "件"
        repairs = 1
        events.append({"kind": "revision", "session_id": session_id, "role": "executor", "field": "unit"})
        errors = verify_report(report, items)
        events.append({"kind": "verification", "session_id": session_id, "role": "verifier", "errors": errors})

    return ReviewResult("needs_review" if errors else "accepted", report, repairs, events)
