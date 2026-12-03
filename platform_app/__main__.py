import argparse
import json
from math import isfinite

from lesson_cli import configured_model
from platform_app.agent import create_agent
from runtime_core import direct_dispatch
from platform_app.container_runner import run_container_worker
from platform_app.process_runner import run_worker


def show_tool_call(tool, call, arguments):
    print(f"[工具请求] {call.name} {json.dumps(arguments, ensure_ascii=False)}")
    observation = direct_dispatch(tool, call, arguments)
    print(f"[工具结果] {json.dumps(observation, ensure_ascii=False)}")
    return observation


def main():
    parser = argparse.ArgumentParser(description="本地 Agent 平台 · 终端入口")
    parser.add_argument("--live", action="store_true", help="使用环境变量配置的兼容模型")
    parser.add_argument("--trace", action="store_true", help="显示工具请求和执行结果")
    parser.add_argument("--model-timeout", type=float, default=120, help="单次模型请求的网络超时（秒，默认 120）")
    parser.add_argument("--container", action="store_true", help="用容器执行便笺工具")
    options = parser.parse_args()
    if not isfinite(options.model_timeout) or options.model_timeout <= 0:
        parser.error("--model-timeout 必须是大于零的有限秒数")
    try:
        model = configured_model(timeout=options.model_timeout) if options.live else None
        note_runner = run_container_worker if options.container else run_worker
        agent = create_agent(
            model,
            dispatch=show_tool_call if options.trace else None,
            note_runner=note_runner,
        )
    except ValueError as error:
        parser.exit(1, f"模型配置有误：{error}\n")

    while True:
        try:
            prompt = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if prompt == "/exit":
            break
        if not prompt:
            continue
        try:
            print(f"Agent > {agent.run(prompt)}")
        except RuntimeError as error:
            print(f"Agent 执行失败：{error}")


if __name__ == "__main__":
    main()
