"""Which gaps are worth a model, calculated without one.

One test reaches a small part of the firmware, so most gaps say nothing new: a function did not run
because nothing that calls it ran either. Explaining the place where the calls stop explains the rest.
A gap is viable when code next to it ran: another line of its function, or a place that leads into it.
"""

import threading
from collections import Counter
from collections.abc import Callable
from fnmatch import fnmatchcase
from typing import NamedTuple

from .codebase import Codebase
from .configuration import Settings, TriageSettings
from .coverage import Coverage, Merged
from .gaps import Gap
from .store import Store

RANK = {"high": 0, "": 1, "low": 2}
# Why a gap is left out. ui/src/lib/causes.ts has the words.
FOLLOWS, NO_WAY, NO_MAP = "follows", "no_way", "no_map"
NO_SOURCE, SKIPPED, SMALL = "no_source", "skipped", "small"
ELSEWHERE = "elsewhere"  # Viable, but not next to what the chosen run executed.
KEPT = 6


class Place(NamedTuple):
    left_out: str  # Empty for a viable gap.
    near: frozenset[int]  # The recordings that ran the code next to it.
    area: str = ""  # high or low, when the project says how much this place matters.


def within(patterns: list[str], file: str) -> bool:
    """A pattern names a file or folder, at any depth. * stands for any text."""
    file = "/" + file.replace("\\", "/").lower()
    wanted = [p.strip().replace("\\", "/").strip("/").lower() for p in patterns]
    return any(fnmatchcase(file, f"*/{p}") or fnmatchcase(file, f"*/{p}/*") for p in wanted if p)


def judge(merged: Merged, code: Codebase, policy: TriageSettings) -> dict[str, Place]:
    """A place for every gap of a view."""
    areas = {
        file: _area(code.locate(file) or file, policy) for file in {g.file for g in merged.gaps.values()}
    }
    return {
        gap.id: _judge(gap, merged, code, policy)._replace(area=areas[gap.file])
        for gap in merged.gaps.values()
    }


def _area(file: str, policy: TriageSettings) -> str:
    return next((a.level for a in policy.areas if within([a.place], file)), "")


def _judge(gap: Gap, merged: Merged, code: Codebase, policy: TriageSettings) -> Place:
    nobody: frozenset[int] = frozenset()
    file = code.locate(gap.file)
    if not file:
        return Place(NO_SOURCE, nobody)
    if within(policy.skip, file):
        return Place(SKIPPED, nobody)
    if len(gap.lines) < policy.smallest:
        return Place(SMALL, nobody)
    own = gap.module, gap.function, gap.entry
    if not gap.whole:
        keys = merged.modules[gap.module][own[1:]]
        return Place("", frozenset(run for key in keys for run in merged.reached[key]))
    if not code.has_map:
        return Place(NO_MAP, nobody)
    ways = code.ways_in.get(own)
    if not ways:
        return Place(NO_WAY, nobody)
    near = frozenset(run for key in ways.places for run in merged.reached[key])
    return Place("" if near or ways.open else FOLLOWS, near)


class Scope:
    def __init__(
        self,
        store: Store,
        coverage: Coverage,
        code: Callable[[dict, str, Merged | None], Codebase],
    ):
        """code: opens the code of a project for an image, with some coverage."""
        self._store, self._coverage, self._code = store, coverage, code
        self._lock = threading.Lock()
        self._known: dict[tuple, tuple] = {}

    def places(self, project: dict, view: str, axf: str) -> dict[str, Place]:
        merged = self._coverage.merged(project["id"], view, axf)
        if not merged:
            return {}
        settings = Settings(**project["settings"])
        rules = [r["id"] for r in self._store.rules(project["id"]) if r["state"] == "confirmed"]
        policy = settings.triage
        # The answer only changes with one of these.
        state = (
            project["source_root"],
            project["axfs"],
            project["prepared"],
            rules,
            policy.skip,
            policy.areas,
            policy.smallest,
        )
        key = project["id"], view
        with self._lock:
            known = self._known.get(key)
            if known and known[0] is merged and known[1] == state:
                return known[2]
            found = judge(merged, self._code(project, settings.image(view), merged), policy)
            self._known.pop(key, None)
            while len(self._known) >= KEPT:
                self._known.pop(next(iter(self._known)))
            self._known[key] = merged, state, found
            return found

    def gaps(self, project: dict, view: str, axf: str, run_id: int | None = None) -> list[dict]:
        """All gaps with what leaves them out, the ones to explain first at the top: those in important areas.
        run_id: a gap is then only viable next to code that this run executed."""
        places = self.places(project, view, axf)
        own = set(self._store.coverage_of_run(run_id)) if run_id else set()
        found = []
        for gap in self._coverage.gap_list(project["id"], view, axf):
            # A recording can be added between the two questions.
            place = places.get(gap["id"], Place(NO_WAY, frozenset()))
            far = run_id and not place.left_out and not own & place.near
            found.append(gap | {"left_out": ELSEWHERE if far else place.left_out, "area": place.area})
        return sorted(found, key=lambda g: RANK[g["area"]])

    def rejected(self, project_id: int, axf: str) -> set[str]:
        """Gaps whose answer a person rejected. They are only asked again on request."""
        return {
            f["gap"]
            for f in self._store.findings(project_id, axf)
            if f["author"] == "agent" and f["review"] == "rejected"
        }

    def work(self, project: dict, view: str, axf: str, run_id: int | None = None) -> list[dict]:
        """The gaps that the triage agent explains when nobody chooses any."""
        rejected = self.rejected(project["id"], axf)
        return [
            gap
            for gap in self.gaps(project, view, axf, run_id)
            if not gap["left_out"] and not gap["finding"] and gap["id"] not in rejected
        ]

    def figures(self, project: dict, view: str, axf: str, run_id: int | None = None) -> dict:
        """total = explained + rejected + viable + everything in left_out."""
        rejected = self.rejected(project["id"], axf)
        found = self.gaps(project, view, axf, run_id)
        left = [g for g in found if not g["finding"]]
        waiting = [g for g in left if g["id"] not in rejected]
        return {
            "total": len(found),
            "explained": len(found) - len(left),
            "rejected": len(left) - len(waiting),
            "viable": sum(not g["left_out"] for g in waiting),
            "left_out": Counter(g["left_out"] for g in waiting if g["left_out"]),
        }
