# 阶段 5 · gVisor 沙箱与宿主 Airlock

## 1. 学习目标

- 每个任务使用一个新的 gVisor 容器，设置根文件系统、网络、临时写入空间和资源预算。
- 在沙箱内部执行模型 → 工具 → 观察 → 模型循环，通过标准输入输出来请求宿主服务。
- 测量权限网关能看到的请求、决策和结果状态，检查宿主凭证的流向。

## 2. 原理

`gateway.py` 在宿主启动会话并维护期限，充当 Harness 的调度部分与 Airlock。`worker.py` 在沙箱内运行 ReAct 循环。`runsc` 作为 Docker 的 OCI runtime，通过 gVisor 的用户态内核处理容器内应用的系统调用。Firecracker 使用 KVM 启动带客户机内核的 MicroVM，两者都能作为本课程同一网关边界内的执行环境。

Docker 以只读镜像启动任务，额外挂载 16 MiB 的 `/work` tmpfs 作为临时写入空间。运行参数要求 0.5 CPU、128 MiB 内存（总内存加交换上限同为 128 MiB）及 32 PID 的容器预算。预算实际生效情况取决于 Linux 主机 cgroup 配置与 `runsc` 版本，需要在部署环境核验。宿主阻断直接网络，模型请求经 `model.complete`、工具请求经 `tool.invoke` 进入同一条受控管道。只有宿主知道模型地址与密钥，容器内部只收到用于执行任务的模型响应。

## 3. 可运行代码

**离线协议实验。** Python 3.11 及以上，从项目根目录运行。Windows 可以把 `python` 换成 `py -3.12`。它启动本机子进程，输出 `mode=protocol`，用于复现管道、参数验证与模型工具循环。

```text
python -m stage05
```

**gVisor 实机实验。** 在 Linux 主机上安装 Docker Engine 和 gVisor，按照官方安装步骤注册 `runsc`，重启 Docker 后运行以下命令。对 Windows 电脑可在 Linux 虚拟机中安装并运行，Docker Desktop 的 Windows 客户端以及 WSL 中存在的 `docker` 命令本身只代表可用的客户端。 [gVisor 安装文档](https://gvisor.dev/docs/user_guide/install/)

```bash
docker info --format '{{json .Runtimes}}'
docker build --tag agent-course-stage05 stage05
python3 -m stage05 --live
docker ps -a --filter 'name=agent-course-'
```

第一条命令应列出 `runsc`。第二条构建时需要获取 Python 基础镜像。第三条输出 `mode=gvisor` 和会话 ID，最后一条检查课程容器已被回收。`--live` 在 runtime 或镜像缺失时明确失败。默认审计文件为 `.agent_runtime/stage05.jsonl`，失败时也写入会话结束状态。

**连接兼容 API。** 不指定模型时宿主使用可复现的课堂模型。连接本地模型服务时，从宿主提供地址和模型名，例如使用支持工具调用的 Ollama 模型。给命令追加 `--live` 即可用同一宿主适配器驱动 gVisor 模式。

```text
python -m stage05 --base-url http://127.0.0.1:11434/v1 --model qwen3
```

从宿主环境变量 `AGENT_API_KEY` 读取可选密钥。远程地址由操作者配置为 HTTPS。模型服务需支持 Chat Completions 的标准工具调用，课程适配器每轮接受至多一个工具调用。

## 4. 代码导读

- `Dockerfile` 只复制 `worker.py`，同时以普通用户运行。`sandbox_command` 选择 `runsc`、关闭网络、删除 Linux capabilities 并配置资源限制。宿主查询运行时并确认 `docker create` 返回的容器 ID，之后才用 `docker start -ai` 附加标准输入输出。
- `worker.py::run_agent` 在沙箱内驱动循环并限制轮数。`HostConversation` 在宿主保存上下文，仅使用操作者提交的任务、模型发出的工具调用和网关生成的观察结果。`exchange` 校验请求编号并设定次数上限，每个 UTF-8 JSON 帧按编码后的字节数限制在 16 KiB。
- `compatible_model` 只在宿主调用兼容 API，使用宿主的 `AGENT_API_KEY`。`exchange` 到期后停止接收会话请求，已发送的外部模型请求可能继续完成。宿主通常按容器 ID 回收容器，创建结果未确认时按会话名尝试清理。回收失败时保留最初的执行错误并补充清理错误。

## 5. 测试用例

```text
python -m unittest discover -s stage05 -p "test_*.py" -v
```

- 测试真实子进程管道往返、多字节文本、帧边界、权限拒绝和模型工具循环顺序。沙箱提交的任务或观察结果会被拒绝。
- 启动本地 HTTP 模型替身验证标准 tool-call ID 和 Observation 传输，并检查密钥只由宿主发送且不出现在审计中。
- 用 Docker 命令的测试替身检查 gVisor 配置、创建与启动顺序、按 ID 清理及创建超时后的按名称清理。在 Linux 上按第 3 节核验实际 runtime 和容器回收。

## 6. 课后思考与拓展

- 如果要允许一个新的宿主操作，如何同时限定请求形状、授权范围，以及响应可公开的字段？
- 分析任务超时后还可能继续完成的跨边界请求。若工具会写入外部状态，如何设计幂等键或撤销流程？
- 画出将 `runsc` 替换成 Firecracker 的部署图，标出 guest 内核、文件系统快照，以及宿主与 guest 之间的 RPC 传输边界。
