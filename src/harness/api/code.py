"""Questions about the code of a project. The triage agent asks the same ones."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from ..codebase import Codebase
from ..runner import Busy
from .contracts import Review
from .services import Services


def routes(services: Services) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{project_id}/code")

    def code_of(project_id: int, image: str) -> Codebase:
        project, settings = services.project(project_id), services.settings(project_id)
        if image and image not in project["axfs"] and image not in settings.groups():
            raise HTTPException(404, f"This project has no image {image}")
        return services.linker.open(project, image)

    @router.get("/search")
    def search(project_id: int, q: str, code: Literal["firmware", "tester"] = "firmware"):
        return code_of(project_id, "").search(q, code)["results"]

    @router.get("/grep")
    def grep(
        project_id: int,
        q: str,
        path: str = "",
        ignore_case: bool = False,
        code: Literal["firmware", "tester"] = "firmware",
    ):
        return code_of(project_id, "").grep(q, path, ignore_case, code)

    @router.get("/function")
    def function(project_id: int, q: str, image: str = "", file: str = "", line: int = 0):
        return code_of(project_id, image).function(q, file, line)

    @router.get("/symbol")
    def symbol(project_id: int, q: str, image: str = ""):
        return code_of(project_id, image).symbol(q)

    @router.get("/unexplained")
    def unexplained(project_id: int, image: str):
        """Functions without a known way in. Those that ran show what the code map misses."""
        return code_of(project_id, image).unexplained()

    # The link agent and its rules.

    @router.get("/links")
    def links(project_id: int):
        return services.linker.view(services.project(project_id))

    @router.post("/links", status_code=202)
    def find_links(request: Request, project_id: int):
        try:
            services.linker.start(services.project(project_id), f"http://127.0.0.1:{request.url.port}")
        except Busy:
            raise HTTPException(409, "The link agent is still busy") from None

    @router.post("/links/stop", status_code=202)
    def stop_links(project_id: int):
        if not services.linker.busy(project_id) or not services.linker.stop():
            raise HTTPException(409, "The link agent is not running")

    @router.post("/rules/{rule_id}")
    def decide_rule(project_id: int, rule_id: int, new: Review):
        """Only confirmed rules are used. A rejected one is not proposed again."""
        state = "confirmed" if new.accept else "rejected"
        if not services.store.decide_rule(project_id, rule_id, state):
            raise HTTPException(404, "Rule not found")
        services.projects.changed()

    return router
