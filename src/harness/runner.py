"""Runs one pipeline at a time in a worker thread and publishes its events."""

import logging
import threading
import time
from collections.abc import Callable
from functools import partial

from .hub import Hub
from .store import Store

log = logging.getLogger(__name__)


class StepFailed(Exception):
    """A step failed. The message is shown to the user."""


class Stopped(Exception):
    """The user pressed Stop. The message, if any, is shown to the user."""


class Busy(Exception):
    """Another run is active."""


class Run:
    """What a pipeline uses to report progress."""

    def __init__(
        self,
        run_id: int,
        inputs: dict,
        settings: dict,
        publish: Callable,
        save: Callable[[dict], None] = lambda result: None,
        project_id: int = 0,
        simulated: bool = False,
    ):
        self.id, self.inputs, self.settings, self.project_id = run_id, inputs, settings, project_id
        self.simulated = simulated
        self.stop = threading.Event()
        self.status = "done"  # What the run is called when the pipeline returns.
        self.result: dict = {}
        self.steps: dict[str, str] = {}
        self._publish, self._save = publish, save
        self._step = ""

    def start(self, step: str) -> None:
        self.check_stop()
        self._step = step
        self.steps[step] = "started"
        self._publish(self.id, step, "start", "", "")

    def log(self, node: str, text: str) -> None:
        self._publish(self.id, self._step, "log", node, text)

    def report(self, **values) -> None:
        """Numbers and files that the UI shows next to the log."""
        self.result |= values
        self._save(self.result)

    def done(self) -> None:
        self.steps[self._step] = "done"
        self._publish(self.id, self._step, "done", "", "")

    def failed(self, text: str) -> None:
        self.steps[self._step] = "failed"
        self._publish(self.id, self._step, "failed", "", text)

    def check_stop(self) -> None:
        if self.stop.is_set():
            raise Stopped

    def wait(self, seconds: float) -> None:
        if self.stop.wait(seconds):
            raise Stopped


class Runner:
    def __init__(
        self,
        store: Store,
        hub: Hub,
        pipeline: Callable[[Run], str],
        simulated: bool,
        conclude: Callable[[Run, str, str], None],
    ):
        """conclude: reports the summary, given the status and message of a run that has ended."""
        self._conclude = conclude
        self._store, self._hub, self._pipeline, self.simulated = store, hub, pipeline, simulated
        self._lock = threading.Lock()
        self._active: Run | None = None

    @property
    def active_id(self) -> int | None:
        active = self._active
        return active.id if active else None

    def _publish(self, run_id: int, step: str, kind: str, node: str, text: str) -> None:
        self._hub.send({"type": "event", "event": self._store.add_event(run_id, step, kind, node, text)})

    def _result(self, run_id: int, result: dict) -> None:
        self._store.set_result(run_id, result)
        self._hub.send({"type": "run", "run": self._store.run(run_id)})

    def start(self, project_id: int, inputs: dict, settings: dict) -> int:
        with self._lock:
            if self._active:
                raise Busy
            run_id = self._store.create_run(project_id, inputs, self.simulated)
            run = self._active = Run(
                run_id,
                inputs,
                settings,
                self._publish,
                partial(self._result, run_id),
                project_id,
                self.simulated,
            )
        self._hub.send({"type": "run", "run": self._store.run(run_id)})
        threading.Thread(target=self._work, args=(run,), name=f"run-{run_id}", daemon=True).start()
        return run_id

    def stop(self, run_id: int) -> bool:
        active = self._active
        if not active or active.id != run_id:
            return False
        active.stop.set()
        return True

    def follow(self, run_id: int, stop: threading.Event) -> None:
        """Waits until a run has ended. stop: ends it as its Stop button does, so what was recorded is kept."""
        asked = False
        while self.active_id == run_id:
            if stop.is_set() and not asked:
                asked = self.stop(run_id)
            time.sleep(0.1)

    def close(self, seconds: float = 60) -> None:
        """Stops the active run and waits until it has let go of the board and TRACE32."""
        end = time.monotonic() + seconds
        while (active := self._active) and time.monotonic() < end:
            active.stop.set()  # Again and again, because the first Stop during a test only ends the test.
            time.sleep(0.05)

    def _work(self, run: Run) -> None:
        try:
            message = self._pipeline(run)
            status = run.status
        except Stopped as e:
            status, message = "stopped", str(e) or "Stopped by the user"
            run.failed(message)
        except StepFailed as e:
            status, message = "failed", str(e)
            run.failed(message)
        except Exception as e:
            log.exception("Run %s crashed", run.id)
            status, message = "failed", f"Unexpected error: {e}"
            run.failed(message)
        try:
            self._conclude(run, status, message)
        except Exception:
            log.exception("Could not summarize run %s", run.id)
        self._store.finish_run(run.id, status, message)
        with self._lock:
            self._active = None
        self._hub.send({"type": "run", "run": self._store.run(run.id)})
