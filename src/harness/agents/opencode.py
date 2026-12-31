"""Runs an agent in OpenCode, without a window. OpenCode holds the login to the model.

It works in an empty folder, and every action except our own tools is denied. It starts tool_server
for them. Token receipts, reasoning and login errors are read from what it prints. The answer never is.

Confirmed on the lab PC with OpenCode 2.3.2: a --standalone run without a window that uses the login, the
config keys below, tool calls through MCP, and the format of the token receipts. --title, --model and
--thinking are in its help but were not tried. Not confirmed: several sessions at the same time, that it refuses a denied action without waiting for a
person, and what it prints when the login is missing.
"""

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from ..runner import Stopped
from . import tool_server
from .contract import AgentFailed, NeedsLogin, Work
from .tool_server import NAME

log = logging.getLogger(__name__)
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LAST_WORDS = 20  # Seconds that OpenCode gets to end by itself once the answer is saved.
SAID = {"reasoning": "thought", "text": "text"}
LOGIN = re.compile(
    r"\b(401|unauthori[sz]ed|log ?in|logged out|sign ?in|authenticat\w*|(token|session)( has)? expired)\b",
    re.I,
)


class OpenCode:
    name = "OpenCode"

    def command(self) -> list[str]:
        """Empty when it is not installed."""
        found = shutil.which("opencode")
        return [found] if found else []

    def problem(self) -> str:
        if self.command():
            return ""
        return "OpenCode was not found on this PC. Install it, or add it to PATH, and start the harness again"

    def run(self, work: Work) -> None:
        empty = work.folder / "work"
        empty.mkdir()
        setup = empty / "opencode.json"
        printed, errors = work.folder / "session.jsonl", work.folder / "errors.txt"
        receipts = Receipts(printed, work.said)
        try:
            setup.write_text(json.dumps(config(work), indent=2), encoding="utf-8")
            code = self._wait(work, empty, printed, errors, receipts)
        finally:
            setup.unlink(missing_ok=True)  # It holds the token.
            _report(work, receipts, final=True)
        if work.tools.saved:
            return
        said = f"{_tail(errors, 4000)}\n{_tail(printed, 4000)}"
        if not work.tools.calls and LOGIN.search(said):
            raise NeedsLogin("OpenCode has no valid login. Open OpenCode, log in, and try again")
        last = _tail(errors, 400).split("\n")[-1]
        raise AgentFailed(
            "OpenCode ended without an answer" + (f": {last}" if last else f" (exit code {code})")
        )

    def _wait(self, work: Work, empty: Path, printed: Path, errors: Path, receipts: "Receipts") -> int | None:
        with printed.open("wb") as out, errors.open("wb") as err:
            try:
                process = subprocess.Popen(
                    [*self.command(), *arguments(work)],
                    cwd=empty,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    creationflags=HIDDEN,
                    start_new_session=sys.platform != "win32",
                )
            except OSError as e:
                raise AgentFailed(f"OpenCode could not be started: {e}") from None
            end, done = time.monotonic() + work.seconds, 0.0
            try:
                while process.poll() is None:
                    if work.stop.wait(0.1):
                        raise Stopped
                    _report(work, receipts)
                    now = time.monotonic()
                    if work.tools.saved:
                        done = done or now
                        if now - done > LAST_WORDS:
                            break
                    elif now > end:
                        raise AgentFailed(f"No answer within {work.seconds / 60:g} minutes")
            finally:
                _end(process)
        return process.returncode


def arguments(work: Work) -> list[str]:
    """No session ID: OpenCode only accepts its own kind (ses_...) and makes one by itself."""
    agent = work.agent
    options = ["run", "--agent", agent.name, "--format", "json", "--thinking", "--archived", "--standalone"]
    options += ["--title", agent.title]
    if work.model:
        options += ["--model", work.model]
    return [*options, agent.message]


def config(work: Work) -> dict:
    agent, deny = work.agent, {"action": "*", "resource": "*", "effect": "deny"}
    server = [sys.executable, "-m", tool_server.__name__, work.address, work.token]
    return {
        "mcp": {"servers": {NAME: {"type": "local", "command": server, "codemode": False}}},
        "permissions": [deny],
        "agents": {
            agent.name: {
                "description": agent.description,
                "mode": "primary",
                "steps": agent.steps,
                "system": f"{work.instructions}\n\nYour tools can have {NAME}_ in front of their names.",
                "permissions": [deny, {"action": f"{NAME}_*", "resource": "*", "effect": "allow"}],
            }
        },
    }


def _tail(path: Path, size: int) -> str:
    return path.read_bytes()[-size:].decode("utf-8", "replace").strip()


def _end(process: subprocess.Popen) -> None:
    """OpenCode starts processes of its own, so all of them have to go."""
    if sys.platform == "win32":
        if process.poll() is None:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=30,
                creationflags=HIDDEN,
            )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    process.wait(10)


def _report(work: Work, receipts: "Receipts", final: bool = False) -> None:
    try:
        work.used(receipts.read(final))
    except OSError:
        log.warning("Usage receipt unavailable for %s", work.folder.name)


class Receipts:
    """Adds up the steps in the JSON lines and passes on what the model said. Reads complete lines only.
    Step IDs are unique within a session."""

    def __init__(
        self, path: Path, said: Callable[[str, str, float], None] = lambda kind, text, at: None
    ) -> None:
        self.path, self._said = path, said
        self.offset = 0
        self.seen: set[str] = set()
        self.input = self.output = self.cached = 0
        self.incomplete = False

    def read(self, final: bool = False) -> dict:
        if self.path.exists():
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                for line in stream:
                    if not final and not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    try:
                        event = json.loads(line)
                        self._consume(event)
                    except (ValueError, KeyError, TypeError, AttributeError):
                        self.incomplete = True
                    else:
                        self._pass_on(event)
        return {
            "input": self.input,
            "output": self.output,
            "cached": self.cached,
            "reported": bool(self.seen),
            "partial": self.incomplete or not self.seen,
        }

    def _pass_on(self, event: dict) -> None:
        """OpenCode prints a part once it is complete, with the time in milliseconds."""
        kind, part, at = SAID.get(event.get("type")), event.get("part"), event.get("timestamp")
        text = part.get("text") if isinstance(part, dict) else None
        if kind and isinstance(text, str) and text.strip():
            self._said(kind, text.strip(), at / 1000 if isinstance(at, int | float) else time.time())

    def _consume(self, event: dict) -> None:
        if event.get("type") != "step_finish":
            return
        part = event["part"]
        uid = part["id"]
        if not isinstance(uid, str) or not uid:
            raise ValueError("Missing step identifier")
        if uid in self.seen:
            return
        tokens = part["tokens"]
        cache = tokens.get("cache", {})
        # The native event separates cache and reasoning from uncached input and text output.
        values = (
            tokens["input"],
            tokens["output"],
            cache.get("read", 0),
            cache.get("write", 0),
            tokens.get("reasoning", 0),
        )
        if any(type(n) is not int or n < 0 for n in values):
            raise ValueError("Invalid token count")
        uncached, text, read, write, reasoning = values
        if tokens.get("total") is not None and tokens["total"] != sum(values):
            raise ValueError("Incompatible token accounting")
        self.seen.add(uid)
        self.input += uncached + read + write
        self.cached += read
        self.output += text + reasoning
