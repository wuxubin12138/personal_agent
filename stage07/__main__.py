import argparse
import asyncio
import json
from dataclasses import asdict
from importlib.util import find_spec

from .runtime import run_review


def main():
    parser = argparse.ArgumentParser(description="Local planner, executor, and verifier lab")
    parser.add_argument("--no-repair", action="store_true", help="Set the repair budget to zero")
    parser.add_argument("--mcp", action="store_true", help="Call the optional local MCP inventory tool")
    args = parser.parse_args()
    options = {"max_repairs": 0 if args.no_repair else 1}
    if args.mcp:
        if find_spec("mcp") is None:
            parser.error("MCP is optional. Install it with: python -m pip install -r stage07/requirements.txt")
        from .mcp_client import fetch_total

        options["total_tool"] = lambda items: asyncio.run(fetch_total(items))
    print(json.dumps(asdict(run_review(**options)), indent=2))


if __name__ == "__main__":
    main()
