"""The link agent: finds out how the firmware passes control where no call shows it.

Pointers that the source fills openly need no model, relations.py follows them alone. What is left are
conventions, such as which table receives an IPC message. The agent describes one as a rule. The code
applies the rule, refuses it when no link follows, and shows the links to a person. Only confirmed
rules reach the triage agent.
"""

import logging
import threading
import time
from collections.abc import Callable

from pydantic import BaseModel, Field

from . import codetools
from .agents import Agent, AgentFailed, Agents, NeedsLogin, Tool, Toolbox, ToolError
from .codebase import Codebase, CodeError
from .codemap import base
from .codetools import CODE_TOOLS, CodeTools
from .configuration import Settings
from .coverage import Coverage
from .hub import Hub
from .insights.usage import aggregate
from .projects import Projects
from .relations import Rule, RuleError
from .runner import Busy, Stopped
from .store import Store

log = logging.getLogger(__name__)
MINUTES = 60
MAX_RULES = 40
EXAMPLES = 8


class Proposal(BaseModel):
    rule: Rule
    reason: str = Field(description="One or two sentences: how the source shows this convention")
    evidence: str = Field(description="file:line where it can be seen")


class Attempt(BaseModel):
    rule: Rule


class Answer(BaseModel):
    rules: list[Proposal]


LINKS = Agent(
    name="links",
    description="Finds how the firmware reaches functions without a direct call",
    skill="link-agent",
    tools=(
        Tool(
            "get_work",
            "What is open: calls through pointers without a known target, functions that ran without a known "
            "way in, tables of functions, switches that call functions, and the rules that exist already.",
        ),
        *CODE_TOOLS,
        Tool("try_rule", "Shows which links a rule would give, or why it cannot be right.", Attempt),
        Tool(
            "record_rules",
            "Checks and saves all rules at once. If it returns errors, correct them and call it again. "
            "An empty list is a valid answer.",
            Answer,
        ),
    ),
    final="record_rules",
    calls=120,
    steps=140,
    title="Coverage harness links",
    message="Find the rules of this firmware. Start with get_work and finish with record_rules.",
)
DOING = codetools.DOING | {
    "get_work": lambda a: "Reading what is open",
    "try_rule": lambda a: f"Trying a rule: {a.get('rule', {}).get('title', '')}",
    "record_rules": lambda a: "Handing in the rules",
}


def _same(rule: dict) -> dict:
    """What a rule does. Two rules can say it with different titles."""
    return {k: v for k, v in Rule(**rule).model_dump().items() if k != "title"}


def describe(code: Codebase, rule: Rule, open_functions: set[str]) -> dict:
    """What follows from a rule. Raises RuleError when it cannot be right."""
    links = code.relations.apply(rule)
    if not links:
        raise RuleError("No link follows from this rule. Check the argument and the names of the values")
    targets = {link["target"] for link in links}
    if code.has_maps and not (built := code.in_axf(targets)):
        raise RuleError(f"No AXF contains {', '.join(sorted(targets)[:5])}, so this code is not in use")
    examples = {}
    for link in links:  # One for each target first.
        examples.setdefault(link["target"], link)
    return {
        "links": len(links),
        "functions": len(targets),
        "built": len(built) if code.has_maps else None,
        "explains": sorted(targets & open_functions),
        "examples": [
            {k: link[k] for k in ("function", "target", "via", "file", "line")}
            for link in list(examples.values())[:EXAMPLES]
        ],
    }


class Session(CodeTools):
    """The tools of LINKS."""

    def __init__(
        self,
        code: Codebase,
        ran: dict[str, list[dict]],
        known: list[dict],
        save: Callable[[list[dict]], None],
    ):
        """ran: functions without a known way in, by image. known: the rules of the project."""
        super().__init__(code)
        self._ran, self._known, self._save = ran, known, save
        self._open = {base(row["function"]) for rows in ran.values() for row in rows}
        self.saved: list[dict] | None = None

    def get_work(self) -> dict:
        try:
            ends = self._code.relations.open_ends()
        except CodeError as e:
            raise ToolError(str(e)) from None
        return ends | {
            "ran_without_known_way_in": {
                image: [{k: r[k] for k in ("function", "file", "line") if k in r} for r in rows[:60]]
                for image, rows in self._ran.items()
            },
            "known_rules": [{"state": r["state"], "rule": r["rule"]} for r in self._known],
        }

    def try_rule(self, rule: dict) -> dict:
        try:
            return describe(self._code, Rule(**rule), self._open)
        except RuleError as e:
            raise ToolError(str(e)) from None

    def record_rules(self, rules: list[dict]) -> dict:
        if self.saved is not None:
            raise ToolError("The rules are already saved")
        errors, found = [], []
        seen = [_same(r["rule"]) for r in self._known]
        if len(rules) > MAX_RULES:
            errors.append(f"At most {MAX_RULES} rules. Keep those that give most links")
        for n, proposal in enumerate(rules[:MAX_RULES], 1):
            rule = proposal["rule"]
            if _same(rule) in seen:
                errors.append(f"rule {n}: this rule exists already, or a person rejected it. Leave it out")
                continue
            seen.append(_same(rule))
            if not rule["title"].strip() or not proposal["reason"].strip():
                errors.append(f"rule {n}: title and reason must not be empty")
            if problem := self._evidence(proposal["evidence"]):
                errors.append(f"rule {n}: evidence: {problem}")
            try:
                found.append(proposal | {"detail": describe(self._code, Rule(**rule), self._open)})
            except RuleError as e:
                errors.append(f"rule {n}: {e}")
        if errors:
            return {"saved": False, "errors": errors}
        self._save(found)
        self.saved = found
        return {"saved": True, "rules": len(found)}

    def _evidence(self, ref: str) -> str:
        file, _, line = ref.strip().rpartition(":")
        if not file or not line.isdigit():
            return "it must be file:line"
        try:
            lines = self._code.lines(file)
        except CodeError as e:
            return str(e)
        return "" if 1 <= int(line) <= len(lines) and lines[int(line) - 1].strip() else f"no code at {ref}"


class Linker:
    """Runs the link agent for one project at a time. It needs no board and is not a part of a run."""

    def __init__(self, hub: Hub, store: Store, coverage: Coverage, projects: Projects, agents: Agents):
        self._hub, self._store, self._coverage, self._projects, self._agents = (
            hub,
            store,
            coverage,
            projects,
            agents,
        )
        self._lock, self._writing, self._stop = threading.Lock(), threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self.job: dict | None = None  # The last one.

    def open(self, project: dict, image: str) -> Codebase:
        """The code of an image, with the coverage of all cores that run it."""
        axf = self._store.file(project["axfs"].get(image))
        cores = Settings(**project["settings"]).groups().get(image)
        merged = None
        if axf and cores:
            view = cores[0] if len(cores) == 1 else image
            merged = self._coverage.merged(project["id"], view, axf["sha256"])
        return self._projects.code(project, image, merged)

    def view(self, project: dict) -> dict:
        """What the page shows."""
        try:
            figures = self.open(project, "").relations.figures()
        except CodeError:
            figures = None
        job = self.job if self.job and self.job["project_id"] == project["id"] else None
        return {"figures": figures, "rules": self._store.rules(project["id"]), "job": job}

    def busy(self, project_id: int) -> bool:
        return bool(self.job and self.job["state"] == "running" and self.job["project_id"] == project_id)

    def start(self, project: dict, address: str) -> None:
        self._agents.check()
        with self._lock:
            if self.job and self.job["state"] == "running":
                raise Busy
            code, ran = self._work_of(project)
            self._stop = threading.Event()
            self._changed(
                id=time.time_ns() // 1000,
                project_id=project["id"],
                state="running",
                message="",
                doing="",
                usage=aggregate([]),
            )
            self._thread = threading.Thread(
                target=self._run, args=(project, code, ran, address), name="links", daemon=True
            )
            self._thread.start()

    def stop(self) -> bool:
        if not self.job or self.job["state"] != "running":
            return False
        self._stop.set()
        return True

    def close(self) -> None:
        self.stop()
        if self._thread:
            self._thread.join(15)

    def forget(self, project_id: int) -> None:
        if self.job and self.job["project_id"] == project_id:
            self.job = None
        self._agents.forget(LINKS, project_id)

    def _changed(self, **values) -> None:
        with self._writing:  # The worker reports the end, and a tool call what the agent does.
            self.job = {**(self.job or {}), **values}
        self._hub.send({"type": "projects"})

    def _work_of(self, project: dict) -> tuple[Codebase, dict[str, list[dict]]]:
        """The code of the image with most recordings, and what ran in each image without a known way in."""
        ran, best = {}, (-1, self.open(project, next(iter(project["axfs"]), "")))
        best[1].index()  # Says it when there is no index yet.
        for image in project["axfs"]:
            code = self.open(project, image)
            try:
                found = code.unexplained()
            except CodeError:  # The AXF is not read.
                continue
            if not found["recorded"]:
                continue
            ran[image] = found["unexplained"]
            best = max(best, (found["checked"], code), key=lambda b: b[0])
        return best[1], ran

    def _run(self, project: dict, code: Codebase, ran: dict, address: str) -> None:
        state, message = "done", ""
        try:
            session = self._agents.session(
                LINKS, project["id"], None, Settings(**project["settings"]).triage.model, "links"
            )

            def save(rules: list[dict]) -> None:
                for r in rules:
                    detail = r["detail"] | {"evidence": r["evidence"]} | session.about
                    self._store.add_rule(project["id"], r["rule"], r["reason"].strip(), detail)

            target = Session(code, ran, self._store.rules(project["id"]), save)
            tools = Toolbox(LINKS, target, lambda tool, given: self._changed(doing=DOING[tool](given)))
            session.run(
                tools, MINUTES * 60, self._stop, address, lambda used: self._changed(usage=aggregate([used]))
            )
            count = len(target.saved or ())
            message = f"New rules to confirm: {count}" if count else "No further rule found"
        except Stopped:
            state, message = "stopped", "Stopped by the user"
        except (AgentFailed, NeedsLogin) as e:
            state, message = "failed", str(e)
        except Exception as e:
            log.exception("The link agent crashed")
            state, message = "failed", f"Unexpected error: {e}"
        self._changed(state=state, message=message, doing="")
