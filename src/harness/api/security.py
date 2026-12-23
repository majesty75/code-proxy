"""Keeps the local server local."""

from fastapi.responses import JSONResponse


class LocalOnly:
    """Refuses requests that another website or machine sends to this server."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            host = headers.get("host", "")
            origin = headers.get("origin")
            local = host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost")
            if not local or origin not in (None, f"http://{host}"):
                return await JSONResponse({"detail": "Local access only"}, 403)(scope, receive, send)
        await self.app(scope, receive, send)
