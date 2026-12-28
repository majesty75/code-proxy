"""Projects, their settings and their files."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from ..configuration import Identifier, Settings, TriageSettings
from .contracts import Inputs, Label, Project
from .preflight import cmm_problems, require_core
from .services import Services


def project_views(services: Services) -> list[dict]:
    stored = {p["id"]: p for p in services.store.projects()}
    found = []
    for project in services.projects.view():
        if project["id"] in stored:
            own = stored[project["id"]]
            settings = Settings(**own["settings"])
            found.append(
                project
                | {
                    "settings": settings,
                    "cmm_problems": cmm_problems(settings),
                    "inputs": Inputs(**own["inputs"]),
                }
            )
    return found


def routes(services: Services) -> APIRouter:
    router = APIRouter()
    store, projects, coverage = services.store, services.projects, services.coverage
    explainer, runner = services.explainer, services.runner

    @router.get("/api/projects")
    def get_projects():
        return project_views(services)

    @router.post("/api/projects", status_code=201)
    def add_project(new: Project):
        """Starts with the settings of the newest project, because the TRACE32 setup rarely differs. The scripts do."""
        others = store.projects()
        settings = Settings(**others[0]["settings"]) if others else Settings()
        settings.triage = TriageSettings()
        settings.baseline = Settings().baseline
        if new.empty_cores:
            settings = Settings(cores={})
        for core in settings.cores.values():
            core.cmm = ""
        return {"id": projects.add(new.name, new.source_root, settings.model_dump())}

    @router.put("/api/projects/{project_id}")
    def change_project(project_id: int, new: Project):
        services.project(project_id)
        projects.change(project_id, new.name, new.source_root, new.tester_root)

    @router.delete("/api/projects/{project_id}")
    def remove_project(project_id: int, files: bool = False):
        """files: also what its runs saved in their folders."""
        services.project(project_id)
        services.require_idle()
        if explainer.active and explainer.job["project_id"] == project_id:
            raise HTTPException(409, "Wait until the triage agent has finished, or stop it")
        if services.linker.busy(project_id):
            raise HTTPException(409, "Wait until the link agent has finished, or stop it")
        if services.writer.busy(project_id):
            raise HTTPException(409, "Wait until the test writer has finished, or stop it")
        if files:
            services.remove_files([r for r in store.runs() if r["project_id"] == project_id])
        explainer.forget(project_id)
        services.linker.forget(project_id)
        services.writer.forget(project_id)
        services.narrator.forget(project_id)
        for coverage_id in store.coverage_ids(project_id):
            coverage.remove(coverage_id)
        projects.remove(project_id)

    @router.post("/api/projects/{project_id}/prepare", status_code=202)
    def prepare(project_id: int):
        services.project(project_id)
        projects.prepare_again(project_id)

    @router.put("/api/projects/{project_id}/settings")
    def save_settings(project_id: int, new: Settings):
        project = services.project(project_id)
        if new == Settings(**project["settings"]):
            return
        active_id = runner.active_id
        if active_id and store.run(active_id)["project_id"] == project_id:
            raise HTTPException(409, "Wait for this run to finish before editing settings")
        if explainer.active and explainer.job["project_id"] == project_id:
            raise HTTPException(409, "Wait for triage to finish before editing settings")
        inputs = Inputs(**project["inputs"])
        if inputs.core not in new.cores:
            inputs.core = next(iter(new.cores), "F")
        store.change_project(
            project_id, settings=new.model_dump(), inputs=inputs.model_dump(exclude={"proposal"})
        )
        projects.changed()

    @router.put("/api/projects/{project_id}/inputs")
    def save_inputs(project_id: int, new: Inputs):
        require_core(Settings(**services.project(project_id)["settings"]), new.core)
        store.change_project(project_id, inputs=new.model_dump(exclude={"proposal"}))

    @router.post("/api/projects/{project_id}/files", status_code=201)
    async def upload(
        request: Request,
        project_id: int,
        kind: Literal["driver", "tester", "axf"],
        name: str,
        image: Identifier | None = None,
    ):
        """The request body is the file itself. image: which AXF of the project this is."""
        project = services.project(project_id)
        if kind == "axf" and image not in Settings(**project["settings"]).images.values():
            raise HTTPException(422, "Say which image this AXF is")
        received = await run_in_threadpool(projects.upload, kind, name)
        try:
            async for part in request.stream():
                await run_in_threadpool(received.write, part)
            return await run_in_threadpool(projects.finish, received, project_id, image)
        except BaseException:
            projects.cancel(received)
            raise

    @router.put("/api/files/{file_id}")
    def rename_file(file_id: int, new: Label):
        if not store.file(file_id):
            raise HTTPException(404, "File not found")
        projects.rename_file(file_id, new.label)

    @router.delete("/api/projects/{project_id}/files/{file_id}")
    def remove_file(project_id: int, file_id: int):
        services.require_idle()
        projects.remove_file(project_id, file_id)

    return router
