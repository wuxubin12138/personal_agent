"""Operator-side model settings for the early command-line labs."""

import os

from runtime_core import ChatCompletionsModel


def configured_model(*, timeout: float = 30) -> ChatCompletionsModel:
    base_url = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:11434/v1")
    model = os.getenv("AGENT_MODEL", "")
    key = os.getenv("AGENT_API_KEY")
    return ChatCompletionsModel(base_url, model, key, timeout=timeout)
