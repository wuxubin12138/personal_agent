import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@asynccontextmanager
async def workspace():
    with TemporaryDirectory(prefix="agent-lesson-") as directory:
        yield Path(directory)


async def exercise():
    messages = [{"role": "user", "content": "请返回练习状态"}]
    async with workspace() as path:
        request = {"id": "exercise-1", "type": "function",
                   "function": {"name": "read_fixture", "arguments": "{}"}}
        messages.append({"role": "assistant", "content": None, "tool_calls": [request]})
        fixture = path / "fixture.txt"
        # 把同步文件操作交给线程，异步函数仍可配合事件循环调度。
        await asyncio.to_thread(fixture.write_text, "ready", encoding="utf-8")
        value = await asyncio.to_thread(fixture.read_text, encoding="utf-8")
        messages.append({"role": "tool", "tool_call_id": request["id"],
                         "content": json.dumps({"value": value})})
    return messages, not path.exists()


async def main():
    messages, cleaned = await exercise()
    print(json.dumps({"messages": messages, "workspace_cleaned": cleaned}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
