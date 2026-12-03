"""用同一条 ReAct 调用链演示浏览器工具与网络策略。"""

import json
from contextlib import nullcontext

from runtime_core import Harness, ScriptedModel, Tool, ToolCall, Turn, direct_dispatch
from stage03.browser import browser_tools
from stage03.network import demo_network


def _registered_tools(browser):
    string = {"type": "string"}
    return (
        Tool("browser_open", "打开课程实验站页面", {"url": string}, browser.open, ("url",)),
        Tool("browser_fill", "向页面输入框填写文字", {"selector": string, "text": string}, browser.fill,
             ("selector", "text")),
        Tool("browser_click", "点击当前实验页中的按钮", {"selector": string}, browser.click, ("selector",)),
        Tool("browser_extract", "提取当前实验页的元素可见文本", {"selector": string}, browser.extract,
             ("selector",)),
    )


def _scripted_model(origin, name):
    def step(index, tool, args):
        def next_turn(messages):
            if index > 1 and not json.loads(messages[-1]["content"])["ok"]:
                return Turn("前一步浏览器操作未完成。")
            return Turn(calls=(ToolCall(str(index), tool, json.dumps(args, ensure_ascii=False)),))

        return next_turn

    def answer(messages):
        result = json.loads(messages[-1]["content"])
        return Turn(result["value"] if result["ok"] else "未能读取问候语。")

    return ScriptedModel([
        step(1, "browser_open", {"url": origin}),
        step(2, "browser_fill", {"selector": "#name", "text": name}),
        step(3, "browser_click", {"selector": "#preview"}),
        step(4, "browser_extract", {"selector": "#result"}),
        answer,
    ])


def _run_agent(network, browser, name, model, task):
    from playwright.sync_api import Error

    tools = _registered_tools(browser)
    allowed = {tool.name for tool in tools}

    def record(call, decision):
        label = call.name if call.name in allowed else "unknown_tool"
        network.record_event("airlock", tool=label, decision=decision)

    def dispatch(tool, call, args):
        if tool.name not in allowed:
            record(call, "deny")
            return {"ok": False, "error": "tool_denied"}
        try:
            result = direct_dispatch(tool, call, args)
        except Error:
            result = {"ok": False, "error": "browser_operation_failed"}
        record(call, "allow" if result["ok"] else result["error"])
        return result

    if task is None:
        prompt = (
            f"打开本地课程实验页面 {network.origin}，在 #name 填写 {json.dumps(name, ensure_ascii=False)}，"
            "点击 #preview，再读取 #result 文本。回复读取到的文本。"
        )
        if model is None:
            model = _scripted_model(network.origin, name)
    else:
        prompt = (
            f"本次课程的实验页面地址为 {network.origin}/。"
            "实验页的输入框是 #name，预览按钮是 #preview，结果区域是 #result。"
            f"\n用户任务：{task}"
        )
    return Harness(model, tools, dispatch=dispatch, on_rejection=record).run(prompt)


def run_demo(name="本地 Agent", model=None, *, task=None, audit_path=None):
    if task is not None and (not task.strip() or model is None):
        raise ValueError("自然语言任务需要非空文本和已配置的模型")
    if audit_path is not None:
        audit_path.parent.mkdir(parents=True, exist_ok=True)
    scope = audit_path.open("a", encoding="utf-8", newline="\n") if audit_path is not None else nullcontext()
    events = []
    with scope as audit:
        try:
            with demo_network() as network:
                events = network.events
                with browser_tools(network) as browser:
                    answer = _run_agent(network, browser, name, model, task)
        finally:
            # 只保存各层生成的结构化摘要，具体参数、URL 和观察文本留在会话内。
            if audit is not None:
                audit.writelines(json.dumps(event, ensure_ascii=True) + "\n" for event in events)
    return answer, events
