"""Puts the parts of the harness together, and starts the local server and the desktop window."""

import argparse
import logging
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .agents import AgentFailed, Agents, ToolError
from .agents.opencode import OpenCode
from .analysis import analyze
from .api import agents as agents_api
from .api import code, insights, projects, runs, system, tests
from .api import coverage as coverage_api
from .api.security import LocalOnly
from .api.services import Services
from .codebase import CodeError
from .coverage import Coverage, CoverageError
from .demo import make_demo
from .explain import Explainer
from .hub import Hub
from .imports import Imports
from .linker import Linker
from .narrator import Narrator
from .projects import ProjectError, Projects
from .recorder import Recorder
from .runner import Run, Runner, StepFailed
from .schema import WrongVersion
from .scope import Scope
from .store import Store
from .testwriter import TestWriter
from .triage import Triage

WEB = Path(__file__).parent / "web"
ROUTES = (projects, code, runs, coverage_api, insights, tests, agents_api, system)
USER_ERRORS = (ProjectError, CoverageError, CodeError, ToolError, AgentFailed)


def build(data: Path, pipeline=None, window=None) -> Services:
    """Creates every part once. The arguments are those of create_app."""
    store, hub = Store(data / "harness.db"), Hub()
    files, coverage = Projects(store, hub, data), Coverage(store, data)

    imports, scope = Imports(store, hub, coverage), Scope(store, coverage, files.code)

    def stored_file(kind: str, sha256: str) -> Path:
        file = store.file_by_hash(kind, sha256)
        if not file or not files.path(file).is_file():
            raise StepFailed(f"The {kind} file is no longer in the harness folder. Add it again")
        return files.path(file)

    def coverage_changed() -> None:
        hub.send({"type": "coverage"})

    pipeline = pipeline or Recorder(
        data,
        stored_file,
        coverage,
        lambda sha256: store.axf(sha256) is not None,
        coverage_changed,
        lambda project_id: Path(store.project(project_id)["source_root"]),
    )
    demo = getattr(pipeline, "simulated", False)
    agents = Agents(store, data, OpenCode())  # The only place that says what runs the models.
    triage, narrator = Triage(store, coverage, files.code, coverage_changed), Narrator(agents)
    explainer = Explainer(hub, coverage, triage, agents)
    linker = Linker(hub, store, coverage, files, agents)

    def execute(run: Run) -> str:
        message = pipeline(run)
        if not demo and run.status == "done":
            analyze(run, store, coverage, explainer, scope)
        return message

    runner = Runner(store, hub, execute, demo, narrator)
    writer = TestWriter(hub, store, coverage, files, agents, scope, runner)
    return Services(
        data=data,
        store=store,
        hub=hub,
        projects=files,
        coverage=coverage,
        imports=imports,
        scope=scope,
        agents=agents,
        explainer=explainer,
        linker=linker,
        writer=writer,
        narrator=narrator,
        runner=runner,
        demo=demo,
        window=window,
    )


def create_app(data: Path, pipeline=None, window=None) -> FastAPI:
    """pipeline: runs a recording, by default the real one.
    window: returns the desktop window for native file dialogs, or None in a browser."""
    services = build(data, pipeline, window)
    app = FastAPI(title="Coverage harness", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)
    app.state.services = services

    def user_error(_request, error: Exception):
        return JSONResponse({"detail": str(error)}, 422)

    for kind in USER_ERRORS:
        app.add_exception_handler(kind, user_error)
    for module in ROUTES:
        app.include_router(module.routes(services))
    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


def listen(port: int) -> socket.socket:
    """Takes the port before the database is opened, so a second harness cannot disturb the run of the first."""
    server = socket.socket()
    # On Windows, SO_REUSEADDR would let two programs share the port.
    option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == "win32" else socket.SO_REUSEADDR
    server.setsockopt(socket.SOL_SOCKET, option, 1)
    try:
        server.bind(("127.0.0.1", port))
        server.listen()
    except OSError:
        server.close()
        raise SystemExit(
            f"Port {port} is in use. The harness may already be open. Otherwise choose another port with --port"
        ) from None
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="harness", description="Firmware coverage harness")
    parser.add_argument("--demo", action="store_true", help="simulate runs, without a board or TRACE32")
    parser.add_argument("--browser", action="store_true", help="only start the server, and open no window")
    parser.add_argument("--port", type=int, default=8737)
    parser.add_argument(
        "--data", type=Path, default=Path.home() / ".coverage-harness", help="folder for the database"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    listener = listen(args.port)
    pipeline = None
    if args.demo:
        pipeline = make_demo()
        pipeline.simulated = True
    windows: list = []
    data = args.data / "demo" if args.demo else args.data
    try:
        app = create_app(data, pipeline, lambda: windows[0] if windows else None)
    except WrongVersion as error:
        raise SystemExit(str(error)) from None
    services = app.state.services
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1))

    def close() -> None:
        services.explainer.close()
        services.linker.close()
        services.writer.close()
        if services.runner.active_id:
            print("Ending the active run")
            services.runner.close()

    url = f"http://127.0.0.1:{args.port}"
    if args.browser or sys.platform != "win32":
        print(f"Coverage harness: {url}")
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            pass
        finally:
            close()
        return

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True  # For the reports.
    thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
    thread.start()
    window = webview.create_window(
        "Coverage harness",
        url,
        width=1360,
        height=900,
        min_size=(900, 600),
        localization={
            "global.quitConfirmation": "A run is active. Closing the harness ends it. Close anyway?"
        },
    )

    def closing() -> None:
        """The window asks after this event, so it only does while a run is active."""
        window.confirm_close = services.runner.active_id is not None

    window.events.closing += closing
    windows.append(window)
    webview.start()
    close()
    server.should_exit = True
    thread.join(5)


if __name__ == "__main__":
    main()
