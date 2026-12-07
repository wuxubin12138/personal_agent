# coding: utf-8
# @Author: wuxubin
import asyncio
import re
import sys
import tomllib
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = PROJECT_ROOT / "platform_app" / "mcp_servers.toml"
APPROVED_MODULES = frozenset({"stage07.mcp_server"})
_ALIAS = re.compile(r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?")
_REGISTRY_LOCK = Lock()


def _validate_alias(server_name):
    if not isinstance(server_name, str) or not _ALIAS.fullmatch(server_name):
        raise ValueError("MCP 名称须为 1–64 个小写字母、数字、横线或下划线，首尾须为字母或数字。")


def _validate_module(module_name):
    if not isinstance(module_name, str) or module_name not in APPROVED_MODULES:
        raise ValueError("MCP 模块未获批准。")


def _read_servers():
    try:
        with CONFIG_PATH.open("rb") as file:
            config = tomllib.load(file)
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeError) as error:
        raise ValueError("MCP 注册表不是有效的 TOML。") from error

    if not config:
        return {}
    if set(config) != {"servers"} or not isinstance(config["servers"], dict):
        raise ValueError("MCP 注册表需要一个 servers 表。")
    servers = {}
    for name, server in config["servers"].items():
        _validate_alias(name)
        if not isinstance(server, dict) or set(server) != {"module"}:
            raise ValueError(f"MCP 服务 {name} 只接受 module 字段。")
        module = server["module"]
        _validate_module(module)
        servers[name] = module
    return servers


def list_registered_servers() -> list[str]:
    """读取注册名。这个操作无需 MCP SDK 或服务进程。"""
    with _REGISTRY_LOCK:
        return sorted(_read_servers())


def register_server(server_name: str, module_name: str) -> None:
    """为已批准模块添加别名，原子替换本地 TOML。"""
    _validate_alias(server_name)
    _validate_module(module_name)
    with _REGISTRY_LOCK:
        servers = _read_servers()
        if servers.get(server_name) == module_name:
            return
        servers[server_name] = module_name
        registry = "\n".join(
            f'[servers.{name}]\nmodule = "{module}"\n' for name, module in sorted(servers.items())
        )

        # 同目录写入后再替换，读者只会看到完整的旧版本或新版本。
        temporary_path = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=CONFIG_PATH.parent,
                prefix=f".{CONFIG_PATH.name}.", suffix=".tmp", delete=False,
            ) as file:
                temporary_path = Path(file.name)
                file.write(registry)
            temporary_path.replace(CONFIG_PATH)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


def load_server_module(server_name: str) -> str:
    _validate_alias(server_name)
    with _REGISTRY_LOCK:
        module = _read_servers().get(server_name)
    if module is None:
        raise ValueError(f"MCP 服务未注册：{server_name}")
    return module


@asynccontextmanager
async def open_mcp_session(server_name):
    module = load_server_module(server_name)

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    print(f"MCP server: {server_name} -> {module}")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        cwd=PROJECT_ROOT,
    )
    async with asyncio.timeout(15):
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(
                reader, writer, read_timeout_seconds=timedelta(seconds=10)
            ) as client:
                await client.initialize()
                yield client


async def list_tool_names(server_name):
    async with open_mcp_session(server_name) as client:
        result = await client.list_tools()
        return [tool.name for tool in result.tools]
