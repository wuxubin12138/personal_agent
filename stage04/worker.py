"""在独立进程里运行的固定课堂任务。"""

import json
import os
import sys
from pathlib import Path


MAX_FRAME = 8192


def read_frame(stream):
    raw = stream.readline(MAX_FRAME + 1)
    if len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
        raise ValueError("会话消息缺失或过大")
    frame = json.loads(raw)
    if not isinstance(frame, dict):
        raise ValueError("会话消息必须是 JSON 对象")
    return frame


def write_frame(stream, frame):
    raw = (json.dumps(frame) + "\n").encode("ascii")
    if len(raw) > MAX_FRAME:
        raise ValueError("会话消息过大")
    stream.write(raw)
    stream.flush()


def main():
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    request = read_frame(stdin)
    welcome = Path("welcome.txt").read_text(encoding="utf-8").strip()

    # 跨边界读取通过宿主管道完成。调用只携带工具名和固定参数。
    write_frame(stdout, {"tool": "read_course_note", "arguments": {}})
    observation = read_frame(stdin)
    if observation.get("ok") is not True:
        raise RuntimeError("宿主没有返回课程说明")

    result = f"{request['task']} | {welcome} | {observation['value']}"
    output = Path("result.txt")
    output.write_text(result, encoding="utf-8")
    write_frame(stdout, {
        "result": output.read_text(encoding="utf-8"),
        "worker_pid": os.getpid(),
        "model_key_present": "AGENT_API_KEY" in os.environ,
    })


if __name__ == "__main__":
    main()
