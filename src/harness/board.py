"""Runs commands on the board over ADB."""

import os
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .runner import Run, StepFailed, Stopped

DATA = "/data"
MODULE = "ufsstor"  # Name of the driver once it is loaded, whatever its file is called.
SHELL, EXIT = "harness-shell=", "harness-exit="  # Marks our own lines in the output.


def adb_command() -> list[str]:
    adb = shutil.which("adb")
    if not adb:
        raise StepFailed("adb was not found on this PC")
    return [adb]


class Process:
    """A running adb command. A thread collects its output, so nothing blocks when the board goes silent."""

    def __init__(self, args: list[str], copy: Path | None = None):
        try:
            self._process = subprocess.Popen(
                [*adb_command(), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as error:
            raise StepFailed(f"adb could not be started: {error}") from None
        self.shell: int | None = None  # Process ID of the shell on the board.
        self.exit: int | None = None  # Exit code on the board. None: it never arrived.
        self._lines: queue.Queue[str] = queue.Queue()
        self._reader = threading.Thread(target=self._read, args=(copy,), daemon=True)
        self._reader.start()

    def _read(self, copy: Path | None) -> None:
        with copy.open("wb") if copy else open(os.devnull, "wb") as out:
            for raw in self._process.stdout:
                # A progress display overwrites its line, so only its last state counts.
                line = raw.decode("utf-8", "replace").rstrip("\r\n").rsplit("\r", 1)[-1]
                # The tester may not end its last line, so our mark can follow its text.
                text, exit_mark, code = line.partition(EXIT)
                if line.startswith(SHELL) and line[len(SHELL) :].isdigit():
                    self.shell = int(line[len(SHELL) :])
                    continue
                if exit_mark and code.isdigit():
                    self.exit = int(code)
                    if not text:
                        continue
                    line, raw = text, text.encode() + b"\n"
                out.write(raw)
                out.flush()
                self._lines.put(line)

    @property
    def code(self) -> int | None:
        """Exit code of adb itself."""
        return self._process.returncode

    @property
    def running(self) -> bool:
        return self._process.poll() is None

    def lines(self) -> list[str]:
        """The lines since the last call. After the end this waits for the rest."""
        if not self.running:
            self._reader.join(5)
        found = []
        while True:
            try:
                found.append(self._lines.get_nowait())
            except queue.Empty:
                return found

    def kill(self) -> None:
        self._process.kill()
        self._process.wait()


class Board:
    """The one board of a run. Every command names it, so another connected board is never touched."""

    def __init__(self, run: Run, serial: str):
        self._run, self._serial = run, serial

    def _start(self, *args: str, copy: Path | None = None) -> Process:
        return Process(["-s", self._serial, *args], copy)

    def _finish(self, process: Process, what: str, limit: float, stoppable: bool = True) -> str:
        end, lines = time.monotonic() + limit, []
        while process.running:
            if stoppable and self._run.stop.is_set():
                process.kill()
                raise Stopped
            if time.monotonic() > end:
                process.kill()
                raise StepFailed(
                    f"{what} did not finish within {limit:g} s. {_last(lines + process.lines())}".strip()
                )
            lines += process.lines()
            time.sleep(0.02)
        return "\n".join(lines + process.lines()).strip()

    def adb(self, *args: str, limit: float = 60) -> str:
        """An adb command that must succeed."""
        text = f"adb -s {self._serial} {' '.join(args)}"
        self._run.log("tester", text)
        process = self._start(*args)
        output = self._finish(process, text, limit)
        if process.code:
            raise StepFailed(f"{text} failed: {_last(output.splitlines()) or 'no output'}")
        return output

    def shell(self, script: str, limit: float = 60, stoppable: bool = True) -> tuple[int, str]:
        """Exit code and output. Old boards do not pass the exit code through adb, so the script prints it."""
        process = self._start("shell", f"(\n{script}\n)\necho {EXIT}$?")
        output = self._finish(process, script, limit, stoppable)
        if process.exit is None:
            raise StepFailed(f"The board did not finish: {script}. {_last(output.splitlines())}".strip())
        return process.exit, output

    def must(self, script: str, limit: float = 60) -> str:
        """A shell command that must succeed."""
        self._run.log("host", script)
        code, output = self.shell(script, limit)
        if code:
            raise StepFailed(
                f"{script} failed with exit code {code}: {_last(output.splitlines()) or 'no output'}"
            )
        return output

    def root(self) -> None:
        self.adb("root")
        # adbd restarts, so the board is gone for a moment.
        end, problem = time.monotonic() + 30, ""
        while time.monotonic() < end:
            try:
                code, user = self.shell("id -u", 10)
                if not code and user == "0":
                    return
                problem = f"commands run as user {user}, not as root"
            except StepFailed as error:
                problem = str(error)
            self._run.wait(0.5)
        raise StepFailed(f"The board did not come back as root: {problem}")

    def push(self, file: Path) -> None:
        self.adb("push", str(file), f"{DATA}/{file.name}", limit=600)

    def loaded(self) -> bool:
        code, output = self.shell("lsmod")
        if code:
            raise StepFailed(f"lsmod failed: {_last(output.splitlines())}")
        return any(line.split()[:1] == [MODULE] for line in output.splitlines())

    def reload_driver(self, name: str) -> None:
        if self.loaded():
            self.must(f"rmmod {MODULE}.ko")
            if self.loaded():
                raise StepFailed("The old driver is still loaded after rmmod")
        self.must(f"insmod {shlex.quote(f'{DATA}/{name}')}", 120)
        if not self.loaded():
            raise StepFailed(f"insmod reported no error, but lsmod does not list {MODULE}")
        self._run.log("host", f"lsmod lists {MODULE}")

    def start(self, command: str, copy: Path) -> Process:
        """Starts a command in /data. Its whole output goes to the file."""
        script = f"cd {DATA} || exit 1\ntrap 'echo {EXIT}$?' EXIT\necho {SHELL}$$\n{command}\nexit $?"
        return self._start("shell", script, copy=copy)

    def end(self, tester: str, process: Process | None = None) -> bool:
        """Kills the tester on the board, and first the shell that could start the next command. False if it survives."""
        first = f"kill -9 {process.shell} 2>/dev/null\n" if process and process.shell else ""
        name = shlex.quote(tester)
        code, _ = self.shell(
            f'{first}for i in 1 2 3 4 5 6 7 8 9 10; do\np=$(pidof {name})\n[ -z "$p" ] && exit 0\nkill -9 $p\nsleep 0.3\ndone\nexit 1',
            30,
            stoppable=False,
        )
        if process and process.running:
            process.kill()
        return code == 0

    def is_running(self, tester: str) -> bool:
        return self.shell(f"pidof {shlex.quote(tester)}")[0] == 0


def _last(lines: list[str]) -> str:
    return next((line.strip()[:300] for line in reversed(lines) if line.strip()), "")


def runs(command: str, tester: str) -> bool:
    """Does this command start the copy of the tester in /data? The shell does not find it by its name alone."""
    return bool(re.search(rf"(?<![\w./-])(?:\./|{DATA}/){re.escape(tester)}(?![\w./-])", command))
