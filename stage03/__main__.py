import argparse
import json
from pathlib import Path

from lesson_cli import configured_model
from stage03.demo import run_demo


def main():
    parser = argparse.ArgumentParser(description="浏览课程实验网页并读取问候语")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--name", default="本地 Agent", help="离线演示填写的称呼")
    mode.add_argument("--live", metavar="任务", help="让配置好的模型在本地实验页执行自然语言任务")
    parser.add_argument("--audit", type=Path, help="把本次会话的事件追加到指定 JSONL 文件")
    args = parser.parse_args()
    try:
        model = configured_model() if args.live is not None else None
        answer, events = run_demo(args.name, model, task=args.live, audit_path=args.audit)
    except ModuleNotFoundError as exc:
        if exc.name != "playwright":
            raise
        parser.exit(
            2,
            "请运行 python -m pip install -r stage03/requirements.txt，"
            "再运行 python -m playwright install chromium。\n",
        )
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(answer)
    for event in events:
        print(json.dumps(event, ensure_ascii=False))


if __name__ == "__main__":
    main()
