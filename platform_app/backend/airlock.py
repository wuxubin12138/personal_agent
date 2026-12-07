# coding: utf-8
# @Author: wuxubin
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


POLICY = {
    "calculate": "allow",
    "open_baidu": "ask",
    "write_note": "allow",
    "inventory_total": "allow",
}


AUDIT_PATH = Path(".agent_runtime/platform.jsonl")


def record(event, **fields):
    row = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_PATH.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def finish_dispatch(execute, tool, call, args, *, policy, allowed, identity):
    if allowed:
        result = execute(tool, call, args)
    else:
        result = {"ok": False, "error": "rejected" if policy == "ask" else "denied"}

    record("observation", **identity, ok=result["ok"], error=result.get("error"))
    return result


def make_dispatch(execute):
    def dispatch(tool, call, args):
        policy = POLICY.get(tool.name, "deny")
        identity = {
            "request_id": uuid4().hex,
            "call_id": call.id,
            "tool": tool.name,
        }
        print(f"[权限] {tool.name}: {policy}")
        record("action", **identity, policy=policy)

        allowed = policy == "allow"
        if policy == "ask":
            try:
                answer = input(f"是否允许「{tool.description}」？输入 yes 批准 > ")
            except (EOFError, KeyboardInterrupt):
                answer = ""
            allowed = answer.strip().casefold() == "yes"
            record("approval", **identity, allowed=allowed)

        return finish_dispatch(execute, tool, call, args, policy=policy, allowed=allowed, identity=identity)

    return dispatch
