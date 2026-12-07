# 本地个人 Agent Runtime

一个单机运行的 Python Agent 平台，包含 Web 工作台、终端工具调用、权限审批、审计、MCP 和 Skill。

## 启动

在项目根目录使用 Python 3.11 或更新版本。以下命令适用于 Windows PowerShell。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m platform_app.web
```

打开 `http://127.0.0.1:8877/`，新建会话后输入 `请计算 10-3`。可在工作台设置 OpenAI 兼容模型的 URL、模型名和 API Key。Linux 和 macOS 可运行 `python3 -m venv .venv`，再用 `.venv/bin/python` 启动。

使用终端模式时，运行 `python -m platform_app --trace`。使用 MCP 和库存 Skill 前，在运行工作台的 Python 环境中安装依赖。

```bash
python -m pip install -r stage07/requirements.txt
```

重启工作台后，可发送 `/skill inventory-report [["笔记本",7],["铅笔",2]]` 验证调用。

## 代码目录

- `platform_app/backend/` 包含 Agent、Web API、会话、权限和工具集成。
- `platform_app/frontend/` 包含工作台页面和静态资源。
- `platform_app/skills/` 包含运行时加载的 Skill 定义。
- `runtime_core.py` 提供工具调用循环和模型适配。
- `stage00/` 至 `stage07/` 包含可独立运行的组件示例。

运行测试可使用 `python -m unittest discover -v`。浏览器实验另外依赖 `stage03/requirements.txt` 和 `python -m playwright install chromium`。
