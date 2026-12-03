# 本地个人 Agent Runtime 实战课程

想一步一步搭建可聊天、可执行任务的 Web Agent，从[连续项目课第 1 课](platform_app/README.md)开始。下面的 `stage00` 至 `stage07` 是各组件的独立参考实验。

这套 Python 课程从工具调用循环开始，逐步加入权限审批、审计、浏览器代理、进程工作区和 gVisor 隔离。在课程最后，可以从浏览器审批并恢复会话，再尝试多 Agent 校验和 MCP。每一阶段都有独立入口和测试，部分阶段共享仓库根目录的基础模块。

## 获取源码

默认从 GitHub 克隆。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git)

```bash
git clone https://github.com/wuxubin12138/personal_agent.git
cd personal_agent
```

也可以使用 GitLab 地址。 [GitLab 仓库](https://gitlab.aistreamrpa.com/wuxubin/personal_agent.git)

```bash
git clone https://gitlab.aistreamrpa.com/wuxubin/personal_agent.git
cd personal_agent
```

## 五分钟开始

在项目根目录运行。需要 Python 3.11 或更新版本。当前 Windows 工作区可以用 `py -3.12`，其他环境可将下列命令中的 `py -3.12` 替换为 Python 3.11+ 的解释器。

```powershell
py -3.12 -X utf8 -m stage00
py -3.12 -X utf8 -m stage01
py -3.12 -X utf8 -m stage02 --interactive
py -3.12 -X utf8 -m unittest discover -v
```

阶段 1 会返回 `结果是 14。`。阶段 2 会新建临时工作区，请求审批删除刚生成的练习文件，并输出 JSONL 审计日志路径。批准时输入 `yes`，其他输入均视为拒绝。没有模型、API Key 或浏览器依赖也能完成这三个实验。安装 Playwright 和 MCP 后重新运行总测试，可同时覆盖对应的集成用例。

## 课程导航

| 阶段 | 实验与代码 | 确认学会了什么 |
| --- | --- | --- |
| 0 | [前置知识](stage00/README.md) · `python -m stage00` | 关联工具调用和观察结果，用异步上下文清理临时资源 |
| 1 | [ReAct 与模型适配](stage01/README.md) · `python -m stage01` | 注册计算器和文档浏览器工具，让模型根据结果继续决策 |
| 2 | [Airlock 权限网关](stage02/README.md) · `python -m stage02 --interactive` | 改变许可策略，查看调用、审批、结果的持久化记录 |
| 3 | [Playwright 与 HTTP 代理](stage03/README.md) · `python -m stage03` | 自动操作本地页面，验证网络策略会检查子资源和跳转 |
| 4 | [进程与会话工作区](stage04/README.md) · `python -m stage04` | 给同一份模板开启两个进程，观察工作区和生命周期隔离 |
| 5 | [gVisor 沙箱](stage05/README.md) · `python -m stage05` | 先验证宿主与执行器协议，再在 Linux/runsc 上验证运行时 |
| 6 | [会话恢复、检索和 Web 审批](stage06/README.md) · `python -m stage06 --serve` | 通过 UI 批准一个待执行调用，观察持久化状态和审计记录 |
| 7 | [分工、校验与 MCP](stage07/README.md) · `python -m stage07` | 用校验反馈驱动一次修正，并按需用 MCP SDK 连接本地工具 |

实验使用固定模型替身重现协议和权限结果。阶段 1、2、3、5 支持连接兼容模型运行自然语言任务，各阶段只暴露其课程工具。模型、策略和工具各自有独立入口，便于逐段调试。

## 理论基础和架构映射

**ReAct 和工具调用。** 一次模型问答通常返回文本。Agent 的控制器会读取结构化工具调用，执行工具，按 `tool_call_id` 回填观察结果，然后继续请求模型。把模型、工具、消息与状态、控制循环看作四个组件。Function Calling 提供协议，工具注册、参数校验、预算和停止条件由程序负责。ReAct 论文中的推理与行动交错，在这里用任务摘要、工具提议和观察结果来教学。 [ReAct 论文](https://arxiv.org/abs/2210.03629) · [OpenAI Function Calling](https://platform.openai.com/docs/guides/function-calling)

**Harness。** 阶段 1 的 `Harness` 负责循环、协议和步数预算。后续课程分别演示会话工作区、资源限制、SQLite 检查点和带校验反馈的有限重试。对写入或外部副作用，应根据执行记录与工具的幂等性判断能否重试。公开 Codex 资料将其 agent loop 描述为模型调用、工具执行和信息回填的循环。 [Codex Agent Loop](https://openai.com/index/unrolling-the-codex-agent-loop/)

**Airlock。** 这是本课对权限网关的命名。阶段 2 执行 `allow`、`ask`、`deny` 策略，默认拒绝未配置工具。阶段 5 将模型凭证留在宿主，由宿主维护模型上下文，沙箱通过受限的 stdio 消息触发模型和工具调用。审计持久化时间、会话、调用、审批和结果状态，阶段 6 页面展示可公开的任务摘要与事件。 [Codex 安全与权限](https://developers.openai.com/codex/security/)

**沙箱。** 阶段 2–3 的网关和代理约束应用提供的入口。阶段 4 通过不同进程、环境变量和工作目录划分生命周期，进程仍使用宿主权限。阶段 5 以 gVisor 的用户态内核增加隔离，并显式控制文件系统、网络、资源限额和销毁。Firecracker 使用基于 KVM 的硬件虚拟化运行 microVM。Codex 的公开云端介绍描述了任务在各自的隔离环境中运行。具体运行边界随产品和环境而异，一个任务一台 Firecracker microVM 是本课程讨论的架构示例。 [Codex 云端介绍](https://openai.com/index/introducing-codex/) · [gVisor](https://gvisor.dev/docs/) · [Firecracker](https://github.com/firecracker-microvm/firecracker)

```mermaid
flowchart LR
    User[本机用户] --> Harness[Harness 会话与执行循环]
    Harness -->|工具提议| Gateway[Airlock 参数校验与策略]
    Gateway -->|ask| User
    Gateway --> Tools[受限工具与模型适配器]
    Gateway --> Audit[审计与观察结果]
    Audit --> Harness
    subgraph Runtime[阶段 5 gVisor 运行时]
        Worker[会话执行器]
    end
    Harness --> Worker
    Worker <-->|stdio 请求与响应| Gateway
```

教学环境按权限逐层推进。阶段 2–4 只运行课程内置的工具和代码。默认命令工具只允许一个预注册任务，浏览器只访问受控练习站。Linux 阶段的实时沙箱验证需要一个已配置 `runsc` 的 Docker 环境。
