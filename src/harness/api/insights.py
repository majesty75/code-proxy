"""The figures of a project."""

from fastapi import APIRouter

from ..insights.project import project_summary
from .services import Services


def routes(services: Services) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/insights")
    def insights(project_id: int) -> dict:
        return project_summary(services.store, services.coverage, services.project(project_id))

    return router
