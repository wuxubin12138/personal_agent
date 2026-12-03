"""One approval for the fixed desktop browser action."""

import re

from platform_app.agent import BAIDU_DESCRIPTION, BAIDU_URL, browser_tool
from platform_app.airlock import POLICY, finish_dispatch, record
from runtime_core import ToolCall, direct_dispatch


def is_browser_request(prompt):
    return re.fullmatch(r"(?:请\s*|帮我\s*)?打开\s*百度[。！!]?", prompt.strip()) is not None


def public_pending(row):
    if row is None:
        return None
    return {**row, "tool": "open_baidu", "description": BAIDU_DESCRIPTION, "target_url": BAIDU_URL}


def approval_identity(session_id, request_id):
    return {"session_id": session_id, "request_id": request_id,
            "call_id": "browser-1", "tool": "open_baidu"}


def start_approval(store, session_id, prompt):
    request_id = store.request_browser_approval(session_id, prompt)
    if request_id is None:
        return None
    record("action", **approval_identity(session_id, request_id), policy="ask")
    return public_pending({"request_id": request_id, "prompt": prompt})


def resolve_approval(store, session_id, request_id, approved):
    prompt = store.take_browser_approval(session_id, request_id)
    if prompt is None:
        return None

    tool = browser_tool()
    call = ToolCall("browser-1", tool.name, "{}")
    identity = approval_identity(session_id, request_id)
    # The browser submits a decision only. The host supplies the call and target.
    allowed = approved and POLICY.get(tool.name) == "ask"
    record("approval", **identity, allowed=allowed, actor="local_web")
    result = finish_dispatch(direct_dispatch, tool, call, {}, policy="ask", allowed=allowed, identity=identity)
    if not allowed:
        answer = "已拒绝打开百度。"
    elif result["ok"] and result.get("value") is True:
        answer = "已请求默认浏览器打开百度。"
    else:
        answer = "已批准，但系统未能启动浏览器。"
    store.save_turn(session_id, prompt, answer)
    return answer
