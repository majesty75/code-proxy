"""Starting, stopping and reading test runs."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from ..configuration import Identifier
from .contracts import Inputs
from .preflight import problems, require_core, start_run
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
        url = f"http://127.0.0.1:{request.url.port or 80}"
        return {"id": start_run(services, project_id, new, url)}

    @router.post("/api/projects/{project_id}/runs/import", status_code=201)
    async def import_run(
        request: Request,
        project_id: int,
        core: Identifier,
        name: str = "",
        file: str = "",
        complete: bool = False,
    ):
        """A test run that was recorded without the harness. The request body is the XML export."""
        project = services.project(project_id)
        image = require_core(services.settings(project_id), core)
        axf = store.file(project["axfs"].get(image))
        if not axf:
            raise HTTPException(422, f"This project has no {image} AXF file, which core {core} needs")
        file = file.replace("\\", "/").rsplit("/", 1)[-1].strip()
        with tempfile.TemporaryDirectory(dir=services.data, prefix="import-") as folder:
            export = Path(folder, "export.xml")
            with await run_in_threadpool(export.open, "wb") as out:
                async for part in request.stream():
                    await run_in_threadpool(out.write, part)
            added = await run_in_threadpool(
                services.imports.add,
                project,
                export,
                axf,
                services.projects.path(axf),
                core,
                name.strip() or file or "Unnamed",
                file,
                complete,
            )
        services.coverage_changed()
        return added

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
        services.delete_run(run_id)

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
