"""Lets the triage agent explain gaps, several at the same time, each in a session of its own.

The findings are saved as they come. The job, and what the agent thought, are only kept in memory: after
a restart the user starts it again, and it goes on with the gaps that have no reason yet.
"""

import json
import logging
import threading
import time
from bisect import insort
from collections import deque
from collections.abc import Callable
from functools import partial

from . import codetools
from .agents import AgentFailed, Agents, NeedsLogin, Toolbox, ToolError
from .configuration import TriageSettings
from .coverage import Coverage
from .hub import Hub
from .insights.usage import aggregate
from .runner import Busy, Stopped
from .triage import TRIAGE, Triage

log = logging.getLogger(__name__)
TRIES = 2  # Per gap, each with a new session.
GIVE_UP = 3  # Gaps in a row without an answer. Something else is wrong then.
MAX_STEPS, MAX_TEXT = 300, 10_000  # Kept per gap, and characters per text.
DOING = codetools.DOING | {
    "get_gap": lambda a: "Reading the gap",
    "get_nearest_hit": lambda a: "Looking for the nearest line that ran",
    "record_finding": lambda a: "Handing in the answer",
}


def _short(text: str) -> str:
    return text if len(text) <= MAX_TEXT else f"{text[:MAX_TEXT]}\n… {len(text) - MAX_TEXT:,} more characters"


class Explainer:
    def __init__(self, hub: Hub, coverage: Coverage, triage: Triage, agents: Agents):
        self._hub, self._coverage, self._triage, self._agents = hub, coverage, triage, agents
        # The second one guards the job, its steps and receipts: sessions and their tool calls change them.
        self._lock, self._writing = threading.Lock(), threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._notify: Callable[[dict], None] | None = None
        self._receipts: dict[str, dict] = {}
        self._steps: dict[str, list[dict]] = {}
        self.job: dict | None = None  # The last one. The UI shows it as it is.

    @property
    def active(self) -> bool:
        return bool(self.job and self.job["state"] == "running")

    def steps(self, gap: str) -> list[dict] | None:
        """What the agent thought and did for a gap of the last job, by time.
        kind: thought, text, tool or problem. A tool has its arguments and its answer."""
        with self._writing:
            return list(self._steps[gap]) if gap in self._steps else None

    def _changed(self, **values) -> None:
        with self._writing:
            self._publish(values)

    def _publish(self, values: dict) -> None:
        self.job = {**(self.job or {}), **values}
        self._hub.send({"type": "explain", "job": self.job})
        if self._notify:
            self._notify(self.job)
            if not self.active:
                self._notify = None

    def _gap(self, gap: str, **values) -> None:
        with self._writing:
            self._publish_gap(gap, values)

    def _publish_gap(self, gap: str, values: dict) -> None:
        self._publish({"gaps": [g | values if g["id"] == gap else g for g in self.job["gaps"]]})

    def _note(self, gap: str, kind: str, text: str, at: float | None = None, **more) -> None:
        """Tool calls arrive at once and thoughts a moment later, so the time decides about the order."""
        step = {"at": at or time.time(), "kind": kind, "text": _short(text)} | more
        with self._writing:
            steps = self._steps[gap]
            if len(steps) < MAX_STEPS:
                insort(steps, step, key=lambda s: s["at"])
            self._publish_gap(gap, {"steps": len(steps)})

    def _used(self, session: str, receipt: dict) -> None:
        with self._writing:
            self._receipts[session] = receipt
            self._publish({"usage": aggregate(self._receipts.values())})

    def start(
        self,
        project: dict,
        view: str,
        axf: str,
        gaps: list[dict],
        address: str,
        policy: TriageSettings,
        run_id: int | None = None,
        notify: Callable[[dict], None] | None = None,
    ) -> dict:
        self._agents.check()  # Better to say now that no agent can work.
        with self._lock:
            if self.active:
                raise Busy
            self._stop = threading.Event()
            with self._writing:
                self._receipts, self._steps = {}, {g["id"]: [] for g in gaps}
                self._notify = notify
                self._publish(
                    {
                        "run_id": run_id,
                        "usage": aggregate([]),
                        "id": time.time_ns() // 1000,
                        "project_id": project["id"],
                        "view": view,
                        "state": "running",
                        "message": "",
                        "gaps": [
                            {
                                "id": g["id"],
                                "module": g["module"],
                                "function": g["function"],
                                "lines": len(g["lines"]),
                                "state": "waiting",
                                "text": "",
                                "doing": "",
                                "steps": 0,
                            }
                            for g in gaps
                        ],
                    }
                )
            self._thread = threading.Thread(
                target=self._work,
                args=(project, view, axf, address, policy),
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
            with self._writing:
                self.job, self._steps = None, {}
        self._agents.forget(TRIAGE, project_id)

    def _work(self, project: dict, view: str, axf: str, address: str, policy: TriageSettings) -> None:
        waiting = deque(gap["id"] for gap in self.job["gaps"])
        counting, failed = threading.Lock(), 0
        endings: list[tuple[str, str]] = []  # Why no further gap begins. Sessions at work go on.

        def explain(gap: str) -> None:
            nonlocal failed
            self._gap(gap, state="running")
            try:
                saved = self._explain(project, view, axf, gap, address, policy)
            except AgentFailed as e:
                if isinstance(e, NeedsLogin):
                    raise
                self._gap(gap, state="failed", text=str(e), doing="")
                with counting:
                    failed += 1
                    if failed >= GIVE_UP and waiting:
                        endings.append(("failed", f"Stopped, because {GIVE_UP} gaps in a row got no answer"))
                return
            text = "" if saved else "Has a reason or ran by now"
            self._gap(gap, state="done" if saved else "skipped", text=text, doing="")
            with counting:
                failed = 0

        def work() -> None:
            while not endings:
                try:
                    gap = waiting.popleft()
                except IndexError:
                    return
                try:
                    if self._stop.is_set():
                        raise Stopped
                    explain(gap)
                except Stopped:
                    endings.append(("stopped", "Stopped by the user"))
                except NeedsLogin as e:
                    endings.append(("login", str(e)))
                except Exception as e:
                    log.exception("Explaining gaps crashed")
                    endings.append(("failed", f"Unexpected error: {e}"))

        workers = [
            threading.Thread(target=work, name=f"explain-{n}", daemon=True)
            for n in range(1, min(policy.parallel, len(waiting)) + 1)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        state, message = endings[0] if endings else ("done", "")
        if state == "done" and any(g["state"] == "failed" for g in self.job["gaps"]):
            state, message = "failed", "Some gaps could not be classified"
        gaps = [
            g | {"doing": ""} | ({"state": "waiting"} if g["state"] == "running" else {})
            for g in self.job["gaps"]
        ]
        self._changed(state=state, message=message, gaps=gaps)

    def _explain(
        self, project: dict, view: str, axf: str, gap: str, address: str, policy: TriageSettings
    ) -> bool:
        """False when there is nothing to explain any more."""
        problem: AgentFailed | None = None

        def called(tool: str, arguments: dict) -> None:
            self._gap(gap, doing=DOING[tool](arguments))

        def answered(tool: str, arguments: dict, answer: dict | str, at: float) -> None:
            given = _short(json.dumps(arguments, indent=2, ensure_ascii=False)) if arguments else ""
            refused = isinstance(answer, str)
            said = answer if refused else json.dumps(answer, indent=2, ensure_ascii=False, default=str)
            self._note(gap, "tool", tool, at, arguments=given, answer=_short(said), refused=refused)

        for attempt in range(1, TRIES + 1):
            if gap in self._coverage.findings(project["id"], axf):
                return False
            session = self._agents.session(
                TRIAGE, project["id"], self.job["run_id"], policy.model, f"{gap}-{attempt}"
            )
            try:
                target = self._triage.gap(project, view, axf, gap, session.about)
            except ToolError:
                return False
            try:
                session.run(
                    Toolbox(TRIAGE, target, called, answered),
                    policy.minutes * 60,
                    self._stop,
                    address,
                    partial(self._used, session.name),
                    partial(self._note, gap),
                )
                return True
            except NeedsLogin:
                raise
            except AgentFailed as e:
                problem = e
                self._note(gap, "problem", str(e))
        raise problem
