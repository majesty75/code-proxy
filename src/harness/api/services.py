"""What the routes share: the parts of the harness, and the checks that several routes need."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import adb, artifacts
from ..agents import Agents
from ..configuration import Settings
from ..coverage import Coverage
from ..explain import Explainer
from ..hub import Hub
from ..imports import Imports
from ..linker import Linker
from ..narrator import Narrator
from ..projects import Projects
from ..runner import Runner
from ..scope import Scope
from ..store import Store
from ..testwriter import TestWriter


@dataclass
class Services:
    data: Path
    store: Store
    hub: Hub
    projects: Projects
    coverage: Coverage
    imports: Imports
    scope: Scope
    agents: Agents
    explainer: Explainer
    linker: Linker
    writer: TestWriter
    narrator: Narrator
    runner: Runner
    demo: bool
    window: Callable[[], Any] | None = None  # Returns the desktop window, or None in a browser.
    listing: dict | None = None  # What adb.devices() returned last. None when nobody has asked yet.

    def project(self, project_id: int) -> dict:
        project = self.store.project(project_id)
        if not project:
            raise HTTPException(404, "Project not found")
        return project

    def settings(self, project_id: int) -> Settings:
        return Settings(**self.project(project_id)["settings"])

    def delete_run(self, run_id: int) -> None:
        """With the coverage it brought."""
        if self.explainer.active and self.explainer.job["run_id"] == run_id:
            raise HTTPException(409, "Stop the triage of this run first")
        for coverage_id in self.store.coverage_of_run(run_id):
            self.coverage.remove(coverage_id)
        self.store.remove_run(run_id)
        self.projects.changed()

    def require_idle(self) -> None:
        if self.runner.active_id:
            raise HTTPException(409, "Wait until the active run has ended")

    def remove_files(self, runs: list[dict]) -> None:
        """Before the runs themselves, so that nothing is forgotten when a file is in use."""
        for run in runs:
            try:
                artifacts.remove(run["result"])
            except OSError as error:
                name = Path(error.filename or run["result"]["folder"]).name
                raise HTTPException(
                    409,
                    f"{name} of run #{run['id']} could not be deleted: {error.strerror or error}."
                    " Close TRACE32 and every program that has it open, then try again",
                ) from None

    def list_devices(self) -> dict:
        self.listing = adb.devices()
        return self.listing

    def coverage_changed(self) -> None:
        self.hub.send({"type": "coverage"})
