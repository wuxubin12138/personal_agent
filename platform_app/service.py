"""Use cases shared by the local Web workspace, independent of HTTP."""

from contextlib import contextmanager
from threading import Lock

from platform_app.agent import create_agent
from platform_app.airlock import POLICY
from platform_app.browser_approval import is_browser_request, public_pending, resolve_approval, start_approval


class WorkspaceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


PENDING_APPROVAL = "此会话还有待处理的浏览器审批。"
HISTORY_CHAR_BUDGET = 16_000
HISTORY_TURN_LIMIT = 12


class WorkspaceService:
    def __init__(self, store, model_settings):
        self.store = store
        self.model_settings = model_settings
        self._active_sessions = set()
        self._active_lock = Lock()

    def new_session(self):
        return {"session_id": self.store.new_session()}

    def list_sessions(self):
        return {"sessions": self.store.list_sessions(), "titles": self.store.session_titles()}

    def get_session(self, session_id):
        self._require_session(session_id)
        history = {"turns": self.store.load_turns(session_id)}
        pending = public_pending(self.store.pending_browser_approval(session_id))
        if pending is not None:
            history["pending"] = pending
        return history

    def _require_session(self, session_id):
        if not self.store.has_session(session_id):
            raise WorkspaceError("not_found", "session_not_found")

    def get_model(self):
        return self.model_settings.snapshot().public()

    def update_model(self, settings):
        try:
            return self.model_settings.update(settings)
        except ValueError as error:
            raise WorkspaceError("invalid", str(error)) from None

    @contextmanager
    def _session_action(self, session_id):
        if session_id is None:
            yield
            return

        # Reserve a single conversation without holding the lock during model or browser I/O.
        with self._active_lock:
            if session_id in self._active_sessions:
                raise WorkspaceError("conflict", "此会话正在处理另一条请求。")
            self._active_sessions.add(session_id)
        try:
            yield
        finally:
            with self._active_lock:
                self._active_sessions.remove(session_id)

    def chat(self, prompt, session_id=None):
        if (not isinstance(prompt, str) or not prompt.strip()
                or session_id is not None and not isinstance(session_id, str)):
            raise WorkspaceError("invalid", "invalid_prompt")
        try:
            prompt.encode("utf-8")
            if session_id is not None:
                session_id.encode("utf-8")
        except UnicodeError:
            raise WorkspaceError("invalid", "invalid_prompt") from None

        with self._session_action(session_id):
            if session_id is not None:
                self._require_session(session_id)
                if self.store.pending_browser_approval(session_id) is not None:
                    raise WorkspaceError("conflict", PENDING_APPROVAL)

            if is_browser_request(prompt):
                return self._request_browser_approval(session_id, prompt)

            try:
                model = self.model_settings.snapshot().create_model()
                # Only the calculator is exposed to the model in Web chat.
                agent = create_agent(model, enabled_tools={"calculate"})
                if model is None or session_id is None:
                    answer = agent.run(prompt)
                else:
                    answer = agent.run(prompt, history=self._model_history(session_id))
                answer.encode("utf-8")
            except (OSError, RuntimeError, ValueError):
                raise WorkspaceError("upstream", "模型或工具执行失败，请检查模型服务、URL 和模型 ID。") from None
            if session_id is not None:
                self.store.save_turn(session_id, prompt, answer)
            return {"answer": answer}

    def _model_history(self, session_id):
        turns = self.store.load_turns(session_id, limit=HISTORY_TURN_LIMIT)
        context = []
        remaining = HISTORY_CHAR_BUDGET
        for turn in reversed(turns):
            size = len(turn["prompt"]) + len(turn["answer"])
            if size > remaining:
                break
            context.append({"role": "assistant", "content": turn["answer"]})
            context.append({"role": "user", "content": turn["prompt"]})
            remaining -= size
        context.reverse()
        return context

    def _request_browser_approval(self, session_id, prompt):
        if session_id is None:
            raise WorkspaceError("invalid", "请先新建或选择一个会话。")
        if POLICY.get("open_baidu") != "ask":
            raise WorkspaceError("forbidden", "当前工具策略未开放网页审批。")
        pending = start_approval(self.store, session_id, prompt)
        if pending is None:
            raise WorkspaceError("conflict", PENDING_APPROVAL)
        return {"pending": pending}

    def decide_approval(self, session_id, request_id, approved):
        if not isinstance(session_id, str) or not isinstance(request_id, str) or type(approved) is not bool:
            raise WorkspaceError("invalid", "审批请求格式有误。")
        try:
            session_id.encode("utf-8")
            request_id.encode("utf-8")
        except UnicodeError:
            raise WorkspaceError("invalid", "审批请求格式有误。") from None
        with self._session_action(session_id):
            answer = resolve_approval(self.store, session_id, request_id, approved)
            if answer is None:
                raise WorkspaceError("conflict", "这条审批已处理，或不属于当前会话。")
            return {"answer": answer}
