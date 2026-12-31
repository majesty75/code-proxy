"""Coverage that was recorded without the harness. Every imported export is a test run of its own.

Its steps did not happen here, so only the coverage step has events. That way an import is listed,
opened, explained and deleted like any other run.
"""

from pathlib import Path

from .configuration import Settings
from .coverage import Coverage
from .hub import Hub
from .insights.evidence import closures, remaining
from .insights.summary import summarize
from .store import Store

PARTLY = "the import was not marked as a full capture"


class Imports:
    def __init__(self, store: Store, hub: Hub, coverage: Coverage):
        self._store, self._hub, self._coverage = store, hub, coverage

    def add(
        self,
        project: dict,
        export: Path,
        axf: dict,
        axf_path: Path,
        core: str,
        name: str,
        file: str,
        complete: bool,
    ) -> dict:
        """axf: the stored file. name: what the run is called. file: how the export was called."""
        known = self._coverage.gap_list(project["id"], core, axf["sha256"])
        added = self._coverage.add(project["id"], export, axf_path, axf["sha256"], core, name, complete)
        row = next(
            r for r in self._store.coverage_runs(project["id"], axf["sha256"]) if r["id"] == added["id"]
        )
        run_id = self._save_run(project, row | {"axf": axf["sha256"]}, file, known)
        self._hub.send({"type": "run", "run": self._store.run(run_id)})
        return added | {"id": run_id, "coverage": added["id"]}

    def _save_run(self, project: dict, row: dict, file: str, known: list[dict]) -> int:
        """known: the gaps from before the import."""
        pid, core, axf, settings = project["id"], row["core"], row["axf"], Settings(**project["settings"])
        stored = self._store.file_by_hash("axf", axf)
        change = self._coverage.change(pid, core, axf, row["id"])
        reached = self._coverage.reached_gaps(pid, core, axf, row["id"], known)
        text = f"{change['hits']:,} lines ran, {change['new']:,} of them for the first time."
        message = f"Imported{f' from {file}' if file else ''}. {text}"
        result = {
            "verdict": "accept" if row["complete"] else "hits_only",
            "limits": [] if row["complete"] else [PARTLY],
            "coverage": {"id": row["id"]} | change,
            "closures": closures(reached, settings.triage),
            "gaps": remaining(self._coverage.gap_list(pid, core, axf), settings.triage),
        }
        inputs = {
            "command": row["name"],
            "imported": True,
            "file": file,
            "recorded": row["recorded"],
            "core": core,
            "image": settings.images[core],
            "project": project["name"],
            "source_root": project["source_root"],
            "axf": stored["name"] if stored else "",
            "hashes": {"axf": axf},
            "export_format": "xml",
        }
        result["summary"] = summarize("done", message, result, False)
        run_id = self._store.add_import(row["id"], pid, row["added"], inputs, result, message)
        self._store.add_event(run_id, "coverage", "start", "", "")
        self._store.add_event(run_id, "coverage", "log", "store", message)
        self._store.add_event(run_id, "coverage", "done", "", "")
        return run_id
