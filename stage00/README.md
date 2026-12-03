# 阶段 0 · 前置知识

## 1. 学习目标

读懂一次 tool call 和结果回填，掌握异步上下文管理，区分浏览器自动化、应用权限和 Linux 隔离机制。

## 2. 原理

- 用户给出任务后，模型可以返回 `assistant.tool_calls`。宿主负责执行，并用 `role: tool` 和相同的 `tool_call_id` 回填结果。下一轮模型根据这个观察选择继续调用或给出回答。
- `await` 让协程在等待时让出执行机会。练习用 `asyncio.to_thread` 运行阻塞的文件操作，再通过 `async with` 退出临时工作区。
- Playwright 的 `BrowserContext` 为页面提供独立的 Cookie 等浏览器会话状态。`Page` 表示单个标签页，`Locator` 根据选择器定位并等待元素。[Playwright Python](https://playwright.dev/python/docs/intro)
- Linux namespace 隔开进程看到的资源视图，cgroup 用来计量和限制资源，seccomp 限制系统调用。gVisor 让应用的系统调用经过用户态内核，Firecracker 提供 KVM microVM 隔离边界。普通容器共享宿主内核，可以结合能力裁剪、seccomp 和适用的 AppArmor 或 SELinux 策略缩小暴露面。 [Linux namespaces](https://man7.org/linux/man-pages/man7/namespaces.7.html) · [cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html) · [seccomp](https://man7.org/linux/man-pages/man2/seccomp.2.html)

## 3. 运行代码

```powershell
py -3.12 -X utf8 -m stage00
```

入口在 [`__main__.py`](__main__.py)。输出包含三条协议消息，最后一条工具结果为 `ready`，`workspace_cleaned` 为 `true`。

## 4. 代码注释说明

`workspace()` 产生一个临时目录，并在退出上下文时清理。`exercise()` 先写入工具调用，再读取练习文件，最后把结果关联到原始调用 ID。

## 5. 测试用例

```powershell
py -3.12 -X utf8 -m unittest stage00.test_prerequisites -v
```

测试检查消息顺序、调用 ID 和退出后的目录清理。

## 6. 思考与拓展

如果一个模型回复包含两个工具调用，工具结果分别用什么字段关联？把练习改成先发起两个只读工具调用，再返回两条结果。再让上下文内主动抛出异常，验证临时目录仍然被清理。
