# 从零搭建本地 Agent · CSDN 系列发布包

![从零搭建本地 Agent 系列封面，画面使用真实工作台截图](assets/系列封面.png)

系列以 `platform_app` 工作台为基础。前五篇从终端 Agent 搭到 Web 分层、SQLite 和真实模型部署，后三篇增加 MCP 注册、聊天工具调用和 Skill 开发。每篇正文可单独复制到 CSDN 的 Markdown 编辑器。

## 获取配套源码

默认从 GitHub 克隆。 [GitHub 仓库](https://github.com/wuxubin12138/personal_agent.git)

```bash
git clone https://github.com/wuxubin12138/personal_agent.git
cd personal_agent
```

也可以使用 Gitee 地址。 [Gitee 仓库](https://gitee.com/wu-xubin/personal_agent.git)

```bash
git clone https://gitee.com/wu-xubin/personal_agent.git
cd personal_agent
```

| 顺序 | 发布稿 | 读者完成的练习 |
| --- | --- | --- |
| 01 | [项目全景与本地启动](01-项目全景与本地启动.md) | 启动最新工作台，定位每个源码文件 |
| 02 | [终端工具调用、权限审批和 Docker 容器](02-终端Agent与容器执行.md) | 注册工具，接入 Ollama，观察 `allow`、`ask`、`deny` 和容器读写边界 |
| 03 | [Web 后端分层、SQLite 会话与审批](03-Web后端分层与数据存储.md) | 调用 HTTP 接口，验证会话、近期上下文和一次性审批 |
| 04 | [聊天工作台与前后端联调](04-聊天工作台与前后端联调.md) | 跑通新建会话、刷新恢复、窄屏交互和审批 |
| 05 | [本地部署、模型接入与验收](05-本地部署模型接入与验收.md) | 用真实 Ollama 回答，按测试和日志排查问题 |
| 06 | [MCP 服务注册与工具发现](06-MCP服务注册与工具发现.md) | 注册服务别名并实际查询工具列表 |
| 07 | [聊天中调用 MCP 与离线回归](07-聊天中调用MCP与离线回归.md) | 从聊天调用库存工具，用日志核对执行 |
| 08 | [编写 Skill 与离线验收](08-编写Skill与离线验收.md) | 编写并保存 SKILL.md，使用真实 MCP 生成报告 |

## 发布素材

- 前五篇使用 [系列封面.png](assets/系列封面.png)，后三篇使用 [续篇封面.png](assets/续篇封面.png)。两张封面均为 1600 × 900，使用实际工作台截图。
- 正文中的图片来自独立实例和无头 Chromium，使用临时 SQLite 和演示消息。续篇另有实机 MCP 注册、工具调用和 Skill 编辑与报告截图。
- 发布时上传 `assets/` 内的插图，用 CSDN 上传后生成的地址替换正文里的对应图片路径。将封面 PNG 设为系列封面或各篇封面。
- GitHub 和 Gitee 的 `main` 分支包含八篇文稿、配图和可运行源码，包括 MCP 和 Skill 续篇。

## 验证范围

网页计算、会话和审批拒绝、真实 Ollama 问答已在本机独立实例运行。`runc` 容器隔离结果来自课程实测，gVisor 留待已配置 `runsc` 的 Linux 环境验收。续篇离线验收启动了真实 MCP 服务，并核对了聊天和报告的持久化。真实模型从自然语言选择 MCP 工具仍为选做。
