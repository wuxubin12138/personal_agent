"""Tool registration and Agent construction shared by the CLI and Web workspace."""

import json
import re
import webbrowser

from arithmetic import calculate
from runtime_core import Harness, Tool, ToolCall, Turn, direct_dispatch

from .airlock import make_dispatch
from .process_runner import run_worker
from .mcp.inventory import inventory_tool


BAIDU_URL = "https://www.baidu.com/"
BAIDU_DESCRIPTION = "用默认浏览器打开百度首页"


class CalculatorDemo:
    """An offline model substitute driven by the prompt and the tool result."""

    def complete(self, messages: list[dict], schemas: list[dict]) -> Turn:
        last = messages[-1]
        if last["role"] == "tool":
            result = json.loads(last["content"])
            if last["tool_call_id"] == "inventory-1":
                if result["ok"]:
                    return Turn(f"库存合计 {result['value']} 件。")
                if result.get("error") == "denied":
                    return Turn("权限网关拒绝了库存工具。")
                return Turn("库存查询失败，请检查输入或 MCP 服务。")
            if last["tool_call_id"] == "note-1":
                if result["ok"]:
                    return Turn(f"临时便笺内容是 {result['value']}。")
                return Turn("子进程未能完成记录。")
            if last["tool_call_id"] == "browser-1":
                if result["ok"] and result["value"]:
                    return Turn("已请求默认浏览器打开百度。")
                return Turn("未能启动浏览器。")
            if result["ok"]:
                return Turn(f"结果是 {result['value']}。")
            return Turn("计算失败，请检查算式。")

        prompt = last["content"].strip()
        if prompt == "/inventory" or prompt.startswith("/inventory "):
            try:
                items = json.loads(prompt.removeprefix("/inventory").strip())
            except (ValueError, RecursionError):
                return Turn('请输入 /inventory [["笔记本", 7], ["铅笔", 2]]')

            arguments = json.dumps({"items": items}, ensure_ascii=True)
            return Turn(calls=(ToolCall("inventory-1", "inventory_total", arguments),))
        if prompt.startswith("记录 "):
            arguments = json.dumps({"text": prompt.removeprefix("记录 ")})
            return Turn(calls=(ToolCall("note-1", "write_note", arguments),))

        match = re.fullmatch(r"(?:请\s*)?计算\s*[:：]?\s*(.+)", last["content"].strip())
        if last["content"].strip() == "打开百度":
            return Turn(calls=(ToolCall("browser-1", "open_baidu", "{}"),))
        if not match:
            return Turn("离线模式支持「请计算 2 + 3 * 4」这样的指令。")
        arguments = json.dumps({"expression": match.group(1)})
        return Turn(calls=(ToolCall("calculator-1", "calculate", arguments),))


def calculate_points(expression: str) -> str:
    return f"{calculate(expression)} 分"


def open_baidu() -> bool:
    return webbrowser.open(BAIDU_URL, new=2)


def browser_tool() -> Tool:
    return Tool("open_baidu", BAIDU_DESCRIPTION, {}, open_baidu)


def create_agent(model=None, *, dispatch=None, note_runner=run_worker, enabled_tools=None) -> Harness:
    calculator = Tool(
        name="calculate",
        description="计算由数字和运算符组成的表达式",
        properties={"expression": {"type": "string"}},
        handler=calculate,
        required=("expression",),
    )
    browser = browser_tool()

    note = Tool(
        name="write_note",
        description="把文字写入临时便笺并读回",
        properties={"text": {"type": "string"}},
        handler=note_runner,
        required=("text",),
    )

    tools = [tool for tool in (calculator, browser, note) if enabled_tools is None or tool.name in enabled_tools]
    if enabled_tools is not None and "inventory_total" in enabled_tools:
        tools.append(inventory_tool())
    return Harness(
        CalculatorDemo() if model is None else model,
        tools,
        dispatch=make_dispatch(dispatch or direct_dispatch),
    )
