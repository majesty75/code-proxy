"""The test writer agent: proposes how a gap with an accepted reason can be reached.

It proposes a test that exists, with parameters, or says what is missing. The code puts the command
together, so the agent never writes a shell line. A person approves it and starts the recording, and
the coverage of that recording says whether the lines of the gap ran.
"""

import re
from collections import Counter
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field

from . import codetools, testlist, triage
from .agents import Agent, Agents, Tool, Toolbox, ToolError
from .codetools import CODE_TOOLS
from .configuration import Settings
from .coverage import Coverage
from .hub import Hub
from .jobs import AgentJob
from .projects import Projects
from .store import Store

TESTABLE = ("HOST_TEST_GAP", "STATE_DEPENDENT", "BACKGROUND", "ERROR_RECOVERY")
TRIES = 3  # Proposals for the same lines.
MAX_LISTED = 60
DEFAULT_PREFIX = "./UfsTester -i "
# Neither can be undone by a reset. Compared without _ and spaces.
FORBIDDEN = {
    "can change the device for good": r"rpmb\w*key|key\w*program|programkey|permanent|(cfg|config)\w*lock"
    r"|disable\w*(ffu|fwupdate|firmwareupdate)",
    "changes the configuration of the device": r"(write|change|(?<!re)set)config|configwrite|provision",
}

ProposalKind = Literal["command", "new_test", "tester_feature", "none"]


class Parameter(BaseModel):
    name: str
    value: str


class Proposal(BaseModel):
    kind: ProposalKind = Field(
        description="command: a test that exists. new_test: no test can do it, but one could be written. "
        "tester_feature: the tester cannot do what is needed, such as injecting an error. "
        "none: no host test can reach it"
    )
    test: str = Field("", description="Only for command: the name or short name from list_tests")
    parameters: list[Parameter] = Field([], description="Only for command")
    why: str = Field(description="One to three sentences: how this reaches the lines of the gap")
    needs: str = Field(
        "",
        description="For command: what must be true before the test, or empty. For the others: what is missing, "
        "so that a person can build it",
    )
    evidence: list[triage.Evidence] = []


class Answer(BaseModel):
    proposal: Proposal


class Words(BaseModel):
    text: str = Field("", description="Words from the name, category or parameters. Empty for all tests")


WRITER = Agent(
    name="tests",
    description="Proposes a test that reaches one coverage gap",
    skill="test-writer-agent",
    tools=(
        Tool(
            "get_target",
            "The gap: lines, function and source, the accepted reason why it did not run, and earlier "
            "proposals with their results.",
        ),
        Tool(
            "get_nearest_hit",
            "The closest lines before and after the gap that ran. "
            "If nothing of the function ran: its callers and what holds its address.",
        ),
        Tool("closest_tests", "The recorded commands that ran most of this function and of its file."),
        Tool(
            "list_tests",
            "Tests of the tester that contain all these words: name, short name, category, parameters and place.",
            Words,
        ),
        *CODE_TOOLS,
        Tool(
            "record_test",
            "Checks and saves the proposal. If it returns errors, correct them and call it again.",
            Answer,
        ),
    ),
    final="record_test",
    calls=50,
    steps=60,
    title="Coverage harness test",
    message="Propose a test for your gap. Start with get_target and finish with record_test.",
)
DOING = codetools.DOING | {
    "get_target": lambda a: "Reading the gap and its reason",
    "get_nearest_hit": lambda a: "Looking for the nearest line that ran",
    "closest_tests": lambda a: "Looking for the closest recordings",
    "list_tests": lambda a: f"Looking for tests: {a.get('text') or 'all'}",
    "record_test": lambda a: "Handing in the proposal",
}


def risk(text: str) -> str:
    """What a test or command with these words may do to the device, or empty."""
    flat = re.sub(r"[_\s]", "", text.lower())
    return next((says for says, pattern in FORBIDDEN.items() if re.search(pattern, flat)), "")


def prefix(command: str) -> str:
    """How this project starts a test, from its last command: everything before the name of the test."""
    match = re.fullmatch(r"([^;&|\"']*\s)[A-Za-z_]\w*(\?\S*)?\s*", command)
    return match[1] if match else DEFAULT_PREFIX


def write_command(before: str, test: str, parameters: list[dict]) -> str:
    given = ",".join(f"{p['name']}={p['value']}" for p in parameters)
    return before + test + (f"?{given}" if given else "")


def acceptable(finding: dict | None) -> str:
    """Why no test is proposed for a gap with this reason, or empty."""
    if not finding or not (finding["author"] == "person" or finding["review"] == "accepted"):
        return "Accept the reason of this gap first"
    if finding["category"] not in TESTABLE:
        return "A new test does not help with a gap of this category"
    return ""


class Session(triage.Session):
    """The tools of WRITER. It works on a gap as triage does."""

    def __init__(self, *args, tests: list[dict], tried: list[dict], command: str, index, save, **kwargs):
        super().__init__(*args, **kwargs)
        self._tests, self._tried, self._before = tests, tried, prefix(command)
        self._index, self._save = index, save
        self._asked: set[str] = set()

    def get_target(self) -> dict:
        found = {k: v for k, v in self.get_gap().items() if k not in ("allowed_categories", "tester_source")}
        reason = self._coverage.findings(self._project["id"], self._axf)[self.gap.id]
        return found | {
            "reason": {"category": reason["category"], "summary": reason["summary"]} | reason["detail"],
            "earlier_proposals": [
                {k: p[k] for k in ("kind", "command", "state", "result")} | {"why": p["detail"]["why"]}
                for p in self._tried
            ],
            "tests": len(self._tests),
        }

    def closest_tests(self) -> dict:
        m, g = self._merged, self.gap
        function, file = Counter(), Counter()
        for key, recordings in m.reached.items():
            if key[3] == g.file:
                file.update(recordings)
                if key[:3] == (g.module, g.function, g.entry):
                    function.update(recordings)
        found = [
            {
                "command": self._command(r),
                "recording": r["id"],
                "lines_of_function": function[r["id"]],
                "lines_of_file": file[r["id"]],
            }
            for r in m.runs
            if file[r["id"]]
        ]
        found.sort(key=lambda r: (-r["lines_of_function"], -r["lines_of_file"]))
        return {"recordings": found[:10], "advice": "None ran this file" if not found else ""}

    def _command(self, recording: dict) -> str:
        run = self._store.run(recording["run_id"]) if recording["run_id"] else None
        return run["inputs"]["command"] if run else recording["name"]

    def list_tests(self, text: str) -> dict:
        words = text.lower().split()
        found = [
            t
            for t in self._tests
            if all(
                w in " ".join((t["name"], t["short"], t["category"], *t["parameters"])).lower() for w in words
            )
        ]
        return {"tests": found[:MAX_LISTED], "total": len(found)}

    def record_test(self, proposal: dict) -> dict:
        if self.saved:
            raise ToolError("The proposal for this gap is already saved")
        command, warnings = "", []
        errors = self._common_errors(proposal)
        if proposal["kind"] == "command":
            problems, warnings = self._command_problems(proposal)
            errors += problems
            command = write_command(self._before, proposal["test"], proposal["parameters"])
            if any(p["command"] == command for p in self._tried):
                errors.append("This command was proposed already. See earlier_proposals in get_target")
        if errors:
            return {"saved": False, "errors": errors}
        detail = {k: proposal[k] for k in ("test", "parameters", "why", "needs", "evidence")}
        self.saved = self._save(self.gap, proposal["kind"], command, detail | {"warnings": warnings})
        return {"saved": True, "command": command}

    def _common_errors(self, p: dict) -> list[str]:
        errors = [] if p["why"].strip() else ["why is empty"]
        kinds = {e["type"] for e in p["evidence"]}
        if "source" not in kinds:
            errors.append("evidence needs at least one entry of type source, from the firmware")
        if p["kind"] == "command" and "test" not in kinds:
            errors.append("evidence needs at least one entry of type test, from the tester")
        if p["kind"] != "command" and not p["needs"].strip():
            errors.append("needs is empty. Say what is missing")
        for n, e in enumerate(p["evidence"], 1):
            if problem := self._evidence_error(e):
                errors.append(f"evidence {n}: {problem}")
        return errors

    def _command_problems(self, p: dict) -> tuple[list[str], list[str]]:
        """Errors for the agent, and warnings for the person who reviews."""
        test = testlist.find(self._tests, p["test"])
        if not test:
            return [f"There is no test {p['test'] or 'without a name'}. Use a name from list_tests"], []
        errors, warnings = [], []
        names = [g["name"] for g in p["parameters"]]
        for given in p["parameters"]:
            if not re.fullmatch(testlist.NAME, given["name"]):
                errors.append(f"{given['name']} is not the name of a parameter")
            if not re.fullmatch(r"[\w.:+-]+", given["value"], re.A):
                errors.append(f"The value of {given['name']} may only have letters, digits and . : + - _")
        if len(set(names)) < len(names):
            errors.append("A parameter is given twice")
        if says := risk(" ".join((test["name"], test["short"], *names))):
            errors.append(f"This test is not allowed, because it {says}")
        elif says := risk(testlist.code(self._index, test["name"])):
            warnings.append(f"The code of this test has words that suggest that it {says}. Read it first")
        unknown = [n for n in names if n not in test["parameters"]]
        if unknown:
            listed = ", ".join(unknown)
            if new := set(unknown) - self._asked:
                self._asked |= new
                errors.append(
                    f"{test['name']} does not seem to read {listed}. Check its code. If you are sure, hand it in again"
                )
            warnings.append(f"The test does not seem to read {listed}")
        return errors, warnings


class TestWriter(AgentJob):
    """Keeps the proposals of all projects, and runs the agent for one gap at a time."""

    __test__ = False  # Not a class of tests, whatever pytest thinks.

    def __init__(self, hub: Hub, store: Store, coverage: Coverage, projects: Projects, agents: Agents):
        super().__init__(hub, agents, WRITER)
        self._store, self._coverage, self._projects = store, coverage, projects

    def tests(self, project: dict) -> list[dict]:
        """Raises CodeError when there is no tester source."""
        index = self._projects.code(project, "", None).index("tester")
        return testlist.read(index, Settings(**project["settings"]).tests.macro)

    def proposals(self, project: dict) -> list[dict]:
        """Newest first, each with its recordings and what they say."""
        runs: dict[int, list[dict]] = {}
        for run in self._store.runs():
            if run["project_id"] == project["id"] and (own := run["inputs"].get("proposal")):
                runs.setdefault(own, []).append(run)
        return [p | self._judged(p, runs.get(p["id"], [])) for p in self._store.proposals(project["id"])]

    def _judged(self, proposal: dict, runs: list[dict]) -> dict:
        target, merged = proposal["target"], None
        if runs:
            merged = self._coverage.merged(proposal["project_id"], proposal["view"], proposal["axf"])
        keys = [
            (target["module"], target["function"], target["entry"], target["file"], line)
            for line in target["lines"]
        ]
        found = []
        for run in runs:
            coverage, test = run["result"].get("coverage") or {}, run["result"].get("test") or {}
            reached = [k[4] for k in keys if merged and coverage.get("id") in merged.reached.get(k, ())]
            found.append(
                {
                    "id": run["id"],
                    "reached": reached,
                    "test_failed": bool(test.get("failed") or test.get("exit_code")),
                    "outcome": outcome(run, len(reached), len(keys)),
                }
            )
        return {"recordings": found, "result": overall(found)}

    def start(self, project: dict, view: str, axf: str, gap: str, address: str) -> None:
        settings = Settings(**project["settings"])

        def prepare() -> Callable[[], str]:
            found = self._coverage.gap(project["id"], view, axf, gap)
            if not found:
                raise ToolError("This gap does not exist any more")
            reason = self._coverage.findings(project["id"], axf).get(gap)
            if problem := acceptable(reason):
                raise ToolError(problem)
            tests = self.tests(project)
            if not tests:
                raise ToolError(
                    "No tests are known. Enter the macro that registers a test under Project setup, Agents"
                )
            tried = [
                p for p in self.proposals(project) if p["axf"] == axf and same_place(p["target"], found[1])
            ]
            if any(p["state"] != "rejected" and p["result"] not in AGAIN for p in tried):
                raise ToolError(
                    "There is an open proposal for this gap. Finish or reject it on the Test writer page"
                )
            if len(tried) >= TRIES:
                raise ToolError(f"{TRIES} proposals did not reach this gap. A person has to look at it now")
            return lambda: self._propose(project, view, axf, gap, address, settings, tests, tried, reason)

        self._begin(project["id"], prepare, view=view, gap=gap)

    def _propose(self, project, view, axf, gap, address, settings, tests, tried, reason) -> str:
        session = self._agents.session(WRITER, project["id"], None, settings.triage.model, gap)

        def save(gap, kind: str, command: str, detail: dict) -> int:
            target = {k: getattr(gap, k) for k in ("module", "function", "entry", "file", "lines")}
            detail |= {"reason": {k: reason[k] for k in ("category", "summary")}} | session.about
            return self._store.add_proposal(project["id"], axf, view, gap.id, target, kind, command, detail)

        code = self._projects.code
        target = Session(
            self._store,
            self._coverage,
            code,
            project,
            view,
            axf,
            gap,
            session.about,
            lambda: None,
            tests=tests,
            tried=tried,
            command=project["inputs"].get("command", ""),
            index=code(project, "", None).index("tester"),
            save=save,
        )
        tools = Toolbox(WRITER, target, lambda tool, given: self._changed(doing=DOING[tool](given)))
        session.run(tools, settings.tests.minutes * 60, self._stop, address, self._used)
        return "New proposal to review"


AGAIN = ("missed", "partly", "failed")  # After these, another proposal makes sense.


def same_place(target: dict, gap) -> bool:
    """A gap that was partly reached has a new ID, but it still shares lines with the old one."""
    own = (gap.module, gap.function, gap.entry, gap.file)
    return own == tuple(target[k] for k in ("module", "function", "entry", "file")) and bool(
        set(target["lines"]) & set(gap.lines)
    )


def outcome(run: dict, reached: int, lines: int) -> str:
    """What one recording says about the lines of a proposal."""
    if run["status"] == "running":
        return "recording"
    if run["simulated"]:
        return "simulated"
    if not (run["result"].get("coverage") or {}).get("id"):
        return "failed"
    if reached:
        return "reached" if reached == lines else "partly"
    return "missed" if run["result"].get("verdict") == "accept" else "unproven"


def overall(recordings: list[dict]) -> str:
    """The best that the recordings show. Twice reached with a passed test is confirmed."""
    reached = [r for r in recordings if r["outcome"] == "reached"]
    passed = [r for r in reached if not r["test_failed"]]
    if any(r["outcome"] == "recording" for r in recordings):
        return "recording"
    if passed:
        return "confirmed" if len(passed) > 1 else "reached"
    if reached:
        return "test_failed"
    order = ("partly", "missed", "unproven", "failed", "simulated")
    return next((o for o in order if any(r["outcome"] == o for r in recordings)), "")
