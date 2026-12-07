# 从零搭建本地 Agent（06）｜MCP 服务注册与工具发现

第 05 篇跑通了本地工作台和 Ollama，还用独立会话验收了浏览器审批。从这一篇开始，工作台可以通过 MCP 连接课程里的库存服务。我们先注册服务、发现工具，再通过 HTTP 请求和自动测试核对这两个步骤分别做了什么。做完本篇，你可以从工作台看到一个真实 MCP 子进程提供的 `inventory_total` 工具。

## 1. 准备本篇的源码和依赖

从 GitHub 或 Gitee 克隆项目的 `main` 分支，即可获得本篇的服务注册、工具发现和工作台源码。在包含 `runtime_core.py`、`platform_app/` 和 `stage07/` 的项目根目录运行命令。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

项目需要 Python 3.11 或更新版本。在 Windows 的 PowerShell 中，为课程环境装入 `stage07/requirements.txt` 声明的 MCP SDK，再用同一个解释器启动 Web 服务。MCP 客户端后续也使用这个解释器启动子进程。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r stage07/requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web --port 8878 --db .agent-course/mcp-lab.sqlite3
```

Linux 或 macOS 可以用下面的命令。首次安装依赖需要能访问当前配置的 Python 包源。

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r stage07/requirements.txt
./.venv/bin/python -X utf8 -m platform_app.web --port 8878 --db .agent-course/mcp-lab.sqlite3
```

在浏览器里打开 [本机工作台](http://127.0.0.1:8878/)。保留「离线演示」即可完成整篇，工具发现这条路径不调用模型服务。

## 2. 先登记一个服务别名

打开侧栏的「MCP 工具」，填写服务别名 `inventory-lab`，「本地服务」选择「课程 MCP 示例服务」，点击「注册服务」。选中刚登记的别名后，点「查看工具」。工具列表应显示 `inventory_total`。

![本地工作台的 MCP 工具弹窗，服务别名和已发现的库存工具](assets/06-MCP服务注册.png)

别名是工作台查阅本地配置用的名字。选择「课程 MCP 示例服务」时，前端提交的模块名是 `stage07.mcp_server`。内置的 `inventory` 也指向同一个课程模块。用两个别名查看工具时，都应得到 `inventory_total`。它们共用一个服务实现，各自有便于查找的注册项。

`platform_app/backend/mcp/client.py` 负责读写 `platform_app/mcp_servers.toml`。完成登记后可以在这个文件里找到对应记录。

```toml
[servers.inventory-lab]
module = "stage07.mcp_server"
```

刷新页面和重启 Web 进程后，登记项都会从 TOML 读回来。`--db` 只指定 SQLite 会话库。要用另一份注册表做练习，可以在另一个解压目录启动服务器。

## 3. 看清注册与发现两条调用链

打开浏览器开发者工具的 Network 面板，观察工作台发出的三种请求。

| 发起动作 | 请求 | 成功响应 |
| --- | --- | --- |
| 打开「MCP 工具」 | `GET /api/mcp/servers` | `200` 和 `{ "servers": [...] }`。读取已登记别名。 |
| 点击「注册服务」 | `POST /api/mcp/servers`，发送 `{ "name": "inventory-lab", "module": "stage07.mcp_server" }` | `200` 和更新后的 `{ "servers": [...] }`。 |
| 点击「查看工具」 | `POST /api/mcp/tools`，发送 `{ "server": "inventory-lab" }` | `200` 和 `{ "server": "inventory-lab", "tools": ["inventory_total"] }`。 |

前端 `platform_app/frontend/static/workspace.js` 仍使用已有的 `api()` 帮手。`platform_app/backend/api.py` 将这三条路由交给 `WorkspaceService.list_mcp_servers()`、`register_mcp_server()` 和 `list_mcp_tools()`。前两条访问注册表。第三条要启动课程服务、建立 MCP 会话并读取工具列表。

后端使用 `APPROVED_MODULES` 校验登记项与实际要启动的模块，当前集合只包含 `stage07.mcp_server`。页面只提交别名与这个固定模块。请求参数没有解释器路径、启动命令或可追加的命令行参数。注册成功说明配置已写入，发现成功才说明解释器能启动该模块并完成协议交互。

## 4. 从 stdin/stdout 建立 MCP 会话

工作台页面和 Python Web 后端之间仍是 HTTP。Web 后端连接课程 MCP 服务时则使用 stdio，客户端启动本地进程，通过标准输入和标准输出交换协议消息。服务入口位于 `stage07/mcp_server.py`，使用 `FastMCP` 暴露库存求和工具。

```python
mcp = FastMCP("inventory-lab")

@mcp.tool()
def inventory_total(items: list[tuple[str, int]]) -> dict[str, int]:
    return {"total": sum_inventory(items)}

if __name__ == "__main__":
    mcp.run(transport="stdio")
```

客户端先把注册别名解析为允许的模块，准备 `StdioServerParameters`，然后在异步上下文中打开本地子进程和 `ClientSession`。以下节选展示了初始化和工具发现。 [MCP 初始化与生命周期](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle) · [MCP 工具协议](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

```python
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
            result = await client.list_tools()
            names = [tool.name for tool in result.tools]
```

实际代码把打开连接的部分封装为 `open_mcp_session()`，`list_tool_names()` 进入这个上下文后调用 `list_tools()`。初始化用来建立连接、协商协议版本和能力。`list_tools()` 请求服务的工具定义，Web 响应取其中的名称。退出上下文时由 SDK 关闭这个短生命周期的连接和服务进程。 [MCP stdio 传输](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)

## 5. 用 HTTP 与测试重复验收

保持 `8878` 端口的课程服务运行，在另一个 PowerShell 窗口发送相同请求。写请求带 `X-Agent-Request: 1` 和 JSON 类型标头，使用与启动终端一致的 `127.0.0.1` 地址。下面换了一个别名 `inventory-http`，便于和页面练习区分。

```powershell
$agentUrl = 'http://127.0.0.1:8878'
$agentHeaders = @{ 'X-Agent-Request' = '1' }

Invoke-RestMethod "$agentUrl/api/mcp/servers"
Invoke-RestMethod "$agentUrl/api/mcp/servers" -Method Post -Headers $agentHeaders `
  -ContentType 'application/json' -Body (@{ name = 'inventory-http'; module = 'stage07.mcp_server' } | ConvertTo-Json)
Invoke-RestMethod "$agentUrl/api/mcp/tools" -Method Post -Headers $agentHeaders `
  -ContentType 'application/json' -Body (@{ server = 'inventory-http' } | ConvertTo-Json) | ConvertTo-Json -Compress
```

最后一条的预期输出如下。若同时登记了别名 `inventory-lab`，在注册表内容中应能看到两个新别名。刷新工作台再打开「MCP 工具」，也可以核对下拉框的内容。

```json
{"server":"inventory-http","tools":["inventory_total"]}
```

课程测试使用临时目录保存注册项。第一个测试验证写入和读取登记项，并检查模块校验。第二个测试通过真实 SDK 启动库存服务，验证指定别名能发现 `inventory_total`，同时覆盖第 08 篇的 Skill 调用链。若报告跳过第二个测试，先确认运行测试的解释器安装了 MCP SDK。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest `
  platform_app.test_web.WebModelTests.test_mcp_registration_lists_aliases_without_starting_a_server `
  platform_app.test_web.WebModelTests.test_registered_alias_discovery_and_offline_skill_run_through_real_mcp -v
```

| 遇到的现象 | 排查位置 |
| --- | --- |
| 点「注册服务」得到 `400` | 检查别名格式，模块选择保留「课程 MCP 示例服务」。 |
| 点「查看工具」得到 `502` | 用启动 Web 的同一个解释器检查 `-m pip show mcp`，然后核对终端报错。 |
| 请求得到 `403` | 检查 `127.0.0.1`、端口以及写请求的 `X-Agent-Request` 标头。 |
| `/api/mcp/servers` 返回 `404` | 检查该端口是否还运行旧版进程，以及当前源码是否包含本篇的 MCP 接口。 |

下一篇会从聊天窗口调用 `inventory_total`，核对 Airlock、工具返回值和会话历史。第 08 篇再把同一条调用链包装成可编辑的库存报告 Skill。

**标签** `Python` `MCP` `Agent` `stdio` `工具调用`
