# 从终端 Agent 到本地 Web Agent 平台

整个课程在同一个 `platform_app` 目录里搭建。`backend/agent.py` 提供 Agent 入口，第一课由终端调用，网页接通后由 Web API 调用。每课都用上一课已经通过的功能做回归，再亲手增加一个能力。

## 目录概览

```text
platform_app/
├── __main__.py、web.py、process_runner.py   终端、Web 和子进程演示入口
├── backend/                               请求处理、Agent、会话和执行器
│   └── mcp/、skills/                       MCP 注册及连接、技能加载及执行
├── frontend/                              页面模板与静态资源
│   ├── index.html
│   └── static/                            workspace.css 与 workspace.js
├── Dockerfile                             便笺工具镜像定义
└── test_agent.py、test_web.py                终端和 Web 回归测试
```

项目根目录的 `runtime_core.py` 由各阶段共用。MCP 别名保存到 `mcp_servers.toml`，技能定义保存到 `skills/<名称>/SKILL.md`。

## MCP 与 Skill 续篇

在项目根目录安装 `stage07/requirements.txt` 中的 MCP SDK，重启 Web 工作台后，可以用侧栏的「MCP 工具」注册课程服务、查看工具，也可用「技能」编写并保存本地 `SKILL.md`。

```powershell
.\.venv\Scripts\python.exe -m pip install -r stage07/requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web --port 8878
```

离线模式可在聊天中发送 `/inventory [["笔记本",7],["铅笔",2]]`，或发送 `/skill inventory-report [["笔记本",7],["铅笔",2]]` 生成带标题的报告。两条指令都调用真实本地 MCP。 [第 06–08 篇](../docs/csdn-series/README.md)

## 现在运行工作台

```powershell
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web
```

打开 `http://127.0.0.1:8877/`。可用 `--port` 和 `--db` 为测试启动独立实例。默认会话数据库是 `.agent-course/chat.sqlite3`，工具审计写入 `.agent_runtime/platform.jsonl`。

| 模块 | 职责 |
| --- | --- |
| `frontend/index.html`、`frontend/static/` | 聊天工作台、会话切换、模型设置和审批交互 |
| `web.py`、`backend/api.py` | Web 服务入口，以及 HTTP 路由、请求验证、错误响应和静态资源 |
| `backend/service.py` | 会话读写、模型调用和审批流程，对同一会话的写请求做互斥 |
| `backend/agent.py`、项目根目录 `runtime_core.py` | 工具注册、模型适配和结果回填 |
| `backend/airlock.py`、`backend/browser_approval.py` | 工具策略、人工决定和审计 |
| `backend/session_store.py`、`backend/model_settings.py` | SQLite 会话及待审请求、进程内模型配置 |
| `backend/process_runner.py`、`backend/container_runner.py` | 终端便笺工具的本地进程和 Docker `runc` 执行器 |

## 课程路线

| 顺序 | 在同一个工程里增加什么 | 当堂验收 |
| --- | --- | --- |
| 1 | 建立终端输入、模型接口、一个计算器工具和结果回填 | 用两条不同算式观察请求和工具结果，再亲手调整工具返回值 |
| 2 | 接入兼容模型的 URL、模型名和 Key，再给同一套 Agent 增加打开百度的工具 | 先输入普通问答，再发「打开百度」，确认默认浏览器由宿主启动 |
| 3 | 在工具分派处加入 Airlock，保存政策决定和工具结果 | 同一个工具的允许和拒绝可以从日志核对 |
| 4 | 把受控工具放进会话子进程，给它独立工作目录，并通过管道回传结果 | 在两个会话写入同名文件，分别读取，再验证退出和超时清理 |
| 5 | 在 Linux 环境把会话执行器切换到 gVisor，宿主保留模型凭证和桌面工具 | 先检查 `runsc`，再验证会话网络、文件写入范围和销毁 |
| 6 | 编写 Web 聊天页和本地 API，复用现有 Agent，保存独立会话 | 从浏览器新建两段会话，刷新后分别查看各自记录 |
| 7 | 把模型配置、工具动作和审批接入聊天页，完成前后端联合验收 | 页面设置模型 → 新建会话 → 问答 → 发「打开百度」 → 在会话查看工具结果 |

## 第 1 课 · 从用户输入到第一次工具回填

### 1. 看终端入口

打开 `platform_app/__main__.py` 的 `main()`。找到 `input("你 > ")` 和 `agent.run(prompt)`。前一行取得你在终端输入的文字，后一行把文字交给 Agent。这一课每次输入独立执行，会话历史在后续课接入。

### 2. 看工具如何注册

打开 `platform_app/backend/agent.py` 的 `create_agent()`。`Tool` 声明可调用的名称、参数和实际执行的函数。`handler=calculate` 把模型看到的工具名与 Python 实现连接起来。模型替身的 `complete()` 从你输入的「请计算」指令提取算式，并返回一个带参数的 `ToolCall`。工具结果回填后，它再次被调用，读取结果并回答。

### 3. 看循环如何联通这两端

打开 `runtime_core.py` 的 `Harness.run()`，按顺序找 `model.complete(...)`、`self.execute(call)`、`messages.append(...)`。先取得工具提议，执行后把观察写入消息，下一轮把它交回模型。模型返回正文且没有新调用时，循环结束。继续跟进 `execute()` 可以看到它先根据工具名查找注册表，再校验参数，最后才分派执行。

### 4. 自己运行并做一个小改动

在项目根目录运行。当前阶段只依赖 Python 3.11+ 的标准库。

```powershell
py -3.12 -X utf8 -m platform_app --trace
```

依次输入 `请计算 2 + 3 * 4`、`请计算 10 - 3`。`--trace` 会打印每次的工具名、参数和返回值，然后才显示 Agent 的回复。输入 `/exit` 退出。

接着在 `platform_app/backend/agent.py` 的 `create_agent()` 正上方亲手写一个包装函数。它仍调用现有安全计算器，同时把结果转换成字符串并加上单位。

```python
def calculate_points(expression: str) -> str:
    return f"{calculate(expression)} 分"
```

只改工具注册里的 `handler=calculate`，换成 `handler=calculate_points`。重新启动终端 Agent，输入 `请计算 10 - 3`。工具返回值应从数字 `7` 变为字符串 `"7 分"`。最终答案也会读取到新值。把两次工具结果交回验收后，将 `handler` 恢复为 `calculate`，后续课程继续使用数字结果。

开发验证命令如下：

```powershell
py -3.12 -X utf8 -m unittest platform_app.test_agent -v
```

入口已预留 `--live` 供下一课使用。第一课用可复现的离线模型替身，把重点放在你亲手接通的工具调用链上。

## 第 2 课 · 使用真实模型

在终端中设置 `AGENT_BASE_URL` 和 `AGENT_MODEL`，需要认证的服务另外设置 `AGENT_API_KEY`。以下示例使用已运行的 Ollama 和已下载的 `qwen3:4b`。

```powershell
$env:AGENT_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:AGENT_MODEL = 'qwen3:4b'
py -3.12 -X utf8 -m platform_app --live --trace --model-timeout 180
```

在 `你 >` 后输入 `用一句话解释什么是 Agent。`，再输入 `请调用计算器工具算 (18 + 6) / 3。`。模型需要先提出工具调用，拿到计算结果后还会收到第二次请求。`--model-timeout` 设置的是每次模型请求的网络超时，默认 120 秒。CPU 推理时，模型加载及生成都有可能耗时。若出现端点错误，先用 `ollama list` 核对模型名，并通过 `http://127.0.0.1:11434/v1/models` 检查本机接口是否响应。

## 第 7 课第一步 · 在网页连接模型

重启 Web 服务，然后打开 `http://127.0.0.1:8877/`。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web
```

在「模型设置」选择「兼容 API」，填写基础地址 `http://127.0.0.1:11434/v1` 和模型 ID `qwen3:4b`，本机 Ollama 默认可以留空 Key。远程兼容服务使用提供商的 HTTPS 基础 URL，并在需要时填写 Key。保存后发送 `用一句话解释什么是 Agent。 /no_think`。再试一次需要计算器的请求。

网页通过 `POST /api/model` 发送设置。`backend/model_settings.py` 保存本次进程的模型配置，切换基础地址时旧 Key 不会转发到新地址。刷新网页会保留配置，重启服务会恢复离线模式。兼容 API 模式下，`backend/service.py` 会把当前会话最近的完整问答连同新消息送给所选模型，上限为 12 轮和 16,000 个字符。普通模型问答可以调用计算器，打开百度通过专门的网页审批流程执行。

## 第 7 课第二步 · 在网页批准打开百度

重启 Web 服务，刷新页面，选择或新建会话，发送 `打开百度`。浏览器里会出现工具审批卡片，显示固定目标 `https://www.baidu.com/`。先点「拒绝」，观察会话里记录的结果。再发一次并点「批准打开」，默认浏览器应打开百度。离线演示和兼容 API 模式都支持这个明确的指令。

`POST /api/chat` 识别这条指令，把待审请求和会话 ID 一起存进 SQLite。刷新会话会从后端恢复待审卡片。批准按钮向 `POST /api/approvals` 发送会话 ID、请求 ID 和决定。后端只领取一次该请求，然后由 Airlock 执行固定网址的工具。它会把决定和结果写进审计，并把这轮问答保存在原会话中。这里用一条明确指令演示审批，不依赖模型选择桌面工具。
