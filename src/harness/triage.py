"""The triage agent and its tools.

A session belongs to one gap of one project, so the agent cannot reach anything else. Source is
only read below the project's folders. The agent's finding is checked here before it is saved:
every file, line, symbol and recording it names must exist.
"""

from collections.abc import Callable

from pydantic import BaseModel, Field

from . import gaps
from .agents import Agent, Tool, ToolError
from .codebase import MARKS, MAX_SPAN, Codebase, CodeError
from .codetools import CODE_TOOLS, CodeTools
from .configuration import Settings
from .coverage import Coverage, Merged
from .store import Store

EVIDENCE = ("source", "test", "symbol", "run")


class Condition(BaseModel):
    file: str
    line: int
    text: str = Field(description="Exactly as in the source")


class Evidence(BaseModel):
    claim: str
    type: str = Field(description="source, test, symbol or run")
    ref: str = Field(
        description="file:line for source and test, the function name for symbol, the recording ID for run"
    )


class Alternative(BaseModel):
    category: str
    why_less_likely: str = ""


class Finding(BaseModel):
    category: str
    confidence: str = Field(description="high, medium or low")
    summary: str
    controlling_condition: Condition | None = None
    evidence: list[Evidence] = []
    alternatives: list[Alternative] = []
    missing_evidence: list[str] = []
    next_step: str = ""


class Answer(BaseModel):
    finding: Finding


TRIAGE = Agent(
    name="triage",
    description="Explains one coverage gap",
    skill="triage-agent",
    tools=(
        Tool(
            "get_gap",
            "Your gap: lines, function, image, cores, source, the recordings it is based on, the allowed "
            "categories, and whether the UfsTester source is available.",
        ),
        Tool(
            "get_nearest_hit",
            "The closest lines before and after the gap that ran. "
            "If nothing of the function ran: its callers and what holds its address.",
        ),
        *CODE_TOOLS,
        Tool(
            "record_finding",
            "Checks and saves the answer. If it returns errors, correct them and call it again.",
            Answer,
        ),
    ),
    final="record_finding",
    calls=40,
    steps=50,
    title="Coverage harness gap",
    message="Explain your gap. Start with get_gap, use only its allowed_categories, and finish with record_finding.",
)


def _flat(text: str) -> str:
    return "".join(text.split())


class Session(CodeTools):
    def __init__(
        self,
        store: Store,
        coverage: Coverage,
        code: Callable[[dict, str, Merged | None], Codebase],
        project: dict,
        view: str,
        axf: str,
        gap: str,
        about: dict,
        changed: Callable[[], None],
    ):
        """code: opens the code of a project for an image, with some coverage.
        about: model and skill, kept with the finding. changed: is told when the finding was saved."""
        found = coverage.gap(project["id"], view, axf, gap)
        if not found:
            raise ToolError("This gap does not exist any more")
        self._merged: Merged = found[0]
        self.gap: gaps.Gap = found[1]
        self._store, self._coverage = store, coverage
        self._project, self._axf, self._about = project, axf, about
        self._settings = Settings(**project["settings"])
        self._image = self._settings.image(view)
        super().__init__(code(project, self._image, self._merged))
        self._has_tests = self._code.has("tester")
        self.saved: int | None = None
        self._changed = changed

    # The tools of TRIAGE. The rest is in CodeTools.

    def get_gap(self) -> dict:
        g, file = self.gap, self._code.locate(self.gap.file)
        return {
            "function": g.function,
            "module": g.module,
            "image": self._image,
            "cores": list(self._merged.cores),
            "allowed_categories": self._settings.triage.allowed,
            "file": file,
            "first": g.lines[0],
            "last": g.lines[-1],
            "lines_with_code": len(g.lines),
            "whole_function": g.whole,
            "address_of_function": f"0x{g.entry:X}",
            "source": self._code.span(file, g.lines[0], min(g.lines[-1], g.lines[0] + MAX_SPAN - 1))
            if file
            else "The source file was not found",
            "recordings": [{k: r[k] for k in ("id", "name", "core", "complete")} for r in self._merged.runs],
            "tester_source": self._has_tests,
        }

    def get_nearest_hit(self) -> dict:
        m, g = self._merged, self.gap
        if not g.whole:
            own = [
                k
                for k in m.modules[g.module][g.function, g.entry]
                if k[3] == g.file and m.state[k] in ("hit", "partial")
            ]
            before, after = [k for k in own if k[4] < g.lines[0]], [k for k in own if k[4] > g.lines[-1]]
            found = {}
            for name, keys, pick in (("before", before, max), ("after", after, min)):
                key = pick(keys, key=lambda k: k[4]) if keys else None
                found[name] = key and {
                    "line": key[4],
                    "state": MARKS[m.state[key]],
                    "recordings": self._code.recordings([key]),
                }
            return {"inside_function": True, "file": self._code.locate(g.file)} | found
        found = self._ask("function", name=g.function, file=self._code.locate(g.file) or "", line=g.lines[0])
        keep = ("callers", "referenced_by", "selected_by", "more", "note", "in_axf", "choose")
        return {
            "inside_function": False,
            "advice": "Nothing of this function ran. Follow its callers with function() until one ran. "
            "No caller is no proof that nothing calls it.",
        } | {k: found[k] for k in keep if k in found}

    def record_finding(self, finding: dict) -> dict:
        if self.saved:
            raise ToolError("The finding for this gap is already saved")
        errors = self._errors(finding)
        if errors:
            return {"saved": False, "errors": errors}
        category, confidence = finding["category"], finding["confidence"]
        review = (
            confidence != "high"
            or category in gaps.ALWAYS_REVIEW
            or (category == gaps.FALLBACK and not self._has_tests)
        )
        detail = {
            k: finding[k]
            for k in ("controlling_condition", "evidence", "alternatives", "missing_evidence", "next_step")
            if finding.get(k)
        }
        self.saved = self._store.add_finding(
            self._project["id"],
            self._axf,
            self.gap.id,
            category,
            finding["summary"].strip(),
            "agent",
            confidence,
            review,
            detail | self._about | {"recordings": [r["id"] for r in self._merged.runs]},
        )
        self._changed()
        return {"saved": True, "needs_review": review}

    # Checks

    def _errors(self, f: dict) -> list[str]:
        if not isinstance(f, dict):
            return ["finding must be an object"]
        errors = []
        if f.get("category") not in self._settings.triage.allowed:
            errors.append(f"category must be one of {', '.join(self._settings.triage.allowed)}")
        if f.get("confidence") not in gaps.CONFIDENCE:
            errors.append("confidence must be high, medium or low")
        if not isinstance(f.get("summary"), str) or not f["summary"].strip():
            errors.append("summary is empty")
        condition = f.get("controlling_condition")
        if condition:
            errors += self._condition_errors(condition)
        elif f.get("category") not in gaps.NO_CONDITION and f.get("confidence") != "low":
            errors.append(
                "controlling_condition is missing. Cite the condition that controls entry to the gap"
            )
        if f.get("confidence") == "low" and not any(str(m).strip() for m in f.get("missing_evidence") or ()):
            errors.append("missing_evidence is empty. With low confidence, say what could not be shown")
        evidence = f.get("evidence")
        if not isinstance(evidence, list) or not all(isinstance(e, dict) for e in evidence):
            evidence = []
        if not any(e.get("type") == "source" for e in evidence):
            errors.append("evidence needs at least one entry of type source")
        for n, e in enumerate(evidence, 1):
            if problem := self._evidence_error(e):
                errors.append(f"evidence {n}: {problem}")
        alternatives = f.get("alternatives") or []
        if not isinstance(alternatives, list) or not all(
            isinstance(a, dict) and a.get("category") in gaps.CATEGORIES for a in alternatives
        ):
            errors.append("alternatives must be a list, each with a category from the same list")
        return errors

    def _condition_errors(self, condition) -> list[str]:
        try:
            line, text = int(condition["line"]), _flat(str(condition["text"]))
            lines = self._code.lines(str(condition["file"]))
        except (KeyError, TypeError, ValueError):
            return ["controlling_condition needs file, line and text"]
        except CodeError as e:
            return [f"controlling_condition: {e}"]
        if (
            not text
            or not 1 <= line <= len(lines)
            or text not in _flat("".join(lines[line - 1 : line + 9]))
            or not _flat(lines[line - 1])
        ):
            return [f"controlling_condition: the text is not at line {line} of {condition['file']}"]
        return []

    def _evidence_error(self, e: dict) -> str:
        kind, ref = e.get("type"), str(e.get("ref", "")).strip()
        if not str(e.get("claim", "")).strip():
            return "claim is empty"
        if kind in ("source", "test"):
            file, _, line = ref.rpartition(":")
            if not file or not line.isdigit():
                return "ref must be file:line"
            try:
                lines = self._code.lines(file, "tester" if kind == "test" else "firmware")
            except CodeError as error:
                return str(error)
            return (
                ""
                if 1 <= int(line) <= len(lines) and lines[int(line) - 1].strip()
                else f"{file} has no code at line {line}"
            )
        if kind == "symbol":
            return "" if self._code.knows(ref) else f"there is no function {ref}"
        if kind == "run":
            return "" if ref in {str(r["id"]) for r in self._merged.runs} else f"there is no recording {ref}"
        return f"type must be one of {', '.join(EVIDENCE)}"


class Triage:
    """Opens the gaps of all projects."""

    def __init__(
        self,
        store: Store,
        coverage: Coverage,
        code: Callable[[dict, str, Merged | None], Codebase],
        changed: Callable[[], None] = lambda: None,
    ):
        self._store, self._coverage, self._code, self._changed = store, coverage, code, changed

    def gap(self, project: dict, view: str, axf: str, gap: str, about: dict) -> Session:
        """What the tools of one session work on."""
        return Session(
            self._store,
            self._coverage,
            self._code,
            project,
            view,
            axf,
            gap,
            about,
            self._changed,
        )
