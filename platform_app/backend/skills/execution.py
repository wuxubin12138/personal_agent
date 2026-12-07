"""Run a user-selected skill with its declared tool."""

import json

from runtime_core import ScriptedModel, ToolCall, Turn

from ..agent import create_agent


def run_skill(skill, task, model=None):
    if model is not None and not task.lstrip().startswith("["):
        # The operator explicitly selected these instructions for this turn.
        prompt = (
            f"已选择技能：{skill.name}\n报告标题：{skill.heading}\n"
            f"技能说明：\n{skill.instructions}\n\n本次任务：\n{task}"
        )
        return create_agent(model, enabled_tools={skill.tool}).run(prompt)

    try:
        items = json.loads(task)
        if not isinstance(items, list):
            raise ValueError
    except (ValueError, RecursionError):
        return f'请输入 /skill {skill.name} [["笔记本", 7], ["铅笔", 2]]'

    call = ToolCall("skill-inventory-1", skill.tool, json.dumps({"items": items}))

    def format_report(messages):
        result = json.loads(messages[-1]["content"])
        if result["ok"]:
            return Turn(f"{skill.heading}\n库存合计 {result['value']} 件。")
        if result.get("error") == "denied":
            return Turn("权限网关拒绝了库存工具。")
        return Turn("库存查询失败，请检查输入或 MCP 服务。")

    scripted = ScriptedModel([Turn(calls=(call,)), format_report])
    return create_agent(scripted, enabled_tools={skill.tool}).run(task)
