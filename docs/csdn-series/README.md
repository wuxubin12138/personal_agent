# 从零搭建本地 Agent · CSDN 系列发布包

![从零搭建本地 Agent 系列封面，画面使用真实工作台截图](assets/系列封面.png)

系列以当前 `platform_app` 工作台为基础，内容从终端 Agent、工具调用和 Docker 执行，逐步走到 Web 分层、SQLite 和真实模型部署。每篇正文可单独复制到 CSDN 的 Markdown 编辑器。

## 获取配套源码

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

| 顺序 | 发布稿 | 读者完成的练习 |
| --- | --- | --- |
| 01 | [项目全景与本地启动](01-项目全景与本地启动.md) | 启动最新工作台，定位每个源码文件 |
| 02 | [终端工具调用、权限审批和 Docker 容器](02-终端Agent与容器执行.md) | 注册工具，接入 Ollama，观察 `allow`、`ask`、`deny` 和容器读写边界 |
| 03 | [Web 后端分层、SQLite 会话与审批](03-Web后端分层与数据存储.md) | 调用 HTTP 接口，验证会话、近期上下文和一次性审批 |
| 04 | [聊天工作台与前后端联调](04-聊天工作台与前后端联调.md) | 跑通新建会话、刷新恢复、窄屏交互和审批 |
| 05 | [本地部署、模型接入与验收](05-本地部署模型接入与验收.md) | 用真实 Ollama 回答，按测试和日志排查问题 |

## 发布素材

- 封面为 [系列封面.png](assets/系列封面.png)，1600 × 900。画面将标题排版与实际工作台截图组合。
- 正文中的图片来自独立实例和无头 Chromium，使用临时 SQLite 和演示消息。截图包含离线工具结果、桌面和移动端工作台、审批过程、模型设置以及实际 `qwen3:4b` 回答。
- 发布时上传 `assets/` 内的插图，用 CSDN 上传后生成的地址替换正文里的对应图片路径。将封面 PNG 设为系列封面或各篇封面。
- 随系列提供的 `本地Agent-教程与源码.zip` 包含五篇文稿、全部图片及可运行源码，适合校阅或发给试读者。

## 验证范围

网页计算、会话和审批拒绝、真实 Ollama 问答已在本机独立实例运行。`runc` 容器隔离结果来自课程实测，gVisor 留待已配置 `runsc` 的 Linux 环境验收。截图采集没有启动系统默认浏览器，也没有使用个人会话库。
