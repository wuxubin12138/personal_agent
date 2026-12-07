# 从终端到网页，用 Python 搭一个带工具和审批的本地 Agent

当前工作台的前后端分层、部署过程和配套图文见[新版 CSDN 系列](csdn-series/README.md)。下文记录早期课堂版本。

配套源码可从 GitHub 或 Gitee 克隆，克隆后进入 `personal_agent` 目录。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

我给这次练习定了一个能现场验收的目标。打开本地网页，新建一段会话，配置模型地址，问它一个问题。然后在同一个输入框发「打开百度」，由宿主弹出浏览器。浏览器动作要先经过人工审批，结果还要留在原会话里。

最终项目在 `platform_app/`。我先把一条命令和一个工具接通，再逐步加模型、权限、执行环境和界面。每一步都回到前一步跑过的功能，确认新组件确实接进去了。

## 运行环境和最终效果

本文命令以 Windows PowerShell 和 Python 3.12 为例。项目本身使用 Python 标准库。Ollama 用于真实模型实验，Docker Desktop 的 Linux 引擎用于容器实验。命令均在项目根目录执行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web
```

打开 `http://127.0.0.1:8877/`。离线模式可以直接新建会话、输入 `请计算10-3`，也可以发 `打开百度` 体验审批。切到「兼容 API」后，普通问题由已配置的模型回答。同一会话里的问答会保存，刷新页面可以继续查看。

应用里的两条执行路径可以这样读：

```text
普通问答 → /api/chat → Harness → 模型 → 回复
                           │
                           └→ 工具请求 → Airlock → 计算器 → 结果回填给模型

打开百度 → /api/chat → SQLite 待审记录 → 网页审批
         → /api/approvals → Airlock → 宿主浏览器 → 结果写回原会话
```

我从 Codex 的公开资料借鉴的是 Agent 循环和沙箱边界的分工。这个项目把 `Harness` 用于模型和工具的往返，把 Airlock 用于权限和审计，把子进程或容器用作指定工具的执行环境。 [OpenAI Codex Agent Loop](https://openai.com/index/unrolling-the-codex-agent-loop/) · [Codex 云端隔离介绍](https://openai.com/index/introducing-codex/)

## 第 1 课 · 从一个计算器开始

先运行终端 Agent，用 `--trace` 把工具提议和观察结果打印出来。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m platform_app --trace
```

```text
你 > 请计算10-3
[权限] calculate: allow
[工具请求] calculate {"expression": "10-3"}
[工具结果] {"ok": true, "value": 7}
Agent > 结果是 7。
```

`platform_app/backend/agent.py` 里的 `Tool` 把模型看到的 `calculate` 名称、参数定义和 Python 函数关联起来。`runtime_core.py` 里的 `Harness.run()` 接收工具提议，通过 `execute()` 查找工具和校验参数，再把执行结果放进 `role: "tool"` 的消息。工具结果里的 `tool_call_id` 对应原请求的 `id`。第二轮模型读取这个结果后才生成最终文本。 [OpenAI Function Calling](https://platform.openai.com/docs/guides/function-calling)

```python
# Harness 已把模型的 assistant 消息加入 messages。
for call in turn.calls:
    result = self.execute(call)
    messages.append({
        "role": "tool",
        "tool_call_id": call.id,
        "content": json.dumps(result, ensure_ascii=False, allow_nan=False),
    })
```

我第一次只看见「结果是 7」，很难判断谁做了计算。实际做了一个小改动后就清楚了。把工具注册的 `handler` 临时换成下面的函数，再跑同一题：

```python
def calculate_points(expression: str) -> str:
    return f"{calculate(expression)} 分"
```

工具结果从数字 `7` 变成了字符串 `"7 分"`，最终回复也跟着变。这个练习把实际计算和回复生成连了起来。验证后把 `handler` 恢复成 `calculate`，保留计算器的数值输出。

## 第 2 课 · 加浏览器工具，并换成真实模型

先验证标准库能启动默认浏览器，再把这个函数注册成无参数工具。宿主固定目标地址，工具参数里无需传网址。

```python
def open_baidu() -> bool:
    return webbrowser.open("https://www.baidu.com/", new=2)
```

离线模式输入 `打开百度` 时，模型替身提出 `open_baidu` 调用。当前版本会先提示是否批准，因为第 3 课已在同一个入口增加了权限判断。

真实模型仍走原来的 `Harness`。启动 Ollama 后，先用 `ollama list` 核对模型。如果没有 `qwen3:4b`，可以执行 `ollama pull qwen3:4b` 下载。

```powershell
$env:AGENT_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:AGENT_MODEL = 'qwen3:4b'
.\.venv\Scripts\python.exe -X utf8 -m platform_app --live --trace --model-timeout 180
```

`lesson_cli.py` 读取设置，`ChatCompletionsModel` 追加 `/chat/completions`。接其他兼容服务时，基础地址和模型 ID 用服务商提供的值。需要认证时在本机设置 `AGENT_API_KEY`。模型和服务端都要支持工具调用，才能完成计算器实验。 [Ollama OpenAI 兼容接口](https://docs.ollama.com/api/openai-compatibility)

这台机器上 `qwen3:4b` 使用 CPU 推理。我遇到的第一个问题是 30 秒超时。确认 Ollama 的模型列表能返回后，用更长的等待上限跑通了问答。真实模型也发出了 `calculate`，Python 返回 `(18 + 6) / 3 = 8.0`，模型再根据这个值作答。这个任务有两次模型请求，`--model-timeout` 作用于单次请求。正文问答和计算器指令都可以用短提示；这里用的 Qwen3 也可在用户消息后试用 `/no_think`。 [Qwen3 推理模式说明](https://github.com/QwenLM/Qwen3)

## 第 3 课 · 让 Airlock 决定能否执行

权限检查放在 `Harness` 的分派入口。`platform_app/backend/airlock.py` 先读取策略，再在允许时调用工具执行函数。无论是否开 `--trace`，都先走这里。

| 策略 | 行为 | 本课验证 |
| --- | --- | --- |
| `allow` | 调用已注册工具 | 计算器继续返回 `7` |
| `deny` | 返回 `denied` | 将 `open_baidu` 临时设为 `deny`，工具分派立即结束 |
| `ask` | 等待当前操作的人工决定 | 输入 `no` 返回 `rejected`，输入 `yes` 才把网址交给默认浏览器 |

审计写在 `.agent_runtime/platform.jsonl`。我的两次审批各留下 `action → approval → observation`。它们都用 `browser-1` 作为模型调用 ID，所以网关另外分配 `request_id` 区分实际操作。

```text
请求 A  policy=ask → allowed=false → ok=false, error=rejected
请求 B  policy=ask → allowed=true  → ok=true
```

这里记录的是工具请求、人工决定和执行结果。即使模型在回复里声称操作成功，也可以回到审计检查宿主实际执行到了哪一步。

## 第 4 课 · 把便笺工具放进独立子进程

`platform_app/backend/worker.py` 从标准输入读一段文字，写入相对路径 `note.txt`，再读回并打印。启动时，`platform_app/backend/process_runner.py` 为每次调用创建一个临时目录，用 `cwd` 指定子进程的工作目录，限制环境变量继承并设置超时。宿主从标准输出拿回结果，随后退出临时目录上下文。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m platform_app.process_runner
```

我运行了两次，每次都写 `note.txt`，临时目录不同，退出后都显示文件已清理。接下来把 `run_worker` 注册成 `write_note` 的执行函数。回到终端 Agent 输入 `记录 今天练习了子进程`，同一条链路就能走完权限判断、文件读写、目录清理和结果回填。

`cwd` 控制相对路径从哪里开始找，子进程仍以当前用户权限运行。精简环境变量控制传给这段程序的环境，系统层文件访问限制由下一课的容器设置提供。

这一步也遇到了一个 Windows 编码问题。用 PowerShell here-string 把含中文的 Python 脚本通过管道送给 `python -`，可能在 Python 读取前就变成问号。`-X utf8` 控制 Python 一端，必要时还要设置 PowerShell 管道的发送编码：

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
```

## 第 5 课 · 给同一个文件工具换容器执行器

先让 `create_agent()` 接收一个可替换的 `note_runner`，`write_note` 的 `handler` 绑定这个参数。传入替身函数做了一次测试，看到 Airlock 放行后确实调用了替身。接下来才把原来的 `platform_app/backend/worker.py` 打进 Docker 镜像。

```dockerfile
FROM python:3.12-slim
WORKDIR /work
COPY backend/worker.py /lesson/worker.py
USER 65534:65534
ENTRYPOINT ["python", "-I", "-X", "utf8", "/lesson/worker.py"]
```

```powershell
docker build -t personal-agent-lesson-worker:local -f platform_app/Dockerfile platform_app
.\.venv\Scripts\python.exe -X utf8 -m platform_app --trace --container
```

输入 `记录 容器执行成功` 后，终端实际出现了 `[执行器] Docker / runc`，Agent 读回了中文便笺。`platform_app/backend/container_runner.py` 用 `docker create` 创建容器，再用 `docker start -ai` 接通标准输入输出。它设置了禁用外网、只读根文件系统和 16 MiB 的 `/work` 临时挂载。`--rm` 负责正常退出时回收，异常路径也会按本次生成的名称尝试清理。

这一课最能说明问题的是对照实验。用同一个镜像和同一份代码，有 `/work` 的 `tmpfs` 时便笺写入成功。去掉挂载后，同一个写入得到 `Read-only file system`。容器回收也通过 Docker 查询验证。实际用的是 Docker Desktop 的 Linux `runc`，它使用 Linux 内核提供的隔离能力。gVisor 的 `runsc` 实机验证仍需一个注册了该运行时的 Linux 环境。 [Docker 运行参数](https://docs.docker.com/reference/cli/docker/container/run/) · [gVisor 安装文档](https://gvisor.dev/docs/user_guide/install/)

```powershell
'Note from container' | docker run --rm -i --runtime=runc --network=none --read-only --tmpfs '/work:rw,nosuid,nodev,noexec,size=16m,mode=1777' personal-agent-lesson-worker:local
'Note from container' | docker run --rm -i --runtime=runc --network=none --read-only personal-agent-lesson-worker:local
```

## 第 6 课 · 把终端入口接成网页和会话

我先用 PowerShell 请求 `POST /api/chat` 拿到「结果是 7」，再做 HTML 输入框。浏览器从同一个地址加载 `platform_app/frontend/index.html`，点「发送」用 `fetch()` 调用此前已经跑通的接口。后端依然调用 `create_agent()`。

```javascript
const response = await fetch("/api/chat", {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-Agent-Request": "1" },
  body: JSON.stringify({ prompt: text, session_id: sessionId }),
});
```

只在页面上追加消息时，刷新会清空。下一步用 `platform_app/backend/session_store.py` 把记录写进 `.agent-course/chat.sqlite3`。`sessions` 表存会话 ID，`turns` 表存带会话 ID 的问题和回答。服务按 `session_id` 查历史，网页的本地存储仅记住选中的 ID。聊天记录来自 SQLite。

这一步碰到过 `ThreadingHTTPServer` 没有 `store` 的报错。原因是把初始化写在了 `serve_forever()` 之后。服务开始收请求前，数据库和配置对象都要准备好。最终用两个会话分别计算 `10-3` 和 `8+1`，切换及刷新后仍各自显示 `7` 和 `9`。

| 请求 | 对应操作 |
| --- | --- |
| `GET /` | 加载聊天页 |
| `POST /api/sessions` | 创建新会话 |
| `GET /api/sessions` | 读取会话列表 |
| `GET /api/sessions/<id>` | 读取该会话的历史和待审批请求 |
| `POST /api/chat` | 提交当前指令，并按会话 ID 保存完成的问答 |

当前会话历史用于保存和恢复界面。每次模型调用从这次用户输入开始，跨轮模型记忆可以继续从这个存储层接入。

## 第 7 课 · 网页配置模型，完成审批和问答

「模型设置」通过 `POST /api/model` 保存运行模式、基础 URL、模型名和可选 Key。Key 只保存在服务端内存。页面只读取是否已配置，切换基础 URL 时旧 Key 不会带到新地址。Web 服务重启后会回到离线模式，SQLite 的聊天记录仍保留。

在页面选择「兼容 API」，基础地址填 `http://127.0.0.1:11434/v1`，模型 ID 填 `qwen3:4b`，本机 Ollama 可留空 Key。保存后发 `用一句话解释什么是 Agent。 /no_think`。实际网页返回了关于感知环境、决策和执行动作的回答。遇到模型设置显示 `not_found` 时，我检查了 `/api/model`，发现旧的 Web 进程还在接收请求。停止旧进程并确认新版接口返回 `200` 后，配置控件恢复可用。

接着在原会话发送 `打开百度`。这个明确指令走后端固定工具入口，在离线和兼容 API 两种模式都可用。普通问答的模型只看到计算器工具。桌面动作由宿主处理，网页审批只能对这一条固定百度首页操作给出决定。

1. `/api/chat` 在 SQLite 创建待审记录，返回 HTTP `202`。刷新页面可以从会话恢复这张审批卡片。
2. 点击批准或拒绝，前端给 `/api/approvals` 发送 `session_id`、`request_id` 和布尔值 `approved`。
3. 后端用一个事务领取原会话中的待审请求，重复提交会被拒绝。Airlock 记录审批和工具结果，完成的问答写回原会话。

```text
你：打开百度
Agent：已请求默认浏览器打开百度。
你：打开百度
Agent：已拒绝打开百度。
```

上面的两条回复来自实际网页。同一会话中的审计也分别记录了 `allowed: true`、`ok: true` 和 `allowed: false`、`error: "rejected"`。批准后的成功状态表示宿主接受了打开请求，百度页面是否加载完成由浏览器决定。

## 最终复测

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest platform_app.test_web platform_app.test_agent stage01.test_react -v
```

本次复测通过 16 项，覆盖模型协议、工具结果回填、会话归属、审批重复提交和跨来源请求。测试用本地 HTTP 兼容端点验证模型协议，并用替身记录浏览器启动调用。实际学习中还分别跑了本机 Ollama 问答、Docker `runc` 读写对照和网页审批。

这套项目的最终主线是同一个 Agent 从终端走到了网页。模型提出工具请求，Harness 管循环，Airlock 决定是否执行，执行器决定在哪运行，SQLite 保存会话与审批。以后更换模型或执行器，可以沿着已有接口继续验证每一层。

**标签** `Python` `Agent` `Ollama` `Docker` `SQLite`
