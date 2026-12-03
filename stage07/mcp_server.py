from mcp.server.fastmcp import FastMCP

from .runtime import inventory_total as sum_inventory


mcp = FastMCP("inventory-lab")


@mcp.tool()
def inventory_total(items: list[tuple[str, int]]) -> dict[str, int]:
    """Return the total quantity from the supplied course inventory rows."""
    return {"total": sum_inventory(items)}


if __name__ == "__main__":
    mcp.run(transport="stdio")
