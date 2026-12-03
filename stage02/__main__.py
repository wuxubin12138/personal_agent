import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from arithmetic import calculate
from lesson_cli import configured_model
from runtime_core import Harness, ScriptedModel, Tool, ToolCall, Turn
from stage02.airlock_gateway import Airlock, ApprovalRequest, AuditLog, Workspace


def tools(workspace: Workspace) -> list[Tool]:
    string = {"type": "string"}
    return [
        Tool("calculate", "执行有限的算术表达式", {"expression": string}, calculate, ("expression",)),
        Tool("read_file", "读取工作区内 UTF-8 文件", {"path": string}, workspace.read_text, ("path",)),
        Tool("write_file", "写入工作区内 UTF-8 文件", {"path": string, "text": string}, workspace.write_text,
             ("path", "text")),
        Tool("delete_file", "经审批后删除工作区内文件", {"path": string}, workspace.delete_file, ("path",)),
        Tool("run_command", "经审批后运行已注册的任务",
             {"task": {"type": "string", "enum": ["python_version"]}}, workspace.run_command, ("task",)),
    ]


def demo_model(filename: str = "lesson.txt") -> ScriptedModel:
    write = ToolCall("demo-write", "write_file", json.dumps({"path": filename, "text": "仅供演示的正文"}))
    read = ToolCall("demo-read", "read_file", json.dumps({"path": filename}))
    delete = ToolCall("demo-delete", "delete_file", json.dumps({"path": filename}))

    def check_write(messages):
        return Turn(calls=(read,)) if json.loads(messages[-1]["content"])["ok"] else Turn("文件写入失败。")

    def check_read(messages):
        return Turn(calls=(delete,)) if json.loads(messages[-1]["content"])["ok"] else Turn("文件读取失败。")

    def answer(messages):
        observation = json.loads(messages[-1]["content"])
        return Turn("文件已写入、读取并已删除。" if observation["ok"] else "文件已写入并读取，删除未获准。")

    return ScriptedModel([Turn(calls=(write,)), check_write, check_read, answer])


def terminal_approval(request: ApprovalRequest) -> tuple[bool, str]:
    target = json.dumps(request.target, ensure_ascii=False)
    try:
        answer = input(f"会话 {request.session_id} 请求 {request.tool} {target}。批准请输入 yes > ")
    except EOFError:
        return False, "no_input"
    return answer.strip().casefold() == "yes", "local_operator"


def operator_policy(path: Path | None) -> dict[str, str]:
    policy = {"calculate": "allow", "read_file": "allow", "write_file": "allow", "delete_file": "ask",
              "run_command": "ask", "model_complete": "allow"}
    if path:
        overrides = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(overrides, dict) or set(overrides) - policy.keys():
            raise ValueError("policy must map registered tool names to allow, ask or deny")
        if any(value not in ("allow", "ask", "deny") for value in overrides.values()):
            raise ValueError("policy must map registered tool names to allow, ask or deny")
        policy.update(overrides)
    return policy


def main():
    parser = argparse.ArgumentParser(description="阶段 2 权限网关练习")
    parser.add_argument("prompt", nargs="?", help="使用 --live 时传入自然语言任务")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--interactive", action="store_true", help="在终端处理审批")
    parser.add_argument("--workspace", type=Path, help="允许文件工具访问的专用目录")
    parser.add_argument("--policy", type=Path, help="操作者的 JSON 策略文件")
    parser.add_argument("--audit", type=Path, help="工作区以外的审计日志文件")
    args = parser.parse_args()
    if args.live != bool(args.prompt):
        parser.error("pass --live together with a nonempty task")

    session = uuid4().hex
    audit_path = args.audit or Path(".agent_runtime") / "stage02" / f"{session}.jsonl"
    scope = nullcontext(args.workspace) if args.workspace else TemporaryDirectory(prefix="airlock-lesson-")
    try:
        with scope as path:
            root = Path(path).resolve()
            if audit_path.resolve().is_relative_to(root):
                raise ValueError("audit log must be outside the tool workspace")
            if args.policy and args.policy.resolve().is_relative_to(root):
                raise ValueError("policy file must be outside the tool workspace")
            if args.policy and audit_path.resolve() == args.policy.resolve():
                raise ValueError("policy file and audit log must be separate")
            workspace = Workspace(root)
            audit = AuditLog(audit_path, session)
            gateway = Airlock(operator_policy(args.policy), audit, terminal_approval if args.interactive else None)
            upstream = configured_model() if args.live else demo_model(f"lesson-{session}.txt")
            audit.emit("plan_summary", message="执行单次课程会话，校验工具提议后记录观察结果")
            try:
                result = Harness(gateway.model(upstream), tools(workspace), gateway.dispatch,
                                 on_rejection=gateway.reject).run(args.prompt or "请写入、读取、然后删除演示文件")
            except BaseException:
                audit.emit("session_end", ok=False)
                raise
            audit.emit("session_end", ok=True)
            print(result)
            print(f"审计日志 {audit.path}")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
