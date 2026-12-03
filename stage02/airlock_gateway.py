"""阶段 2 的逻辑网关。假定宿主工作区由本机操作者独占。"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import Lock
from uuid import uuid4

from runtime_core import Tool, ToolCall, direct_dispatch


class AuditLog:
    def __init__(self, path: Path, session_id: str):
        self.path = path
        self.session_id = session_id
        self.lock = Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, kind: str, **details):
        record = {"timestamp": datetime.now(timezone.utc).isoformat(), "session_id": self.session_id,
                  "kind": kind, **details}
        with self.lock, self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=True) + "\n")

    def read(self) -> list[dict]:
        with self.lock, self.path.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream]


@dataclass(frozen=True)
class ApprovalRequest:
    session_id: str
    call_id: str
    tool: str
    target: str | None


def audit_label(value, limit: int = 180) -> str | None:
    return value[:limit] if isinstance(value, str) else None


def audit_call_id(value: str) -> str:
    # 保留常规工具 ID。长 ID 仍可关联，但不会扩大事件体积。
    if len(value) <= 180 and not value.startswith("sha256:"):
        return value
    return "sha256:" + sha256(value.encode("utf-8", errors="surrogatepass")).hexdigest()


class Airlock:
    def __init__(self, policy: dict[str, str], audit: AuditLog,
                 approve: Callable[[ApprovalRequest], tuple[bool, str]] | None = None):
        if set(policy.values()) - {"allow", "ask", "deny"}:
            raise ValueError("policy supports allow, ask or deny")
        self.policy = dict(policy)
        self.audit = audit
        self.approve = approve

    def dispatch(self, tool: Tool, call: ToolCall, args: dict) -> dict:
        # 日志中保留审批目标和结果状态，省略文件正文与模型消息。
        target = args.get("path", args.get("task"))
        name = tool.name
        strategy = self.policy.get(name, "deny")
        identity = {"call_id": audit_call_id(call.id), "tool": name}
        self.audit.emit("action", **identity, policy=strategy, target=audit_label(target))
        try:
            tool.validate(args)
        except ValueError:
            result = {"ok": False, "error": "invalid_arguments"}
        else:
            try:
                result = self.authorize(tool, call, args, target, strategy, identity)
            except KeyboardInterrupt:
                self.audit.emit("observation", **identity, ok=False, error="interrupted")
                raise

        self.audit.emit("observation", **identity, ok=result["ok"], error=result.get("error"))
        return result

    def authorize(self, tool, call, args, target, strategy, identity):
        if strategy == "deny":
            return {"ok": False, "error": "denied"}
        if strategy == "ask":
            request = ApprovalRequest(self.audit.session_id, call.id, tool.name, target)
            try:
                allowed, actor = self.approve(request) if self.approve else (False, "no_approver")
            except KeyboardInterrupt:
                self.audit.emit("approval", **identity, actor="interrupted", allowed=False)
                raise
            self.audit.emit("approval", **identity, actor=audit_label(actor), allowed=allowed is True)
            if allowed is not True:
                return {"ok": False, "error": "rejected"}
        return direct_dispatch(tool, call, args)

    def reject(self, call: ToolCall, reason: str):
        identity = {"call_id": audit_call_id(call.id), "tool": audit_label(call.name)}
        self.audit.emit("action", **identity, policy="deny")
        self.audit.emit("observation", **identity, ok=False, error=reason)

    def model(self, upstream):
        return GatewayModel(upstream, self)


class GatewayModel:
    """适配统一的 complete 接口，凭证由宿主侧模型适配器持有。"""

    def __init__(self, upstream, gateway: Airlock):
        self.upstream = upstream
        self.gateway = gateway

    def complete(self, messages, schemas):
        def invoke():
            return self.upstream.complete(messages, schemas)

        name = "model_complete"
        result = self.gateway.dispatch(Tool(name, "调用会话模型", {}, invoke), ToolCall(uuid4().hex, name, "{}"), {})
        if not result["ok"]:
            raise RuntimeError(f"model call: {result['error']}")
        return result["value"]


class Workspace:
    MAX_BYTES = 32_768
    RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])\Z", re.IGNORECASE)

    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.root = root.resolve()

    def path(self, name: str) -> Path:
        parts = name.replace("\\", "/").split("/")
        if len(name) > 512 or any(
            part in ("", ".", "..") or part.endswith((" ", ".")) or ":" in part
            or any(ord(ch) < 32 or ch in '<>"|?*' for ch in part)
            or self.RESERVED.fullmatch(part.split(".", 1)[0].rstrip()) for part in parts
        ):
            raise ValueError("expected a relative workspace path")

        current = self.root
        for index, part in enumerate(parts):
            current = current / part
            leaf = index == len(parts) - 1
            try:
                info = current.lstat()
            except FileNotFoundError:
                if leaf:
                    return current
                raise ValueError("parent directory does not exist") from None
            reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            if reparse or stat.S_ISLNK(info.st_mode):
                raise ValueError("workspace links are forbidden")
            if leaf and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                raise ValueError("expected a regular, unlinked file")
            if not leaf and not stat.S_ISDIR(info.st_mode):
                raise ValueError("expected a directory")
        return current

    def read_text(self, path: str) -> str:
        with self.path(path).open("rb") as stream:
            data = stream.read(self.MAX_BYTES + 1)
        if len(data) > self.MAX_BYTES:
            raise ValueError("file exceeds size limit")
        return data.decode("utf-8")

    def write_text(self, path: str, text: str) -> int:
        data = text.encode("utf-8")
        if len(data) > self.MAX_BYTES:
            raise ValueError("text exceeds size limit")
        destination = self.path(path)
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".agent-", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(data)
                stream.close()
                temporary.replace(destination)
            finally:
                stream.close()
                temporary.unlink(missing_ok=True)
        return len(data)

    def delete_file(self, path: str) -> bool:
        self.path(path).unlink()
        return True

    def run_command(self, task: str) -> str:
        # 工具参数只选择已注册的任务。解释器和参数全部由课程代码控制。
        commands = {"python_version": [sys.executable, "-I", "--version"]}
        if task not in commands:
            raise ValueError("unknown command task")
        runtime_env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR") if name in os.environ}
        try:
            result = subprocess.run(commands[task], cwd=self.root, shell=False, env=runtime_env,
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=True)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            raise RuntimeError("command failed or timed out") from error
        return (result.stdout or result.stderr).strip()
