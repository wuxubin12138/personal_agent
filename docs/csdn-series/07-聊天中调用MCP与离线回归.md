# 从零搭建本地 Agent（07）｜聊天中调用 MCP 与离线回归

上一篇在工作台注册了 `inventory-lab`，并用 `list_tools()` 查到了 `inventory_total`。这一篇让聊天页真正提交库存明细，观察权限检查、MCP 调用、结果回填和会话保存。实验只需要 Python 和 MCP SDK。

GitHub 和 Gitee 的 `main` 分支均包含 MCP 和 Skill 续篇源码。克隆后，在项目根目录执行本文命令。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

## 先从聊天里跑通两组数据

如果还没安装依赖，先安装 MCP SDK，然后启动工作台。端口被已有服务占用时，关闭旧服务或选一个空闲端口。

```powershell
.\.venv\Scripts\python.exe -m pip install -r stage07/requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web --port 8878
```

打开本地工作台，在「模型设置」选择「离线演示」。把这两条消息分别送进聊天框。命令后面的内容是 JSON 数组，每行恰好包含一个商品名和一个数量。 [本地工作台](http://127.0.0.1:8878/)

| 聊天输入 | 预期回复 |
| --- | --- |
| `/inventory [["笔记本", 7], ["铅笔", 2]]` | 库存合计 9 件。 |
| `/inventory [["橡皮", 5]]` | 库存合计 5 件。 |

![真实工作台先后通过 MCP 算出库存 9 件和 5 件](assets/07-MCP聊天调用.png)

## 跟着一次调用读代码

```text
聊天输入 → POST /api/chat → WorkspaceService.chat()
            → CalculatorDemo 产生 ToolCall
            → Harness 校验参数 → Airlock 检查策略
            → inventory.py 连接 MCP 并调用 inventory_total
            → Harness 用原 tool_call_id 回填 → 生成答复 → SQLite
```

1. 打开 `platform_app/backend/agent.py`，找到 `CalculatorDemo.complete()` 的 `/inventory` 分支。输入被解析成 `{"items": [...]} `，调用对象里的 `inventory-1` 是这一轮的调用 ID。相同函数下一次收到 `role: tool` 时，会用它找到库存结果处理分支。
2. 看同一个文件里的 `create_agent()`。应用服务把 `inventory_total` 列入本轮工具集合，工厂把 `inventory_tool()` 登记给 Harness。再看 `runtime_core.py` 的 `Harness.execute()`：查找工具、解析参数、调用分派器。
3. 打开 `platform_app/backend/airlock.py`。这项只读求和工具在课程里用 `allow`。策略通过后分派器才会调到 `inventory.py`。将策略临时改成 `deny` 并重启，可以看到拒绝消息。练习后把策略恢复为 `allow`。
4. 打开 `platform_app/backend/mcp/inventory.py`。这里先校验明细，再用注册表中的 `inventory` 别名启动课程服务。侧栏选择的其他别名用于发现工具。下面两行是实际发出 MCP 调用的位置。

```python
async with open_mcp_session("inventory") as client:
    response = await client.call_tool("inventory_total", {"items": items})
```

MCP 服务用 `structuredContent` 返回对象。适配器检查 `total` 是整数后，把它作为工具结果返回。Harness 以原调用 ID 生成工具消息，离线模型替身据此生成「库存合计 9 件。」。关闭服务或传入非法明细时，工具会返回失败结果，聊天也会显示失败提示。

## 用日志区分“算对了”和“真的调用了”

```powershell
Get-Content .\.agent_runtime\platform.jsonl -Encoding utf8 -Tail 20 |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Where-Object { $_.tool -eq 'inventory_total' } |
    Select-Object event, request_id, call_id, policy, ok, error
```

查看最近一对 `action` 和 `observation`。两行的 `request_id` 应相同，第一行是 `allow`，第二行的 `ok` 是 `True`。两次聊天的 `request_id` 各自不同，即使离线示例里的 `call_id` 同为 `inventory-1` 也能区分。再刷新网页，先前两轮应仍可见。

## 暂时没有可用模型，怎么验收

兼容 API 模式会把工具名和参数声明交给模型，由模型决定是否发出结构化 `tool_calls`。真实模型有时会直接回答，CPU 推理也可能等到 180 秒模型请求超时。仅凭正确数字不能确认模型调用了工具。调试时先看 Airlock 是否出现该工具的 `action`，再检查 MCP 的执行结果。

没有模型权重时，可以用 `ScriptedModel` 固定第一轮工具调用，让第二轮的回调断言 `tool_call_id` 和实测结果。`runtime_core.py` 中的模型替身按顺序返回两个 `Turn`，真实 MCP 服务和 Airlock 照常执行。本篇两组离线用例和整条工具回填链可先通过，真实模型自动选工具等端点可用时再验证。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest platform_app.test_mcp_registry platform_app.test_web -v
```

试着把两组商品数量都改掉，先写下预期，再跑一遍。等确认结果来自 MCP，下一篇就用一份 `SKILL.md` 给同一工具定义复用流程和报告标题。

**标签** `Python` `MCP` `Agent` `Tool Calling` `测试`
