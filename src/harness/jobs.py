"""One agent at work in a thread, outside of a run, and what the page shows of it."""

import logging
import threading
import time
from collections.abc import Callable

from .agents import Agent, AgentFailed, Agents, NeedsLogin
from .hub import Hub
from .insights.usage import aggregate, combine
from .runner import Busy, StepFailed, Stopped

log = logging.getLogger(__name__)


class AgentJob:
    def __init__(self, hub: Hub, agents: Agents, agent: Agent):
        self._hub, self._agents, self._agent = hub, agents, agent
        self._lock, self._writing, self._stop = threading.Lock(), threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self.job: dict | None = None  # The last one.
        self._spent = aggregate([])  # By the sessions of this job that ended.

    @property
    def running(self) -> bool:
        return bool(self.job and self.job["state"] == "running")

    def busy(self, project_id: int) -> bool:
        return self.running and self.job["project_id"] == project_id

    def stop(self) -> bool:
        if not self.running:
            return False
        self._stop.set()
        return True

    def close(self) -> None:
        """When the harness ends, no agent must stay behind."""
        self.stop()
        if self._thread:
            self._thread.join(15)

    def forget(self, project_id: int) -> None:
        if self.job and self.job["project_id"] == project_id:
            self.job = None
        self._agents.forget(self._agent, project_id)

    def _begin(self, project_id: int, prepare: Callable[[], Callable[[], str]], **about) -> None:
        """prepare: raises when there is nothing to work on. It returns the work, which returns its result in words."""
        self._agents.check()
        with self._lock:
            if self.running:
                raise Busy
            work = prepare()
            self._stop, self._spent = threading.Event(), aggregate([])
            self._changed(
                **about,
                id=time.time_ns() // 1000,
                project_id=project_id,
                state="running",
                message="",
                doing="",
                usage=aggregate([]),
            )
            self._thread = threading.Thread(
                target=self._run, args=(work,), name=self._agent.name, daemon=True
            )
            self._thread.start()

    def _changed(self, **values) -> None:
        with self._writing:  # The worker reports the end, and a tool call what the agent does.
            self.job = {**(self.job or {}), **values}
        self._hub.send({"type": "projects"})

    def _used(self, receipt: dict) -> None:
        self._changed(usage=combine([self._spent, aggregate([receipt])]))

    def _run(self, work: Callable[[], str]) -> None:
        try:
            state, message = "done", work()
        except Stopped:
            state, message = "stopped", "Stopped by the user"
        except (AgentFailed, NeedsLogin, StepFailed) as e:
            state, message = "failed", str(e)
        except Exception as e:
            log.exception("The %s agent crashed", self._agent.name)
            state, message = "failed", f"Unexpected error: {e}"
        self._changed(state=state, message=message, doing="")
