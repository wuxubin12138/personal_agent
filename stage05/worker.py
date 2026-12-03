"""只有此模块被复制进镜像。所有宿主请求通过标准输入输出。"""

import json
import os
import sys
from pathlib import Path


MAX_FRAME = 16 * 1024
MAX_STEPS = 3
MAX_REQUESTS = 2 * MAX_STEPS


def read_frame(stream):
    raw = stream.readline(MAX_FRAME + 1)
    if len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
        raise ValueError("消息缺失、缺少换行或超过大小上限")
    frame = json.loads(raw.decode("utf-8"))
    if not isinstance(frame, dict):
        raise ValueError("消息必须是 JSON 对象")
    return frame


def write_frame(stream, frame):
    raw = (json.dumps(frame, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    if len(raw) > MAX_FRAME:
        raise ValueError("消息超过大小上限")
    stream.write(raw)
    stream.flush()


def run_agent(request):
    for _ in range(MAX_STEPS):
        reply = request("model.complete", {})
        if "answer" in reply:
            return reply["answer"]
        call = reply["tool_call"]
        request("tool.invoke", {"name": call["name"], "arguments": call["arguments"]})
    raise RuntimeError("Agent 步数已达上限")


def main():
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    read_frame(stdin)  # 宿主握手后再开始发请求。
    request_id = 0

    def request(method, params):
        nonlocal request_id
        request_id += 1
        write_frame(stdout, {"id": request_id, "method": method, "params": params})
        reply = read_frame(stdin)
        if reply.get("id") != request_id or type(reply.get("ok")) is not bool:
            raise ValueError("网关响应与请求不匹配")
        if reply["ok"]:
            return reply["value"]
        if method == "tool.invoke":
            return {"error": reply["error"]}
        raise RuntimeError("模型调用未通过网关")

    answer = run_agent(request)
    # cwd 是本会话的临时可写层。镜像根文件系统在实机模式下只读。
    output = Path("result.txt")
    output.write_text(answer, encoding="utf-8")
    write_frame(stdout, {"answer": output.read_text(encoding="utf-8"),
                         "model_key_present": "AGENT_API_KEY" in os.environ})


if __name__ == "__main__":
    main()
