# coding: utf-8
# @Author: wuxubin
"""Startup and dependency wiring for the local Web workspace."""

import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path

from .backend.api import Handler
from .backend.model_settings import ModelSettings
from .backend.service import WorkspaceService
from .backend.session_store import SessionStore


DEFAULT_DB = Path(__file__).resolve().parents[1] / ".agent-course" / "chat.sqlite3"


def create_server(store, port=8877):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.service = WorkspaceService(store, ModelSettings(server.server_port))
    return server


def main():
    parser = argparse.ArgumentParser(description="启动本地 Agent 工作台")
    parser.add_argument("--port", type=int, default=8877, help="本机端口，0 表示自动分配")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="会话数据库路径")
    options = parser.parse_args()
    if not 0 <= options.port <= 65535:
        parser.error("端口须为 0 至 65535。")
    options.db.parent.mkdir(parents=True, exist_ok=True)
    with create_server(SessionStore(options.db), options.port) as server:
        print(f"Agent API 已启动：http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
