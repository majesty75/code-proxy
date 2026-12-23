"""What the routes share: the parts of the harness, and the checks that several routes need."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import adb
from ..agents import Agents
from ..configuration import Settings
from ..coverage import Coverage
from ..explain import Explainer
from ..hub import Hub
from ..linker import Linker
from ..narrator import Narrator
from ..projects import Projects
from ..runner import Runner
from ..store import Store


@dataclass
class Services:
    data: Path
    store: Store
    hub: Hub
    projects: Projects
    coverage: Coverage
    agents: Agents
    explainer: Explainer
    linker: Linker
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

    def require_idle(self) -> None:
        if self.runner.active_id:
            raise HTTPException(409, "Wait until the active run has ended")

    def list_devices(self) -> dict:
        self.listing = adb.devices()
        return self.listing

    def coverage_changed(self) -> None:
        self.hub.send({"type": "coverage"})
