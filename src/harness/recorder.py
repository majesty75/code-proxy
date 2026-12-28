"""Records one test: board, TRACE32, recording, export and import of the coverage.

Every step is plain code. The steps and their order are described in PLAN.md.
"""

import json
import logging
import re
import shlex
import shutil
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .board import DATA, Board, Process
from .configuration import Settings
from .coverage import Coverage, CoverageError, moved
from .insights.evidence import closures
from .runner import Run, StepFailed, Stopped
from .telemetry import Samples
from .trace32 import Refused, Trace32, Trace32Error, close_all, source_file

log = logging.getLogger(__name__)

MIN_RECORDS = 100
BURST_SECONDS = 1
TL_INIT_LIMIT = 300
EXPORT_LIMIT = 3600
ARMED, STREAM = 1, 5  # Values of Trace.STATE() and Analyzer.MODE().
MINUTE = 60
SAMPLES = 40  # Records that are checked for source code.
NOT_STARTED = (126, 127)  # Exit codes of a shell that could not start the command.
SIGNALS = range(129, 160)  # Exit codes of a shell whose command was ended by a signal, such as a crash.


class Lines:
    """Shows the output of a test without flooding the page. The file has all of it."""

    BURST, PAUSE, TAIL = 100, 2.0, 10

    def __init__(self, run: Run, file: str):
        self._run, self._file = run, file
        self._free, self._next, self._held = self.BURST, 0.0, []
        self._hidden = 0

    def show(self, lines: list[str]) -> None:
        for line in lines:
            if not line.strip():
                continue
            now = time.monotonic()
            if self._free or now >= self._next:
                self._free = max(0, self._free - 1)
                self._next = now + self.PAUSE
                self._skip(self._held)
                self._held = []
                self._run.log("host", line[:500])
            else:
                self._held.append(line)
                if len(self._held) > self.TAIL:
                    self._held.pop(0)
                    self._hidden += 1

    def _skip(self, held: list[str]) -> None:
        self._hidden += len(held)
        if self._hidden:
            self._run.log("host", f"… {self._hidden:,} more lines in {self._file}")
        self._hidden = 0

    def end(self) -> None:
        """The last lines matter most, so they are always shown."""
        self._skip([])
        for line in self._held:
            self._run.log("host", line[:500])
        self._held = []


class Recorder:
    """The pipeline of a real run."""

    simulated = False

    def __init__(
        self,
        folder: Path,
        file: Callable[[str, str], Path],
        coverage: Coverage,
        axf_is_read: Callable[[str], bool],
        imported: Callable[[], None],
        source: Callable[[int], Path],
    ):
        """file: finds a file of a project by its kind and hash. axf_is_read: the AXF has been analysed.
        imported: called when the coverage store has changed. source: the firmware source folder of a project."""
        self._folder, self._file, self._coverage = folder, file, coverage
        self._axf_is_read, self._imported, self._source = axf_is_read, imported, source
        self._powerview = None  # The process that the last run started.

    def __call__(self, run: Run) -> str:
        source = self._source(run.project_id)
        recording = Recording(run, self._file, self._coverage, self._axf_is_read, self._imported, source)
        try:
            recording.make_folder(self._folder)
            with recording.board_time():
                recording.prepare_board()
                recording.check_trace(self._powerview)
                recording.record()
                recording.export()
            return recording.merge()
        except (Trace32Error, StepFailed, Stopped) as error:
            recording.problem = str(error) or "Stopped by the user"
            if isinstance(error, Trace32Error):
                raise StepFailed(recording.problem) from None
            raise
        except Exception as error:
            recording.problem = f"Unexpected error: {error}"
            raise
        finally:
            self._powerview = recording.trace32.process or self._powerview
            recording.trace32.disconnect()
            run.report(powerview=None)
            recording.save()


class Recording:
    def __init__(
        self,
        run: Run,
        file: Callable,
        coverage: Coverage,
        axf_is_read: Callable,
        imported: Callable,
        source: Path,
    ):
        self.run, self.source = run, source
        self._coverage, self._axf_is_read, self._imported = coverage, axf_is_read, imported
        hashes = run.inputs["hashes"]
        self.driver, self.tester, self.axf = (
            file(kind, hashes[kind]) for kind in ("driver", "tester", "axf")
        )
        self.core, self.sha = run.inputs["core"], hashes["axf"]
        self.board = Board(run, run.inputs["device"])
        self.trace32 = Trace32(run.stop, self.powerview)
        self.folder: Path | None = None
        self.problem = ""
        self.ended = ""  # Why the test did not run to its end: "stopped", "timeout" or "".
        self.limits: list[str] = []  # Why lines that were not hit may have run anyway.
        self.flow_errors: int | None = None

    def say(self, text: str) -> None:
        self.run.log("trace32", text)

    def powerview(self, state: dict) -> None:
        """Shows what PowerView does, and logs when it is blocked and when it goes on."""
        blocked = ("dialog", "stuck")
        before = (self.run.result.get("powerview") or {}).get("state")
        self.run.report(powerview=state)
        if state["state"] == before:
            return
        if state["state"] == "dialog":
            self.say(f"PowerView is blocked by a message: {state['text']}")
        elif state["state"] == "stuck":
            self.say(f"PowerView does not answer and does no work, during {state['doing']}")
        elif before in blocked:
            self.say("PowerView goes on")

    @contextmanager
    def board_time(self) -> Iterator[None]:
        """Reports how long this run needed the board and TRACE32, also when it fails."""
        began = time.monotonic()
        try:
            yield
        finally:
            self.run.report(board_seconds=round(time.monotonic() - began, 1))

    # The run folder

    def make_folder(self, data: Path) -> None:
        self.run.start("board")
        # Windows does not allow some characters in a folder name, nor a dot at its end.
        project = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", self.run.inputs["project"]).strip(" .") or "project"
        root = Path(self.run.settings["artifact_folder"] or data / "runs").expanduser().resolve() / project
        # A new database starts at run 1 again, and must not mix its files with older ones.
        name, n = f"run-{self.run.id:04}", 1
        try:
            while (root / name).exists():
                n += 1
                name = f"run-{self.run.id:04}-{n}"
            self.folder = root / name
            self.folder.mkdir(parents=True)
        except OSError as error:
            self.folder = None
            raise StepFailed(f"The artifact folder cannot be used: {error}") from None
        self.run.report(folder=str(self.folder))

    def save(self) -> None:
        """Writes the record of this run next to its files."""
        if not self.folder:
            return
        if self.problem:
            self.run.steps = {
                step: "failed" if state == "started" else state for step, state in self.run.steps.items()
            }
        record = {
            "run": self.run.id,
            "inputs": self.run.inputs,
            "steps": self.run.steps,
            "problem": self.problem,
            **{
                k: v
                for k, v in self.run.result.items()
                if k not in ("folder", "files", "deadline", "powerview")
            },
        }
        try:
            (self.folder / "result.json").write_text(json.dumps(record, indent=2), "utf-8")
            self.list_files()
        except OSError:
            log.exception("The record of run %s could not be saved", self.run.id)

    def list_files(self) -> None:
        self.run.report(
            files=[
                {"name": f.name, "size": f.stat().st_size}
                for f in sorted(self.folder.iterdir())
                if f.is_file()
            ]
        )

    # Steps 1 to 5: the board

    def prepare_board(self) -> None:
        run, board = self.run, self.board
        board.adb("get-state")
        board.root()
        run.log("host", "ready, commands run as root")
        # A tester that is left over would keep the driver busy and its own file locked.
        if board.is_running(self.tester.name):
            run.log("host", f"ending a {self.tester.name} that still runs")
            if not board.end(self.tester.name):
                raise StepFailed(f"An old {self.tester.name} cannot be killed. Restart the board")
        run.done()

        run.start("push")
        for file in (self.driver, self.tester):
            board.push(file)
            run.log("host", f"{DATA}/{file.name} written")
        run.done()

        run.start("driver")
        board.reload_driver(self.driver.name)
        run.done()

        run.start("chmod")
        board.must(f"chmod +x {shlex.quote(f'{DATA}/{self.tester.name}')}")
        run.done()

        run.start("tl_init")
        command = f"{shlex.quote(f'./{self.tester.name}')} -i tl_init"
        run.log("tester", command)
        output, process = self._test(command, "tl_init.log", TL_INIT_LIMIT)
        if self.ended == "stopped":
            raise Stopped
        if self.ended:
            raise StepFailed(f"tl_init did not finish within {TL_INIT_LIMIT} s")
        if not output["passed"]:
            raise StepFailed(
                f"tl_init did not print PASSED (exit code {process.exit}). If the core was left halted, restart the board"
            )
        run.log("device", "initialised, tl_init PASSED")
        run.done()

    def _test(
        self, command: str, file: str, limit: float, watch: Callable[[dict], None] = lambda counts: None
    ) -> tuple[dict, Process]:
        """Runs a tester command to its end, or until the limit or Stop. Counts the lines with a result."""
        process = self.board.start(command, self.folder / file)
        lines, counts = Lines(self.run, file), {"passed": 0, "failed": 0}
        end = time.monotonic() + limit if limit else None

        def read() -> None:
            new = process.lines()
            for name in counts:
                counts[name] += sum(bool(re.search(rf"\b{name.upper()}\b", line)) for line in new)
            lines.show(new)

        try:
            while process.running and not self.ended:
                read()
                watch(counts)
                if self.run.stop.wait(0.1):
                    self.ended = "stopped"
                elif end and time.monotonic() > end:
                    self.ended = "timeout"
        finally:
            # Also when TRACE32 fails, so the board is not left with a test that nobody watches.
            if process.running:
                self.run.log("tester", f"ending {self.tester.name} on the board")
                try:
                    if not self.board.end(self.tester.name, process):
                        self.run.log(
                            "host",
                            f"{self.tester.name} could not be killed. Restart the board before the next run",
                        )
                except StepFailed as error:
                    self.run.log("host", str(error))
                process.kill()
            read()
            lines.end()
        return counts, process

    # Steps 6 to 9: TRACE32 and the check of the trace

    def check_trace(self, old) -> None:
        run, t32 = self.run, self.trace32
        settings = run.settings["cores"][self.core]
        run.start("trace32")
        closed = close_all(old)
        self.say(f"{closed} old TRACE32 closed" if closed else "no old TRACE32 was open")
        self.say(settings["launch"])
        version = t32.launch(settings["launch"], settings["port"])
        t32.wait_for_script(self.say)  # The launch command or the TRACE32 set-up can start one.
        self.say(f"PowerView {version} answers on port {settings['port']}")
        run.done()

        run.start("cmm")
        script = Path(run.inputs["cmm"])
        self.say(f'ChDir.DO "{script}"')
        try:
            printed = t32.run_script(script, self.folder / "cmm.log", self.say)
        finally:
            self.list_files()
        for line in [line for line in printed.splitlines() if line.strip()][-20:]:
            self.say(line.strip()[:500])
        state = str(t32.ask("STATE.TARGET()"))
        if "down" in state.lower():
            raise StepFailed(f"The script finished, but TRACE32 is not attached to {self.core}: {state}")
        if not t32.ask("STATE.RUN()"):
            self.say("the core was halted, Go")
            t32.cmd("Go")
        run.log(
            "powertrace", f"attached to {self.core}, trace method {t32.ask_or('unknown', 'Trace.METHOD()')}"
        )
        run.done()

        run.start("arm")
        self._arm()
        run.done()

        run.start("burst")
        run.wait(BURST_SECONDS)
        t32.cmd("Trace.OFF")
        burst = {"records": int(t32.ask("Trace.RECORDS()", 300))}
        run.report(burst=burst)
        run.log("powertrace", f"{burst['records']:,} records")
        if burst["records"] < MIN_RECORDS:
            raise StepFailed(f"Burst check: {burst['records']} records, at least {MIN_RECORDS} needed")
        burst["flow_errors"] = self._count("FLOWERROR", 600)
        burst["fifo_overflows"] = self._count("FIFOFULL", 600)
        run.report(burst=burst)
        self.say(f"{burst['flow_errors']:,} flow errors, {burst['fifo_overflows']:,} FIFO overflows")
        # The whole recording is counted again after the test. Overflows there leave only its hits.
        strict = run.settings["check_fifo"]
        if burst["flow_errors"] or (strict and burst["fifo_overflows"]):
            allowed = "none are allowed" if strict else "no flow error is allowed"
            raise StepFailed(
                f"Burst check: {burst['flow_errors']:,} flow errors and {burst['fifo_overflows']:,} FIFO overflows, {allowed}"
            )
        if burst["fifo_overflows"]:
            self.say("The FIFO check is off in Project setup, so the run goes on")
        self._check_source(burst)
        run.done()

    def _arm(self) -> None:
        self.trace32.cmd("Trace.Init")
        self.trace32.cmd("Trace.Arm")
        state = self.trace32.ask("Trace.STATE()")
        if state != ARMED:
            raise StepFailed(f"The trace is not armed after Trace.Arm (state {state})")
        self.run.log("powertrace", "Trace.Arm")

    def _count(self, what: str, limit: float | None) -> int:
        try:
            self.trace32.cmd(f"Trace.Find {what} /ALL", limit)
        except Refused as error:
            if "not found" not in str(error).lower():
                raise
            return 0
        found = int(self.trace32.ask("FOUND.COUNT()"))
        if what == "FLOWERROR" and not found:
            # Also counts hard errors: trace data that TRACE32 cannot read at all.
            found = int(self.trace32.ask_or(0, "Trace.FLOW.ERRORS()"))
        return found

    def _check_source(self, burst: dict) -> None:
        """Do recorded addresses lead to source files on this PC? Library code may have none, so one is enough."""
        checked, seen, missing = self._sources(burst["records"])
        folders = None
        if missing and not seen:
            # The AXF holds the paths of the build PC. The project knows where the same files are here.
            folders = next((f for name in dict.fromkeys(missing) if (f := moved(self.source, name))), None)
        if folders:
            self.say(f"The source was built in {folders[0]}. On this PC it is in {folders[1]}")
            try:
                self.trace32.cmd('sYmbol.SourcePATH.Translate "{}" "{}"'.format(*folders))
                self.trace32.cmd("sYmbol.SourceRELOAD")
                checked, seen, missing = self._sources(burst["records"])
            except Refused as error:
                self.say(f"TRACE32 did not take the source folder: {error}")
        burst |= {"source_checked": checked, "source_seen": seen}
        self.run.report(burst=burst)
        if not checked:
            raise StepFailed("Burst check: no record has a program address, so the trace cannot be decoded")
        if not seen and folders:
            # The symbols are right, because the project has the file. The coverage does not need TRACE32 to show it.
            self.say("TRACE32 still does not show the source. The harness finds it, so the run goes on")
            return
        if not seen:
            raise StepFailed(
                f"Burst check: TRACE32 names the source file {missing[0]}, but it is neither there nor in the firmware source folder of the project. Check the folder in Project setup"
                if missing
                else "Burst check: TRACE32 knows no source for the recorded code. Check that the CMM script loads the AXF with symbols"
            )
        self.say(f"source found for {seen} of {checked} checked addresses")

    def _sources(self, count: int) -> tuple[int, int, list[str]]:
        """Of some recorded addresses: how many there are, how many have a source file here, and the paths that do not."""
        t32 = self.trace32
        first = int(t32.ask("Trace.FIRST()"))
        spread = [first + count * i // SAMPLES for i in range(SAMPLES)]
        # Not every record carries an address, so a dense stretch follows the spread one.
        dense = range(first + count // 2, first + min(count, count // 2 + 5 * SAMPLES))
        checked = seen = 0
        missing = []
        for record in dict.fromkeys([*spread, *dense]):
            if checked >= SAMPLES or (seen and record not in spread):
                break
            address = str(t32.ask_or("", f"Trace.RECORD.ADDRESS({record}.)"))
            if not re.search(r"[1-9a-fA-F]", address.rsplit(":", 1)[-1].removeprefix("0x")):
                continue
            checked += 1
            name = str(t32.ask_or("", f"sYmbol.SOURCEFILE({address})"))
            if source_file(name):
                seen += 1
            elif name:
                missing.append(name)
        return checked, seen, missing

    # Step 10: the recording

    def record(self) -> None:
        run, t32 = self.run, self.trace32
        run.start("record")
        self._arm()
        minutes = run.settings["timeout_minutes"]
        if minutes:
            run.report(deadline=time.time() + minutes * MINUTE)
        command = run.inputs["command"]
        run.log("tester", command)
        began, samples = time.monotonic(), Samples()
        next_look, next_word, over = 0.0, began + 5, False

        def ended_early() -> bool:
            state = t32.ask("Trace.STATE()", stoppable=False)  # Stop must not cost us the recording.
            if state != ARMED:
                self.limits.append("the recording ended before the test")
                run.log(
                    "powertrace",
                    f"The recording ended before the test (state {state}). The trace file or the disk may be full",
                )
            return state != ARMED

        def watch(counts: dict) -> None:
            nonlocal next_look, next_word, over
            now = time.monotonic()
            if over or now < next_look:
                return
            next_look = now + 2
            if ended_early():
                over = True
                return
            if not samples.due(now - began):
                return
            records = t32.ask_or(None, "Trace.RECORDS()", stoppable=False)
            if records is None:
                return
            run.report(samples=samples.add(now - began, int(records), counts))
            if now >= next_word:
                next_word = now + 30
                run.log("powertrace", f"{int(records):,} records")

        try:
            counts, process = self._test(command, "tester.log", minutes * MINUTE, watch)
        finally:
            run.report(deadline=None)
        # From here on, Stop means: give up the export too.
        run.stop.clear()
        if not over:
            ended_early()
        state = str(t32.ask("STATE.TARGET()", stoppable=False))
        t32.cmd("Trace.OFF")
        if "running" not in state.lower() or re.search("reset|down", state.lower()):
            # A halted core runs nothing, and a reset can switch the trace off without a flow error.
            self.limits.append("the core did not run to the end of the test")
            run.log("powertrace", f"The core does not run after the test: {state}")

        test = counts | {"exit_code": process.exit, "ended": self.ended or "finished"}
        if self.ended:
            self.limits.append(
                "the test was stopped"
                if self.ended == "stopped"
                else f"the test timed out after {minutes} min"
            )
        elif process.exit is None:
            test["ended"] = "lost"
            self.limits.append("the connection to the test broke")
        elif process.exit in NOT_STARTED:
            self.limits.append("a command of the test could not be started")
        elif process.exit in SIGNALS:
            self.limits.append("the test crashed or was killed")
        run.report(test=test)
        run.log(
            "host",
            {
                "finished": f"exit code {process.exit}, {counts['passed']:,} lines with PASSED, {counts['failed']:,} with FAILED",
                "stopped": "stopped by the user",
                "timeout": f"timed out after {minutes} min",
                "lost": "ADB ended without an exit code. The board may have restarted",
            }[test["ended"]],
        )
        if process.exit in NOT_STARTED and not counts["passed"] + counts["failed"]:
            raise StepFailed(
                f"The test did not start (exit code {process.exit}), so nothing was merged. Check the test command and tester.log"
            )

        # Waits until TRACE32 has received everything that PowerTrace still holds.
        seconds = time.monotonic() - began
        records = int(t32.ask("Trace.RECORDS()", None))
        run.log("powertrace", f"{records:,} records in all")
        size = t32.ask_or(0, "Trace.SIZE()") or 0
        if t32.ask_or(None, "Analyzer.MODE()") != STREAM and 0.99 * size <= records <= size:
            self.limits.append("the trace buffer was full")
            run.log(
                "powertrace",
                "The trace buffer was full, so part of the test is missing. STREAM mode avoids this",
            )
        run.report(records=records, samples=samples.add(seconds, records, counts))
        run.done()

    # Step 11: the export

    def export(self) -> None:
        run, t32 = self.run, self.trace32
        run.start("export")
        as_json = run.inputs["export_format"] == "json"
        try:
            self.say("Break")
            t32.cmd("Break")
            end = time.monotonic() + 10
            while t32.ask("STATE.RUN()"):
                if time.monotonic() > end:
                    raise StepFailed(f"Core {self.core} does not halt, so the recording cannot be decoded")
                run.wait(0.2)
            # The reset also restores the default settings, so they are set after it.
            t32.cmd("COVerage.RESet")
            t32.cmd("COVerage.METHOD INCremental")
            t32.cmd("COVerage.Option.SourceMetric ObjectCode")
            self.say("COVerage.ADD decodes the recording. This can take long")
            t32.checked("COVerage.ADD", None)
            t32.checked(f'COVerage.SAVE "{self.folder / "coverage.acd"}"', EXPORT_LIMIT)
            self.say("coverage.acd saved")
            self._check_recording()
            if as_json:
                self.say("ISTATistic.ADD counts the executions")
                try:
                    t32.cmd("ISTATistic.RESet")
                    t32.checked("ISTATistic.ADD", None)
                except Refused as error:
                    as_json = False
                    self.say(f"There will be no JSON export. {error}")
        finally:
            self._resume()

        self._export("COVerage.EXPORT.ListLine", "results.xml", b"</TRACE32>")
        self.list_files()
        if as_json:
            self._extra(
                "JSON export", lambda: self._export("COVerage.EXPORT.JSON", "results.json", (b"}", b"]"))
            )
        if run.settings["keep_trace"]:
            self._extra("raw trace", self._keep_trace)
        run.log("store", "export complete")
        run.done()

    def _check_recording(self) -> None:
        """The same checks as in the burst, now for the whole recording."""
        self.say("looking for errors in the whole recording")
        try:
            self.flow_errors = self._count("FLOWERROR", None)
            overflows = self._count("FIFOFULL", None)
        except Refused as error:
            self.say(str(error))
            overflows = None
        if overflows is None:
            self.limits.append("the number of FIFO overflows is unknown")
        elif overflows:
            self.limits.append(f"{overflows:,} FIFO overflows")
        self.run.report(trace={"flow_errors": self.flow_errors, "fifo_overflows": overflows})
        self.say(f"{_number(self.flow_errors)} flow errors, {_number(overflows)} FIFO overflows")

    def _resume(self) -> None:
        """Lets the core run again. With AutoArm or AutoInit on, this would overwrite or clear the recording."""
        if not self.trace32.connected:
            self.say(
                f"Core {self.core} may still be halted. PowerView is closed when the next run starts. If tl_init fails then, restart the board"
            )
            return
        try:
            self.trace32.cmd("Trace.AutoArm OFF", stoppable=False)
            self.trace32.cmd("Trace.AutoInit OFF", stoppable=False)
            self.trace32.cmd("Go", stoppable=False)
            self.say("Go, the core runs again")
        except Trace32Error as error:
            self.say(f"The core could not be started again. {error}")

    def _export(self, command: str, name: str, end: bytes | tuple[bytes, ...]) -> None:
        file = self.folder / name
        self.say(f"{command} {name}")
        self.trace32.checked(f'{command} "{file}"', EXPORT_LIMIT)
        try:
            with file.open("rb") as f:
                f.seek(max(0, file.stat().st_size - 200))
                complete = f.read().rstrip(b"\0\r\n\t ").endswith(end)
        except OSError:
            raise StepFailed(f"TRACE32 reported no error, but {name} was not written") from None
        if not complete:
            raise StepFailed(f"{name} is not complete")

    def _extra(self, what: str, work: Callable[[], None]) -> None:
        """The store only needs the XML, so nothing that goes wrong here costs the coverage. Stop only skips it."""
        try:
            work()
        except (Trace32Error, StepFailed, OSError) as error:
            self.say(f"The {what} was not saved, the coverage is not affected. {error}")
        except Stopped:
            self.run.stop.clear()
            self.say(f"Saving the {what} was stopped, the coverage is not affected")
        self.list_files()

    def _keep_trace(self) -> None:
        stream = self.trace32.ask_or(None, "Analyzer.MODE()") == STREAM
        self.say(f"saving the raw trace, {shutil.disk_usage(self.folder).free / 2**30:,.0f} GB are free")
        self.trace32.checked(
            f'{"Trace.STREAMSAVE" if stream else "Trace.SAVE"} "{self.folder / "trace.sad"}"', None
        )
        self.say("raw trace saved")

    # Into the coverage store

    def merge(self) -> str:
        run = self.run
        run.start("coverage")
        verdict = "quarantine" if self.flow_errors != 0 else "hits_only" if self.limits else "accept"
        run.report(verdict=verdict, limits=self.limits)
        if verdict == "quarantine":
            raise StepFailed(
                f"The recording has {_number(self.flow_errors)} flow errors, so its coverage cannot be trusted and was not merged. The export is kept in the run folder"
            )
        run.log(
            "store",
            "every check passed, so lines without a hit count as missed"
            if verdict == "accept"
            else f"only hits count, because {' and '.join(self.limits)}",
        )
        if not self._axf_is_read(self.sha):
            run.log("elf", "waiting until the AXF is read")
            end = time.monotonic() + 1800
            while not self._axf_is_read(self.sha) and time.monotonic() < end:
                run.wait(0.5)
        known = self._coverage.gap_list(run.project_id, self.core, self.sha)
        try:
            added = self._coverage.add(
                run.project_id,
                self.folder / "results.xml",
                self.axf,
                self.sha,
                self.core,
                run.inputs["command"],
                verdict == "accept",
                run.id,
            )
        except CoverageError as error:
            raise StepFailed(f"{error}. The export is kept in the run folder") from None
        run.log("elf", "addresses match the AXF")
        change = self._coverage.change(run.project_id, self.core, self.sha, added["id"])
        reached = self._coverage.reached_gaps(run.project_id, self.core, self.sha, added["id"], known)
        policy = Settings.model_validate(run.settings).triage
        run.report(coverage={"id": added["id"]} | change, closures=closures(reached, policy))
        self._imported()
        run.log("store", f"{change['hits']:,} lines ran, {change['new']:,} of them for the first time")
        run.done()
        text = f"{change['hits']:,} lines ran, {change['new']:,} of them for the first time."
        if self.ended:
            run.status = "stopped"
            return f"{'Stopped by the user' if self.ended == 'stopped' else 'Timed out'}. The recorded part was merged: {text}"
        return f"Coverage merged: {text}" + (
            f" Only hits count, because {' and '.join(self.limits)}." if self.limits else ""
        )


def _number(count: int | None) -> str:
    return "an unknown number of" if count is None else f"{count:,}"
