"""Coverage browsing, explanations and human review."""

import re
import time
from collections import Counter
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from .. import report
from ..analysis import follow
from ..configuration import Identifier
from ..runner import Busy
from .contracts import Chosen, Explain, Review
from .services import Services


def routes(services: Services) -> APIRouter:
    router = APIRouter()
    store, coverage, explainer = services.store, services.coverage, services.explainer

    def image_for(project_id: int, view: str) -> str:
        try:
            return services.settings(project_id).image(view)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    def axf_of(project_id: int, image: str) -> dict | None:
        return store.file(services.project(project_id)["axfs"].get(image))

    @router.get("/api/projects/{project_id}/coverage")
    def get_coverage(project_id: int):
        settings = services.settings(project_id)
        found = {view: axf_of(project_id, settings.image(view)) for view in settings.views()}
        return {
            view: file and coverage.summary(project_id, view, file["sha256"]) for view, file in found.items()
        }

    def covered(project_id: int, view: Identifier) -> str:
        axf = axf_of(project_id, image_for(project_id, view))
        if not axf:
            raise HTTPException(404, f"This project has no {image_for(project_id, view)} AXF file")
        return axf["sha256"]

    @router.get("/api/projects/{project_id}/coverage/{view}")
    def get_modules(project_id: int, view: Identifier, q: str = "", cause: str = ""):
        """cause: only what has lines with this category. OPEN is not triaged yet, REVIEW waits for a person."""
        return coverage.modules(project_id, view, covered(project_id, view), q, cause)

    @router.get("/api/projects/{project_id}/coverage/{view}/functions")
    def get_functions(project_id: int, view: Identifier, module: str, q: str = "", cause: str = ""):
        return coverage.functions(project_id, view, covered(project_id, view), module, q, cause)

    def in_place(found: list[dict], place: dict) -> list[dict]:
        return [g for g in found if all(g[key] == value for key, value in place.items())]

    def require_run(project_id: int, view: str, run_id: int | None) -> dict | None:
        """A run whose coverage is part of this view."""
        if run_id is None:
            return None
        run = store.run(run_id)
        if not run or run["project_id"] != project_id:
            raise HTTPException(404, "Run not found")
        members = services.settings(project_id).views()[view]
        if not store.coverage_of_run(run_id) or run["inputs"]["core"] not in members:
            raise HTTPException(422, f"Run #{run_id} has no coverage in {view}")
        if run["status"] == "running":
            raise HTTPException(409, "Wait until this run has ended")
        return run

    @router.get("/api/projects/{project_id}/coverage/{view}/scope")
    def get_scope(project_id: int, view: Identifier, run: int | None = None):
        """How many gaps are worth explaining, and what leaves out the others."""
        axf = covered(project_id, view)
        require_run(project_id, view, run)
        return services.scope.figures(services.project(project_id), view, axf, run)

    @router.get("/api/projects/{project_id}/coverage/{view}/gaps")
    def get_gaps(
        project_id: int,
        view: Identifier,
        limit: int = Query(20, ge=1, le=1000),
        unexplained: bool = False,
        offset: int = Query(0, ge=0),
        review: bool = False,
        priority: bool = False,
        viable: bool = False,
        run: int | None = None,
        file: str | None = None,
        module: str | None = None,
        function: str | None = None,
        entry: int | None = None,
    ):
        """In the order in which they are worth explaining. file, or module, function and entry: only the gaps there.
        viable: only gaps that no reason leaves out, and with run only those next to what it executed."""
        axf = covered(project_id, view)
        require_run(project_id, view, run)
        found = services.scope.gaps(services.project(project_id), view, axf, run)
        policy = services.settings(project_id).triage
        for gap in found:
            category = (gap["finding"] or {}).get("category")
            gap["importance"] = policy.importance(category) if category else None
        place = {"file": file, "module": module, "function": function, "entry": entry}
        found = in_place(found, {key: value for key, value in place.items() if value is not None})
        if viable:
            found = [g for g in found if not g["left_out"]]
        if review:
            found = [g for g in found if (g["finding"] or {}).get("to_review")]
        if priority:
            found.sort(
                key=lambda g: (bool((g["finding"] or {}).get("to_review")), g["importance"] or 0),
                reverse=True,
            )
        eligible = [g for g in found if not (unexplained and g["finding"])]
        return {"total": len(found), "eligible": len(eligible), "gaps": eligible[offset : offset + limit]}

    @router.get("/api/projects/{project_id}/coverage/{view}/gaps/places")
    def get_gap_places(project_id: int, view: Identifier):
        """The files and functions that have gaps, and how many."""
        found = coverage.gap_list(project_id, view, covered(project_id, view))
        files = Counter(g["file"] for g in found)
        functions = Counter((g["module"], g["function"], g["entry"]) for g in found)
        return {
            "files": [{"file": file, "gaps": count} for file, count in sorted(files.items())],
            "functions": [
                {"module": module, "function": function, "entry": entry, "gaps": count}
                for (module, function, entry), count in sorted(functions.items())
            ],
        }

    @router.post("/api/projects/{project_id}/coverage/{view}/gaps/{gap}", status_code=201)
    def explain_gap(project_id: int, view: Identifier, gap: str, new: Chosen):
        """A person chooses the category. This overrules the agent."""
        axf = covered(project_id, view)
        if not coverage.gap(project_id, view, axf, gap):
            raise HTTPException(404, "This gap does not exist any more")
        added = store.add_finding(project_id, axf, gap, new.category, new.note.strip(), "person")
        services.coverage_changed()
        return {"id": added}

    @router.post("/api/projects/{project_id}/coverage/{view}/explain", status_code=201)
    def explain(request: Request, project_id: int, view: Identifier, new: Explain):
        """Starts the triage agent. In a place that a person chose, every gap without a reason counts,
        also one whose answer was rejected."""
        project, axf = services.project(project_id), covered(project_id, view)
        run = require_run(project_id, view, new.run)
        gaps = in_place(coverage.gap_list(project_id, view, axf), new.place)
        if not gaps:
            raise HTTPException(
                422,
                "There is no gap to explain. A line that did not run is a gap only after a complete recording",
            )
        if new.place:
            found = [g for g in gaps if not g["finding"]]
        else:
            found = services.scope.work(project, view, axf, new.run)
        if not found:
            left = services.scope.figures(project, view, axf, new.run)["left_out"]
            if new.place or not left:
                raise HTTPException(422, "Every gap has a reason already, or its answer was rejected")
            raise HTTPException(
                422,
                f"No open gap lies next to code that {f'run #{new.run}' if new.run else 'a recording'} executed."
                " Choose a file or function to explain its gaps anyway",
            )
        chosen = services.settings(project_id).triage
        try:
            return explainer.start(
                project,
                view,
                axf,
                found[: new.limit],
                f"http://127.0.0.1:{request.url.port}",
                chosen,
                new.run,
                follow(run["id"], store, services.hub, coverage) if run else None,
            )
        except Busy:
            raise HTTPException(409, "The triage agent is still busy") from None

    @router.get("/api/explain/gaps/{gap}")
    def followed(gap: str):
        """What the agent thought and did for one gap of the current or last job, oldest first."""
        steps = explainer.steps(gap)
        if steps is None:
            raise HTTPException(404, "This gap is not part of the last triage")
        return steps

    @router.post("/api/explain/stop", status_code=202)
    def stop_explaining():
        if not explainer.stop():
            raise HTTPException(409, "The triage agent is not running")

    @router.post("/api/findings/{finding_id}/review")
    def review_finding(finding_id: int, new: Review):
        """A rejected finding no longer counts."""
        finding = store.finding(finding_id)
        if not finding:
            raise HTTPException(404, "Finding not found")
        if finding["author"] == "person" and new.accept:
            raise HTTPException(422, "Only an answer of the agent can be accepted")
        store.review_finding(finding_id, "accepted" if new.accept else "rejected")
        services.coverage_changed()

    @router.get("/api/projects/{project_id}/coverage/{view}/recordings")
    def get_recordings(project_id: int, view: Identifier, module: str, function: str, entry: int):
        """Which recordings, and so which test commands, reached this function."""
        found = coverage.reached(project_id, view, covered(project_id, view), module, function, entry)
        if found is None:
            raise HTTPException(404, "No coverage for this function")
        return found

    @router.get("/api/projects/{project_id}/coverage/{view}/report")
    def get_report(project_id: int, view: Identifier, format: Literal["html", "xlsx"] = "html"):
        """For people without the harness. It holds no source text."""
        project, axf = services.project(project_id), covered(project_id, view)
        found = coverage.report(project_id, view, axf)
        if not found:
            raise HTTPException(404, "Nothing is recorded for this core yet")
        body = getattr(report, format)(
            project["name"], axf_of(project_id, image_for(project_id, view)), **found
        )
        name = re.sub(
            r"[^A-Za-z0-9._-]+",
            "-",
            f"coverage-{project['name']}-{view}-{time.strftime('%Y-%m-%d')}.{format}",
        )
        kind = (
            "text/html"
            if format == "html"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return Response(
            body, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'}
        )

    @router.get("/api/projects/{project_id}/coverage/{view}/lines")
    def get_lines(project_id: int, view: Identifier, module: str, function: str, entry: int):
        root = Path(services.project(project_id)["source_root"])
        parts = coverage.function(project_id, view, covered(project_id, view), module, function, entry, root)
        if parts is None:
            raise HTTPException(404, "No coverage for this function")
        return parts

    @router.delete("/api/coverage/{coverage_id}")
    def remove_coverage(coverage_id: int):
        """An imported run is nothing without its coverage, so it goes too."""
        run = store.run_of_coverage(coverage_id)
        if run and run["inputs"].get("imported"):
            services.delete_run(run["id"])
        else:
            coverage.remove(coverage_id)
        services.coverage_changed()

    return router
