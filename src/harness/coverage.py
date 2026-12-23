"""The coverage store: reads TRACE32 exports and merges them per AXF file.

A block is one <line> entry of the export: an address range that belongs to one source line.
TRACE32 lists every block of the program, also those that never ran, so the first export of
an AXF defines what there is to cover.

Lines are counted per function, as TRACE32 does: a header line that is compiled into two
functions counts in both. So lines add up to functions, functions to modules, modules to the
total. Every line has exactly one state: hit, partial, missed or unknown. "missed" needs proof:
a complete recording on every core in view. Without it the line is unknown.
"""

import gzip
import hashlib
import logging
import re
import shutil
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zlib
from array import array
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from elftools.elf.elffile import ELFFile

from . import axf
from .sources import decode
from .store import Store

log = logging.getLogger(__name__)

IMAGE_OF_CORE = {"H0": "H", "H1": "H", "F": "F", "M": "M"}
# What the user can look at: each core, and H for both cores that run the H image.
VIEWS = {"H0": ("H0",), "H1": ("H1",), "H": ("H0", "H1"), "F": ("F",), "M": ("M",)}
NEVER, PARTIAL, FULL = 0, 1, 2
# Tags of an address range with the object code metric, from app_code_coverage.pdf. The "exec" tags
# mean that every instruction ran, and that a conditional branch went only one way.
TAGS = {"never": NEVER, "partial": PARTIAL, "ok": FULL, "condexec": FULL, "onlyexec": FULL, "notexec": FULL,
        "taken": FULL, "nottaken": FULL}
STATES = ("hit", "partial", "missed", "unknown")
MIN_MATCH = 0.9  # Share of functions in an export that must start where the AXF has one.


MAX_JUMP = 60  # Longer stretches without code split the shown source of a function.


class CoverageError(Exception):
    """The message is shown to the user."""


class Block(NamedTuple):
    start: int
    end: int
    overlay: str
    file: str
    line: int
    module: str
    function: str
    entry: int  # Address of the function.
    bytes: int
    branches: int


class Result(NamedTuple):
    """What one recording, or several together, did with a block."""

    state: int = NEVER
    bytes_ok: int = 0
    both: int = 0  # Conditional branches that went both ways,
    taken: int = 0  # only one way,
    not_taken: int = 0  # or only the other.

    @property
    def ways(self) -> int:
        return 2 * self.both + self.taken + self.not_taken


def join(a: Result, b: Result, branches: int) -> Result:
    if not b.state or a == b:
        return a
    if not a.state:
        return b
    if branches == 1:
        taken, not_taken = a.both or a.taken or b.both or b.taken, a.both or a.not_taken or b.both or b.not_taken
        both = int(bool(taken and not_taken))
        ways = (both, int(bool(taken)) - both, int(bool(not_taken)) - both)
    else:  # The export does not say which branch went which way, so this is the least that is certain.
        ways = max(a, b, key=lambda r: r.ways)[2:]
    return Result(max(a.state, b.state), max(a.bytes_ok, b.bytes_ok), *ways)


def pack(results: list[Result]) -> bytes:
    flat = array("I", (n for r in results for n in r))
    if sys.byteorder == "big":
        flat.byteswap()
    return zlib.compress(flat.tobytes(), 1)


def unpack(data: bytes) -> list[Result]:
    flat = array("I", zlib.decompress(data))
    if sys.byteorder == "big":
        flat.byteswap()
    n = len(Result._fields)
    return list(map(Result._make, zip(*(flat[i::n] for i in range(n)))))


def _address(text: str) -> tuple[str, int]:
    """Overlay ID and address of P:0:10230 or P:10230."""
    m = re.fullmatch(r"[A-Z]+:(?:(?:0x)?(\w+):)?(?:0x)?([0-9A-Fa-f]+)", text)
    if not m:
        raise CoverageError(f"Unknown address in the export: {text}")
    return m[1] or "0", int(m[2], 16)


def read_export(path: Path) -> dict:
    """Programs in a COVerage.EXPORT.ListLine file, each with its functions and blocks."""
    programs: dict[str, dict] = {}
    info, waiting, skipped = None, [], 0
    parents: list[ET.Element] = []
    try:
        for event, node in ET.iterparse(path, events=("start", "end")):
            if event == "start":
                parents.append(node)
                if node.tag.startswith("COVerage.EXPORT."):
                    info = dict(node.attrib)
                    if node.tag != "COVerage.EXPORT.ListLine":
                        raise CoverageError(f"This is a {node.tag} file. Use COVerage.EXPORT.ListLine")
                    if info.get("metric") != "object":
                        raise CoverageError(f"This export uses the metric {info.get('metric')}. Use COVerage.Option.SourceMetric ObjectCode")
                continue
            parents.pop()
            if node.tag == "line":
                text = {c.tag: (c.text or "").strip() for c in node}
                span = re.search(r"\\(\d+)(?:--(\d+))?$", text.get("tree", ""))
                if not span or not text.get("srcpath"):
                    skipped += 1
                else:
                    tag = re.sub(r"[\s_-]", "", text.get("cov", "")).lower()
                    if tag not in TAGS:
                        raise CoverageError(f"Unknown coverage state in the export: {text.get('cov')!r}")
                    overlay, start = _address(text["addrFrom"])
                    # A range such as 1--339 also takes in the lines without code before 339.
                    waiting.append((start, _address(text["addrTo"])[1], overlay, text["srcpath"].replace("\\", "/"),
                                    int(span[2] or span[1]), Result(
                                        TAGS[tag], *(int(text.get(k) or 0) for k in ("bytesok", "ok", "taken", "nottaken"))
                                    ), int(text.get("bytes") or 0), int(text.get("never") or 0)))
                node.clear()
            elif node.tag in ("function", "module"):
                names = (node.findtext("tree") or "").strip().lstrip("\\").split("\\", 2)
                program = programs.setdefault(names[0], {"starts": set(), "blocks": {}})
                function, entry = names[2] if len(names) > 2 else "", 0
                if node.tag == "function" and waiting:
                    entry = _address(node.findtext("addrFrom").strip())[1]
                    program["starts"].add(entry)
                for start, end, overlay, file, line, result, size, never in waiting:
                    branches = result.both + result.taken + result.not_taken + never
                    block = Block(start, end, overlay, file, line, names[1] if len(names) > 1 else "", function, entry, size, branches)
                    program["blocks"][block] = join(program["blocks"].get(block, Result()), result, branches)
                waiting = []
                # Finished children would otherwise keep the whole file in memory.
                node.clear()
                if parents:
                    parents[-1].remove(node)
    except ET.ParseError as e:
        raise CoverageError(f"The export is incomplete or not XML: {e}") from e
    except (KeyError, AttributeError, ValueError) as e:
        raise CoverageError("The export has an entry without an address, or with an unreadable number") from e
    if info is None:
        raise CoverageError("This is not a TRACE32 coverage export")
    programs = {name: p for name, p in programs.items() if p["blocks"]}
    if not programs:
        raise CoverageError("The export lists no source lines. Were the symbols loaded in TRACE32?")
    return {"info": info, "programs": programs, "skipped": skipped}


def _function_starts(path: Path) -> set[int]:
    with path.open("rb") as f:
        symbols = ELFFile(f).get_section_by_name(".symtab")
        return {s["st_value"] & ~1 for s in (symbols.iter_symbols() if symbols else ()) if s["st_info"]["type"] == "STT_FUNC"}


def _choose(programs: dict[str, dict], axf_path: Path) -> str:
    """The program in the export that was built into this AXF. TRACE32 can have several loaded."""
    known = _function_starts(axf_path)
    match = {name: len(p["starts"] & known) / (len(p["starts"]) or 1) for name, p in programs.items()}
    # Two cores can use the same addresses, so the name decides between equal matches.
    best = max(match, key=lambda name: (name.lower() == axf_path.stem.lower(), match[name]) if match[name] >= MIN_MATCH else (False, match[name]))
    if match[best] < MIN_MATCH:
        raise CoverageError(
            f"This export does not belong to {axf_path.name}: only {match[best]:.0%} of the functions in {best} start where the AXF has one"
        )
    return best


def find_source(root: Path, built: str) -> Path | None:
    """The file below root that has the longest path ending in common with the build path."""
    parts = [p for p in PurePosixPath(built).parts if p not in ("/", "..", ".")]
    for i in range(len(parts)):
        path = root.joinpath(*parts[i:]) if ":" not in parts[i] else None
        if path and path.is_file() and path.resolve().is_relative_to(root.resolve()):
            # A bare name at the top says little when folders further down hold the same name.
            if i < len(parts) - 1:
                return path
    wanted = [p.lower() for p in parts]
    scores = defaultdict(list)
    for candidate in axf.index_sources(root).get(wanted[-1], ()) if wanted else ():
        n = 0
        while n < min(len(wanted), len(candidate)) and wanted[-1 - n] == candidate[-1 - n]:
            n += 1
        scores[n].append(candidate)
    best = scores[max(scores)] if scores else []
    return root.joinpath(*best[0]) if len(best) == 1 else None


def _counts(states) -> dict:
    found = dict.fromkeys(STATES, 0)
    for state in states:
        found[state] += 1
    return found


class Merged:
    """The recordings of some cores put together. Blocks and lines are referred to by position."""

    def __init__(self, blocks: list[Block], runs: list[dict], cores: tuple[str, ...], shared: list[tuple[int, int]]):
        self.blocks = blocks
        # Overlays share addresses. Until TRACE32 is known to tell them apart, neither a hit nor a miss there counts.
        self.unsure = [any(low <= b.start < high for low, high in shared) for b in blocks]
        self.cores = {core: "complete" if any(r["complete"] for r in runs if r["core"] == core)
                      else "partial" if any(r["core"] == core for r in runs) else "none" for core in cores}
        self.lines: dict[tuple, list[int]] = defaultdict(list)
        for i, b in enumerate(blocks):
            self.lines[b.module, b.function, b.entry, b.file, b.line].append(i)
        self.best = [Result()] * len(blocks)
        self.ran_in: list[list[int]] = [[] for _ in blocks]
        self.runs = []
        seen: set[tuple] = set()
        for run in runs:
            results = unpack(run["results"])
            ran = [i for i, r in enumerate(results) if r.state]
            for i in ran:
                self.best[i] = join(self.best[i], results[i], blocks[i].branches)
                self.ran_in[i].append(run["id"])
            hits = {(b.module, b.function, b.entry, b.file, b.line) for i in ran if not self.unsure[i] for b in (blocks[i],)}
            self.runs.append({k: v for k, v in run.items() if k != "results"} | {"hits": len(hits), "new": len(hits - seen)})
            seen |= hits
        proven = all(state == "complete" for state in self.cores.values())
        self.state: dict[tuple, str] = {}
        self.why: dict[tuple, str] = {}
        self.modules: dict[str, dict[tuple[str, int], list[tuple]]] = defaultdict(lambda: defaultdict(list))
        for key, found in self.lines.items():
            sure = [self.best[i].state for i in found if not self.unsure[i]]
            if any(sure):
                self.state[key] = "hit" if len(sure) == len(found) and min(sure) == FULL else "partial"
            elif len(sure) < len(found):
                self.state[key], self.why[key] = "unknown", "overlay"
            elif proven:
                self.state[key] = "missed"
            else:
                self.state[key], self.why[key] = "unknown", "recording"
            self.modules[key[0]][key[1:3]].append(key)

    def numbers(self, keys: list[tuple]) -> dict:
        """Lines per state, and how many ways of the conditional branches were seen."""
        found = [i for key in keys for i in self.lines[key]]
        return _counts(self.state[key] for key in keys) | {
            "ways": 2 * sum(self.blocks[i].branches for i in found),
            "ways_seen": sum(self.best[i].ways for i in found if not self.unsure[i]),
        }

    def gap(self, key: tuple) -> str:
        """What is missing on a line, in words. Empty when nothing is."""
        if self.why.get(key) == "overlay":
            return "Unknown: shares addresses with another overlay"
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


class Coverage:
    def __init__(self, store: Store, folder: Path):
        self._store, self._folder = store, folder / "coverage"
        self._lock = threading.Lock()
        self._merged: dict[tuple, Merged] = {}

    def add(self, project_id: int, export: Path, axf_path: Path, axf_sha: str, core: str, name: str, complete: bool, run_id: int | None = None) -> dict:
        """Imports one export. complete: the whole test was recorded without flow errors or FIFO overflow."""
        digest = hashlib.sha256()
        with export.open("rb") as f:
            while data := f.read(1 << 20):
                digest.update(data)
        sha = digest.hexdigest()
        if self._store.axf(axf_sha) is None:
            raise CoverageError("Wait until the harness has read the AXF file of this project")
        found = read_export(export)
        program = _choose(found["programs"], axf_path)
        blocks = found["programs"][program]["blocks"]
        layout = sorted(blocks)
        with self._lock:
            if any(r["sha256"] == sha and r["core"] == core for r in self._store.coverage_runs(project_id, axf_sha)):
                raise CoverageError(f"This export is already imported for core {core}")
            known = self._store.coverage_blocks(axf_sha)
            if known and known != layout:
                other = len(set(known) ^ set(layout))
                raise CoverageError(f"This export lists different code than the earlier ones for this AXF: {other:,} entries differ")
            self._folder.mkdir(parents=True, exist_ok=True)
            kept = self._folder / f"{sha}.xml.gz"
            if not kept.exists():
                part = kept.with_suffix(".part")
                with export.open("rb") as raw, gzip.open(part, "wb", 6) as out:
                    shutil.copyfileobj(raw, out)
                part.replace(kept)
            added = self._store.add_coverage(None if known else layout, {
                "project_id": project_id, "axf": axf_sha, "core": core, "name": name, "added": time.time(), "recorded": int(found["info"].get("ts") or 0) or None,
                "complete": complete, "sha256": sha, "run_id": run_id, "results": pack([blocks[b] for b in layout]),
            })
        ignored = sorted(set(found["programs"]) - {program})
        return {"id": added, "program": program, "ignored": ignored, "skipped": found["skipped"]}

    def remove(self, coverage_id: int) -> None:
        with self._lock:
            sha = self._store.remove_coverage(coverage_id)
            if sha:
                (self._folder / f"{sha}.xml.gz").unlink(missing_ok=True)

    def upgrade(self, owner: Callable[[str], tuple[int, Path] | None]) -> None:
        """Reads the kept exports again that an older version stored with less detail.
        owner: project and path of an AXF."""
        for old in self._store.old_measurements():
            kept, found = self._folder / f"{old['sha256']}.xml.gz", owner(old["axf"])
            if not found or not kept.exists():
                log.warning("Coverage %s cannot be read again, its AXF or export is gone", old["name"])
                continue
            with tempfile.TemporaryDirectory(dir=self._folder) as folder:
                export = Path(folder, "export.xml")
                with gzip.open(kept) as raw, export.open("wb") as out:
                    shutil.copyfileobj(raw, out)
                try:
                    self.add(found[0], export, found[1], old["axf"], old["core"], old["name"], bool(old["complete"]), old["run_id"])
                except CoverageError as e:
                    log.warning("Coverage %s could not be read again: %s", old["name"], e)
        self._store.drop_old_measurements()

    def _view(self, project_id: int, view: str, axf_sha: str) -> Merged | None:
        runs = [r for r in self._store.coverage_runs(project_id, axf_sha) if r["core"] in VIEWS[view]]
        if not runs:
            return None
        key = (axf_sha, view, *(r["id"] for r in runs))
        if key not in self._merged:
            shared = [(o["start"], o["end"]) for o in (self._store.axf(axf_sha) or {}).get("overlays", ())]
            full = [r for r in self._store.coverage_runs(project_id, axf_sha, results=True) if r["core"] in VIEWS[view]]
            merged = Merged([Block(*b) for b in self._store.coverage_blocks(axf_sha)], full, VIEWS[view], shared)
            while len(self._merged) >= len(VIEWS):
                self._merged.pop(next(iter(self._merged)), None)
            self._merged[key] = merged
            return merged
        return self._merged[key]

    def summary(self, project_id: int, view: str, axf_sha: str) -> dict | None:
        m = self._view(project_id, view, axf_sha)
        if not m:
            return None
        why = list(m.why.values())
        return m.numbers(list(m.lines)) | {
            "cores": m.cores, "why": {"overlay": why.count("overlay"), "recording": why.count("recording")}, "runs": m.runs[::-1],
        }

    def modules(self, project_id: int, view: str, axf_sha: str, query: str = "") -> list[dict]:
        """query: part of a module or function name."""
        m, query = self._view(project_id, view, axf_sha), query.strip().lower()
        return [
            {"name": name, "functions": len(functions)} | m.numbers([key for keys in functions.values() for key in keys])
            for name, functions in sorted(m.modules.items() if m else ())
            if query in name.lower() or any(query in f.lower() for f, _ in functions)
        ]

    def functions(self, project_id: int, view: str, axf_sha: str, module: str, query: str = "") -> list[dict]:
        m, query = self._view(project_id, view, axf_sha), query.strip().lower()
        if query in module.lower():
            query = ""
        found = m.modules.get(module, {}) if m else {}
        return [{"name": name, "entry": entry} | m.numbers(keys) for (name, entry), keys in sorted(found.items()) if query in name.lower()]

    def function(self, project_id: int, view: str, axf_sha: str, module: str, function: str, entry: int, root: Path) -> list[dict] | None:
        """The source of one function in parts: its own code first, then code inlined from elsewhere."""
        m = self._view(project_id, view, axf_sha)
        keys = m.modules.get(module, {}).get((function, entry)) if m else None
        if not keys:
            return None
        files = defaultdict(list)
        for key in sorted(keys, key=lambda k: k[4]):
            files[key[3]].append(key)
        own = min((m.blocks[i] for key in keys for i in m.lines[key]), key=lambda b: b.start).file
        parts = []
        for file in sorted(files, key=lambda f: (f != own, f)):
            path, text = find_source(root, file), None
            if path:
                text = decode(path.read_bytes()).replace("\r\n", "\n").removesuffix("\n").split("\n")
            spans: list[list[tuple]] = []
            for key in files[file]:
                if spans and key[4] - spans[-1][-1][4] <= MAX_JUMP:
                    spans[-1].append(key)
                else:
                    spans.append([key])
            for span in spans:
                with_code = {key[4]: {
                    "state": m.state[key], "gap": m.gap(key),
                    "runs": sorted({r for i in m.lines[key] if not m.unsure[i] for r in m.ran_in[i]}),
                } for key in span}
                numbers = range(span[0][4], span[-1][4] + 1) if text else with_code
                parts.append({
                    "file": file, "path": str(path or ""), "own": file == own,
                    # The source folder is of another version when it ends before the code does.
                    "changed": bool(text) and span[-1][4] > len(text),
                    "lines": [{"line": n, "text": text[n - 1] if text and n <= len(text) else ""} | with_code.get(n, {}) for n in numbers],
                })
        return parts
