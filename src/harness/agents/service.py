"""Runs agents: opens sessions, counts their tokens, and answers the tool calls of other processes."""

import logging
import secrets
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from ..store import Store
from .contract import NO_RECEIPT, Agent, AgentFailed, Backend, Toolbox, ToolError, Work

log = logging.getLogger(__name__)


class Agents:
    def __init__(self, store: Store, data: Path, backend: Backend):
        self.store, self.data, self.backend = store, data, backend
        self._open: dict[str, Toolbox] = {}

    def problem(self) -> str:
        """Why no agent can work, or empty. A missing login can stay hidden until an agent runs."""
        return self.backend.problem()

    def check(self) -> None:
        if problem := self.problem():
            raise AgentFailed(problem)

    def session(self, agent: Agent, project_id: int, run_id: int | None, model: str, label: str) -> "Session":
        """label: what the session is about, for its folder."""
        return Session(self, agent, project_id, run_id, model.strip(), f"{uuid4().hex}-{label}")

    def folder(self, agent: Agent, project_id: int) -> Path:
        return self.data / agent.name / str(project_id)

    def forget(self, agent: Agent, project_id: int) -> None:
        shutil.rmtree(self.folder(agent, project_id), ignore_errors=True)

    # Tool calls from another process. The token opens one session and nothing else.

    def publish(self, tools: Toolbox) -> str:
        token = secrets.token_urlsafe(24)
        self._open[token] = tools
        return token

    def withdraw(self, token: str) -> None:
        self._open.pop(token, None)

    def tools(self, token: str) -> Toolbox:
        found = self._open.get(token)
        if not found:
            raise ToolError("Unknown session")
        return found


class Session:
    def __init__(
        self, agents: Agents, agent: Agent, project_id: int, run_id: int | None, model: str, name: str
    ):
        self._agents, self._agent, self._project_id, self._run_id = agents, agent, project_id, run_id
        self._model, self.name = model, name
        self._instructions, digest = agent.instructions()
        backend = agents.backend.name
        # Kept with the answer, so everyone can see where it came from.
        self.about = {
            "model": model or f"default of {backend}",
            "backend": backend,
            "skill": digest,
            "session": name,
        }

    def run(
        self,
        tools: Toolbox,
        seconds: float,
        stop: threading.Event,
        address: str,
        used: Callable[[dict], None] = lambda receipt: None,
        said: Callable[[str, str, float], None] = lambda kind, text, at: None,
    ) -> None:
        """Returns once the answer is saved. Raises what Backend.run raises.

        used: is told the tokens of this session whenever they change. Every started session is counted,
        also when it fails or when its tokens stay unknown. said: is told what the model says, see Work."""
        agents = self._agents
        agents.check()
        folder = agents.folder(self._agent, self._project_id) / self.name
        folder.mkdir(parents=True)
        last: dict | None = None

        def count(receipt: dict) -> None:
            nonlocal last
            if receipt != last:
                last = receipt
                agents.store.save_attempt(
                    self._project_id, self.name, self._run_id, receipt, self._agent.name
                )
                used(receipt)

        token = agents.publish(tools)
        try:
            agents.backend.run(
                Work(
                    tools=tools,
                    instructions=self._instructions,
                    folder=folder,
                    model=self._model,
                    seconds=seconds,
                    stop=stop,
                    used=count,
                    said=said,
                    address=address,
                    token=token,
                )
            )
        finally:
            agents.withdraw(token)
            if last is None:
                count(NO_RECEIPT)
        if not tools.saved:
            raise AgentFailed(f"{agents.backend.name} ended without an answer")
