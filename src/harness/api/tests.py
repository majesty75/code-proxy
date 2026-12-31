"""Proposals of the test writer agent, their review, and the tests that exist."""

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Request

from ..runner import Busy, StepFailed
from ..testwriter import prefix, risk
from .contracts import Decide, Inputs, Loop, Propose
from .preflight import require_ready, start_run
from .services import Services


def _start(
    services: Services,
    project_id: int,
    new: Propose,
    url: str,
    record: Callable[[str, int], int] | None = None,
) -> None:
    project, settings = services.project(project_id), services.settings(project_id)
    if new.view not in settings.views():
        raise HTTPException(404, "This project has no such view")
    axf = services.store.file(project["axfs"].get(settings.image(new.view)))
    if not axf:
        raise HTTPException(404, "The AXF file of this gap is not in the project")
    try:
        services.writer.start(project, new.view, axf["sha256"], new.gap, url, record)
    except Busy:
        raise HTTPException(409, "The test writer is still busy") from None


def routes(services: Services) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{project_id}/tests")
    writer, store = services.writer, services.store

    @router.get("")
    def proposals(project_id: int):
        return writer.proposals(services.project(project_id))

    @router.get("/list")
    def tests(project_id: int):
        """Empty until the project names the macro that registers a test."""
        return writer.tests(services.project(project_id))

    @router.get("/targets")
    def targets(project_id: int):
        """Where a new test helps most."""
        return writer.targets(services.project(project_id))

    @router.post("", status_code=202)
    def propose(request: Request, project_id: int, new: Propose):
        _start(services, project_id, new, f"http://127.0.0.1:{request.url.port}")

    @router.post("/loop", status_code=202)
    def loop(request: Request, project_id: int, new: Loop):
        """Proposes, records and judges until the lines of the gap ran. Whoever starts it approves the recordings."""
        project, settings = services.project(project_id), services.settings(project_id)
        url = f"http://127.0.0.1:{request.url.port or 80}"
        if new.core not in settings.views().get(new.view, ()):
            raise HTTPException(422, f"Choose a core of {new.view}, where the gap is")
        if services.runner.active_id:
            raise HTTPException(409, "Another run is still active")
        # The board and the files of this moment, whatever the page changes later.
        inputs = Inputs(**project["inputs"]).model_copy(update={"core": new.core, "proposal": None})
        example = inputs.model_copy(update={"command": prefix(inputs.command) + "Test"})
        require_ready(services, project, example, settings)

        def record(command: str, proposal: int) -> int:
            chosen = inputs.model_copy(update={"command": command, "proposal": proposal})
            try:
                return start_run(services, project_id, chosen, url, loop=True)
            except HTTPException as error:
                raise StepFailed(f"The recording could not start. {error.detail}") from None

        _start(services, project_id, new, url, record)

    @router.post("/stop", status_code=202)
    def stop(project_id: int):
        if not writer.busy(project_id) or not writer.stop():
            raise HTTPException(409, "The test writer is not running")

    @router.post("/{proposal_id}")
    def decide(project_id: int, proposal_id: int, new: Decide):
        """A person can correct the command before it is approved."""
        found = next(
            (p for p in writer.proposals(services.project(project_id)) if p["id"] == proposal_id), None
        )
        if not found:
            raise HTTPException(404, "Proposal not found")
        command = found["command"]
        if new.state == "approved":
            if found["kind"] != "command":
                raise HTTPException(422, "Only a command can be approved")
            command = new.command.strip()
            if not command:
                raise HTTPException(422, "Enter a test command")
            if says := risk(command):
                raise HTTPException(422, f"This command is not allowed, because it {says}")
            if found["recordings"] and command != found["command"]:
                raise HTTPException(
                    409, "This command was recorded already. Reject it and propose a new test"
                )
        store.decide_proposal(proposal_id, new.state, command)
        services.projects.changed()

    return router
