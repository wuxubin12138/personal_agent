import argparse
import json
import webbrowser

from arithmetic import calculate
from lesson_cli import configured_model
from runtime_core import Harness, ScriptedModel, Tool, ToolCall, Turn


def open_docs() -> bool:
    return webbrowser.open("https://docs.python.org/3/", new=2)


def tools(include_browser: bool = False) -> list[Tool]:
    result = [Tool("calculate", "计算只包含数字和算术运算符的表达式",
                   {"expression": {"type": "string"}}, calculate, ("expression",))]
    if include_browser:
        result.append(Tool("open_docs", "打开 Python 官方文档首页", {}, open_docs))
    return result


def demo_model(browser: bool = False) -> ScriptedModel:
    def answer(messages):
        observation = json.loads(messages[-1]["content"])
        if browser:
            return Turn("已请求打开 Python 文档。" if observation["ok"] and observation["value"] else "浏览器未能打开。")
        return Turn(f"结果是 {observation['value']}。")

    call = ToolCall("lesson-1", "open_docs", "{}") if browser else ToolCall(
        "lesson-1", "calculate", '{"expression": "2 + 3 * 4"}')
    return ScriptedModel([Turn(calls=(call,)), answer])


def main():
    parser = argparse.ArgumentParser(description="阶段 1 ReAct 练习")
    parser.add_argument("prompt", nargs="?", help="使用 --live 时传入自然语言任务")
    parser.add_argument("--live", action="store_true", help="连接操作者配置的兼容模型")
    parser.add_argument("--open-docs", action="store_true", help="启用打开 Python 文档的工具")
    args = parser.parse_args()
    if args.live and not args.prompt:
        parser.error("--live requires a prompt")
    if args.prompt and not args.live:
        parser.error("the offline demo uses a fixed prompt; use --live for a custom prompt")
    prompt = args.prompt or ("请打开 Python 文档" if args.open_docs else "请计算 2 + 3 * 4")
    try:
        model = configured_model() if args.live else demo_model(args.open_docs)
        print(Harness(model, tools(args.open_docs)).run(prompt))
    except (RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
