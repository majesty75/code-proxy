"""Starting, stopping and reading test runs."""

import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ..runner import Busy
from .contracts import Inputs
from .preflight import problems, require_approved, require_core, snapshot
from .services import Services


def routes(services: Services) -> APIRouter:
    router = APIRouter()
    store, runner = services.store, services.runner

    @router.post("/api/projects/{project_id}/check")
    def check(project_id: int, new: Inputs):
        """Uses the last device list, because this runs on every keystroke."""
        project = services.project(project_id)
        return problems(project, new, services.settings(project_id), store, services.listing)

    @router.post("/api/projects/{project_id}/runs", status_code=201)
    def start(request: Request, project_id: int, new: Inputs):
        project, settings = services.project(project_id), services.settings(project_id)
        require_core(settings, new.core)
        if new.proposal is not None:
            require_approved(store.proposal(project_id, new.proposal), new, settings)
        store.change_project(project_id, inputs=new.model_dump(exclude={"proposal"}))
        if not new.command.strip():
            raise HTTPException(422, "Enter a test command")
        # A simulated run opens no files, so it only needs a command.
        missing = [] if services.demo else problems(project, new, settings, store, services.list_devices())
        if missing:
            raise HTTPException(422, missing[0]["text"])
        config = settings.model_dump() | {"callback_url": f"http://127.0.0.1:{request.url.port or 80}"}
        try:
            return {"id": runner.start(project_id, snapshot(project, new, settings, store), config)}
        except Busy:
            raise HTTPException(409, "Another run is still active") from None

    @router.get("/api/runs/{run_id}")
    def run(run_id: int):
        found = store.run(run_id)
        if not found:
            raise HTTPException(404, "Run not found")
        return {"run": found, "events": store.events(run_id)}

    @router.delete("/api/runs/{run_id}")
    def remove_run(run_id: int, files: bool = False):
        """With the coverage it recorded. files: also what it saved in its folder."""
        found = store.run(run_id)
        if not found:
            raise HTTPException(404, "Run not found")
        if runner.active_id == run_id:
            raise HTTPException(409, "Stop this run first")
        if files:
            services.remove_files([found])
        for coverage_id in store.coverage_of_run(run_id):
            services.coverage.remove(coverage_id)
        store.remove_run(run_id)
        services.projects.changed()

    @router.post("/api/runs/{run_id}/stop", status_code=202)
    def stop(run_id: int):
        if not runner.stop(run_id):
            raise HTTPException(409, "This run is not active")

    @router.post("/api/runs/{run_id}/open", status_code=204)
    def open_folder(run_id: int):
        """Shows the files of a run in the file manager of this PC."""
        folder = ((store.run(run_id) or {}).get("result") or {}).get("folder")
        if not folder or not Path(folder).is_dir():
            raise HTTPException(404, "The folder of this run is gone")
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])

    return router
