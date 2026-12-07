# 从零搭建本地 Agent（03）｜Web 后端分层、SQLite 会话与审批

终端里的 Agent 已经能算 `10-3`。把它接到网页时，我先保留这条可复现的调用链，再让结果进入会话数据库。每接一步都能验证一个行为。换入口后计算器还能执行，刷新后能找回原会话，桌面浏览器只在用户批准后启动。

这一篇继续在同一个 `platform_app` 工程上接线。示例使用 Python 3.11 及以上版本的标准库，命令以 Windows PowerShell 和 Python 3.12 为例。

配套源码可从 GitHub 或 Gitee 克隆，克隆后进入 `personal_agent` 目录。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

## 从终端调用换成 HTTP 请求

终端把 `input()` 读出的字符串交给 `agent.run(prompt)`。Web 入口把同一字符串从 JSON 请求中取出，再交给 `WorkspaceService.chat()`。`platform_app/web.py` 的 `create_server()` 在启动时完成组装。请求解析、路由和状态码在 `platform_app/backend/api.py`，执行与保存流程在 `platform_app/backend/service.py`。

```python
def create_server(store, port=8877):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.service = WorkspaceService(store, ModelSettings(server.server_port))
    return server
```

这几个模块沿着请求的方向工作。

| 模块 | 职责 |
| --- | --- |
| `platform_app/web.py` | 组装服务，启动本机监听。 |
| `platform_app/backend/api.py` | 检查请求来源、读取有大小限制的 JSON、选择路由，返回状态码和响应。 |
| `platform_app/backend/service.py` | 编排会话、模型和审批，决定何时创建 Agent、读取历史、保存结果。 |
| `platform_app/backend/agent.py`、`runtime_core.py` | 注册本次可用工具，执行模型调用、参数校验、工具派发和结果回填。 |
| `platform_app/backend/airlock.py`、`platform_app/backend/browser_approval.py` | 按工具策略决定许可，处理固定的桌面动作和审计事件。 |
| `platform_app/backend/session_store.py`、`platform_app/backend/model_settings.py` | 前者用 SQLite 存会话状态，后者在当前服务进程保存模型设置。 |

本篇用 `calculate` 演示普通 Web 问答。模型提出计算请求后，Harness 查找工具并校验参数，Airlock 记录 `allow` 决定，工具返回的值进入 `role=tool` 消息，接着由模型生成公开答复。离线模式也走这个流程，只是 `CalculatorDemo` 根据输入和实际工具结果生成固定格式的回复。`platform_app/backend/service.py` · `platform_app/backend/agent.py` · `runtime_core.py`

先运行 Web 服务。以下命令使用临时目录中的测试数据库，便于把练习会话与自己的数据库分开。

```powershell
$agentTestDb = Join-Path $env:TEMP ('personal-agent-' + [guid]::NewGuid().ToString('N') + '.sqlite3')
py -3.12 -X utf8 -m platform_app.web --port 8877 --db $agentTestDb
```

另开一个 PowerShell 窗口验证 API。`POST` 请求统一带 `X-Agent-Request: 1`。`ConvertTo-Json` 生成的字符串显式转成 UTF-8 字节，兼容 PowerShell 不同版本对请求正文的默认编码。

```powershell
$agentBase = 'http://127.0.0.1:8877'
$agentHeaders = @{ 'X-Agent-Request' = '1' }

function Invoke-AgentPost($Route, $Data) {
    $json = $Data | ConvertTo-Json -Compress
    Invoke-RestMethod -Method Post -Uri "$agentBase$Route" -Headers $agentHeaders `
        -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($json))
}

Invoke-AgentPost '/api/chat' @{ prompt = '请计算10-3' }
```

这条请求省略 `session_id`，返回 `answer` 为 `结果是 7。`，也适合先检查 HTTP 到计算工具的链路。下一步只给请求补一个会话 ID，就能查看持久化效果。`platform_app/backend/api.py`

## 增加会话表，保留已有数据

Web 服务默认把项目根目录下的 `.agent-course/chat.sqlite3` 交给 `SessionStore`。启动参数 `--db` 可以指定另一份数据库。每次连接打开外键校验，SQL 的会话 ID、提示词和回答通过占位符传入。数据库保存三类记录。

| 表 | 字段 | 约束和用途 |
| --- | --- | --- |
| `sessions` | `id` | 会话主键，由服务端生成。 |
| `turns` | `id`、`session_id`、`prompt`、`answer` | 一行是一轮完成的问答。`session_id` 指向 `sessions.id`，`turns_by_session` 索引用于按会话和轮次查询。 |
| `browser_approvals` | `session_id`、`request_id`、`prompt` | `session_id` 是主键和外键，`request_id` 唯一。每个会话最多保留一条待审批提示。 |

提交成功后，`save_turn()` 把用户输入与最终答案一起写入。标题由第一条已保存的非空提示词生成，空会话显示「新会话」。`GET /api/sessions` 保留原有会话 ID 列表 `sessions`，另带按 ID 索引的 `titles`。启动用 `CREATE TABLE IF NOT EXISTS` 和 `CREATE INDEX IF NOT EXISTS` 创建缺失结构，已有的 `sessions`、`turns` 数据按原格式读取，旧会话的标题随列表查询生成。`platform_app/backend/session_store.py` · [SQLite 外键](https://www.sqlite.org/foreignkeys.html)

```powershell
$firstSession = (Invoke-AgentPost '/api/sessions' @{}).session_id
$otherSession = (Invoke-AgentPost '/api/sessions' @{}).session_id

Invoke-AgentPost '/api/chat' @{ session_id = $firstSession; prompt = '请计算10-3' }
Invoke-RestMethod "$agentBase/api/sessions/$firstSession" | ConvertTo-Json -Depth 5
Invoke-RestMethod "$agentBase/api/sessions/$otherSession" | ConvertTo-Json -Depth 5
Invoke-RestMethod "$agentBase/api/sessions" | ConvertTo-Json -Depth 5
```

第一个会话的 `turns` 有一轮问答，第二个会话的 `turns` 为空。用同一 `--db` 重新启动并查询第一个 ID，已保存的回答仍可读。默认数据库会保存用户实际输入和回答，练习真实模型前要知道这些内容会写到哪里。

## 把桌面动作做成一条待审批记录

网页发送 `打开百度` 时，`WorkspaceService` 在创建普通问答 Agent 之前识别这条明确指令。识别成功且 Airlock 策略为 `ask` 时，后端创建待审记录，返回 `202` 和 `pending`。刷新网页后，`GET /api/sessions/{id}` 可以重新取得卡片内容。

决定接口读取 `session_id`、`request_id`、布尔值 `approved`。`take_browser_approval()` 用 `BEGIN IMMEDIATE` 先取得 SQLite 写入事务，再按两个 ID 查找和删除。已处理的请求或属于其他会话的 ID 会返回冲突。领取成功后，宿主代码构造无参数的 `open_baidu` 工具调用，目标固定为 `https://www.baidu.com/`。拒绝与批准都会留下结果，批准时才调用系统默认浏览器。`platform_app/backend/browser_approval.py` · [SQLite 事务](https://www.sqlite.org/lang_transaction.html)

下面用拒绝演示完整往返，便于先检查交互状态。

```powershell
$pending = (Invoke-AgentPost '/api/chat' @{
    session_id = $firstSession
    prompt = '打开百度'
}).pending

$pending | ConvertTo-Json -Depth 5
Invoke-AgentPost '/api/approvals' @{
    session_id = $firstSession
    request_id = $pending.request_id
    approved = $false
}
```

返回 `已拒绝打开百度。`，重新查会话时可看到这轮结果。实际体验批准时，从网页再发一次 `打开百度`，核对卡片中的固定目标并点「批准打开」。系统接收启动请求后，页面会显示「已请求默认浏览器打开百度。」这个结果反映宿主已发出打开请求，网页能否加载取决于实际浏览器和网络状态。

![本地工作台的真实会话记录，拒绝决定已写回该会话](assets/03-审批审计结果.png)

## 接入兼容模型，限定历史的传递范围

Web 设置有 `offline` 与 `live` 两种模式。`POST /api/model` 保存 `mode`、`base_url`、`model` 和可选的 `api_key`。真实模型使用 OpenAI 风格的 Chat Completions 接口。配置填写基础 URL，例如 Ollama 的 `http://127.0.0.1:11434/v1`，由适配器拼上 `/chat/completions`。远程服务使用 HTTPS。保存设置只校验参数，实际发问时才请求模型。Web 的模型网络超时按每次请求 180 秒配置。`platform_app/backend/model_settings.py` · [Ollama OpenAI 兼容接口](https://docs.ollama.com/api/openai-compatibility)

本机已运行 Ollama 并安装 `qwen3:4b` 时，可以用同一个测试会话切换模型。

```powershell
Invoke-AgentPost '/api/model' @{
    mode = 'live'
    base_url = 'http://127.0.0.1:11434/v1'
    model = 'qwen3:4b'
}

Invoke-AgentPost '/api/chat' @{
    session_id = $firstSession
    prompt = '请用一句话说明前面那道算式的结果。 /no_think'
}
```

配置和 Key 随服务进程存活，网页刷新后仍可查询，服务重启后恢复离线默认设置。设置接口用 `has_key` 表示是否设过 Key。同一基础地址留空 Key 会保留已有值，换地址时必须为新地址重新提供所需凭证。`clear_key: true` 可以主动清空。聊天和待审批请求仍由 SQLite 单独保存。

在兼容 API 模式下，服务从当前会话读取最近最多 12 轮已完成问答，按提示词和答案成对装入上下文，历史合计最多 16,000 字符，超预算时只保留能装下的连续新近轮次。当前问题随后加入。SQLite 可保存更多历史供页面查看。离线计算与省略 `session_id` 的问答独立执行。配置远程模型时，这批历史也会发送给配置的模型端点。`platform_app/backend/service.py`

## 请求与状态码

| 请求 | 请求数据 | 预期结果 |
| --- | --- | --- |
| `POST /api/sessions` | 空正文或空对象 | `201`，返回 `session_id`。 |
| `GET /api/sessions` | 无 | `200`，返回 `sessions` 和 `titles`。 |
| `GET /api/sessions/{id}` | 路径中的会话 ID | `200`，返回 `turns`，有待审记录时包含 `pending`。未知会话返回 `404`。 |
| `POST /api/chat` | `prompt`，可选 `session_id` | `200` 返回 `answer`。显式浏览器指令需提供会话 ID，符合审批策略时返回 `202` 和 `pending`。 |
| `GET /api/model` | 无 | `200`，返回模式、基础 URL、模型名和 `has_key`。 |
| `POST /api/model` | `mode`、`base_url`、`model`，另可提供 `api_key` 或 `clear_key` | `200` 返回公开设置，格式或配置无效返回 `400`。 |
| `POST /api/approvals` | `session_id`、`request_id`、`approved` | `200` 返回处理结果，重复或不属于该会话的请求返回 `409`。 |

业务错误以 `{"error": "..."}` 返回。`400` 对应无效输入，`403` 对应来源或策略拒绝，`409` 对应会话正在处理其他写请求或已有待处理审批，`502` 对应普通问答中的模型或工具错误。浏览器启动失败由审批流程返回一条可读的结果。`platform_app/backend/api.py` 对带数据的写入路由读取 1 至 8192 字节的 UTF-8 JSON 对象，并要求 `Content-Type: application/json`。

## 看清本地边界和审计记录

服务只监听 `127.0.0.1`，检查 `Host`，有 `Origin` 的 `POST` 还必须与本机地址同源。自定义请求头让普通的跨站表单无法触发这套写接口。页面只加载明确列出的本地 HTML、CSS 和脚本，CSP 允许同源脚本和样式。具备本机接口访问能力的进程属于这个单用户课堂环境的信任范围。[同源策略](https://developer.mozilla.org/zh-CN/docs/Web/Security/Same-origin_policy) · [CSP](https://developer.mozilla.org/zh-CN/docs/Web/HTTP/Guides/CSP)

服务进程为每个正在处理写操作的会话做短暂登记。一个会话在等待模型时，另一个会话仍能处理请求；同一会话的聊天和审批写入发生冲突时返回 `409`。SQLite 确保一条待审请求只能被领取一次。领取、桌面浏览器启动、日志和问答保存是不同步骤。如果服务在领取后退出，需要用户重新发起这项桌面操作。多进程共享同一数据库时仍有数据库约束，会话写入登记的作用域是单个服务进程。`platform_app/backend/service.py` · `platform_app/backend/session_store.py`

从项目根目录运行时，Airlock 追加写入 `.agent_runtime/platform.jsonl`。浏览器审批用 `session_id` 和 `request_id` 串起 `action`、`approval`、`observation`。计算器工具的审计依靠 `request_id`、`call_id` 和工具名关联。日志保存工具策略、审批决定和结果状态，问答正文另存在 SQLite。JSONL 由当前宿主用户管理，适合本地排查调用流程。`platform_app/backend/airlock.py`

```powershell
Get-Content -Encoding UTF8 .agent_runtime/platform.jsonl -Tail 12
py -3.12 -X utf8 -m unittest platform_app.test_web platform_app.test_agent -v
```

回归测试会核对真实 HTTP 请求与本地模拟模型端点的交互、工具结果回填、会话历史隔离、标题生成、审批拒绝和重复消费。测试里的桌面浏览器调用有替身，网页上实际点「批准打开」可以单独检查宿主浏览器行为。`platform_app/test_web.py` · `platform_app/test_agent.py`
