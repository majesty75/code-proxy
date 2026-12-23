"""Lets the triage agent explain gaps, one after the other, in a worker thread.

The findings are saved as they come. The job itself is only kept in memory: after a restart
the user starts it again, and it goes on with the gaps that have no reason yet.
"""

import logging
import threading
import time
from collections.abc import Callable
from functools import partial

from .agents import AgentFailed, Agents, NeedsLogin, Toolbox, ToolError
from .coverage import Coverage
from .hub import Hub
from .insights.usage import aggregate
from .runner import Busy, Stopped
from .triage import TRIAGE, Triage

log = logging.getLogger(__name__)
TRIES = 2  # Per gap, each with a new session.
GIVE_UP = 3  # Gaps in a row without an answer. Something else is wrong then.
DOING = {
    "get_gap": lambda a: "Reading the gap",
    "get_nearest_hit": lambda a: "Looking for the nearest line that ran",
    "get_source_span": lambda a: f"Reading {str(a.get('file', '')).rsplit('/', 1)[-1]}",
    "search_source": lambda a: f"Searching the source for {a.get('text', '')}",
    "search_tests": lambda a: f"Searching the tests for {a.get('text', '')}",
    "find_runs_hitting": lambda a: f"Looking for recordings that reach {a.get('symbol', '')}",
    "record_finding": lambda a: "Handing in the answer",
}


class Explainer:
    def __init__(self, hub: Hub, coverage: Coverage, triage: Triage, agents: Agents):
        self._hub, self._coverage, self._triage, self._agents = hub, coverage, triage, agents
        self._lock, self._writing = threading.Lock(), threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._notify: Callable[[dict], None] | None = None
        self._receipts: dict[str, dict] = {}
        self.job: dict | None = None  # The last one. The UI shows it as it is.

    @property
    def active(self) -> bool:
        return bool(self.job and self.job["state"] == "running")

    def _changed(self, **values) -> None:
        with self._writing:  # The worker reports gaps, and a tool call what the agent does.
            self.job = {**(self.job or {}), **values}
            self._hub.send({"type": "explain", "job": self.job})
            if self._notify:
                self._notify(self.job)
                if not self.active:
                    self._notify = None

    def start(
        self,
        project: dict,
        view: str,
        axf: str,
        gaps: list[dict],
        address: str,
        model: str,
        minutes: int,
        run_id: int | None = None,
        notify: Callable[[dict], None] | None = None,
    ) -> dict:
        self._agents.check()  # Better to say now that no agent can work.
        with self._lock:
            if self.active:
                raise Busy
            self._stop = threading.Event()
            self._receipts = {}
            self._notify = notify
            self._changed(
                run_id=run_id,
                usage=aggregate([]),
                id=time.time_ns() // 1000,
                project_id=project["id"],
                view=view,
                state="running",
                message="",
                doing="",
                gaps=[
                    {
                        "id": g["id"],
                        "module": g["module"],
                        "function": g["function"],
                        "lines": len(g["lines"]),
                        "state": "waiting",
                        "text": "",
                    }
                    for g in gaps
                ],
            )
            self._thread = threading.Thread(
                target=self._work,
                args=(project, view, axf, address, model, minutes),
                name="explain",
                daemon=True,
            )
            self._thread.start()
        return self.job

    def stop(self, run_id: int | None = None) -> bool:
        with self._lock:
            if not self.active or (run_id and self.job["run_id"] != run_id):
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
        self._agents.forget(TRIAGE, project_id)

    def _gap(self, n: int, **values) -> None:
        gaps = [*self.job["gaps"]]
        gaps[n] = gaps[n] | values
        self._changed(gaps=gaps, doing="")

    def _work(
        self,
        project: dict,
        view: str,
        axf: str,
        address: str,
        model: str,
        minutes: int,
    ) -> None:
        state, message, failed = "done", "", 0
        try:
            for n, gap in enumerate(self.job["gaps"]):
                if self._stop.is_set():
                    raise Stopped
                self._gap(n, state="running")
                try:
                    saved = self._explain(project, view, axf, gap["id"], address, model, minutes)
                    self._gap(
                        n,
                        state="done" if saved else "skipped",
                        text="" if saved else "Has a reason or ran by now",
                    )
                    failed = 0
                except NeedsLogin:
                    self._gap(n, state="waiting")
                    raise
                except AgentFailed as e:
                    self._gap(n, state="failed", text=str(e))
                    failed += 1
                    if failed == GIVE_UP and n + 1 < len(self.job["gaps"]):
                        state, message = "failed", f"Stopped, because {GIVE_UP} gaps in a row got no answer"
                        break
        except Stopped:
            state, message = "stopped", "Stopped by the user"
        except NeedsLogin as e:
            state, message = "login", str(e)
        except Exception as e:
            log.exception("Explaining gaps crashed")
            state, message = "failed", f"Unexpected error: {e}"
        if state == "done" and any(g["state"] == "failed" for g in self.job["gaps"]):
            state, message = "failed", "Some gaps could not be classified"
        gaps = [g | {"state": "waiting"} if g["state"] == "running" else g for g in self.job["gaps"]]
        self._changed(state=state, message=message, doing="", gaps=gaps)

    def _explain(
        self,
        project: dict,
        view: str,
        axf: str,
        gap: str,
        address: str,
        model: str,
        minutes: int,
    ) -> bool:
        """False when there is nothing to explain any more."""
        problem: AgentFailed | None = None
        for attempt in range(1, TRIES + 1):
            if gap in self._coverage.findings(project["id"], axf):
                return False
            session = self._agents.session(
                TRIAGE, project["id"], self.job["run_id"], model, f"{gap}-{attempt}"
            )
            try:
                target = self._triage.gap(project, view, axf, gap, session.about)
            except ToolError:
                return False
            tools = Toolbox(
                TRIAGE, target, lambda tool, arguments: self._changed(doing=DOING[tool](arguments))
            )
            try:
                session.run(tools, minutes * 60, self._stop, address, partial(self._used, session.name))
                return True
            except NeedsLogin:
                raise
            except AgentFailed as e:
                problem = e
        raise problem

    def _used(self, session: str, receipt: dict) -> None:
        self._receipts[session] = receipt
        self._changed(usage=aggregate(self._receipts.values()))
