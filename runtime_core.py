"""Small, shared Tool Calling vocabulary for the early lessons."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict
    handler: Callable[..., object]
    required: tuple[str, ...] = ()

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name,
            "description": self.description,
            "parameters": {"type": "object", "properties": self.properties,
                           "required": list(self.required), "additionalProperties": False},
        }}

    def decode(self, arguments: str) -> dict:
        # 模型生成的参数始终经过解析与校验，和用户输入处在同一个信任级别。
        if len(arguments) > 65_536:
            raise ValueError("tool arguments too large")
        args = json.loads(arguments)
        self.validate(args)
        return args

    def validate(self, args: dict) -> None:
        if not isinstance(args, dict) or args.keys() - self.properties.keys() or set(self.required) - args.keys():
            raise ValueError("invalid argument keys")
        types = {"string": (str,), "integer": (int,), "number": (float, int),
                 "boolean": (bool,), "object": (dict,), "array": (list,)}
        for key, value in args.items():
            schema = self.properties[key]
            if "type" in schema and type(value) not in types[schema["type"]]:
                raise ValueError(f"invalid type for {key}")
            if "enum" in schema and value not in schema["enum"]:
                raise ValueError(f"invalid value for {key}")


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str

    def message(self) -> dict:
        return {"id": self.id, "type": "function", "function": {
            "name": self.name, "arguments": self.arguments,
        }}


@dataclass(frozen=True)
class Turn:
    content: str = ""
    calls: tuple[ToolCall, ...] = ()


class ScriptedModel:
    """可复现的模型替身，回调可以检查上一轮工具结果。"""

    def __init__(self, turns: Iterable[Turn | Callable[[list[dict]], Turn]]):
        self.turns = iter(turns)

    def complete(self, messages: list[dict], schemas: list[dict]) -> Turn:
        turn = next(self.turns, None)
        if turn is None:
            raise RuntimeError("scripted model exhausted")
        return turn(messages) if callable(turn) else turn


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 上游模型地址由本机操作者配置，凭证只发送给这个端点。
        return None


class ChatCompletionsModel:
    def __init__(self, base_url: str, model: str, api_key: str | None = None, timeout: float = 30):
        parsed = urlsplit(base_url)
        local_http = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        if (not parsed.hostname or (parsed.scheme != "https" and not local_http)
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("configure an HTTPS model base URL or a loopback HTTP base URL")
        if not model.strip():
            raise ValueError("configure a model ID")
        if api_key and not all(33 <= ord(character) <= 126 for character in api_key):
            raise ValueError("AGENT_API_KEY must contain printable ASCII without whitespace")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def complete(self, messages: list[dict], schemas: list[dict]) -> Turn:
        body = {"model": self.model, "messages": messages}
        if schemas:
            body.update(tools=schemas, tool_choice="auto")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(self.url, data=json.dumps(body, allow_nan=False).encode("utf-8"), headers=headers)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(1_048_577)
        except HTTPError as error:
            raise RuntimeError(f"model endpoint HTTP {error.code}") from None
        except (HTTPException, OSError):
            raise RuntimeError("model endpoint unavailable or timed out") from None
        if len(raw) > 1_048_576:
            raise RuntimeError("model response exceeds the size limit")
        try:
            message = json.loads(raw)["choices"][0]["message"]
            content = message.get("content") or ""
            calls = []
            for item in message.get("tool_calls") or []:
                if item.get("type") != "function":
                    raise ValueError("unsupported tool call type")
                calls.append(ToolCall(item["id"], item["function"]["name"], item["function"]["arguments"]))
            if not isinstance(content, str) or any(
                not all(isinstance(value, str) for value in (call.id, call.name, call.arguments)) for call in calls
            ):
                raise ValueError("invalid message fields")
        except (AttributeError, IndexError, KeyError, TypeError, ValueError, RecursionError):
            raise RuntimeError("model returned an incompatible chat/completions response") from None
        return Turn(content, tuple(calls))


def direct_dispatch(tool: Tool, call: ToolCall, args: dict) -> dict:
    """阶段 1 的裸调用。支持返回 JSON 可序列化的工具结果。"""
    try:
        return {"ok": True, "value": tool.handler(**args)}
    except ValueError as error:
        return {"ok": False, "error": "invalid_input", "message": str(error)}
    except (OSError, RuntimeError):
        return {"ok": False, "error": "tool_failed"}


class Harness:
    def __init__(self, model, tools: Iterable[Tool], dispatch=None, max_steps: int = 8, on_rejection=None):
        registered = list(tools)
        self.tools = {tool.name: tool for tool in registered}
        if len(self.tools) != len(registered) or max_steps < 1:
            raise ValueError("tool names must be unique and step budget must be positive")
        self.model = model
        self.dispatch = direct_dispatch if dispatch is None else dispatch
        self.max_steps = max_steps
        self.on_rejection = on_rejection

    def run(self, prompt: str, *, history: Iterable[dict] = ()) -> str:
        messages = [*history, {"role": "user", "content": prompt}]
        schemas = [tool.schema() for tool in self.tools.values()]
        seen_ids = set()
        for _ in range(self.max_steps):
            turn = self.model.complete(messages, schemas)
            if not turn.calls:
                return turn.content
            ids = {call.id for call in turn.calls}
            if len(turn.calls) > 8 or len(ids) != len(turn.calls) or ids & seen_ids or "" in ids:
                if self.on_rejection:
                    for call in turn.calls[:8]:
                        self.on_rejection(call, "bad_call_batch")
                raise RuntimeError("invalid tool call batch")
            seen_ids.update(ids)
            messages.append({"role": "assistant", "content": turn.content or None,
                             "tool_calls": [call.message() for call in turn.calls]})
            for call in turn.calls:
                result = self.execute(call)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(result, ensure_ascii=False, allow_nan=False)})
        raise RuntimeError("agent step budget exhausted")

    def execute(self, call: ToolCall) -> dict:
        tool = self.tools.get(call.name)
        if tool is None:
            return self.reject(call, "unknown_tool")
        try:
            args = tool.decode(call.arguments)
        except (ValueError, RecursionError):
            return self.reject(call, "invalid_arguments")
        return self.dispatch(tool, call, args)

    def reject(self, call: ToolCall, reason: str) -> dict:
        if self.on_rejection:
            self.on_rejection(call, reason)
        return {"ok": False, "error": reason}
