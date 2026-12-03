# 阶段 7　规划、执行、校验与 MCP

## 学习目标

- 用单进程里的三个独立角色演示规划 Agent、执行 Agent 和校验 Agent 的数据交接。
- 给修订设定预算，让确定性校验器决定任务通过或转交人工。
- 使用 MCP Python SDK，通过标准输入输出调用一个固定的本地工具。

## 原理讲解

`plan_inventory` 交付结构化计划，`execute_plan` 按工具边界调用固定的库存计算函数，`verify_report` 参照原始输入检查行数、总数和单位。课程在初稿中有意省略单位，校验器返回错误字段，Harness 允许执行角色补齐一次并重新检查。当总数也错误时，任务状态变为 `needs_review`。这个 Reflexion 练习使用校验反馈来约束修订，三个角色以本地 Python 函数扮演。

MCP 负责描述和调用工具。固定服务器通过 `stdio` 接收请求，客户端选择固定的模块和工具名，执行角色得到结构化总数后仍需经过校验。把工具换成 MCP 提供方时，规划、校验和修订预算可以沿用。课程提供方只计算本地库存数量。[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

## 可运行代码

在项目根目录运行，使用 Python 3.11 或更新版本。Windows 可把命令里的 `python` 换成 `py -3.12`。

```powershell
python -m stage07
python -m stage07 --no-repair
```

首次运行输出 `accepted`，库存共 3 行、12 件，修订 1 次。第二次运行保留缺少单位的初稿，输出 `needs_review`。

选学 MCP 时，在当前项目的虚拟环境中安装依赖并运行。

```powershell
python -m pip install -r stage07/requirements.txt
python -m stage07 --mcp
```

客户端会启动并管理 `stage07.mcp_server` 子进程，实际通过 MCP 会话调用 `inventory_total`。成功结果同样包含库存总数 12。

## 代码注释说明

| 文件 | 阅读入口 |
| --- | --- |
| [`runtime.py`](runtime.py) | `plan_inventory` 生成计划，`execute_plan` 核对工具名并生成初稿，`verify_report` 独立检查输出。`run_review` 管理有界反馈闭环。 |
| [`mcp_client.py`](mcp_client.py) | `fetch_total` 启动本地服务器，完成 MCP 初始化、固定工具调用和结果类型校验。 |
| [`mcp_server.py`](mcp_server.py) | `inventory_total` 用 SDK 暴露一个有类型定义的本地计算工具。 |

## 测试用例

```powershell
python -m unittest discover -s stage07 -p 'test_*.py' -v
```

用例覆盖缺失字段、错误总数、非法库存数据、工具边界、一次修订以及预算耗尽。安装 MCP SDK 后，同一条测试命令还会验证真实 `stdio` 往返。

## 课后思考题和拓展任务

1. 让校验器返回错误字段和错误码，比较结构化反馈与自由文本对修订器行为的影响。
2. 将阶段 6 的事件存储接到这里，保存 `verification` 和 `revision`，并把预算耗尽的任务放入人工复核列表。
3. 为另一个固定的本地只读工具声明参数和返回值。为它添加独立的权限配置和结果校验，再通过 MCP 连接。
