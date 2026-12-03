"""将 Playwright 的四个页面操作封装成能注册给 Agent 的工具。"""

from contextlib import ExitStack, contextmanager

from stage03.network import DemoNetwork, NetworkPolicy


class BrowserTools:
    def __init__(self, page, policy: NetworkPolicy):
        self.page = page
        self.policy = policy

    def open(self, url: str) -> str:
        from playwright.sync_api import Error

        decision = self.policy.check(url, "GET")
        if decision:
            raise ValueError(f"页面请求被拒绝（{decision}）")
        try:
            response = self.page.goto(url, wait_until="load")
        except Error as exc:
            raise ValueError("页面加载失败或跳转被拦截") from exc
        if response is None or not response.ok or self.policy.check(self.page.url, "GET"):
            raise ValueError("页面加载失败或跳转被拦截")
        return self.page.title()

    def _locator(self, selector: str):
        if self.policy.check(self.page.url, "GET"):
            raise ValueError("请先打开实验页面")
        return self.page.locator(selector)

    def fill(self, selector: str, text: str) -> str:
        if len(text) > 256:
            raise ValueError("实验输入最多 256 个字符")
        self._locator(selector).fill(text)
        return "已填写"

    def click(self, selector: str) -> str:
        self._locator(selector).click()
        return "已点击"

    def extract(self, selector: str) -> str:
        return self._locator(selector).inner_text().strip()[:4096]


@contextmanager
def browser_tools(network: DemoNetwork):
    from playwright.sync_api import sync_playwright

    with ExitStack() as cleanup:
        playwright = cleanup.enter_context(sync_playwright())
        host, port = network.proxy_address
        browser = playwright.chromium.launch(
            proxy={"server": f"http://{host}:{port}", "bypass": "<-loopback>"},
            args=["--disable-quic"],
        )
        cleanup.callback(browser.close)
        context = browser.new_context(service_workers="block", accept_downloads=False)
        cleanup.callback(context.close)
        context.set_default_timeout(3000)

        def route_request(route):
            decision = network.policy.check(route.request.url, route.request.method)
            if decision:
                network.record_event("browser", method=route.request.method, decision=decision)
                route.abort("blockedbyclient")
                return
            route.continue_()

        context.route("**/*", route_request)
        context.route_web_socket("**/*", lambda socket: socket.close())
        yield BrowserTools(context.new_page(), network.policy)
