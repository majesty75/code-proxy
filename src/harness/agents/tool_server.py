"""MCP server with the tools of one session, for a backend that runs in another process.

The backend starts it with the address of the harness and the token of the session. It holds no tools
and no logic: it asks the harness which tools there are, and passes every call on.
"""

import json
import sys
import urllib.error
import urllib.request
from functools import partial

import anyio
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent
from mcp.types import Tool as Description

NAME = "harness"
# A proxy of the company network must not see these calls.
direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(address: str, body: dict | None = None):
    """The text of an error goes to the agent."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(address, data, {"Content-Type": "application/json"})
    try:
        with direct.open(request, timeout=120) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())["detail"]
        except (ValueError, KeyError, TypeError):
            detail = None
        text = detail if isinstance(detail, str) else f"The harness answered with error {e.code}"
        raise RuntimeError(text) from None
    except OSError as e:
        raise RuntimeError(f"The harness does not answer: {e}") from None


async def serve(session: str) -> None:
    server = Server(NAME)

    @server.list_tools()
    async def tools() -> list[Description]:
        return [Description(**tool) for tool in await anyio.to_thread.run_sync(ask, session)]

    @server.call_tool(validate_input=False)  # The harness checks the arguments.
    async def call(name: str, arguments: dict) -> list[TextContent]:
        answer = await anyio.to_thread.run_sync(partial(ask, f"{session}/{name}", arguments))
        return [TextContent(type="text", text=json.dumps(answer, ensure_ascii=False))]

    async with stdio_server() as (incoming, outgoing):
        await server.run(incoming, outgoing, server.create_initialization_options())


if __name__ == "__main__":
    address, token = sys.argv[1:3]
    anyio.run(serve, f"{address}/api/agents/{token}")
