"""宿主负责工作区、进程生命周期、跨边界派发和审计。"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from uuid import uuid4

from .worker import read_frame, write_frame


LESSON = Path(__file__).resolve().parent


def dispatch(request):
    if request == {"tool": "read_course_note", "arguments": {}}:
        return {"ok": True, "value": "宿主课程说明"}
    return {"ok": False, "error": "deny"}


def run_session(task, audit_path, template_dir=LESSON / "template", workspace_parent=None, timeout=10):
    if not isinstance(task, str) or not task.strip() or len(task) > 512:
        raise ValueError("任务长度须为 1 到 512 字符")
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("超时须为大于零的有限秒数")
    session_id = uuid4().hex
    audit_path = Path(audit_path)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    def audit(event, **fields):
        entry = {"time": datetime.now(timezone.utc).isoformat(), "session_id": session_id,
                 "event": event, **fields}
        with audit_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # 可见环境采用正向清单，Windows 仅保留启动 CPython 所需的 SystemRoot。
    worker_env = {"SystemRoot": os.environ["SystemRoot"]} if "SystemRoot" in os.environ else {}
    audit("session_started")
    status = "error"
    try:
        with TemporaryDirectory(prefix=f"agent-{session_id}-", dir=workspace_parent) as directory:
            shutil.copytree(template_dir, directory, dirs_exist_ok=True)
            # 固定脚本及参数。-I 让受控 worker 不从用户站点目录读取 Python 包。
            command = [sys.executable, "-I", str(LESSON / "worker.py")]
            with subprocess.Popen(command, cwd=directory, env=worker_env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as process:
                outcome = Queue(maxsize=1)
                deadline = monotonic() + timeout

                def exchange():
                    try:
                        write_frame(process.stdin, {"task": task})
                        request = read_frame(process.stdout)
                        observation = dispatch(request)
                        audit("tool_requested", tool="read_course_note" if observation["ok"] else "unknown")
                        audit("tool_result", decision="allow" if observation["ok"] else "deny")
                        write_frame(process.stdin, observation)
                        outcome.put(read_frame(process.stdout))
                    except Exception as error:
                        outcome.put(error)

                transport = Thread(target=exchange, daemon=True)
                transport.start()
                try:
                    result = outcome.get(timeout=timeout)
                    if isinstance(result, Exception):
                        raise result
                    if process.wait(timeout=max(deadline - monotonic(), 0)) != 0:
                        raise RuntimeError("会话子进程异常退出")
                except (Empty, subprocess.TimeoutExpired) as error:
                    status = "timeout"
                    raise TimeoutError("会话超时") from error
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                    transport.join()
        status = "ok"
        return {"session_id": session_id, **result}
    finally:
        audit("session_finished", status=status)
