"""宿主调度 gVisor 和窄 RPC，处理模型代理、工具策略及审计。"""

import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from uuid import uuid4

from .worker import MAX_REQUESTS, read_frame, write_frame


IMAGE = "agent-course-stage05"
WORKER = Path(__file__).with_name("worker.py").resolve()
NOTE = "沙箱通过宿主网关读取课程说明。"


def sandbox_command(container, image):
    return [
        "docker", "create", "--runtime=runsc", "--name", container, "--interactive", "--rm",
        "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true", "--cpus=0.5", "--memory=128m",
        "--memory-swap=128m", "--pids-limit=32", "--user=65534:65534",
        "--tmpfs", "/work:rw,nosuid,nodev,noexec,size=16m,mode=1777", "--workdir=/work", image,
    ]


def demo_model(messages):
    # 与线上模型使用同一个边界：初次返回结构化调用，接收 Observation 后给出答案。
    if len(messages) == 1:
        return {"tool_call": {"call_id": "lesson-note", "name": "read_course_note", "arguments": {}}}
    observation = messages[-1]["content"]
    if isinstance(observation, str):
        return {"answer": f"课程说明：{observation}"}
    return {"answer": "网关拒绝了该工具请求。"}


def compatible_model(base_url, model_id):
    # 模型适配器只从宿主加载。容器镜像不包含运行时或它的凭证。
    from runtime_core import ChatCompletionsModel, Tool

    backend = ChatCompletionsModel(base_url, model_id, os.environ.get("AGENT_API_KEY"), timeout=5)
    schemas = [Tool("read_course_note", "读取固定的课程说明", {}, lambda: NOTE).schema()]

    def complete(history):
        messages = [history[0]]
        for action, observation in zip(history[1::2], history[2::2]):
            call = action["tool_call"]
            messages.extend([
                {"role": "assistant", "content": None, "tool_calls": [{
                    "id": call["call_id"], "type": "function", "function": {
                        "name": call["name"], "arguments": json.dumps(call["arguments"], allow_nan=False),
                    },
                }]},
                {"role": "tool", "tool_call_id": call["call_id"],
                 "content": json.dumps(observation["content"], ensure_ascii=False)},
            ])
        response = backend.complete(messages, schemas)
        if not response.calls:
            if len(response.content) > 2048:
                raise RuntimeError("模型回答超过本实验的长度预算")
            return {"answer": response.content}
        if len(response.calls) != 1:
            raise RuntimeError("本实验每轮只处理一个工具调用")
        call = response.calls[0]
        if len(call.arguments) > 1024:
            raise RuntimeError("工具参数超出长度预算")
        arguments = json.loads(call.arguments)
        tool_call = {"call_id": call.id, "name": call.name, "arguments": arguments}
        if not valid_tool_call(tool_call):
            raise RuntimeError("模型返回了无效的工具调用")
        return {"tool_call": tool_call}

    return complete


def valid_task(task):
    return isinstance(task, str) and 1 <= len(task) <= 512 and bool(task.strip())


def valid_tool_call(call):
    return (isinstance(call, dict) and set(call) == {"call_id", "name", "arguments"}
            and isinstance(call["call_id"], str) and 1 <= len(call["call_id"]) <= 128
            and isinstance(call["name"], str) and 1 <= len(call["name"]) <= 64
            and isinstance(call["arguments"], dict))


class HostConversation:
    """只从操作者输入、宿主模型响应和网关工具结果建立模型上下文。"""

    def __init__(self, task, model):
        self.messages = [{"role": "user", "content": task}]
        self.model = model
        self.pending_call = None
        self.answer = None

    def dispatch(self, request):
        number = request["id"]
        deny = {"id": number, "ok": False, "error": "deny"}
        if set(request) != {"id", "method", "params"} or self.answer is not None:
            return deny

        method, params = request["method"], request["params"]
        if method == "model.complete" and params == {} and self.pending_call is None:
            value = self.model(self.messages)
            if "answer" in value:
                self.answer = value["answer"]
            else:
                self.pending_call = value["tool_call"]
            return {"id": number, "ok": True, "value": value}

        call = self.pending_call
        if (method != "tool.invoke" or call is None
                or params != {"name": call["name"], "arguments": call["arguments"]}):
            return deny
        self.pending_call = None
        allowed = params == {"name": "read_course_note", "arguments": {}}
        self.messages.extend([
            {"role": "assistant", "tool_call": call},
            {"role": "tool", "content": NOTE if allowed else {"error": "deny"}},
        ])
        if allowed:
            return {"id": number, "ok": True, "value": NOTE}
        return deny


def check_runtime(image):
    try:
        runtime = subprocess.run(["docker", "info", "--format", "{{json .Runtimes}}"],
                                 capture_output=True, check=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("无法查询 Docker。请确认 Linux Docker daemon 正在运行。") from error
    if "runsc" not in (json.loads(runtime.stdout) or {}):
        raise RuntimeError("Docker daemon 未注册 runsc runtime。")
    try:
        subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"无法读取实验镜像 {image}，请先构建镜像。") from error


def create_container(name, image):
    try:
        created = subprocess.run(sandbox_command(name, image), capture_output=True, check=True, timeout=8)
    except subprocess.TimeoutExpired as error:
        raise TimeoutError("创建容器超时") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("Docker 无法创建 gVisor 容器") from error
    container_id = created.stdout.strip()
    if not re.fullmatch(rb"[0-9a-f]{64}", container_id):
        raise RuntimeError("Docker 未返回可确认的容器 ID")
    return container_id.decode("ascii")


def remove_container(container, *, creation_uncertain=False):
    # --rm 清理与显式删除可能同时开始，稍后读到不存在也算已完成回收。
    for _ in range(3):
        cleanup = subprocess.run(["docker", "rm", "-f", container], capture_output=True, timeout=8)
        if cleanup.returncode == 0:
            return
        # 创建未确认时再检查固定名字，给仍在 daemon 端完成的请求留出收尾时间。
        missing = b"No such container" in cleanup.stderr
        if missing and not creation_uncertain:
            return
        if not missing and b"already in progress" not in cleanup.stderr:
            break
        sleep(0.2)
    if missing and creation_uncertain:
        return
    raise RuntimeError(f"无法确认实验容器 {container} 已清理")


@contextmanager
def prepared_container(name, image, audit):
    container = name
    primary = None
    try:
        container = create_container(name, image)
        yield container
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            remove_container(container, creation_uncertain=container == name)
        except (OSError, RuntimeError, subprocess.SubprocessError) as cleanup_error:
            audit("cleanup_failed", container=container)
            if primary is None:
                raise
            primary.add_note(f"清理容器时发生错误：{cleanup_error}")


def exchange(process, task, audit, timeout, model):
    outcome = Queue(maxsize=1)
    stopped = Event()
    deadline = monotonic() + timeout
    conversation = HostConversation(task, model)

    def transport():
        try:
            write_frame(process.stdin, {"protocol": 1})
            for expected_id in range(1, MAX_REQUESTS + 2):
                request = read_frame(process.stdout)
                if set(request) == {"answer", "model_key_present"}:
                    if (conversation.answer is None or request["answer"] != conversation.answer
                            or type(request["model_key_present"]) is not bool):
                        raise ValueError("沙箱结果格式无效")
                    outcome.put(request)
                    return
                if (type(request.get("id")) is not int or request["id"] != expected_id
                        or expected_id > MAX_REQUESTS):
                    raise ValueError("沙箱请求编号无效或超出预算")
                method = request.get("method")
                if method not in ("model.complete", "tool.invoke"):
                    method = "unknown"
                audit("rpc_requested", request_id=expected_id, method=method)
                try:
                    response = conversation.dispatch(request)
                except Exception:
                    if not stopped.is_set():
                        audit("rpc_result", request_id=expected_id, method=method, decision="error")
                    raise
                if stopped.is_set():
                    return
                audit("rpc_result", request_id=expected_id, method=method,
                      decision="allow" if response["ok"] else "deny")
                write_frame(process.stdin, response)
            raise ValueError("沙箱请求次数超过上限")
        except Exception as error:
            outcome.put(error)

    bridge = Thread(target=transport, daemon=True)
    bridge.start()
    try:
        final = outcome.get(timeout=timeout)
        if isinstance(final, Exception):
            raise final
        if process.wait(timeout=max(deadline - monotonic(), 0)) != 0:
            raise RuntimeError("沙箱执行器异常退出")
        return final
    except (Empty, subprocess.TimeoutExpired) as error:
        raise TimeoutError("沙箱会话超时") from error
    finally:
        stopped.set()
        if process.poll() is None:
            process.kill()
        process.wait()
        # 上游模型请求可能已发出，等待它返回不会阻止销毁沙箱。
        bridge.join(timeout=0.2)


def run_demo(task, audit_path, *, live=False, image=IMAGE, timeout=15, model=demo_model):
    if not valid_task(task):
        raise ValueError("任务长度须为 1 到 512 字符")
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("超时须为大于零的有限秒数")
    session_id = uuid4().hex
    mode = "gvisor" if live else "protocol"
    audit_path = Path(audit_path)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    def audit(event, **fields):
        entry = {"time": datetime.now(timezone.utc).isoformat(), "session_id": session_id,
                 "mode": mode, "event": event, **fields}
        with audit_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    status = "error"
    audit("session_started")
    try:
        if live:
            check_runtime(image)
            with prepared_container(f"agent-course-{session_id}", image, audit) as container:
                with subprocess.Popen(["docker", "start", "-ai", container], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                    result = exchange(process, task, audit, timeout, model)
        else:
            env = {"SystemRoot": os.environ["SystemRoot"]} if "SystemRoot" in os.environ else {}
            with TemporaryDirectory(prefix="agent-protocol-") as directory, subprocess.Popen(
                [sys.executable, "-I", str(WORKER)], cwd=directory, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            ) as process:
                result = exchange(process, task, audit, timeout, model)
        status = "ok"
        return {"mode": mode, "session_id": session_id, **result}
    except TimeoutError:
        status = "timeout"
        raise
    finally:
        audit("session_finished", status=status)
