"""What the harness sees of a PowerView from the outside."""

import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from harness import powerview


@pytest.fixture
def program():
    started = []

    def start(code: str) -> int:
        # On Windows, the python of a virtual environment only starts another one. So the program tells its ID.
        code = "import os; print(os.getpid(), flush=True)\n" + code
        started.append(subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True))
        return int(started[-1].stdout.readline())

    yield start
    for process in started:
        process.kill()
        process.wait()


def test_tells_a_program_that_works_from_one_that_hangs(program, monkeypatch):
    monkeypatch.setattr(powerview, "PATIENCE", 0.5)
    monkeypatch.setattr(powerview, "LOOK_EVERY", 0.2)
    monkeypatch.setattr(powerview, "IDLE_LIMIT", 0.6)
    working, hanging = program("while True: pass"), program("import time; time.sleep(60)")
    both = [powerview.Silence(lambda pid=pid: [pid]) for pid in (working, hanging)]
    assert both[0].look() is None  # Too early to say anything.
    end = time.monotonic() + 2.5
    while time.monotonic() < end:
        views = [silence.look() for silence in both]
        if views[1]:
            last = views
        time.sleep(0.05)
    assert both[0].hopeless(last[0]) == "" and last[0].idle_seconds == 0
    assert last[1].idle_seconds > 0.6 and "PowerView hangs" in both[1].hopeless(last[1])


def test_a_program_that_is_gone_is_not_called_idle(monkeypatch):
    monkeypatch.setattr(powerview, "PATIENCE", 0)
    silence = powerview.Silence(lambda: [])
    assert powerview.processor_seconds([]) is None
    assert silence.look() == powerview.View()


class Desktop:
    """Windows with these windows: process, class, title, visible, owner, enabled, labels."""

    def __init__(self, **windows):
        self.windows = {name: SimpleNamespace(**about) for name, about in windows.items()}

    def top_level(self):
        return list(self.windows)

    def __getattr__(self, name):
        return lambda window: getattr(self.windows[window], name)

    def text(self, label):
        return label


def window(title="", kind="T32", process=7, visible=True, owner=None, enabled=True, labels=()):
    return locals()


BOX = {"kind": powerview.MESSAGE_BOX, "title": "TRACE32", "labels": ["", "debug port\nfail"]}


def test_reads_the_message_box_that_blocks_the_program():
    def found(**windows):
        return powerview.message_boxes([7], Desktop(**windows))

    assert found(main=window("PowerView", enabled=False), box=window(owner="main", **BOX)) == [
        "TRACE32: debug port fail"
    ]
    assert found(box=window(**BOX)) == ["TRACE32: debug port fail"]  # Before there is a main window.
    # A dialog of the user's script in PowerView's own style blocks its window too.
    assert found(main=window(enabled=False), own=window("Setup", owner="main")) == ["Setup"]
    # These block nothing: a search dialog, a hidden box, and the box of another program.
    assert found(main=window("PowerView"), search=window(owner="main", **BOX)) == []
    assert found(box=window(visible=False, **BOX)) == []
    assert found(box=window(process=8, **BOX)) == []


@pytest.mark.skipif(sys.platform != "win32", reason="opens a real message box")
def test_reads_a_real_message_box(program):
    pid = program(
        "import ctypes; ctypes.windll.user32.MessageBoxW(None, 'debug port fail', 'Harness test', 0)"
    )
    end = time.monotonic() + 15
    while not (found := powerview.message_boxes([pid])) and time.monotonic() < end:
        time.sleep(0.2)
    assert found == ["Harness test: debug port fail"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can tell")
def test_other_systems_show_no_message_boxes():
    assert powerview.message_boxes([1]) == []
