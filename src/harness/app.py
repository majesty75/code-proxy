"""Local web server and desktop window."""

import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import adb, sources
from .board import runs
from .coverage import IMAGE_OF_CORE, VIEWS, Coverage, CoverageError
from .demo import make_demo
from .hub import Hub
from .projects import ProjectError, Projects
from .recorder import Recorder
from .runner import Busy, Runner, StepFailed
from .steps import STEPS
from .store import Store

WEB = Path(__file__).parent / "web"
Core = Literal["H0", "H1", "F", "M"]
View = Literal["H0", "H1", "H", "F", "M"]


class Inputs(BaseModel):
    """What the user picks for a run. The ids are files of the project."""

    command: str = ""
    core: Core = "F"
    driver: int | None = None
    tester: int | None = None
    device: str = ""


class CoreSettings(BaseModel):
    cmm: str = ""
    launch: str = ""
    port: int = Field(20000, ge=1, le=65535)


class Settings(BaseModel):
    export_format: Literal["xml", "json"] = "xml"
    cores: dict[Core, CoreSettings] = Field(
        default_factory=lambda: {c: CoreSettings() for c in ("H0", "H1", "F", "M")}
    )
    timeout_minutes: int = Field(180, ge=0)
    artifact_folder: str = ""
    keep_trace: bool = True


class Label(BaseModel):
    label: str


class Project(BaseModel):
    name: str
    source_root: str
    tester_root: str = ""  # Source of the tester, optional.


class PickRequest(BaseModel):
    kind: Literal["cmm", "folder"]


def cmm_problem(path: str) -> str:
    if not path:
        return "Add the CMM script"
    if not path.lower().endswith(".cmm"):
        return "This is not a .cmm file"
    return "" if Path(path).is_file() else "CMM script not found"


class LocalOnly:
    """Refuses requests that another website or machine sends to this server."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            host = headers.get("host", "")
            origin = headers.get("origin")
            if host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost") or origin not in (None, f"http://{host}"):
                return await JSONResponse({"detail": "Local access only"}, 403)(scope, receive, send)
        await self.app(scope, receive, send)


def cmm_problems(settings: Settings) -> dict[str, str]:
    return {core: cmm_problem(chosen.cmm) for core, chosen in settings.cores.items()}


def device_problem(serial: str, listing: dict | None) -> str:
    """listing: what adb.devices() returned, or None when nobody has asked yet."""
    if listing and listing["problem"]:
        return listing["problem"]
    if not serial:
        return "Choose an ADB device"
    if listing is None:
        return ""
    found = next((d for d in listing["devices"] if d["serial"] == serial), None)
    if not found:
        return f"ADB device {serial} is not connected"
    return found["problem"] and f"ADB device {serial}: {found['problem']}"


def problems(project: dict, inputs: Inputs, settings: Settings, store: Store, listing: dict | None) -> list[dict]:
    """What is missing before a real run can start."""
    core = settings.cores.get(inputs.core, CoreSettings())
    image = IMAGE_OF_CORE[inputs.core]
    axf = store.file(project["axfs"].get(image))
    driver, tester = (store.file(i) if i in project["files"] else None for i in (inputs.driver, inputs.tester))
    unread = axf and not store.axf(axf["sha256"]) and project["prepared"].get("problem")
    checks = [
        (axf, "axf", f"Add the {image} AXF file, which core {inputs.core} needs"),
        (not unread, "axf", f"The {image} AXF file could not be read: {unread}"),
        (driver, "driver", "Choose a driver"),
        (tester, "tester", "Choose a tester"),
        (not tester or not inputs.command.strip() or runs(inputs.command, tester["name"]), "command",
         f"The command does not start {tester and tester['name']}, the tester you chose"),
        (not device_problem(inputs.device, listing), "device", device_problem(inputs.device, listing)),
        (not cmm_problem(core.cmm), "trace32", f"{cmm_problem(core.cmm)} for core {inputs.core}"),
        (core.launch, "trace32", f"Add the TRACE32 launch command for core {inputs.core}"),
    ]
    return [{"field": field, "text": text} for ok, field, text in checks if not ok]


def snapshot(project: dict, inputs: Inputs, settings: Settings, store: Store) -> dict:
    """What this run uses, by name and hash. Later changes in the project do not alter it."""
    used = {"driver": store.file(inputs.driver), "tester": store.file(inputs.tester),
            "axf": store.file(project["axfs"].get(IMAGE_OF_CORE[inputs.core]))}
    return {
        "command": inputs.command.strip(),
        "core": inputs.core,
        "picked": {"driver": inputs.driver, "tester": inputs.tester, "device": inputs.device},
        "device": inputs.device,
        "project": project["name"],
        "source_root": project["source_root"],
        "cmm": settings.cores[inputs.core].cmm if inputs.core in settings.cores else "",
        **{kind: file["name"] if file else "" for kind, file in used.items()},
        "hashes": {kind: file["sha256"] for kind, file in used.items() if file},
        "export_format": settings.export_format,
        "timeout_minutes": settings.timeout_minutes,
    }


def create_app(data: Path, pipeline=None, window=None) -> FastAPI:
    """pipeline: runs a recording, by default the real one.
    window: returns the desktop window for native file dialogs, or None in a browser."""
    store, hub = Store(data / "harness.db"), Hub()
    projects, coverage = Projects(store, hub, data), Coverage(store, data)

    def owner(sha256: str) -> tuple[int, Path] | None:
        file = store.file_by_hash("axf", sha256)
        found = [p["id"] for p in store.projects() if file and file["id"] in p["axfs"].values()]
        return (found[-1], projects.path(file)) if found else None

    coverage.upgrade(owner)

    def stored_file(kind: str, sha256: str) -> Path:
        file = store.file_by_hash(kind, sha256)
        if not file or not projects.path(file).is_file():
            raise StepFailed(f"The {kind} file is no longer in the harness folder. Add it again")
        return projects.path(file)

    pipeline = pipeline or Recorder(
        data, stored_file, coverage, lambda sha256: store.axf(sha256) is not None, lambda: hub.send({"type": "coverage"}))
    demo = getattr(pipeline, "simulated", False)
    runner = Runner(store, hub, pipeline, demo)
    app = FastAPI(title="Coverage harness", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)

    @app.exception_handler(ProjectError)
    @app.exception_handler(CoverageError)
    def user_error(_request, error: Exception):
        return JSONResponse({"detail": str(error)}, 422)

    listing: dict | None = None

    def list_devices() -> dict:
        nonlocal listing
        listing = adb.devices()
        return listing

    def project_or_404(project_id: int) -> dict:
        project = store.project(project_id)
        if not project:
            raise HTTPException(404, "Project not found")
        return project

    def wait_for_run() -> None:
        if runner.active_id:
            raise HTTPException(409, "Wait until the active run has ended")

    @app.get("/api/projects")
    def get_projects():
        stored = {p["id"]: p for p in store.projects()}
        found = []
        for project in projects.view():
            if project["id"] in stored:
                own = stored[project["id"]]
                settings = Settings(**own["settings"])
                found.append(project | {"settings": settings, "cmm_problems": cmm_problems(settings), "inputs": Inputs(**own["inputs"])})
        return found

    @app.get("/api/state")
    def state():
        return {
            "demo": demo,
            "can_pick": bool(window and window()),
            "steps": [vars(s) for s in STEPS],
            "projects": get_projects(),
            "runs": store.runs(),
            "active": runner.active_id,
        }

    @app.post("/api/projects", status_code=201)
    def add_project(new: Project):
        """Starts with the settings of the newest project, because the TRACE32 setup rarely differs. The scripts do."""
        others = store.projects()
        settings = Settings(**others[0]["settings"]) if others else Settings()
        for core in settings.cores.values():
            core.cmm = ""
        return {"id": projects.add(new.name, new.source_root, settings.model_dump())}

    @app.put("/api/projects/{project_id}")
    def change_project(project_id: int, new: Project):
        project_or_404(project_id)
        projects.change(project_id, new.name, new.source_root, new.tester_root)

    @app.delete("/api/projects/{project_id}")
    def remove_project(project_id: int):
        """The files that its runs saved stay on disk."""
        project_or_404(project_id)
        wait_for_run()
        for coverage_id in store.coverage_ids(project_id):
            coverage.remove(coverage_id)
        projects.remove(project_id)

    @app.post("/api/projects/{project_id}/prepare", status_code=202)
    def prepare(project_id: int):
        project_or_404(project_id)
        projects.prepare_again(project_id)

    @app.put("/api/projects/{project_id}/settings")
    def save_settings(project_id: int, new: Settings):
        project_or_404(project_id)
        store.change_project(project_id, settings=new.model_dump())
        projects.changed()

    @app.put("/api/projects/{project_id}/inputs")
    def save_inputs(project_id: int, new: Inputs):
        project_or_404(project_id)
        store.change_project(project_id, inputs=new.model_dump())

    @app.post("/api/projects/{project_id}/check")
    def check(project_id: int, new: Inputs):
        """Uses the last device list, because this runs on every keystroke."""
        project = project_or_404(project_id)
        return problems(project, new, Settings(**project["settings"]), store, listing)

    @app.get("/api/devices")
    def get_devices():
        return list_devices()

    @app.post("/api/projects/{project_id}/files", status_code=201)
    async def upload(request: Request, project_id: int, kind: Literal["driver", "tester", "axf"], name: str, image: Literal["H", "F", "M"] | None = None):
        """The request body is the file itself. image: which AXF of the project this is."""
        project_or_404(project_id)
        if kind == "axf" and not image:
            raise HTTPException(422, "Say which image this AXF is")
        received = projects.upload(kind, name)
        try:
            async for data in request.stream():
                received.write(data)
            return projects.finish(received, project_id, image)
        except BaseException:
            projects.cancel(received)
            raise

    @app.put("/api/files/{file_id}")
    def rename_file(file_id: int, new: Label):
        if not store.file(file_id):
            raise HTTPException(404, "File not found")
        projects.rename_file(file_id, new.label)

    @app.delete("/api/projects/{project_id}/files/{file_id}")
    def remove_file(project_id: int, file_id: int):
        wait_for_run()
        projects.remove_file(project_id, file_id)

    @app.get("/api/projects/{project_id}/search")
    def search(project_id: int, q: str, limit: int = Query(10, ge=1, le=50), code: Literal["firmware", "tester"] = "firmware"):
        """Also the triage agent's search_source and search_tests tools."""
        index = projects.index_path(project_id, "tester_" if code == "tester" else "")
        if not index:
            raise HTTPException(409, f"The {'UfsTester source' if code == 'tester' else 'source'} of this project is not indexed yet")
        return sources.search(index, q, limit)

    def axf_of(project_id: int, image: str) -> dict | None:
        return store.file(project_or_404(project_id)["axfs"].get(image))

    @app.get("/api/projects/{project_id}/coverage")
    def get_coverage(project_id: int):
        """Per core, plus H for both H cores. Null where nothing is imported yet."""
        found = {view: axf_of(project_id, view[0]) for view in VIEWS}
        return {view: file and coverage.summary(project_id, view, file["sha256"]) for view, file in found.items()}

    def covered(project_id: int, view: View) -> str:
        axf = axf_of(project_id, view[0])
        if not axf:
            raise HTTPException(404, f"This project has no {view[0]} AXF file")
        return axf["sha256"]

    @app.get("/api/projects/{project_id}/coverage/{view}")
    def get_modules(project_id: int, view: View, q: str = ""):
        return coverage.modules(project_id, view, covered(project_id, view), q)

    @app.get("/api/projects/{project_id}/coverage/{view}/functions")
    def get_functions(project_id: int, view: View, module: str, q: str = ""):
        return coverage.functions(project_id, view, covered(project_id, view), module, q)

    @app.get("/api/projects/{project_id}/coverage/{view}/lines")
    def get_lines(project_id: int, view: View, module: str, function: str, entry: int):
        root = Path(project_or_404(project_id)["source_root"])
        parts = coverage.function(project_id, view, covered(project_id, view), module, function, entry, root)
        if parts is None:
            raise HTTPException(404, "No coverage for this function")
        return parts

    @app.post("/api/projects/{project_id}/coverage", status_code=201)
    async def import_coverage(request: Request, project_id: int, core: Core, name: str, complete: bool = False):
        """The request body is the XML file."""
        axf = axf_of(project_id, IMAGE_OF_CORE[core])
        if not axf:
            raise HTTPException(422, f"This project has no {IMAGE_OF_CORE[core]} AXF file, which core {core} needs")
        with tempfile.TemporaryDirectory(dir=data, prefix="import-") as folder:
            export = Path(folder, "export.xml")
            with export.open("wb") as out:
                async for part in request.stream():
                    out.write(part)
            added = await run_in_threadpool(
                coverage.add, project_id, export, projects.path(axf), axf["sha256"], core, name.strip() or "Unnamed", complete)
        hub.send({"type": "coverage"})
        return added

    @app.delete("/api/coverage/{coverage_id}")
    def remove_coverage(coverage_id: int):
        coverage.remove(coverage_id)
        hub.send({"type": "coverage"})

    @app.post("/api/pick")
    def pick(request: PickRequest):
        w = window and window()
        if not w:
            raise HTTPException(501, "File dialogs need the desktop window")
        import webview

        if request.kind == "folder":
            chosen = w.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            chosen = w.create_file_dialog(webview.FileDialog.OPEN, file_types=("TRACE32 scripts (*.cmm)",))
        return {"path": next(iter(chosen or ()), None)}

    @app.post("/api/projects/{project_id}/runs", status_code=201)
    def start(project_id: int, new: Inputs):
        store.change_project(project_or_404(project_id)["id"], inputs=new.model_dump())
        project = project_or_404(project_id)
        settings = Settings(**project["settings"])
        if not new.command.strip():
            raise HTTPException(422, "Enter a test command")
        # A simulated run opens no files, so it only needs a command.
        missing = [] if demo else problems(project, new, settings, store, list_devices())
        if missing:
            raise HTTPException(422, missing[0]["text"])
        try:
            return {"id": runner.start(project_id, snapshot(project, new, settings, store), settings.model_dump())}
        except Busy:
            raise HTTPException(409, "Another run is still active") from None

    @app.get("/api/runs/{run_id}")
    def run(run_id: int):
        found = store.run(run_id)
        if not found:
            raise HTTPException(404, "Run not found")
        return {"run": found, "events": store.events(run_id)}

    @app.post("/api/runs/{run_id}/stop", status_code=202)
    def stop(run_id: int):
        if not runner.stop(run_id):
            raise HTTPException(409, "This run is not active")

    @app.post("/api/runs/{run_id}/open", status_code=204)
    def open_folder(run_id: int):
        """Shows the files of a run in the file manager of this PC."""
        folder = ((store.run(run_id) or {}).get("result") or {}).get("folder")
        if not folder or not Path(folder).is_dir():
            raise HTTPException(404, "The folder of this run is gone")
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])

    @app.get("/api/events")
    async def events():
        async def stream():
            queue = hub.listen()
            try:
                yield ": connected\n\n"
                while True:
                    try:
                        message = await asyncio.wait_for(queue.get(), 15)
                        yield f"data: {json.dumps(message)}\n\n"
                    except TimeoutError:
                        yield ": still here\n\n"
            finally:
                hub.unlisten(queue)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


def main() -> None:
    parser = argparse.ArgumentParser(prog="harness", description="Firmware coverage harness")
    parser.add_argument("--demo", action="store_true", help="simulate runs, without a board or TRACE32")
    parser.add_argument("--browser", action="store_true", help="only start the server, and open no window")
    parser.add_argument("--port", type=int, default=8737)
    parser.add_argument("--data", type=Path, default=Path.home() / ".coverage-harness", help="folder for the database")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    pipeline = None
    if args.demo:
        pipeline = make_demo()
        pipeline.simulated = True
    windows: list = []
    data = args.data / "demo" if args.demo else args.data
    app = create_app(data, pipeline, lambda: windows[0] if windows else None)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=1)
    )
    url = f"http://127.0.0.1:{args.port}"
    if args.browser or sys.platform != "win32":
        print(f"Coverage harness: {url}")
        server.run()
        return

    import webview

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    windows.append(webview.create_window("Coverage harness", url, width=1360, height=900, min_size=(900, 600)))
    webview.start()
    server.should_exit = True
    thread.join(5)


if __name__ == "__main__":
    main()
