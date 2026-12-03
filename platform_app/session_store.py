# coding: utf-8
# @Author: wuxubin
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4


class SessionStore:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY
                );

                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    prompt TEXT NOT NULL,
                    answer TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS browser_approvals (
                    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id),
                    request_id TEXT NOT NULL UNIQUE,
                    prompt TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS turns_by_session ON turns(session_id, id);
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.row_factory = sqlite3.Row
            yield db

    def new_session(self):
        session_id = uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO sessions (id) VALUES (?)", (session_id,))
        return session_id

    def save_turn(self, session_id, prompt, answer):
        with self.connect() as db:
            db.execute(
                "INSERT INTO turns (session_id, prompt, answer) VALUES (?, ?, ?)",
                (session_id, prompt, answer),
            )

    def load_turns(self, session_id, *, limit=None):
        with self.connect() as db:
            if limit is None:
                rows = db.execute(
                    "SELECT prompt, answer FROM turns WHERE session_id = ? ORDER BY id",
                    (session_id,),
                )
            else:
                rows = db.execute(
                    "SELECT prompt, answer FROM ("
                    "SELECT id, prompt, answer FROM turns WHERE session_id = ? ORDER BY id DESC LIMIT ?"
                    ") ORDER BY id",
                    (session_id, limit),
                )
            return [dict(row) for row in rows]
            
    def list_sessions(self):
        with self.connect() as db:
            return [row["id"] for row in db.execute(
                "SELECT id FROM sessions ORDER BY rowid DESC"
            )]

    def session_titles(self):
        with self.connect() as db:
            rows = db.execute("""
                SELECT sessions.id, (
                    SELECT prompt FROM turns
                    WHERE turns.session_id = sessions.id AND length(trim(prompt)) > 0
                    ORDER BY turns.id LIMIT 1
                ) AS first_prompt
                FROM sessions
            """)
            titles = {}
            for row in rows:
                title = " ".join((row["first_prompt"] or "").split())
                titles[row["id"]] = f"{title[:35]}…" if len(title) > 36 else title or "新会话"
            return titles

    def has_session(self, session_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            return row is not None

    def request_browser_approval(self, session_id: str, prompt: str) -> str | None:
        request_id = uuid4().hex
        with self.connect() as db:
            cursor = db.execute(
                "INSERT INTO browser_approvals (session_id, request_id, prompt) VALUES (?, ?, ?) "
                "ON CONFLICT(session_id) DO NOTHING",
                (session_id, request_id, prompt),
            )
            return request_id if cursor.rowcount else None

    def pending_browser_approval(self, session_id: str) -> dict[str, str] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT request_id, prompt FROM browser_approvals WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def take_browser_approval(self, session_id: str, request_id: str) -> str | None:
        with self.connect() as db:
            # Serialize approval consumers before reading the pending request.
            db.execute("BEGIN IMMEDIATE")
            keys = (session_id, request_id)
            row = db.execute(
                "SELECT prompt FROM browser_approvals WHERE session_id = ? AND request_id = ?", keys
            ).fetchone()
            if row is None:
                return None
            db.execute("DELETE FROM browser_approvals WHERE session_id = ? AND request_id = ?", keys)
            return row["prompt"]
