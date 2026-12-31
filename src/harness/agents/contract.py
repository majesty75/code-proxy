"""What an agent is, and what a backend has to do.

An agent has instructions and tools. It hands in its answer by calling its last tool, which checks it.
So a backend only has to let a model call tools, and never has to read an answer from its text.
"""

import hashlib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ValidationError

HERE = Path(__file__).resolve().parents[1]
SKILLS = next((p for p in (HERE / "skills", HERE.parents[1] / "skills") if p.is_dir()), HERE / "skills")


class AgentFailed(Exception):
    """No answer. The message is shown to the user."""


class NeedsLogin(AgentFailed):
    """No agent can work before the user has logged in."""


class ToolError(Exception):
    """A tool cannot answer. The message goes to the agent."""


class NoArguments(BaseModel):
    pass


@dataclass(frozen=True)
class Tool:
    """The name is also the name of the method that answers."""

    name: str
    description: str
    arguments: type[BaseModel] = NoArguments

    def schema(self) -> dict:
        """JSON schema of the arguments, as MCP and the APIs of models expect it."""
        return self.arguments.model_json_schema()


@dataclass(frozen=True)
class Agent:
    name: str
    description: str
    skill: str  # Folder below skills.
    tools: tuple[Tool, ...]
    final: str  # The tool that takes the answer.
    calls: int  # After that, only the final tool answers.
    steps: int  # After that, no tool answers.
    title: str
    # One line without special characters, because on Windows it can pass through a .cmd file.
    message: str

    def instructions(self) -> tuple[str, str]:
        """What the agent is told, and a short hash of its skill."""
        text = (SKILLS / self.skill / "SKILL.md").read_text(encoding="utf-8")
        digest = hashlib.sha256(text.encode()).hexdigest()[:12]
        body = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S).strip()
        return f"You run without a human, so never ask a question.\n\n{body}", digest


class Target(Protocol):
    """Answers the tools of one agent about one thing, with a method per tool."""

    saved: object | None  # The answer, once it was accepted.


class Toolbox:
    """The tools of one session. Every backend calls them here, so the limits and checks are always the same."""

    def __init__(
        self,
        agent: Agent,
        target: Target,
        progress: Callable[[str, dict], None] = lambda tool, arguments: None,
        answered: Callable[[str, dict, dict | str, float], None] = lambda tool, arguments, answer, at: None,
    ):
        """progress: is told of a valid call before it is answered. answered: of every call afterwards, with
        the answer, or the text of a refusal, and when it began in Unix seconds."""
        self.agent, self.calls = agent, 0
        self._target, self._progress, self._answered = target, progress, answered
        self._tools = {tool.name: tool for tool in agent.tools}

    @property
    def saved(self) -> bool:
        return self._target.saved is not None

    def call(self, name: str, arguments: dict) -> dict:
        at = time.time()
        try:
            answer = self._answer(name, arguments)
        except ToolError as e:
            self._answered(name, arguments, str(e), at)
            raise
        self._answered(name, arguments, answer, at)
        return answer

    def _answer(self, name: str, arguments: dict) -> dict:
        tool, final = self._tools.get(name), self.agent.final
        if not tool:
            raise ToolError(f"Unknown tool {name}")
        self.calls += 1
        if self.calls > self.agent.steps:
            raise ToolError(f"All {self.agent.steps} calls are used")
        if self.calls > self.agent.calls and name != final:
            raise ToolError(f"All {self.agent.calls} calls are used. Call {final} with what you have")
        try:
            values = tool.arguments.model_validate(arguments).model_dump()
        except ValidationError as e:
            wrong = "; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in e.errors())
            raise ToolError(f"Wrong arguments for {name}: {wrong}") from None
        self._progress(name, values)
        return getattr(self._target, name)(**values)


# Tokens of one session: input (with cached), output (with reasoning), cached, reported and partial.
# reported: the backend said something about tokens. partial: some of it is missing or unreadable.
NO_RECEIPT = {"input": 0, "output": 0, "cached": 0, "reported": False, "partial": True}


@dataclass(frozen=True)
class Work:
    """One session of one agent."""

    tools: Toolbox
    instructions: str
    folder: Path  # New and empty, for what the backend wants to keep.
    model: str  # Empty: the one that the backend uses by itself.
    seconds: float
    stop: threading.Event
    used: Callable[[dict], None]  # Takes the tokens so far, as in NO_RECEIPT. Never a difference.
    # Takes what the model says, a finished part at a time: "thought" or "text", the words, and when in
    # Unix seconds. It is only shown. Not every model shows its reasoning.
    said: Callable[[str, str, float], None]
    # Only for a backend that runs the tools in another process: the harness answers them below
    # <address>/api/agents/<token>. Any other backend calls tools.call() directly.
    address: str
    token: str

    @property
    def agent(self) -> Agent:
        return self.tools.agent


class Backend(Protocol):
    name: str  # Shown to the user, and kept with every answer.

    def problem(self) -> str:
        """Why no agent can work now, or empty. Asked often, so it must be quick."""

    def run(self, work: Work) -> None:
        """Returns once work.tools.saved is true.

        Otherwise raises NeedsLogin, AgentFailed, or Stopped soon after work.stop is set. Nothing it
        started may be left when it returns or raises. The agent gets the tools in work.tools and no others.
        """
