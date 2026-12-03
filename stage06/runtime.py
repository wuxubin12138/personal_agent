import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


MEMORY = (
    ("audit", "审计 日志 audit", "审计日志应关联会话、工具调用、审批决定和执行结果。"),
    ("browser", "Playwright 浏览器 browser", "Playwright 可以用定位器和页面上下文管理浏览器操作。"),
    ("isolation", "隔离 沙箱 sandbox gVisor", "会话沙箱负责限制执行环境能够触达的资源。"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    source_id TEXT PRIMARY KEY, keywords TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY, call_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('pending', 'finished', 'denied')),
    draft TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
    timestamp TEXT NOT NULL, kind TEXT NOT NULL, call_id TEXT, details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
    role TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    session_id TEXT PRIMARY KEY REFERENCES sessions(session_id), content TEXT NOT NULL
);
"""


class DecisionConflict(RuntimeError):
    """The approval no longer refers to a pending call."""


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(SCHEMA)
            connection.executemany("INSERT OR IGNORE INTO memory VALUES (?, ?, ?)", MEMORY)
            connection.commit()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _message(connection, session_id, role, content):
        connection.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )

    @staticmethod
    def _event(connection, session_id, kind, call_id=None, **details):
        connection.execute(
            "INSERT INTO events (session_id, timestamp, kind, call_id, details) VALUES (?, ?, ?, ?, ?)",
            (session_id, datetime.now(timezone.utc).isoformat(), kind, call_id,
             json.dumps(details, ensure_ascii=False)),
        )

    @staticmethod
    def _retrieve(connection, prompt):
        # Exercise a deterministic retrieval step with local, labeled reference data.
        query = prompt.casefold()
        matches = []
        for source, keywords, content in connection.execute("SELECT source_id, keywords, content FROM memory"):
            score = sum(keyword in query for keyword in keywords.casefold().split())
            if score:
                matches.append((-score, source, content))
        if matches:
            _, source, content = min(matches)
            return source, content
        return None, "没有找到与请求匹配的参考资料。"

    def start(self, prompt: str) -> str:
        prompt = prompt.strip()
        if not 1 <= len(prompt) <= 500:
            raise ValueError("任务长度须为 1–500 个字符。")
        session_id = uuid.uuid4().hex
        lookup_call_id = uuid.uuid4().hex
        write_call_id = uuid.uuid4().hex
        with self._connect() as connection, connection:
            connection.execute("INSERT INTO sessions VALUES (?, ?, 'pending', '')",
                               (session_id, write_call_id))
            self._message(connection, session_id, "user", prompt)
            self._event(connection, session_id, "plan_summary", summary="检索资料并申请保存备忘。")
            self._event(connection, session_id, "action", lookup_call_id, tool="retrieve_memory")
            source, reference = self._retrieve(connection, prompt)
            draft = f"备忘：{reference}\n资料来源：{source}" if source else reference
            connection.execute("UPDATE sessions SET draft = ? WHERE session_id = ?", (draft, session_id))
            self._event(connection, session_id, "observation", lookup_call_id, source_id=source)
            self._message(connection, session_id, "assistant", f"申请保存备忘。{draft}")
            self._event(connection, session_id, "action", write_call_id, tool="save_note")
            self._event(connection, session_id, "approval", write_call_id,
                        policy="ask", decision="pending")
        return session_id

    def resolve(self, session_id: str, call_id: str, decision: str) -> None:
        if decision not in ("approve", "deny"):
            raise ValueError("请选择批准或拒绝。")
        with self._connect() as connection, connection:
            # Acquire the write reservation before reading the pending checkpoint.
            # Approval, local side effect, and new status commit together.
            connection.execute("BEGIN IMMEDIATE")
            session = connection.execute(
                "SELECT draft FROM sessions WHERE session_id = ? AND call_id = ? AND status = 'pending'",
                (session_id, call_id),
            ).fetchone()
            if session is None:
                raise DecisionConflict("调用与当前待审批记录不匹配。")

            approved = decision == "approve"
            status = "finished" if approved else "denied"
            if approved:
                connection.execute("INSERT INTO notes VALUES (?, ?)", (session_id, session["draft"]))
            self._event(connection, session_id, "approval", call_id,
                        actor="local_user", decision=decision)
            self._event(connection, session_id, "observation", call_id, saved=approved)
            self._message(connection, session_id, "tool", "已保存备忘。" if approved else "保存申请已拒绝。")
            self._message(connection, session_id, "assistant", "任务已完成。" if approved else "任务已结束。")
            self._event(connection, session_id, "completion", status=status)
            connection.execute("UPDATE sessions SET status = ? WHERE session_id = ?", (status, session_id))

    def list_sessions(self):
        with self._connect() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT session_id, status FROM sessions ORDER BY rowid DESC LIMIT 20"
            )]

    def snapshot(self, session_id: str):
        with self._connect() as connection:
            connection.execute("BEGIN")  # All reads see the same committed version.
            session = connection.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if session is None:
                return None
            note = connection.execute("SELECT content FROM notes WHERE session_id = ?", (session_id,)).fetchone()
            messages = [dict(row) for row in connection.execute(
                "SELECT role, content FROM messages WHERE session_id = ? ORDER BY seq", (session_id,)
            )]
            events = []
            for row in connection.execute("SELECT * FROM events WHERE session_id = ? ORDER BY seq", (session_id,)):
                event = dict(row)
                event["details"] = json.loads(event["details"])
                events.append(event)
            return {**dict(session), "note": note["content"] if note else None,
                    "messages": messages, "events": events}
