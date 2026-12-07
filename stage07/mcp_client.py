from platform_app.backend.mcp.client import open_mcp_session

from .runtime import validate_items


async def fetch_total(items, *, server_name="inventory"):
    validate_items(items)
    async with open_mcp_session(server_name) as client:
        tools = await client.list_tools()
        print("MCP tools:", [tool.name for tool in tools.tools])
        response = await client.call_tool(
            "inventory_total", {"items": [list(row) for row in items]}
        )

    payload = response.structuredContent
    if response.isError or not isinstance(payload, dict) or type(payload.get("total")) is not int:
        raise ValueError("MCP inventory tool returned an invalid result")
    return payload["total"]
