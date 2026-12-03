import argparse
import json
import subprocess
from pathlib import Path

from .gateway import IMAGE, compatible_model, demo_model, run_demo


def main():
    parser = argparse.ArgumentParser(description="运行 gVisor 调度或本地协议实验")
    parser.add_argument("task", nargs="?", default="读取课程说明")
    parser.add_argument("--live", action="store_true", help="强制使用 Docker 的 runsc runtime")
    parser.add_argument("--image", default=IMAGE, help="使用已构建的可信课程镜像")
    parser.add_argument("--audit", type=Path, default=Path(".agent_runtime/stage05.jsonl"))
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--base-url", help="宿主模型 API 的 /v1 基础地址")
    parser.add_argument("--model", help="宿主使用的模型 ID")
    options = parser.parse_args()
    if bool(options.base_url) != bool(options.model):
        parser.error("--base-url 和 --model 需要一起指定")
    try:
        model = compatible_model(options.base_url, options.model) if options.base_url else demo_model
        result = run_demo(options.task, options.audit, live=options.live,
                          image=options.image, timeout=options.timeout, model=model)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        details = "\n".join([str(error), *getattr(error, "__notes__", [])])
        parser.exit(1, f"阶段 5 会话失败：{details}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
