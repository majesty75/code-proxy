"""The state of the whole harness, its live events, and what belongs to this PC."""

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..steps import STEPS
from .contracts import PickRequest
from .projects import project_views
from .services import Services

CHECKS = Path(__file__).parents[1] / "checks.json"  # Written by tools/record_checks.py.
KEEP_ALIVE = 15  # Seconds without an event.


def without_samples(run: dict) -> dict:
    """The list of runs leaves out what only the page of one run shows."""
    result = run["result"]
    return run | {"result": result and {k: v for k, v in result.items() if k != "samples"}}


def routes(services: Services) -> APIRouter:
    router = APIRouter()

    @router.get("/api/state")
    def state():
        return {
            "demo": services.demo,
            "can_pick": bool(services.window and services.window()),
            "steps": [vars(s) for s in STEPS],
            "projects": project_views(services),
            "runs": [without_samples(run) for run in services.store.runs()],
            "active": services.runner.active_id,
            "explain": services.explainer.job,
            "links": services.linker.job,
            "tests": services.writer.job,
            "agent_problem": services.agents.problem(),
        }

    @router.get("/api/events")
    async def events():
        async def stream():
            queue = services.hub.listen()
            try:
                yield ": connected\n\n"
                while True:
                    try:
                        message = await asyncio.wait_for(queue.get(), KEEP_ALIVE)
                        yield f"data: {json.dumps(message)}\n\n"
                    except TimeoutError:
                        yield ": still here\n\n"
            finally:
                services.hub.unlisten(queue)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @router.get("/api/devices")
    def get_devices():
        return services.list_devices()

    @router.get("/api/checks")
    def get_checks():
        """The recorded results of the tests of the harness itself, or null when none were recorded."""
        try:
            return json.loads(CHECKS.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except ValueError:
            raise HTTPException(500, "The recorded test results cannot be read. Record them again") from None

    @router.post("/api/pick")
    def pick(request: PickRequest):
        w = services.window and services.window()
        if not w:
            raise HTTPException(501, "File dialogs need the desktop window")
        import webview

        if request.kind == "folder":
            chosen = w.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            chosen = w.create_file_dialog(webview.FileDialog.OPEN, file_types=("TRACE32 scripts (*.cmm)",))
        return {"path": next(iter(chosen or ()), None)}

    return router
