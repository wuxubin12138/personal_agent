from dataclasses import dataclass, field
from threading import Lock
from urllib.parse import urlsplit

from runtime_core import ChatCompletionsModel


@dataclass(frozen=True)
class ModelConfig:
    mode: str = "offline"
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = ""
    api_key: str = field(default="", repr=False)

    def public(self):
        return {"mode": self.mode, "base_url": self.base_url,
                "model": self.model, "has_key": bool(self.api_key)}

    def create_model(self):
        if self.mode == "live":
            return ChatCompletionsModel(self.base_url, self.model, self.api_key, timeout=180)
        return None


class ModelSettings:
    def __init__(self, server_port):
        self.server_port = server_port
        self.config = ModelConfig()
        self.lock = Lock()

    def snapshot(self):
        with self.lock:
            return self.config

    def update(self, data):
        mode = data.get("mode")
        url = data.get("base_url")
        model = data.get("model")
        key = data.get("api_key", "")
        clear_key = data.get("clear_key", False)
        if mode not in ("offline", "live") or any(not isinstance(value, str) for value in (url, model, key)):
            raise ValueError("请检查运行模式、基础 URL 和模型 ID。")
        if type(clear_key) is not bool or len(url) > 2048 or len(model) > 256 or len(key) > 2048:
            raise ValueError("模型设置格式有误。")
        if clear_key and key:
            raise ValueError("请在填写新 Key 和清除旧 Key 之间选择一项。")
        url = url.strip().rstrip("/")
        model = model.strip()
        if any(value in url for value in ("\r", "\n", "\t")) or any(character.isspace() for character in url):
            raise ValueError("基础 URL 中不能有空白字符。")
        if url.casefold().endswith("/chat/completions"):
            raise ValueError("请填写基础 URL，省略 /chat/completions。")
        try:
            parsed = urlsplit(url)
            port = parsed.port
            is_local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            is_self = is_local and port == self.server_port
        except ValueError:
            raise ValueError("基础 URL 格式有误。") from None
        if is_self:
            raise ValueError("模型地址不能指向这个 Web 服务。")
        if mode == "live" and not model:
            raise ValueError("兼容 API 模式需要填写模型 ID。")

        with self.lock:
            if not clear_key and not key and url == self.config.base_url:
                key = self.config.api_key
            try:
                if url or mode == "live":
                    ChatCompletionsModel(url, model or "validation", key)
            except ValueError:
                raise ValueError("请检查基础 URL 和 API Key。远程 URL 使用 HTTPS，本机回环地址可用 HTTP。") from None
            if key and not url:
                raise ValueError("填写 API Key 时需要同时填写基础 URL。")
            self.config = ModelConfig(mode, url, model, key)
            return self.config.public()
