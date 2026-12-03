# 阶段 1 · 最简 ReAct Agent

## 1. 学习目标

实现一个能注册工具、调用模型、读取工具结果并在有限步数内回答的循环。

## 2. 原理

`Tool.schema()` 向模型描述工具名称和 JSON 参数。模型以结构化格式返回 `ToolCall`，`Harness` 校验名称和参数，将执行结果写回对话列表。当模型回复只有正文时，循环结束。脚本模型提供确定性教学案例，HTTP 适配器使用兼容的 `/chat/completions` 协议。 [OpenAI Function Calling](https://platform.openai.com/docs/guides/function-calling)

## 3. 运行代码

```powershell
py -3.12 -X utf8 -m stage01
py -3.12 -X utf8 -m stage01 --open-docs
```

第一条命令返回 `结果是 14。`。第二条命令通过 `webbrowser` 打开固定的 Python 官方文档首页。浏览器窗口依赖当前桌面环境。

要输入自己的自然语言指令，可使用已启动的本地兼容服务，例如 Ollama。把模型 ID 改为你已安装且明确支持 tool calling 的模型 ID。

```powershell
$env:AGENT_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:AGENT_MODEL = 'qwen3:8b'
py -3.12 -X utf8 -m stage01 --live '请调用计算器，求 (18+6)/3'
```

对 DeepSeek、Qwen 等托管提供方，使用其文档中的 HTTPS 兼容地址和支持工具调用的模型 ID，通过当前进程环境 `AGENT_API_KEY` 提供密钥。选择使用标准工具调用消息的模式。某些推理模式要求回传专有推理字段，可选用这些提供方的标准对话模式。 [Ollama 兼容 API](https://docs.ollama.com/api/openai-compatibility) · [DeepSeek Tool Calls](https://api-docs.deepseek.com/guides/tool_calls)

## 4. 代码注释说明

- [`__main__.py`](__main__.py) 声明两个工具和演示模型。演示模型从上一步观察结果生成最终文本。
- [`runtime_core.py`](../runtime_core.py) 定义消息协议、参数校验、调用循环和 HTTP 模型适配器。
- [`arithmetic.py`](../arithmetic.py) 解释有限的 AST 算术节点，并限制表达式长度、指数和结果范围。

## 5. 测试用例

```powershell
py -3.12 -X utf8 -m unittest stage01.test_react -v
```

测试覆盖结果回填、错误参数、未知工具、循环预算、安全的算术子集和本地 HTTP 兼容端点往返。HTTP 测试使用临时本地服务和测试凭证。

## 6. 思考与拓展

如果任何已注册工具都能在宿主进程执行，模型从一条不可信消息中收到的工具指令会有什么影响？添加一个确定性的单位换算工具，再为其错误参数补一条测试。
