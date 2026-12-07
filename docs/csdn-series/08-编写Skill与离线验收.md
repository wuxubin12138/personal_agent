# 从零搭建本地 Agent（08）｜编写 Skill 与离线验收

先用同一批库存跑两次。第一次用工程自带的 `inventory-report`，得到「库存报告」。第二次用自己写的 `weekly-inventory`，得到「每周库存汇总」。两次都让 MCP 工具计算总数。只改标题就能看到 Skill 定义生效，再改数量就能确认结果来自工具。

从 GitHub 或 Gitee 克隆项目的 `main` 分支，即可获得本篇的 Skill 源码。在能看到 `platform_app/`、`stage07/` 和 `runtime_core.py` 的项目根目录运行命令。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

## 先跑一次内置技能

以下命令以 Windows PowerShell 为例。已有课程虚拟环境时，直接用其中的解释器。这里的「离线」指普通问答使用本地模型替身，库存计算仍会经过本机 MCP 子进程，因此运行前要用同一个解释器安装依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r stage07/requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web --port 8878 --db .agent-course/skill-lesson.sqlite3
```

打开工作台，在「模型设置」中确认当前是「离线演示」。新建会话，把下面整行粘贴到聊天输入框并发送。 [本地工作台](http://127.0.0.1:8878/)

```text
/skill inventory-report [["笔记本", 7], ["铅笔", 2]]
```

预期得到两行文本。

```text
库存报告
库存合计 9 件。
```

`/skill` 后面先写技能名称，再写一个 JSON 数组。每行是 `[商品名, 数量]`，双引号要使用 JSON 的英文双引号。库存工具接受 1 至 30 行，数量为 0 至 1000 的整数。`inventory` 是本课适配器使用的 MCP 注册名，配套源码已经把它指向 `stage07.mcp_server`。 [工具实现](../../stage07/mcp_server.py) · [输入校验](../../stage07/runtime.py) · [MCP 配置](../../platform_app/mcp_servers.toml)

## 用网页编写一个自己的 Skill

点工作台侧栏的「技能」，展开「编写或更新技能」，按下表填写。建议第一次用 `weekly-inventory`，方便与内置技能对照。

| 界面字段 | 示例值 |
| --- | --- |
| 技能名称 | `weekly-inventory` |
| 描述 | `需要生成每周库存汇总时使用。` |
| 报告标题 | `每周库存汇总` |
| 操作说明 | `根据给定明细调用 inventory_total。用工具返回的总量填写报告，并以件为单位。` |

点「保存技能」，预期出现「已保存 weekly-inventory。」同名保存会更新该技能文件。点 `weekly-inventory` 对应的「填入指令」，编辑器会把 `/skill weekly-inventory` 放进聊天输入框，留给你补参数和发送。

![本地工作台的技能编辑器与库存技能字段](assets/08-Skill编辑器.png)

使用与内置技能相同的明细再次发送。

```text
/skill weekly-inventory [["笔记本", 7], ["铅笔", 2]]
```

预期标题变为「每周库存汇总」，第二行仍为「库存合计 9 件。」把 `7` 改为 `10`，再发送一次，应得到「库存合计 12 件。」刷新网页后，先前的问答仍在会话中，已保存技能也可以从「技能」面板重新选用。

![离线演示中调用库存技能并得到库存报告](assets/08-Skill库存报告.png)

## 对照网页保存的 `SKILL.md`

回到项目根目录，在另一个 PowerShell 窗口读取刚保存的文件。

```powershell
Get-Content -Encoding UTF8 -LiteralPath 'platform_app/skills/weekly-inventory/SKILL.md'
```

对应的文件结构如下。也可以在新的有效名称目录中手写 `SKILL.md`，然后关闭并重新打开网页里的「技能」面板验证发现结果。

```markdown
---
name: weekly-inventory
description: 需要生成每周库存汇总时使用。
tool: inventory_total
heading: 每周库存汇总
---

根据给定明细调用 inventory_total。用工具返回的总量填写报告，并以件为单位。
```

课程加载器从固定位置 `platform_app/skills/<技能名>/SKILL.md` 读取 UTF-8 文件。首行和元数据结束行都是 `---`，其中四个字段各写一行。这个小型格式使用单行纯文本，不用 YAML 引号、列表、标签或注释。`name` 只用小写英文字母、数字和单个连字符，必须与目录名一致。末段是 Markdown 正文，文件大小上限为 16 KiB。 [内置技能](../../platform_app/skills/inventory-report/SKILL.md) · [加载器源码](../../platform_app/backend/skills/__init__.py)

网页保存时提交名称、描述、标题、说明，后端为它设置 `tool: inventory_total` 并验证完整内容。加载时同样检查工具名和文件位置，链接文件以及非法目录名会报错。保存成功后以原子替换更新 `SKILL.md`。`--db` 仅指定会话数据库，网页编写的技能保存在当前项目的 `platform_app/skills/` 下。

## 跟一次工具调用和结果回填

技能页面通过 `GET /api/skills` 读取名称、描述和工具名，`POST /api/skills` 保存定义。聊天仍走 `POST /api/chat`，`WorkspaceService` 识别 `/skill`，按名称读取技能，再把剩余文本交给 `run_skill()`。从下表顺着点进源码就能把步骤串起来。 [HTTP 路由](../../platform_app/backend/api.py) · [应用服务](../../platform_app/backend/service.py)

| 文件 | 从哪里开始读 |
| --- | --- |
| `platform_app/backend/skills/__init__.py` | `list_skills()`、`load_skill()`、`save_skill()` 处理本地定义。 |
| `platform_app/backend/skills/execution.py` | `run_skill()` 解析输入，构造第一轮调用，从第二轮观察结果格式化报告。 |
| `platform_app/backend/agent.py` 与 `runtime_core.py` | `create_agent()` 注册此技能声明的工具。`Harness` 查找工具、校验参数并回填 `role=tool`。 |
| `platform_app/backend/airlock.py` | 查 `POLICY`，记录工具动作与结果。`inventory_total` 使用 `allow`。 |
| `platform_app/backend/mcp/inventory.py` | 通过 `stdio` 连接 `inventory` 服务，调用固定的 `inventory_total` 并读取结构化整数 `total`。 |

离线时，`run_skill()` 使用 `ScriptedModel` 固定前后两轮。第一轮发出库存 `ToolCall`，工具返回后，第二轮读取回填的真实结果，使用 `heading` 和总数输出报告。正文说明被保存供查看和兼容模型使用，离线格式只由代码和标题决定。 [执行代码](../../platform_app/backend/skills/execution.py) · [Harness](../../runtime_core.py) · [MCP 适配器](../../platform_app/backend/mcp/inventory.py)

## 核对审计，再选做自然语言

成功发送后，在项目根目录查看最近的技能库存事件。`request_id` 是每次请求的新值，同一次动作和观察应当使用相同的值。

```powershell
Get-Content -Encoding UTF8 -LiteralPath '.agent_runtime/platform.jsonl' -Tail 50 |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Where-Object { $_.tool -eq 'inventory_total' -and $_.call_id -eq 'skill-inventory-1' } |
    Select-Object -Last 2 -Property event, tool, call_id, request_id, policy, ok
```

预期先有 `action`，其中 `policy` 为 `allow`，再有 `observation`，其中 `ok` 为 `True`。日志给出调用状态，聊天答复给出实际总数。若页面提示库存查询失败，先确认启动 Web 服务的解释器安装了 `stage07/requirements.txt`，再核对 `mcp_servers.toml` 里是否存在 `inventory`。[Airlock 源码](../../platform_app/backend/airlock.py)

还可以用两条命令跑独立测试。第二条用真实本地 MCP 往返，依赖已安装时会执行该用例。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest platform_app.backend.skills.test_skills -v
.\.venv\Scripts\python.exe -X utf8 -m unittest platform_app.test_web.WebModelTests.test_registered_alias_discovery_and_offline_skill_run_through_real_mcp -v
```

选做时可切到「兼容 API」，输入 `/skill weekly-inventory 请汇总笔记本 7 件和铅笔 2 件。`。此时服务会把所选技能的说明与本次任务交给模型，注册的工具仍是该技能声明的 `inventory_total`。模型是否会按格式提出工具调用取决于具体模型与兼容接口。只看到答案里的「9 件」还无法证明工具运行，应对照这次实际新增的 `inventory_total` 调用审计。JSON 数组命令在两种模式中都走确定性执行，适合作为本课验收。 [执行分支](../../platform_app/backend/skills/execution.py) · [Web 集成测试](../../platform_app/test_web.py)

**标签** `Python` `Agent` `MCP` `Skill` `本地部署`
