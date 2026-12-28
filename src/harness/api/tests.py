"""Proposals of the test writer agent, their review, and the tests that exist."""

from fastapi import APIRouter, HTTPException, Request

from ..runner import Busy
from ..testwriter import risk
from .contracts import Decide, Propose
from .services import Services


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

    @router.post("", status_code=202)
    def propose(request: Request, project_id: int, new: Propose):
        project, settings = services.project(project_id), services.settings(project_id)
        if new.view not in settings.views():
            raise HTTPException(404, "This project has no such view")
        axf = store.file(project["axfs"].get(settings.image(new.view)))
        if not axf:
            raise HTTPException(404, "The AXF file of this gap is not in the project")
        try:
            writer.start(project, new.view, axf["sha256"], new.gap, f"http://127.0.0.1:{request.url.port}")
        except Busy:
            raise HTTPException(409, "The test writer is still busy") from None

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
