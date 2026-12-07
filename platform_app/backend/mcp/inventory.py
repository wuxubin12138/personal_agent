# coding: utf-8
# @Author: wuxubin
import asyncio

from runtime_core import Tool
from stage07.runtime import validate_items

from .client import open_mcp_session


async def fetch_inventory_total(items):
    validate_items(items)
    rows = [list(row) for row in items]
    # 聊天工具一直使用 inventory。服务发现页选择的别名仅用于列出工具。
    async with open_mcp_session("inventory") as client:
        response = await client.call_tool("inventory_total", {"items": rows})

    payload = response.structuredContent
    if response.isError or not isinstance(payload, dict) or type(payload.get("total")) is not int:
        raise ValueError("MCP 未返回有效的库存总数。")
    return payload["total"]


def run_inventory_total(items):
    try:
        return asyncio.run(fetch_inventory_total(items))
    except (ImportError, OSError, ExceptionGroup) as error:
        raise RuntimeError("MCP 库存服务不可用。") from error


def inventory_tool():
    return Tool(
        name="inventory_total",
        description="计算传入的库存明细总数",
        properties={
            "items": {
                "type": "array",
                "description": '每行是 [商品名, 数量]，如 [["笔记本", 7], ["铅笔", 2]]。商品名为 1 到 100 字符，数量为 0 到 1000 的整数。',
                "minItems": 1,
                "maxItems": 30,
                "items": {"type": "array", "minItems": 2, "maxItems": 2},
            },
        },
        handler=run_inventory_total,
        required=("items",),
    )
