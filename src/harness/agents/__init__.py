"""Everything between the harness and a language model.

The rest of the harness describes an agent, hands over its tools and gets a checked answer. Which
program or API runs the model is decided by the backend, and nothing outside this package depends on it.
"""

from .contract import Agent, AgentFailed, Backend, NeedsLogin, Tool, Toolbox, ToolError, Work
from .service import Agents, Session

__all__ = [
    "Agent",
    "AgentFailed",
    "Agents",
    "Backend",
    "NeedsLogin",
    "Session",
    "Tool",
    "ToolError",
    "Toolbox",
    "Work",
]
