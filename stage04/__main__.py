import argparse
import json
from pathlib import Path

from .session import run_session


def main():
    parser = argparse.ArgumentParser(description="启动一次独立的课程子进程")
    parser.add_argument("task", nargs="?", default="整理课程资料")
    parser.add_argument("--audit", type=Path, default=Path(".agent_runtime/stage04.jsonl"))
    parser.add_argument("--timeout", type=float, default=10)
    options = parser.parse_args()
    try:
        result = run_session(options.task, options.audit, timeout=options.timeout)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"阶段 4 会话失败：{error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
