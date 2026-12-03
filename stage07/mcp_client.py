import asyncio
import sys
from datetime import timedelta
from pathlib import Path

from .runtime import validate_items


async def fetch_total(items):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    validate_items(items)
    # The invoking code chooses the local server and the only callable tool.
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "stage07.mcp_server"],
        cwd=Path(__file__).resolve().parent.parent,
    )
    async with asyncio.timeout(15):
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=10)) as client:
                await client.initialize()
                response = await client.call_tool("inventory_total", {"items": [list(row) for row in items]})
    payload = response.structuredContent
    if response.isError or not isinstance(payload, dict) or type(payload.get("total")) is not int:
        raise ValueError("MCP inventory tool returned an invalid result")
    return payload["total"]
