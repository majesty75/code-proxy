"""Run the browser acceptance suite against disposable loopback harnesses.

One harness simulates its runs. The other one uses the real recorder with a stand-in board and TRACE32.
"""

import os
import socket
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pytest import MonkeyPatch
from test_coverage import export
from test_recorder import Lab

from harness import powerview
from harness.app import create_app
from harness.demo import make_demo

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def serve(app: FastAPI) -> Iterator[str]:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", timeout_graceful_shutdown=2))
        worker = threading.Thread(target=server.run, args=([listener],), daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=5)


@contextmanager
def lab(folder: Path) -> Iterator[Lab]:
    """A project that is ready to record. Its script waits for a moment, and COVerage.ADD never answers."""
    folder.mkdir()
    with MonkeyPatch.context() as patch:
        for name, seconds in {"PATIENCE": 0.5, "LOOK_EVERY": 0.2, "DIALOG_LIMIT": 4}.items():
            patch.setattr(powerview, name, seconds)
        patch.setattr(powerview, "message_boxes", lambda pids: ["TRACE32: debug port fail"] if pids else [])
        found = Lab(folder, patch)
        found.cmm.write_text('PRINT "attached to F"\nSTOP 4\n')
        found.prepare(hang=["COVerage.ADD"])
        try:
            yield found
        finally:
            for process in found.powerviews:
                if process:
                    process.kill()
                    process.wait()


def main() -> None:
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        path = Path(folder)
        (path / "trace.xml").write_bytes(export())
        demo = make_demo(speed=30)
        demo.simulated = True
        simulated = stack.enter_context(serve(create_app(path, demo)))
        real = stack.enter_context(serve(stack.enter_context(lab(path / "lab")).c.app))
        subprocess.run(
            [
                "node",
                "node_modules/@playwright/test/cli.js",
                "test",
                "e2e/",
                "--workers=2",
                "--output",
                str(path / "results"),
            ],
            cwd=ROOT / "ui",
            env=os.environ
            | {"HARNESS_TEST_URL": simulated, "HARNESS_REAL_URL": real, "HARNESS_TEST_DATA": str(path)},
            check=True,
        )


if __name__ == "__main__":
    main()
