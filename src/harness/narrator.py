"""Lets the summary agent put the calculated result of a run into words.

The model never sees source code and never changes a number. It gets the facts of one run, and its
text is checked against them before it is saved. Whatever goes wrong, the calculated summary stays.
"""

import json
import logging
import re

from pydantic import BaseModel, Field

from .agents import Agent, AgentFailed, Agents, Tool, Toolbox, ToolError
from .configuration import Settings
from .gaps import TITLES
from .insights.summary import checks_passed, eligible, summarize
from .insights.usage import aggregate, credit
from .runner import Run, Stopped

log = logging.getLogger(__name__)

LIMITS = {"headline": 240, "risk": 500, "next": 400}
FINDING_LIMIT = 500
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# Nothing that the harness records can support these.
OVERCLAIM = re.compile(
    r"\b(prevent(?:s|ed|ing)?|guarantee[sd]?|fixe[sd]|resolved|bug[- ]free|defect[- ]free)\b", re.I
)


class Finding(BaseModel):
    evidence: str = Field(description="ID of an evidence row, such as R1 or G2")
    text: str


class Summary(BaseModel):
    headline: str
    findings: list[Finding] = []
    risk: str
    next: str


class Answer(BaseModel):
    summary: Summary


SUMMARY = Agent(
    name="summary",
    description="Explains the result of one recording",
    skill="summary-agent",
    tools=(
        Tool(
            "get_run",
            "The facts of your run: outcome, checks, coverage before and after, triage and the evidence rows.",
        ),
        Tool(
            "record_summary",
            "Checks and saves the text. If it returns errors, correct them and call it again.",
            Answer,
        ),
    ),
    final="record_summary",
    calls=10,
    steps=12,
    title="Coverage harness summary",
    message="Summarize your run. Start with get_run and finish with record_summary.",
)


def facts(run: Run, summary: dict) -> dict:
    """Everything the agent may use. The evidence rows are the ones the page shows."""
    result = run.result
    return {
        "run": run.id,
        "core": run.inputs["core"],
        "command": run.inputs["command"],
        "outcome": summary["outcome"],
        "checks_passed": checks_passed(result),
        "complete_capture": result["verdict"] == "accept",
        "limits": result.get("limits", []),
        "coverage": {k: v for k, v in result["coverage"].items() if k != "id"},
        "calculated": {key: summary[key] for key in ("change", "risk", "next")},
        "evidence": [
            {
                "id": row["id"],
                "state": "ran in this run" if row["kind"] == "reached" else "still open",
                "function": row["function"],
                "file": row["file"].rsplit("/", 1)[-1],
                "first_line": row["lines"][0],
                "last_line": row["lines"][-1],
                "category": TITLES[row["category"]][0],
                "importance": row["importance"],
                "confidence": row["confidence"],
                "finding": row["text"],
            }
            for row in summary["evidence"]
        ],
    }


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(text)}


def problems(summary: object, known: dict) -> list[str]:
    """Why a text cannot be saved. Empty when it can."""
    if not isinstance(summary, dict):
        return ["summary must be an object"]
    errors, texts = [], {}
    for field, limit in LIMITS.items():
        texts[field] = summary.get(field)
        errors += _length(field, texts[field], limit)
    findings = summary.get("findings")
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return [*errors, "findings must be a list of objects"]
    ids, seen = {row["id"] for row in known["evidence"]}, set()
    for n, finding in enumerate(findings, 1):
        name, ref = f"finding {n}", finding.get("evidence")
        if ref not in ids:
            errors.append(f"{name}: there is no evidence {ref}")
        elif ref in seen:
            errors.append(f"{name}: {ref} is already explained")
        seen.add(str(ref))
        texts[name] = finding.get("text")
        errors += _length(name, texts[name], FINDING_LIMIT)
    # An evidence ID holds a digit too, and may be named in a sentence.
    allowed = _numbers(json.dumps(known, ensure_ascii=False))
    for field, text in texts.items():
        if not isinstance(text, str):
            continue
        if unknown := sorted(_numbers(text) - allowed):
            errors.append(f"{field}: {', '.join(unknown)} is not in the facts")
        if claim := OVERCLAIM.search(text):
            errors.append(f"{field}: a recording cannot show that something is {claim[0].lower()}")
    return errors


def _length(field: str, text: object, limit: int) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return [f"{field} is empty"]
    return [f"{field} is longer than {limit} characters"] if len(text) > limit else []


class Session:
    """The tools of SUMMARY."""

    def __init__(self, known: dict):
        self._known = known
        self.saved: dict | None = None

    def get_run(self) -> dict:
        return self._known

    def record_summary(self, summary: dict) -> dict:
        if self.saved:
            raise ToolError("The summary of this run is already saved")
        if errors := problems(summary, self._known):
            return {"saved": False, "errors": errors}
        self.saved = {field: summary[field].strip() for field in LIMITS} | {
            "findings": [{"evidence": f["evidence"], "text": f["text"].strip()} for f in summary["findings"]]
        }
        return {"saved": True}


class Narrator:
    """Reports the summary of every run that has ended."""

    def __init__(self, agents: Agents):
        self._agents = agents

    def __call__(self, run: Run, status: str, message: str) -> None:
        summary = summarize(status, message, run.result, run.simulated)
        run.report(summary=summary)
        settings = Settings.model_validate(run.settings).summary
        if run.simulated or status != "done" or not eligible(status, run.result) or run.stop.is_set():
            return
        run.start("review")
        note = "The model summary is switched off in the project setup"
        if settings.enabled:
            try:
                run.log("orchestrator", "calling the summary agent with the calculated result")
                run.report(narrative=self._write(run, facts(run, summary), settings.minutes))
                note = ""
            except Stopped:
                note = "The model summary was stopped"
            except AgentFailed as error:
                note = str(error)
            except Exception:
                log.exception("The summary agent crashed in run %s", run.id)
                note = "The summary agent ended unexpectedly"
        run.report(narrative_note=note)
        run.log("summary", f"{note}. The calculated summary is used" if note else "Summary saved")
        run.done()

    def forget(self, project_id: int) -> None:
        self._agents.forget(SUMMARY, project_id)

    def _write(self, run: Run, known: dict, minutes: int) -> dict:
        model, answer = Settings.model_validate(run.settings).triage.model, Session(known)
        session = self._agents.session(SUMMARY, run.project_id, run.id, model, f"run-{run.id}")

        def used(receipt: dict) -> None:
            run.report(**credit(run.result, SUMMARY.name, aggregate([receipt])))

        session.run(Toolbox(SUMMARY, answer), minutes * 60, run.stop, run.settings["callback_url"], used)
        return answer.saved | session.about
