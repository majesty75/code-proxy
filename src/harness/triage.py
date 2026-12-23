"""The triage agent and its tools.

A session belongs to one gap of one project, so the agent cannot reach anything else. Source is
only read below the project's folders. The agent's finding is checked here before it is saved:
every file, line, symbol and recording it names must exist.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import gaps, sources
from .agents import Agent, Tool, ToolError
from .configuration import Settings
from .coverage import Coverage, Merged, find_source
from .store import Store

MAX_SPAN = 200  # Lines per call.
MAX_HIT_LINES = 40  # Of each search result.
EVIDENCE = ("source", "test", "symbol", "run")
MARKS = {"hit": "ran", "partial": "partly", "missed": "missed", "unknown": "unknown"}


class SourceSpan(BaseModel):
    file: str
    first: int
    last: int
    code: Literal["firmware", "tester"] = "firmware"


class Text(BaseModel):
    text: str


class Symbol(BaseModel):
    symbol: str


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
            "If nothing of the function ran: the functions that contain its name.",
        ),
        Tool(
            "get_source_span",
            "Source with line numbers, up to 200 lines. Each line of code says ran, partly, missed or unknown.",
            SourceSpan,
        ),
        Tool(
            "search_source",
            "Ranked functions and declarations of the firmware source. "
            "Matches names, parts of names and words in comments.",
            Text,
        ),
        Tool("search_tests", "The same search in the UfsTester source.", Text),
        Tool("find_runs_hitting", "Recordings that reached a function, with their command lines.", Symbol),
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


class Session:
    def __init__(
        self,
        store: Store,
        coverage: Coverage,
        index: Callable[[str], Path | None],
        project: dict,
        view: str,
        axf: str,
        gap: str,
        about: dict,
        changed: Callable[[], None],
    ):
        """index: path of the search index, for the prefix of a source folder.
        about: model and skill, kept with the finding. changed: is told when the finding was saved."""
        found = coverage.gap(project["id"], view, axf, gap)
        if not found:
            raise ToolError("This gap does not exist any more")
        self._merged: Merged = found[0]
        self.gap: gaps.Gap = found[1]
        self._store, self._index, self._project, self._view, self._axf, self._about = (
            store,
            index,
            project,
            view,
            axf,
            about,
        )
        self._settings = Settings(**project["settings"])
        self._roots = {"firmware": project["source_root"], "tester": project["tester_root"]}
        self.saved: int | None = None
        self._changed = changed

    # Source

    def _file(self, file: str, code: str) -> Path:
        root = self._roots.get(code)
        if not root:
            raise ToolError(
                "This project has no UfsTester source"
                if code == "tester"
                else 'code must be "firmware" or "tester"'
            )
        path = Path(root, str(file).replace("\\", "/")).resolve()
        if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
            raise ToolError(f"{file} is not a file of the {code} source. Use a path as the search returns it")
        return path

    @staticmethod
    def _lines(path: Path) -> list[str]:
        return sources.decode(path.read_bytes()).replace("\r\n", "\n").removesuffix("\n").split("\n")

    def _built(self, path: Path) -> set[str]:
        """What the export calls this file."""
        same_name = {
            key[3] for key in self._merged.lines if key[3].rsplit("/", 1)[-1].lower() == path.name.lower()
        }
        root = Path(self._roots["firmware"])
        return {file for file in same_name if (found := find_source(root, file)) and found.resolve() == path}

    def _span(self, path: Path, first: int, last: int, code: str) -> str:
        states: dict[int, str] = {}
        if code == "firmware":
            built, rank = self._built(path), list(MARKS)
            for (
                key,
                state,
            ) in self._merged.state.items():  # A line can be in several functions. The best result counts.
                if key[3] in built and first <= key[4] <= last:
                    states[key[4]] = min(states.get(key[4], state), state, key=rank.index)
        text = self._lines(path)
        return "\n".join(
            f"{n:>6} {MARKS.get(states.get(n, ''), ''):<7} {text[n - 1]}"
            for n in range(first, min(last, len(text)) + 1)
        )

    def _own_file(self) -> str | None:
        root = Path(self._roots["firmware"])
        path = find_source(root, self.gap.file)
        return path.resolve().relative_to(root.resolve()).as_posix() if path else None

    def _search(self, text: str, prefix: str) -> dict:
        index = self._index(prefix)
        if not index:
            raise ToolError(
                "This project has no UfsTester source, so it is unknown which tests exist"
                if prefix
                else "The source is not indexed yet"
            )
        hits = []
        for hit in sources.search(index, str(text), 6):
            lines = hit["text"].split("\n")
            hits.append(hit | {"text": "\n".join(lines[:MAX_HIT_LINES]), "cut": len(lines) > MAX_HIT_LINES})
        return {"results": hits}

    # Coverage

    def _recordings(self, keys: list[tuple]) -> list[dict]:
        """Which recordings reached one of these lines."""
        m = self._merged
        ran = {run for key in keys for run in m.reached[key]}
        return [{k: r[k] for k in ("id", "name", "core", "complete")} for r in m.runs if r["id"] in ran]

    def _functions(self, name: str, file: str = "") -> list[list[tuple]]:
        """Lines of every function with this name, as written in the export or without class and arguments."""
        return [
            keys
            for functions in self._merged.modules.values()
            for (function, _), keys in functions.items()
            if name in (function, sources.base_name(function))
            and (not file or any(k[3].rsplit("/", 1)[-1].lower() == file for k in keys))
        ]

    def _ran(self, functions: list[list[tuple]]) -> str:
        states = {self._merged.state[key] for keys in functions for key in keys}
        return (
            "not in the AXF"
            if not states
            else "ran"
            if states & {"hit", "partial"}
            else "unknown"
            if "unknown" in states
            else "missed"
        )

    # The tools of TRIAGE.

    def get_gap(self) -> dict:
        g, file = self.gap, self._own_file()
        return {
            "function": g.function,
            "module": g.module,
            "image": self._settings.image(self._view),
            "cores": list(self._merged.cores),
            "allowed_categories": self._settings.triage.allowed,
            "file": file,
            "first": g.lines[0],
            "last": g.lines[-1],
            "lines_with_code": len(g.lines),
            "whole_function": g.whole,
            "address_of_function": f"0x{g.entry:X}",
            "source": self._span(
                self._file(file, "firmware"),
                g.lines[0],
                min(g.lines[-1], g.lines[0] + MAX_SPAN - 1),
                "firmware",
            )
            if file
            else "The source file was not found",
            "recordings": [{k: r[k] for k in ("id", "name", "core", "complete")} for r in self._merged.runs],
            "tester_source": self._index("tester_") is not None,
        }

    def get_source_span(self, file: str, first: int, last: int, code: str = "firmware") -> dict:
        path = self._file(file, code)
        if not 1 <= first <= last:
            raise ToolError("first must be at least 1 and not after last")
        end = min(last, first + MAX_SPAN - 1)
        text = self._span(path, first, end, code)
        if not text:
            raise ToolError(f"{file} has only {len(self._lines(path))} lines")
        return {"file": file, "source": text, "cut": end < last}

    def search_source(self, text: str) -> dict:
        return self._search(text, "")

    def search_tests(self, text: str) -> dict:
        return self._search(text, "tester_")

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
                    "recordings": self._recordings([key]),
                }
            return {"inside_function": True, "file": self._own_file()} | found
        name, index = sources.base_name(g.function), self._index("")
        callers = []
        for user in sources.users(index, name) if index and re.fullmatch(r"\w+", name) else ():
            functions = self._functions(
                sources.base_name(user["name"]), user["file"].rsplit("/", 1)[-1].lower()
            )
            at = [
                user["first"] + n
                for n, line in enumerate(user["text"].split("\n"))
                if re.search(rf"\b{re.escape(name)}\b", line)
            ]
            callers.append(
                {
                    "function": user["name"],
                    "file": user["file"],
                    "lines": at,
                    "state": self._ran(functions),
                    "recordings": self._recordings([k for keys in functions for k in keys]),
                }
            )
        callers.sort(key=lambda c: c["state"] != "ran")
        return {
            "inside_function": False,
            "possible_callers": callers[:20],
            "more": max(0, len(callers) - 20),
            "note": "Nothing of this function ran. These functions contain its name. That can be a call, a table entry or a comment, so read the lines. "
            "An empty list is no proof that nothing calls it.",
        }

    def find_runs_hitting(self, symbol: str) -> dict:
        functions = self._functions(str(symbol))
        if not functions:
            raise ToolError(f"The AXF has no function {symbol}")
        return {
            "state": self._ran(functions),
            "recordings": self._recordings([k for keys in functions for k in keys]),
        }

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
            or (category == "HOST_TEST_GAP" and not self._index("tester_"))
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
        elif f.get("category") not in ("UNKNOWN", "DEAD_CODE_CANDIDATE"):
            errors.append(
                "controlling_condition is missing. Cite the condition that controls entry to the gap"
            )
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
            isinstance(a, dict) and a.get("category") in gaps.CHOSEN for a in alternatives
        ):
            errors.append("alternatives must be a list, each with a category from the same list")
        return errors

    def _condition_errors(self, condition) -> list[str]:
        try:
            line, text = int(condition["line"]), _flat(str(condition["text"]))
            lines = self._lines(self._file(condition["file"], "firmware"))
        except (KeyError, TypeError, ValueError):
            return ["controlling_condition needs file, line and text"]
        except ToolError as e:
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
                lines = self._lines(self._file(file, "tester" if kind == "test" else "firmware"))
            except ToolError as error:
                return str(error)
            return (
                ""
                if 1 <= int(line) <= len(lines) and lines[int(line) - 1].strip()
                else f"{file} has no code at line {line}"
            )
        if kind == "symbol":
            index = self._index("")
            return (
                ""
                if ref and (self._functions(ref) or (index and sources.defined(index, ref)))
                else f"there is no function {ref}"
            )
        if kind == "run":
            return "" if ref in {str(r["id"]) for r in self._merged.runs} else f"there is no recording {ref}"
        return f"type must be one of {', '.join(EVIDENCE)}"


class Triage:
    """Opens the gaps of all projects."""

    def __init__(
        self,
        store: Store,
        coverage: Coverage,
        index: Callable[[int, str], Path | None],
        changed: Callable[[], None] = lambda: None,
    ):
        self._store, self._coverage, self._index, self._changed = store, coverage, index, changed

    def gap(self, project: dict, view: str, axf: str, gap: str, about: dict) -> Session:
        """What the tools of one session work on."""
        return Session(
            self._store,
            self._coverage,
            lambda prefix: self._index(project["id"], prefix),
            project,
            view,
            axf,
            gap,
            about,
            self._changed,
        )
