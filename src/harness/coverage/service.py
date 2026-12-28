"""The coverage of each project: imports, removals and everything the pages ask for."""

import gzip
import hashlib
import logging
import shutil
import tempfile
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

from .. import gaps
from ..configuration import Settings
from ..sources import decode
from ..store import Store
from .blocks import NO_STATE, Block, CoverageError, pack
from .export import choose_program, only_data, read_export
from .locate import find_source
from .merge import Merged

log = logging.getLogger(__name__)

MAX_MERGED_VIEWS = 6
MAX_JUMP = 60  # Longer stretches without code split the shown source of a function.


def _has(row: dict, cause: str) -> bool:
    return not cause or (row["to_review"] > 0 if cause == "REVIEW" else cause in row["causes"])


class Coverage:
    def __init__(self, store: Store, folder: Path):
        self._store, self._folder = store, folder / "coverage"
        self._lock = threading.Lock()
        self._merged: dict[tuple, Merged] = {}

    def add(
        self,
        project_id: int,
        export: Path,
        axf_path: Path,
        axf_sha: str,
        core: str,
        name: str,
        complete: bool,
        run_id: int | None = None,
    ) -> dict:
        """Imports one export. complete: the whole test was recorded without flow errors or FIFO overflow."""
        digest = hashlib.sha256()
        with export.open("rb") as f:
            while data := f.read(1 << 20):
                digest.update(data)
        sha = digest.hexdigest()
        if self._store.axf(axf_sha) is None:
            raise CoverageError("Wait until the harness has read the AXF file of this project")
        found = read_export(export)
        program = choose_program(found["programs"], axf_path)
        blocks = found["programs"][program]["blocks"]
        silent = [b for b, result in blocks.items() if result.state == NO_STATE]
        data = only_data(silent, axf_path) if silent else set()
        for block in data:
            del blocks[block]
        layout = sorted(blocks)
        with self._lock:
            if any(
                r["sha256"] == sha and r["core"] == core
                for r in self._store.coverage_runs(project_id, axf_sha)
            ):
                raise CoverageError(f"This export is already imported for core {core}")
            known = self._store.coverage_blocks(axf_sha)
            if known and known != layout:
                other = len(set(known) ^ set(layout))
                raise CoverageError(
                    f"This export lists different code than the earlier ones for this AXF: {other:,} entries differ"
                )
            self._folder.mkdir(parents=True, exist_ok=True)
            kept = self._folder / f"{sha}.xml.gz"
            if not kept.exists():
                part = kept.with_suffix(".part")
                with export.open("rb") as raw, gzip.open(part, "wb", 6) as out:
                    shutil.copyfileobj(raw, out)
                part.replace(kept)
            added = self._store.add_coverage(
                None if known else layout,
                {
                    "project_id": project_id,
                    "axf": axf_sha,
                    "core": core,
                    "name": name,
                    "added": time.time(),
                    "recorded": int(found["info"].get("ts") or 0) or None,
                    "complete": complete,
                    "sha256": sha,
                    "run_id": run_id,
                    "results": pack([blocks[b] for b in layout]),
                },
            )
        ignored = sorted(set(found["programs"]) - {program})
        return {"id": added, "program": program, "ignored": ignored, "skipped": found["skipped"] + len(data)}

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
                    self.add(
                        found[0],
                        export,
                        found[1],
                        old["axf"],
                        old["core"],
                        old["name"],
                        bool(old["complete"]),
                        old["run_id"],
                    )
                except CoverageError as e:
                    log.warning("Coverage %s could not be read again: %s", old["name"], e)
        self._store.drop_old_measurements()

    def _view(self, project_id: int, view: str, axf_sha: str) -> Merged | None:
        project = self._store.project(project_id)
        members = Settings(**project["settings"]).views().get(view) if project else None
        if not members:
            return None
        runs = [r for r in self._store.coverage_runs(project_id, axf_sha) if r["core"] in members]
        if not runs:
            return None
        key = (project_id, axf_sha, members, *(r["id"] for r in runs))
        with self._lock:
            return self._cached(key, project_id, axf_sha, members)

    def merged(self, project_id: int, view: str, axf_sha: str) -> Merged | None:
        """None when there is no recording."""
        return self._view(project_id, view, axf_sha)

    def _cached(self, key: tuple, project_id: int, axf_sha: str, members: tuple[str, ...]) -> Merged:
        if key not in self._merged:
            shared = [(o["start"], o["end"]) for o in (self._store.axf(axf_sha) or {}).get("overlays", ())]
            full = [
                r
                for r in self._store.coverage_runs(project_id, axf_sha, results=True)
                if r["core"] in members
            ]
            merged = Merged([Block(*b) for b in self._store.coverage_blocks(axf_sha)], full, members, shared)
            while len(self._merged) >= MAX_MERGED_VIEWS:
                self._merged.pop(next(iter(self._merged)), None)
            self._merged[key] = merged
            return merged
        return self._merged[key]

    def change(self, project_id: int, view: str, axf: str, recording_id: int) -> dict:
        """Lines reached before and after one recording, on the same inventory."""
        m = self._view(project_id, view, axf)
        before = sum(run["new"] for run in m.runs if run["id"] < recording_id)
        own = next(run for run in m.runs if run["id"] == recording_id)
        return {
            "hits": own["hits"],
            "new": own["new"],
            "before": before,
            "after": before + own["new"],
            "total": len(m.lines),
        }

    def reached_gaps(
        self, project_id: int, view: str, axf: str, recording_id: int, before: list[dict]
    ) -> list[dict]:
        """Which of the gaps from before a recording it reached, each with the lines that ran."""
        m = self._view(project_id, view, axf)
        found = []
        for gap in before:
            keys = ((gap["module"], gap["function"], gap["entry"], gap["file"], n) for n in gap["lines"])
            ran = [key[4] for key in keys if recording_id in m.reached.get(key, ())]
            if ran:
                found.append(gap | {"reached": ran})
        return found

    def repeated(self, project_id: int, view: str, axf: str) -> dict[str, int]:
        """How many reached lines a second recording has confirmed."""
        m = self._view(project_id, view, axf)
        counts = [len(ids) for ids in m.reached.values() if ids] if m else []
        return {"confirmed": sum(n > 1 for n in counts), "reached": len(counts)}

    def findings(self, project_id: int, axf_sha: str) -> dict[str, dict]:
        return gaps.current(self._store.findings(project_id, axf_sha))

    def gap(self, project_id: int, view: str, axf_sha: str, gap_id: str) -> tuple[Merged, gaps.Gap] | None:
        m = self._view(project_id, view, axf_sha)
        return (m, m.gaps[gap_id]) if m and gap_id in m.gaps else None

    def gap_list(self, project_id: int, view: str, axf_sha: str) -> list[dict]:
        """All gaps, the ones to explain first at the top."""
        m, findings = self._view(project_id, view, axf_sha), self.findings(project_id, axf_sha)
        return [self._gap(gap, findings) for gap in m.gaps.values()] if m else []

    @staticmethod
    def _gap(gap: gaps.Gap, findings: dict[str, dict]) -> dict:
        finding = findings.get(gap.id)
        return gap._asdict() | {"finding": finding and finding | {"to_review": gaps.to_review(finding)}}

    def summary(self, project_id: int, view: str, axf_sha: str) -> dict | None:
        m = self._view(project_id, view, axf_sha)
        if not m:
            return None
        why = list(m.why.values())
        return m.numbers(list(m.lines), self.findings(project_id, axf_sha)) | {
            "cores": m.cores,
            "why": {
                "overlay": why.count("overlay"),
                "recording": why.count("recording"),
                "no_state": why.count("no_state"),
            },
            "runs": m.runs[::-1],
        }

    def modules(
        self, project_id: int, view: str, axf_sha: str, query: str = "", cause: str = ""
    ) -> list[dict]:
        """query: part of a module or function name. cause: only what has lines with this category, or REVIEW."""
        m, query, findings = (
            self._view(project_id, view, axf_sha),
            query.strip().lower(),
            self.findings(project_id, axf_sha),
        )
        rows = (
            {"name": name, "functions": len(functions)}
            | m.numbers([key for keys in functions.values() for key in keys], findings)
            for name, functions in sorted(m.modules.items() if m else ())
            if query in name.lower() or any(query in f.lower() for f, _ in functions)
        )
        return [row for row in rows if _has(row, cause)]

    def functions(
        self, project_id: int, view: str, axf_sha: str, module: str, query: str = "", cause: str = ""
    ) -> list[dict]:
        m, query, findings = (
            self._view(project_id, view, axf_sha),
            query.strip().lower(),
            self.findings(project_id, axf_sha),
        )
        if query in module.lower():
            query = ""
        found = m.modules.get(module, {}) if m else {}
        rows = (
            {"name": name, "entry": entry} | m.numbers(keys, findings)
            for (name, entry), keys in sorted(found.items())
            if query in name.lower()
        )
        return [row for row in rows if _has(row, cause)]

    def report(self, project_id: int, view: str, axf_sha: str) -> dict | None:
        """Everything that a report shows."""
        summary = self.summary(project_id, view, axf_sha)
        if not summary:
            return None
        modules = self.modules(project_id, view, axf_sha)
        return {
            "summary": summary,
            "modules": modules,
            "functions": {m["name"]: self.functions(project_id, view, axf_sha, m["name"]) for m in modules},
            "found": self.gap_list(project_id, view, axf_sha),
        }

    def reached(
        self, project_id: int, view: str, axf_sha: str, module: str, function: str, entry: int
    ) -> list[dict] | None:
        """Which recordings reached a function, the one with most of its lines first. only: lines that no other one reached."""
        m = self._view(project_id, view, axf_sha)
        keys = m.modules.get(module, {}).get((function, entry)) if m else None
        if not keys:
            return None
        ids = [m.reached[key] for key in keys]
        lines, only = (
            Counter(run for own in ids for run in own),
            Counter(run for own in ids if len(own) == 1 for run in own),
        )
        found = [
            {k: r[k] for k in ("id", "name", "core", "run_id")}
            | {"lines": lines[r["id"]], "only": only[r["id"]]}
            for r in m.runs
            if r["id"] in lines
        ]
        return sorted(found, key=lambda r: -r["lines"])

    def function(
        self, project_id: int, view: str, axf_sha: str, module: str, function: str, entry: int, root: Path
    ) -> list[dict] | None:
        """The source of one function in parts: its own code first, then code inlined from elsewhere."""
        m = self._view(project_id, view, axf_sha)
        keys = m.modules.get(module, {}).get((function, entry)) if m else None
        if not keys:
            return None
        findings = self.findings(project_id, axf_sha)
        files = defaultdict(list)
        for key in sorted(keys, key=lambda k: k[4]):
            files[key[3]].append(key)
        # A function can start with inlined code. So the file that the module is named after comes first.
        own = next(
            (f for f in sorted(files) if PureWindowsPath(f).stem.casefold() == module.casefold()), None
        ) or (min((m.blocks[i] for key in keys for i in m.lines[key]), key=lambda b: b.start).file)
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
                with_code = {
                    key[4]: {
                        "state": m.state[key],
                        "gap": m.gap(key),
                        "cause": m.cause(key, findings),
                        "runs": sorted(m.reached[key]),
                    }
                    for key in span
                }
                own_gaps = dict.fromkeys(m.gap_of[key] for key in span if key in m.gap_of)
                numbers = range(span[0][4], span[-1][4] + 1) if text else with_code
                parts.append(
                    {
                        "file": file,
                        "path": str(path or ""),
                        "own": file == own,
                        # The source folder is of another version when it ends before the code does.
                        "changed": bool(text) and span[-1][4] > len(text),
                        "gaps": [self._gap(m.gaps[gap], findings) for gap in own_gaps],
                        "lines": [
                            {"line": n, "text": text[n - 1] if text and n <= len(text) else ""}
                            | with_code.get(n, {})
                            for n in numbers
                        ],
                    }
                )
        return parts
