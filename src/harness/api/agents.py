"""The tools of the agents, for a backend that runs in another process. The token says which session calls."""

from fastapi import APIRouter

from .services import Services


def routes(services: Services) -> APIRouter:
    router = APIRouter()

    @router.get("/api/agents/{token}")
    def tools(token: str):
        """In the format of MCP."""
        return [
            {"name": t.name, "description": t.description, "inputSchema": t.schema()}
            for t in services.agents.tools(token).agent.tools
        ]

    @router.post("/api/agents/{token}/{tool}")
    def call(token: str, tool: str, arguments: dict):
        return services.agents.tools(token).call(tool, arguments)

    return router
