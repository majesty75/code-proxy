"""Puts the recordings of some cores together and gives every line one state."""

from collections import Counter, defaultdict

from .. import gaps
from .blocks import FULL, NO_STATE, Block, Result, join, unpack

STATES = ("hit", "partial", "missed", "unknown")


def _counts(states) -> dict:
    found = dict.fromkeys(STATES, 0)
    for state in states:
        found[state] += 1
    return found


class Merged:
    """The recordings of some cores put together. Blocks and lines are referred to by position."""

    def __init__(
        self, blocks: list[Block], runs: list[dict], cores: tuple[str, ...], shared: list[tuple[int, int]]
    ):
        self.blocks = blocks
        # Overlays share addresses. Until TRACE32 is known to tell them apart, neither a hit nor a miss there counts.
        self.unsure = [any(low <= b.start < high for low, high in shared) for b in blocks]
        self.cores = {
            core: "complete"
            if any(r["complete"] for r in runs if r["core"] == core)
            else "partial"
            if any(r["core"] == core for r in runs)
            else "none"
            for core in cores
        }
        self.lines: dict[tuple, list[int]] = defaultdict(list)
        for i, b in enumerate(blocks):
            self.lines[b.module, b.function, b.entry, b.file, b.line].append(i)
        self.best = [Result()] * len(blocks)
        ran_in: list[list[int]] = [[] for _ in blocks]
        self.runs = []
        seen: set[tuple] = set()
        for run in runs:
            results = unpack(run["results"])
            ran = [i for i, r in enumerate(results) if r.ran]
            for i, r in enumerate(results):
                if r.state == NO_STATE:
                    self.best[i] = join(self.best[i], r, blocks[i].branches)
            ways, better = 0, False
            for i in ran:
                before = self.best[i]
                self.best[i] = join(before, results[i], blocks[i].branches)
                ran_in[i].append(run["id"])
                if not self.unsure[i] and self.best[i] != before:
                    better = True
                    ways += self.best[i].ways - before.ways
            hits = {
                (b.module, b.function, b.entry, b.file, b.line)
                for i in ran
                if not self.unsure[i]
                for b in (blocks[i],)
            }
            self.runs.append(
                {k: v for k, v in run.items() if k != "results"}
                | {"hits": len(hits), "new": len(hits - seen), "new_ways": ways, "adds": better, "only": 0}
            )
            seen |= hits
        no_state = {i for i, r in enumerate(self.best) if r.state == NO_STATE}
        # Recordings that reached a line.
        self.reached = {
            key: {run for i in found if not self.unsure[i] for run in ran_in[i]}
            for key, found in self.lines.items()
        }
        alone = Counter(next(iter(ids)) for ids in self.reached.values() if len(ids) == 1)
        for run in self.runs:
            run["only"] = alone[run["id"]]
        proven = all(state == "complete" for state in self.cores.values())
        self.state: dict[tuple, str] = {}
        self.why: dict[tuple, str] = {}
        self.modules: dict[str, dict[tuple[str, int], list[tuple]]] = defaultdict(lambda: defaultdict(list))
        for key, found in self.lines.items():
            sure = [self.best[i].state for i in found if not self.unsure[i] and i not in no_state]
            if any(sure):
                self.state[key] = "hit" if len(sure) == len(found) and min(sure) == FULL else "partial"
            elif len(sure) < len(found):
                overlay = any(self.unsure[i] for i in found)
                self.state[key], self.why[key] = "unknown", "overlay" if overlay else "no_state"
            elif proven:
                self.state[key] = "missed"
            else:
                self.state[key], self.why[key] = "unknown", "recording"
            self.modules[key[0]][key[1:3]].append(key)
        found = [
            gap
            for functions in self.modules.values()
            for keys in functions.values()
            for gap in gaps.find(keys, self.state)
        ]
        self.gaps = {gap.id: gap for gap in sorted(found, key=gaps.order)}
        self.gap_of = {
            (gap.module, gap.function, gap.entry, gap.file, line): gap.id
            for gap in found
            for line in gap.lines
        }
        # Why a line is unknown for lack of a complete recording.
        self.unproven = gaps.NOT_RECORDED if "none" in self.cores.values() else gaps.UNRELIABLE

    def cause(self, key: tuple, findings: dict[str, dict]) -> str:
        """The category of a line that did not run. Empty for one that did."""
        if self.state[key] == "missed":
            finding = findings.get(self.gap_of[key])
            return finding["category"] if finding else gaps.OPEN
        causes = {"overlay": gaps.OVERLAY, "recording": self.unproven, "no_state": gaps.UNRELIABLE}
        return causes.get(self.why.get(key, ""), "")

    def numbers(self, keys: list[tuple], findings: dict[str, dict]) -> dict:
        """Lines per state and per cause, and how many ways of the conditional branches were seen."""
        found = [i for key in keys for i in self.lines[key]]
        causes = Counter(cause for key in keys if (cause := self.cause(key, findings)))
        own = {self.gap_of[key] for key in keys if key in self.gap_of}
        return _counts(self.state[key] for key in keys) | {
            "causes": causes,
            "gaps": len(own),
            "open_gaps": len(own - findings.keys()),
            "to_review": sum(gaps.to_review(findings.get(gap)) for gap in own),
            "ways": 2 * sum(self.blocks[i].branches for i in found),
            "ways_seen": sum(self.best[i].ways for i in found if not self.unsure[i]),
        }

    def gap(self, key: tuple) -> str:
        """What is missing on a line, in words. Empty when nothing is."""
        if self.why.get(key) == "overlay":
            return "Unknown: shares addresses with another overlay"
        if self.why.get(key) == "no_state":
            return "Unknown: TRACE32 does not say whether it ran"
        if self.why.get(key) == "recording":
            return "Did not run, but there is no complete recording yet"
        if self.state[key] == "missed":
            return "Never ran"
        found = [i for i in self.lines[key] if not self.unsure[i]]
        said = []
        if self.state[key] == "partial":
            size, done = sum(self.blocks[i].bytes for i in found), sum(self.best[i].bytes_ok for i in found)
            said.append(f"Ran partly: {done} of {size} bytes" if size else "Ran partly")
        branches = sum(self.blocks[i].branches for i in found)
        both, taken, not_taken = (sum(self.best[i][n] for i in found) for n in (2, 3, 4))
        if branches == 1 and taken + not_taken:
            said.append("Branch was always taken" if taken else "Branch was never taken")
        elif branches - both:
            said.append(f"{branches - both} of {branches} branches did not go both ways")
        return ". ".join(said)
