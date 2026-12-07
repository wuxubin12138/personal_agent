# 从零搭建本地 Agent（02）｜终端工具调用、权限审批和 Docker 容器

从终端输入 `请计算 2 + 3 * 4`，程序先拿到一个结构化工具调用，执行计算，再把 `14` 回填给模型生成回复。接下来给同一个 Agent 接上 Ollama，用权限网关审批浏览器操作，最后把临时便笺工具的执行器从普通子进程换成 Docker 容器。前后的工具名称和参数保持一致，切换的只有执行位置。

本文用 Windows PowerShell 和 Python 3.12 演示，项目支持 Python 3.11 及以上。离线 Agent、审计和子进程使用 Python 标准库，只有真实模型和容器实验分别需要 Ollama 与 Docker 的 Linux 引擎。以下命令都从项目根目录执行。

配套源码可从 GitHub 或 Gitee 克隆，克隆后进入 `personal_agent` 目录。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git) · [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

下面是同一个计算工具接到网页后的实际结果。接下来的实验先通过终端观察工具请求、执行和结果回填。

![真实工作台中的离线计算器调用，2 加 3 乘 4 返回 14](assets/02-离线工具结果.png)

## 一、从终端入口接出工具调用循环

先运行一遍，观察 `[工具请求]` 和 `[工具结果]` 怎样出现在最终回答之前。

```powershell
py -3.12 -X utf8 -m platform_app --trace
```

```text
你 > 请计算 2 + 3 * 4
[权限] calculate: allow
[工具请求] calculate {"expression": "2 + 3 * 4"}
[工具结果] {"ok": true, "value": 14}
Agent > 结果是 14。
你 > /exit
```

`platform_app/__main__.py` 用 `input()` 读取文字，把每次输入交给 `agent.run(prompt)`。默认构建的是 `CalculatorDemo`，它用固定规则识别算式并生成 `ToolCall`。这让初次调试可以集中在协议和执行路径，无需等待模型下载或推理。终端循环每次以一个新任务运行，同一任务内的调用与观察共享上下文。

打开 `platform_app/backend/agent.py`，在 `create_agent()` 中找到计算器的注册。`Tool` 同时描述模型看到的 JSON 参数和 Python 实际调用的函数。

```python
calculator = Tool(
    name="calculate",
    description="计算由数字和运算符组成的表达式",
    properties={"expression": {"type": "string"}},
    handler=calculate,
    required=("expression",),
)
```

模型输出的是名字和参数字符串，例如 `ToolCall("calculator-1", "calculate", '{"expression":"2 + 3 * 4"}')`。`Harness.execute()` 从注册表查找名字，再调 `Tool.decode()` 检查必填字段、类型和额外字段，最后交给执行分派。真正的计算在 `arithmetic.py` 中完成。它用 `ast.parse()` 解析表达式，然后只解释数字和预先登记的算术节点，还为表达式长度、幂指数和结果大小设置了上限。

在 `runtime_core.py` 的 `Harness.run()` 中，可以按以下顺序跟踪一次完整循环。这段摘录省略了调用批次和重复 ID 的检查。

```python
turn = self.model.complete(messages, schemas)
if not turn.calls:
    return turn.content

messages.append({
    "role": "assistant",
    "content": turn.content or None,
    "tool_calls": [call.message() for call in turn.calls],
})
for call in turn.calls:
    result = self.execute(call)
    messages.append({
        "role": "tool",
        "tool_call_id": call.id,
        "content": json.dumps(result, ensure_ascii=False, allow_nan=False),
    })
```

第二次 `complete()` 收到工具结果，其中 `tool_call_id` 指向此前的调用。模型这一轮只返回正文时，循环结束。默认预算是八轮模型调用，超过预算时明确报错。这是后续终端与 Web 一起复用的 Harness。 [OpenAI 工具调用文档](https://platform.openai.com/docs/guides/function-calling)

### 用一个改动确认回填真的生效

仓库中已有 `calculate_points()` 包装函数。暂时把计算器注册中的 `handler=calculate` 改成 `handler=calculate_points`，重新运行并输入 `请计算 10 - 3`。工具结果里的数字 `7` 会变成字符串 `"7 分"`，演示模型的回答也会读到这个变化。观察完成后恢复 `handler=calculate`，后面的示例会继续使用数值结果。

## 二、切换到 Ollama，继续使用同一个 Harness

安装 Ollama 后，先用 `ollama list` 检查本机模型。示例使用支持工具调用的 `qwen3:4b`，首次下载需要网络和磁盘空间。运行 `Invoke-RestMethod` 检查本机兼容接口是否可以访问。如果 Ollama 未运行，可以打开它的桌面应用，或在独立终端执行 `ollama serve`。 [Ollama 兼容 API](https://docs.ollama.com/api/openai-compatibility)

```powershell
ollama list
# 本机缺少该模型时再执行
ollama pull qwen3:4b
(Invoke-RestMethod 'http://127.0.0.1:11434/v1/models').data | Select-Object id
```

在启动 Agent 的 PowerShell 中配置基础 URL 和模型 ID。若这个终端之前为别的提供商设置了 `AGENT_API_KEY`，先清除它，再连接本机 Ollama。

```powershell
$env:AGENT_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:AGENT_MODEL = 'qwen3:4b'
Remove-Item Env:AGENT_API_KEY -ErrorAction SilentlyContinue
py -3.12 -X utf8 -m platform_app --live --trace --model-timeout 180
```

先输入 `用一句话解释什么是 Agent。`，再输入 `请调用计算器工具算 (18 + 6) / 3。`。第一条可直接获得正文。第二条用来观察模型是否发出 `calculate`，以及结果 `8.0` 是否回到模型。模型也可能直接口算，因此工具请求与工具结果才是判断工具链是否跑通的依据。

`lesson_cli.py` 读取 `AGENT_BASE_URL`、`AGENT_MODEL` 和可选的 `AGENT_API_KEY`，构造 `ChatCompletionsModel`。适配器为基础 URL 追加 `/chat/completions`，发送 `messages` 与工具声明，把返回值转换成内部的 `Turn`。换用其他兼容服务时使用该服务的 HTTPS 基础地址和模型 ID，按服务要求在宿主环境设置密钥。

CPU 推理遇到超时时，先确认 `/v1/models` 能应答，再用短提示检查冷启动。`--model-timeout` 的默认值为 120 秒，作用于单次模型请求的网络等待。调用计算器通常会经历模型提议和读取观察两次请求，一条终端指令的总耗时可以超过一个请求的超时设置。Qwen3 也可以在支持的版本上尝试在用户消息后加 `/no_think`。 [Qwen3 官方仓库](https://github.com/QwenLM/Qwen3)

## 三、把工具权限放在宿主 Airlock

为什么 `calculate` 可以直接执行，`open_baidu` 却应经过人工审批？它们使用同一个工具协议，但打开宿主默认浏览器会改变用户的桌面状态。`platform_app/backend/airlock.py` 把这个选择集中到工具白名单与策略表。

```python
POLICY = {
    "calculate": "allow",
    "open_baidu": "ask",
    "write_note": "allow",
}
```

在 `platform_app/backend/agent.py` 中，`create_agent()` 把 `make_dispatch(dispatch or direct_dispatch)` 传给 Harness。工具先通过参数校验，再由 Airlock 读取策略。缺失策略默认取 `deny`。`ask` 在终端读取当前用户的决定，只有输入 `yes` 才进入执行函数。`--trace` 会换用负责打印的执行函数，该函数仍由 Airlock 调用，所以打开跟踪不会绕过审批。

打开两个对照任务。当前终端浏览器工具只会请求打开固定的百度首页，命令和工具参数都没有可编辑的网址字段。

```powershell
py -3.12 -X utf8 -m platform_app --trace
```

1. 输入 `打开百度`，在审批提示处输入 `no`，观察这次没有启动默认浏览器。
2. 再输入 `打开百度`，输入 `yes`，观察宿主默认浏览器是否打开目标。是否成功加载页面由本机浏览器和网络决定。
3. 输入 `/exit` 回到 PowerShell，按 `request_id` 查看对应的动作、决定与结果。

```powershell
Get-Content -LiteralPath '.agent_runtime/platform.jsonl' -Encoding UTF8 -Tail 12 |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Select-Object event, tool, request_id, policy, allowed, ok, error
```

每条 JSONL 记录还包括 UTC 时间和模型调用 ID。批准的 `ask` 可看到 `action`、`approval`、`observation`，拒绝时结果的 `error` 是 `rejected`。观察事件存成功状态和错误码，`--trace` 才会把已执行工具的参数与结果明文打印到终端，调试便笺时适合用练习文本。Harness 拒绝未注册工具或无效参数发生在网关之前，本篇的 Airlock 审计覆盖到达分派层的操作。

## 四、将临时便笺放进独立子进程

桌面浏览器由宿主打开。便笺需要的是一个有限的文件写入环境，适合作为独立执行器的第一个任务。`platform_app/backend/worker.py` 只从标准输入接收文本，写到当前目录的 `note.txt`，再读出并打印。文件名由课程代码写死，工具参数里只有 `text`。

```python
import sys
from pathlib import Path

note = Path("note.txt")
note.write_text(sys.stdin.read(), encoding="utf-8")
print(note.read_text(encoding="utf-8"))
```

`platform_app/backend/process_runner.py` 每次创建一个 `TemporaryDirectory`，用解释器的绝对路径启动固定 worker，设置该目录为 `cwd`。`subprocess.run()` 在发送文本后关闭标准输入，worker 的 `sys.stdin.read()` 能读到 EOF。代码以 UTF-8 读写管道，环境只保留存在的 `SystemRoot`，子进程不会从这里继承宿主的模型 Key。五秒超时针对这次子进程通信和等待，超时后 `subprocess.run()` 会清理直接子进程，目录上下文再尝试清理工作区。

```powershell
py -3.12 -X utf8 -m platform_app.process_runner
```

应看到两次不同的 `agent-session-…\note.txt` 路径，以及两次 `退出后文件还在 False`。两次执行都使用 `note.txt`，各自读回自己的文字。也可以走完整入口，运行 `py -3.12 -X utf8 -m platform_app --trace`，输入 `记录 子进程便笺`，从工具请求一路看到返回值。这一步分离了工作区与进程生命周期，worker 仍以宿主用户身份运行，工作目录只是默认路径，系统权限并未因改变 `cwd` 而收窄。

连接便笺与执行器的是 `create_agent(..., note_runner=run_worker)`。注册中的 `handler=note_runner` 接受同样的一个 `text` 参数，CLI 的 `--container` 只把可调用对象换成 `run_container_worker`。权限规则、请求的工具名和 Harness 的结果回填共用原来的实现。

## 五、切换到 Docker `runc`，亲手验证写入边界

确认 Docker Linux daemon 已运行，再构建课程镜像。`docker info` 第一项应为 `linux`。如果 Windows 提示找不到 `dockerDesktopLinuxEngine` 管道，先确认 Docker Desktop 的 Linux 引擎已启动，再重新检查。 [Docker 构建文档](https://docs.docker.com/reference/cli/docker/buildx/build/)

```powershell
docker info --format '{{.OSType}} {{.DefaultRuntime}}'
docker build -t personal-agent-lesson-worker:local -f platform_app/Dockerfile platform_app
```

镜像以 Python 3.12 slim 为基础，仅将 worker 复制进镜像。工作目录 `/work` 和脚本目录 `/lesson` 彼此分开，进程使用数值 UID/GID `65534:65534`。

```dockerfile
FROM python:3.12-slim
WORKDIR /work
COPY backend/worker.py /lesson/worker.py
USER 65534:65534
ENTRYPOINT ["python", "-I", "-X", "utf8", "/lesson/worker.py"]
```

```powershell
py -3.12 -X utf8 -m platform_app --container --trace
```

输入 `记录 容器执行成功`。成功路径会打印 `[执行器] Docker / runc`，工具和 Agent 都应读回该文本。`platform_app/backend/container_runner.py` 用 `docker create` 建立容器，再把创建结果返回的 ID 传给 `docker start -ai`，附加 stdin/stdout。容器通过 `--network=none` 关闭外部连通，根文件系统只读，`/work` 单独挂载为 16 MiB 的可写 tmpfs。镜像和启动参数都没有宿主文件目录绑定，也没有向容器注入模型密钥的配置。便笺文本通过标准输入跨过宿主与容器边界。

### 同一镜像做两次对照

先将 `/work` 挂成临时可写目录。用 ASCII 输入可以让第一次试验聚焦在文件权限，省去 PowerShell 管道编码影响。

```powershell
'container note' | docker run --rm -i --pull=never --runtime=runc --network=none --read-only --tmpfs '/work:rw,nosuid,nodev,noexec,size=16m,mode=1777' personal-agent-lesson-worker:local
```

预期输出 `container note`。再用完全相同的镜像和输入，省略 tmpfs。

```powershell
'container note' | docker run --rm -i --pull=never --runtime=runc --network=none --read-only personal-agent-lesson-worker:local
```

第二条命令应返回非零退出码，worker 写 `note.txt` 时出现 `Read-only file system`。两个实验都使用 `-i` 接收文本，输入结束后让 worker 读到 EOF。Windows PowerShell 5.1 将中文管道传给原生命令时可能使用不同的发送编码。要重复中文实验，可以在当前终端先设置 `$OutputEncoding = [System.Text.UTF8Encoding]::new($false)` 与 `[Console]::OutputEncoding = $OutputEncoding`。若用 PowerShell 生成 Dockerfile 或 UTF-8 输入样本，显式使用无 BOM 的 UTF-8，避免把文件开头的字节顺序标记混入输入。`-X utf8` 只影响 Python 端的默认编码。 [PowerShell 字符编码说明](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_character_encoding)

### 核对退出、清理与 runtime

原入口用 `--rm` 配置退出后自动回收，异常路径还会按本次生成的 `personal-agent-note-…` 名称尝试执行 `docker rm -f`。创建和附加执行各有十秒超时，后备清理另有五秒。Docker daemon 不可达时，需要在恢复后查询容器状态；杀掉 Docker 客户端只会结束客户端进程。

```powershell
docker ps -a --filter 'name=personal-agent-note-' --format '{{.Names}} {{.Status}}'
docker info --format '{{.OSType}} default={{.DefaultRuntime}} {{range $name, $runtime := .Runtimes}}{{$name}} {{end}}'
```

第一条无输出说明本次查询没有找到该命名前缀的容器。`16 MiB` 是 `/work` 文件系统容量，这个入口尚未配置 CPU、容器总内存或 PID 数量。当前 `platform_app` 明确选用 Docker Linux 的 `runc`，容器内进程通过 Linux 内核的容器隔离运行。gVisor 的 `runsc` 用用户态内核处理容器应用的系统调用，要在 Docker 已注册该 runtime 的 Linux 环境继续验证。两条命令的写入对照证明的是此次 `runc` 配置中的文件系统边界。 [Docker 容器参数](https://docs.docker.com/reference/cli/docker/container/run/) · [gVisor 安装指南](https://gvisor.dev/docs/user_guide/install/)

## 六、验收清单

```powershell
py -3.12 -X utf8 -m unittest platform_app.test_agent -v
```

- 跑两条不同的算式，检查结构化参数和工具结果，确认模型读回的 `tool_call_id` 对应本次调用。自动测试会覆盖计算和回填，也会检查自定义模型超时参数。
- 在线时分别跑普通问答和计算请求。分别确认 API 能回答与模型实际发出工具调用。
- 用 `no` 与 `yes` 做终端审批对照，按 `request_id` 核对两次决定及观察事件。
- 运行两次本地 worker，检查同名文件各自读回并在返回后清理。用 `--container` 跑同样的便笺请求，再用有无 tmpfs 的实验检查受控写入和只读失败。

下一篇会把同一套 Agent 放进本机 Web 工作台。HTTP 层负责接请求，SQLite 记录会话，网页审批交给服务端验证后再执行宿主动作。

**标签** `Python` `AI Agent` `Ollama` `Docker` `工具调用`
