# 阶段 3 · Playwright 与网络网关

## 1. 学习目标

- 把打开网页、填写输入框、点击按钮、读取可见文本注册为 ReAct 工具。
- 跟踪 Agent 工具调用、浏览器请求与代理转发三个层级的事件。
- 验证来源白名单与域名黑名单如何作用于导航、跳转和页面子资源。

## 2. 原理讲解

Harness 把模型给出的 JSON 参数校验后送进 Airlock。工具调度器允许本节注册的四种操作，Playwright 在一个全新 Chromium 上下文中执行，再把结果作为 `role=tool` 消息送回模型。点击按钮只在当前实验页生成文本，页面没有发送表单的功能。

网页会自行发出子资源与跳转请求，因而 `browser_open` 的 URL 检查只管工具主动发起的导航。课件同时用浏览器上下文路由检查请求来源，并让 Chromium 的 HTTP 流量经过只回连固定实验站套接字的本地转发代理。代理把 `302` 交回浏览器，由浏览器发起的每一跳单独经过策略。代理和实验站都监听本机回环地址。`localhost` 作为本节的黑名单域名，允许来源只有实验站的精确 `127.0.0.1` 地址和随机端口。资源加载与重定向测试都在同一个本地实验环境中完成。

本节的可信执行边界是受控的浏览器工具、脚本及 HTTP 实验页。浏览器禁用服务工作线程、下载、WebSocket、QUIC，代理只转发限定来源的 HTTP `GET` 和 `HEAD`。代理的约束依赖客户端流量经过它，主机内具有直接网络能力的代码仍由操作系统权限管理。真实沙箱要用独立的网络边界限制出站能力。

## 3. 可运行代码

在项目根目录运行，以下 `python` 指向 Python 3.11 或以上的环境。在 Windows 上也可以使用 `py -3.12`。

```powershell
python -m pip install -r stage03/requirements.txt
python -m playwright install chromium
python -X utf8 -m stage03 --name "本地 Agent"
```

预期第一行是 `你好，本地 Agent！`。后续 JSON 行包括四条工具处理结果，另有允许的代理转发和 `domain-denied` 事件。示例使用确定性的离线模型替身，浏览器实际访问的只有本机实验站。浏览器安装步骤需要可访问 Playwright 下载源。

配置好阶段 1 的 `AGENT_BASE_URL` 和 `AGENT_MODEL` 后，可让兼容模型接收自己的任务。托管服务需要的 `AGENT_API_KEY` 由宿主适配器使用。模型收到本次实验页地址和工具观察结果，浏览器仍然使用同样的来源和网络策略。

```powershell
python -X utf8 -m stage03 --live '打开实验页，输入课程同学，点击预览并返回结果' --audit .agent_runtime/stage03/events.jsonl
```

`--audit` 也可用于离线演示。它把当前会话的时间、会话 ID、工具名称和代理判定追加为 JSONL。事件里省略任务文本、工具参数、请求 URL 和查询参数，以及观察结果正文。

## 4. 代码注释说明

| 文件 | 阅读重点 |
| --- | --- |
| `demo.py` | `_registered_tools` 声明工具与参数。`_run_agent` 将调度器传给共享的 Harness，`run_demo` 管理会话以及可选的 JSONL 写入。 |
| `browser.py` | `BrowserTools` 封装页面操作。`browser_tools` 负责代理、上下文路由及浏览器的释放。 |
| `network.py` | `NetworkPolicy.check` 的黑名单优先于来源白名单。 `_proxy_handler` 转发到固定套接字，限制响应字节数和允许返回的响应头。 |
| `test_browser.py` | 白名单、黑名单、代理边界与端到端浏览器测试。 |

## 5. 测试用例

```powershell
python -m unittest discover -s stage03 -p "test_*.py" -v
```

| 用例 | 预期行为 |
| --- | --- |
| 来源与域名策略 | 即使域名存在于来源白名单，命中黑名单仍被拒绝。协议、端口和请求方法参与校验。 |
| 转发代理 | 对 `CONNECT` 和 `POST` 返回 `403`，允许的跳转源请求到达实验站，被拒绝的下一跳不会到达。 |
| Chromium 实验 | 页面可填写、点击和读取。样式表通过代理加载，黑名单脚本和跳转目标无法到达实验站。 |
| Harness 调用链 | Agent 从浏览器工具的观察结果取得问候语，四次工具调用均留有事件。 |
| 自定义任务与持久化 | 模型收到任务和本次实验站地址，JSONL 保留工具和代理事件。输入值、任务和请求查询值不会写入文件。 |

未安装 Playwright 时，浏览器测试会跳过。安装了 Playwright 的环境需同时安装 Chromium 才能运行端到端用例。

## 6. 课后思考与拓展

- 为什么工具 `open` 的 URL 校验看不到 HTML 发出的样式表和脚本请求？
- 为什么代理要把跳转交回浏览器，对下一跳单独判定？试着把实验页的 CSS 路径改成同样的本地黑名单域名，比较两层事件。
- 给日志添加 `session_id` 和 `call_id`，从一次工具调用定位到相应的 HTTP 请求。先确定日志是否要包含查询参数或表单字段。
