"""Starts TRACE32 PowerView and controls it over its Remote API.

How a script is followed to its end, and how a script error is found, is ported from t32mcp by
Lauterbach (Apache-2.0). See NOTICE.
"""

import csv
import io
import os
import queue
import shlex
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from lauterbach.trace32 import rcl

from .runner import Stopped

HOST = "127.0.0.1"
START_LIMIT = 120  # Seconds until a new PowerView must answer.
SCRIPT_LIMIT = 600
QUICK = 60
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Trace32Error(Exception):
    """The message is shown to the user."""


class Refused(Trace32Error):
    """TRACE32 answered with an error. The connection still works."""


class Lost(Trace32Error):
    """PowerView is gone, or does not listen yet."""


def powerviews() -> list[tuple[int, str]]:
    """Process ID and name of every PowerView on this PC. Only Windows can tell."""
    if sys.platform != "win32":
        return []
    listing = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq t32m*"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=30, creationflags=HIDDEN,
    ).stdout
    rows = [row for row in csv.reader(io.StringIO(listing)) if len(row) > 1 and row[1].isdigit()]
    # t32mcp is the MCP server of Lauterbach and no PowerView.
    return [(int(row[1]), row[0]) for row in rows if not row[0].lower().startswith("t32mcp")]


def close_all(started: subprocess.Popen | None) -> int:
    """Ends every PowerView, and the one that the last run started. Returns how many there were."""
    closed = 0
    if started and started.poll() is None:
        started.kill()
        started.wait()
        closed += sys.platform != "win32"
    end = time.monotonic() + 15
    found = powerviews()
    closed += len(found)
    while found:
        for pid, _ in found:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, creationflags=HIDDEN)
        time.sleep(0.3)
        found = powerviews()
        if found and time.monotonic() > end:
            raise Trace32Error(f"{found[0][1]} (process {found[0][0]}) could not be closed. Close it by hand")
    return closed


class Trace32:
    """One PowerView and the connection to it.

    Every call runs in a thread of its own. So Stop works while TRACE32 decodes for an hour, and a dialog
    that blocks PowerView cannot block the harness.
    """

    def __init__(self, stop: threading.Event):
        self._stop = stop
        self._api: rcl.Debugger | None = None
        self.process: subprocess.Popen | None = None

    def _call(self, work: Callable, what: str, limit: float | None, stoppable: bool = True):
        if stoppable and self._stop.is_set():
            raise Stopped
        answer: queue.Queue = queue.Queue()

        def worker():
            try:
                answer.put((work(), None))
            except BaseException as error:
                answer.put((None, error))

        threading.Thread(target=worker, name="trace32", daemon=True).start()
        end = time.monotonic() + limit if limit else None
        stopping = False
        while True:
            try:
                value, error = answer.get(timeout=0.1)
                break
            except queue.Empty:
                pass
            if stoppable and not stopping and self._stop.is_set():
                # A quick command may still finish, which keeps the connection usable.
                stopping, end = True, time.monotonic() + 2
            if end and time.monotonic() > end:
                self.disconnect()
                if stopping:
                    raise Stopped
                raise Trace32Error(f"TRACE32 did not finish {what} within {limit:g} s. Look for an open dialog in PowerView")
        if error is None:
            return value
        if isinstance(error, (rcl.CommandError, rcl.FunctionError)):
            raise Refused(f"{what}: {str(error.args[0]).strip() if error.args else 'failed'}")
        if isinstance(error, OSError):
            self.disconnect()
            raise Lost(f"The connection to TRACE32 was lost during {what}. PowerView may have been closed")
        raise Trace32Error(f"{what}: {error or type(error).__name__}")

    def _connected(self) -> "rcl.Debugger":
        if not self._api:
            raise Trace32Error("TRACE32 is not connected")
        return self._api

    @property
    def connected(self) -> bool:
        return self._api is not None

    def disconnect(self) -> None:
        """PowerView stays open, so the user can look at it."""
        api, self._api = self._api, None
        if api:
            # Closing alone would not wake a thread that waits for an answer.
            try:
                api.library._link._line._socket.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError):
                pass
            api.disconnect()

    def launch(self, command: str, port: int) -> str:
        """Runs the user's command and waits until PowerView answers. Returns its version."""
        try:
            socket.create_connection((HOST, port), 1).close()
        except OSError:
            pass
        else:
            raise Trace32Error(f"Port {port} is used by another program. Choose another API port")
        try:
            # Windows splits the command line itself, exactly as in a command prompt.
            self.process = subprocess.Popen(
                command if sys.platform == "win32" else shlex.split(command),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError) as error:
            raise Trace32Error(f"The launch command could not be started: {error}") from None
        end, problem = time.monotonic() + START_LIMIT, "nothing listens on the port"
        while time.monotonic() < end:
            try:
                # The first call sees every error as it is.
                self._api = self._call(lambda: rcl.connect(node=HOST, port=port, protocol="TCP", timeout=None), "the connection", QUICK)
                return str(self.ask_or("unknown", "VERSION.SOFTWARE()"))
            except Lost:
                pass
            except Trace32Error as error:
                problem = str(error)
                if "Minimum required software" in problem:
                    raise
            # A batch file ends with code 0 once PowerView runs.
            if self.process.poll():
                raise Trace32Error(f"TRACE32 ended at once with exit code {self.process.returncode}. Check the launch command and the license")
            if self._stop.wait(0.5):
                raise Stopped
        raise Trace32Error(
            f"TRACE32 does not answer on port {port} ({problem}). The launch command must turn on the Remote API there, "
            f"with --t32-api-rcl=TCP:{port} or with RCL=NETTCP and PORT={port} in its config file")

    def cmd(self, text: str, limit: float | None = QUICK, stoppable: bool = True) -> None:
        self._call(lambda: self._connected().cmd(text), text, limit, stoppable)

    def ask(self, text: str, limit: float | None = QUICK, stoppable: bool = True):
        """The value of a PRACTICE function."""
        return self._call(lambda: self._connected().fnc(text), text, limit, stoppable)

    def ask_or(self, default, text: str, stoppable: bool = True):
        """For functions that not every trace method or version has."""
        try:
            return self.ask(text, stoppable=stoppable)
        except Refused:
            return default

    def checked(self, text: str, limit: float | None) -> None:
        """For long commands, which can fail without saying so in their answer."""
        self.cmd("ERROR.RESet")
        self.cmd(text, limit)
        if self.ask("ERROR.OCCURRED()"):
            raise Refused(f"{text}: {self.ask('ERROR.MESSAGE()')}")

    def wait_for_script(self, say: Callable[[str], None], limit: float = SCRIPT_LIMIT) -> None:
        """Until no script is left. One that stopped at an error stays on the stack, but no longer runs."""
        end, halted, told = time.monotonic() + limit, 0, False
        while True:
            left = max(1, end - time.monotonic())
            if not self.ask("PRACTICE.StackDepth()", left):
                return
            running = self._call(lambda: self._connected()._get_practice_state(), "the script", left)
            # Two in a row, because a script that just starts looks the same.
            halted = 0 if running else halted + 1
            if halted >= 2:
                if self.ask("ERROR.OCCURRED()", left):
                    raise Trace32Error(self._script_error())
                if not told:
                    say("The script waits. Look for a dialog in PowerView")
                    told = True
            else:
                told = told and not running
            if time.monotonic() > end:
                raise Trace32Error(f"The script did not finish within {limit / 60:g} min")
            if self._stop.wait(0.2):
                raise Stopped

    def _script_error(self) -> str:
        command = str(self.ask("ERROR.CMDLINE()")).removeprefix("B::").strip()
        text = f"The script stopped at an error: {self.ask('ERROR.MESSAGE()')}"
        if command:
            text += f". Command: {command}"
        file = self.ask_or("", "PRACTICE.CALLER.FILE(0.)")
        if file:
            text += f". At: {file}, line {self.ask_or('?', 'PRACTICE.CALLER.LINE(0.)')}"
        return text

    def run_script(self, script: Path, copy: Path, say: Callable[[str], None]) -> str:
        """Runs a script in its own folder. Returns what it printed, which also goes to the file."""
        self.cmd("ERROR.RESet")
        try:
            self.cmd(f'AREA.OPEN A000 "{copy}" /Create /NoFileCache')
            logged = True
        except Refused as error:
            say(f"Its output cannot be saved. {error}")
            logged = False
        try:
            self.cmd(f'ChDir.DO "{script}"', SCRIPT_LIMIT)
            self.wait_for_script(say)
        finally:
            if logged and self.connected:
                try:
                    self.cmd("AREA.CLOSE A000", stoppable=False)
                except Trace32Error:
                    pass
        return copy.read_text("utf-8", "replace") if copy.exists() else ""


def source_file(name: object) -> bool:
    return bool(name) and os.path.isfile(str(name))
