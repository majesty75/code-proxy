"""Real recorder, stand-in board and stand-in TRACE32. Everything between them is the real code."""

import json
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

import fake_adb
import pytest
from fastapi.testclient import TestClient
from test_app import FIXTURES, add_project, prepared, save_settings, start, upload, view, wait_for
from test_coverage import export

from harness import adb, board, powerview, recorder, trace32
from harness.app import create_app

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in board needs sh")
HERE = Path(__file__).parent
# Prints like the real one: one result per test case. "slow" runs until it is killed.
TESTER = b"""#!/bin/sh
echo "$@" >> "$BOARD/ran"
echo $$ >> "$BOARD/pids"
for t in "$@"; do
  case $t in
    -i) ;;
    tl_init) [ -f "$BOARD/no_init" ] && echo "link down" || echo "tl_init PASSED" ;;
    slow) echo "slow starts"; while :; do sleep 0.1; done ;;
    second) sleep 1; echo "second PASSED" ;;
    many) i=0; while [ $i -lt 500 ]; do i=$((i+1)); echo "loop $i"; done ;;
    bad) echo "bad FAILED"; exit 3 ;;
    *) echo "$t PASSED" ;;
  esac
done
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Lab:
    def __init__(self, folder: Path, monkeypatch):
        self.folder, self.board, self.log = folder, folder / "board", folder / "t32.log"
        fake_adb.make_board(self.board)
        command = [sys.executable, str(HERE / "fake_adb.py"), str(self.board)]
        monkeypatch.setattr(board, "adb_command", lambda: command)
        monkeypatch.setattr(
            adb,
            "devices",
            lambda: {"devices": [{"serial": "BOARD1", "model": "", "problem": ""}], "problem": ""},
        )
        monkeypatch.setattr(recorder, "BURST_SECONDS", 0.05)
        self.powerviews, launch = [], trace32.Trace32.launch

        def remember(view, *args):
            try:
                return launch(view, *args)
            finally:
                self.powerviews.append(view.process)

        monkeypatch.setattr(trace32.Trace32, "launch", remember)
        self.c = TestClient(create_app(folder / "app"), base_url="http://127.0.0.1")
        add_project(self.c, ["F"], name="Product: A/B.")
        prepared(self.c)
        self.inputs = {
            "driver": upload(self.c, "driver", "ufsstor_v2.ko", b"\x7fELF driver").json()["id"],
            "tester": upload(self.c, "tester", "UfsTester", TESTER).json()["id"],
            "device": "BOARD1",
            "core": "F",
        }
        self.cmm, self.scenario, self.port = folder / "attach F.cmm", folder / "scenario.json", free_port()
        self.cmm.write_text('PRINT "attached to F"\nENDDO\n')
        (folder / "export.xml").write_bytes(export())
        self.settings = view(self.c)["settings"]
        self.settings["cores"]["F"] = {
            "cmm": str(self.cmm),
            "port": self.port,
            "launch": shlex.join(
                [sys.executable, str(HERE / "fake_trace32.py"), str(self.port), str(self.scenario)]
            ),
        }

    def prepare(self, settings=None, **scenario) -> None:
        """Saves the settings, and what TRACE32 does in the next run."""
        self.scenario.write_text(
            json.dumps(
                {
                    "log": str(self.log),
                    "source": str(FIXTURES / "src/main.cpp"),
                    "xml": str(self.folder / "export.xml"),
                }
                | scenario
            )
        )
        save_settings(self.c, **self.settings | (settings or {}))

    def start(self, command="./UfsTester -i tc_read tc_write", settings=None, **scenario) -> int:
        self.prepare(settings, **scenario)
        response = start(self.c, **self.inputs | {"command": command})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def wait(self, run_id: int) -> dict:
        body = wait_for(self.c, run_id, 30)
        run = body["run"]
        self.texts = [e["text"] for e in body["events"]]
        self.steps = [e["step"] for e in body["events"] if e["kind"] == "done"]
        return run

    def record(self, *args, **kwargs) -> dict:
        return self.wait(self.start(*args, **kwargs))

    def until(self, run_id: int, text: str) -> None:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if any(text in e["text"] for e in self.c.get(f"/api/runs/{run_id}").json()["events"]):
                return
            time.sleep(0.02)
        raise AssertionError(f"{text!r} did not appear")

    def stop(self, run_id: int) -> None:
        assert self.c.post(f"/api/runs/{run_id}/stop").status_code == 202

    @property
    def commands(self) -> list[str]:
        return self.log.read_text().splitlines()

    def summary(self) -> dict | None:
        return self.c.get(f"/api/projects/{self.c.project}/coverage").json()["F"]

    def testers(self) -> bool:
        """Does a tester of this board still run?"""
        listing = subprocess.run(["ps", "-axo", "pid="], capture_output=True, text=True).stdout.split()
        return any(pid in listing for pid in (self.board / "pids").read_text().split())


@pytest.fixture
def lab(tmp_path, monkeypatch):
    lab = Lab(tmp_path, monkeypatch)
    yield lab
    for process in lab.powerviews:
        if process:
            process.kill()
            process.wait()


def test_a_whole_run_ends_in_the_coverage_store(lab):
    run = lab.record()
    assert (run["status"], run["message"]) == (
        "done",
        "Coverage merged: 3 lines ran, 3 of them for the first time.",
    )
    assert lab.steps == [
        "board",
        "push",
        "driver",
        "chmod",
        "tl_init",
        "trace32",
        "cmm",
        "arm",
        "burst",
        "record",
        "export",
        "coverage",
        "review",
    ]
    result = run["result"]
    assert result["coverage"] | {"id": 0} == {
        "id": 0,
        "hits": 3,
        "new": 3,
        "before": 0,
        "after": 3,
        "total": 6,
    }
    # The first recording proves the first misses, so it cannot have closed a gap.
    assert (result["closures"]["closed"], result["gaps"]["total"]) == (0, 1)
    assert result["samples"][-1] | {"t": 0} == {
        "t": 0,
        "records": result["records"],
        "passed": 2,
        "failed": 0,
    }
    assert result["board_seconds"] > 0
    assert "not found" in result["narrative_note"] and "narrative" not in result
    listed = lab.c.get("/api/state").json()["runs"][0]["result"]
    assert "samples" not in listed and listed["records"] == result["records"]
    summary = lab.summary()
    assert (summary["hit"], summary["missed"], summary["cores"]) == (2, 1, {"F": "complete"})
    assert summary["runs"][0]["name"] == "./UfsTester -i tc_read tc_write"

    # The board got the chosen files, and tl_init came before the test.
    assert (lab.board / "data/UfsTester").read_bytes() == TESTER
    assert (lab.board / "ran").read_text().splitlines() == ["-i tl_init", "-i tc_read tc_write"]

    wanted = [
        "ChDir.DO",
        "Trace.Init",
        "Trace.Arm",
        "Trace.OFF",
        "Trace.Find FLOWERROR",
        "Trace.Find FIFOFULL",
        "Trace.Init",
        "Trace.Arm",
        "Trace.OFF",
        "Break",
        "COVerage.RESet",
        "COVerage.METHOD",
        "COVerage.Option.SourceMetric",
        "COVerage.ADD",
        "COVerage.SAVE",
        "Trace.Find FLOWERROR",
        "Trace.Find FIFOFULL",
        "Trace.AutoArm OFF",
        "Trace.AutoInit OFF",
        "Go",
        "COVerage.EXPORT.ListLine",
        "Trace.STREAMSAVE",
    ]
    done = [c for c in lab.commands if not c.startswith(("ERROR.", "AREA."))]
    assert [c for c, w in zip(done, wanted, strict=True) if not c.startswith(w)] == []

    result = run["result"]
    # Half of the sampled records carry no address in the stand-in.
    assert result["burst"] == {
        "records": 48210,
        "flow_errors": 0,
        "fifo_overflows": 0,
        "source_checked": 20,
        "source_seen": 20,
    }
    assert result["test"] == {"passed": 2, "failed": 0, "exit_code": 0, "ended": "finished"}
    assert (result["verdict"], result["deadline"], result["coverage"]["new"]) == ("accept", None, 3)
    folder = Path(result["folder"])
    assert folder == lab.folder.resolve() / "app/runs/Product- A-B/run-0001"
    assert (
        {f["name"] for f in result["files"]}
        == {f.name for f in folder.iterdir()}
        == {"tl_init.log", "cmm.log", "tester.log", "coverage.acd", "results.xml", "trace.sad", "result.json"}
    )
    assert (folder / "tester.log").read_text() == "tc_read PASSED\ntc_write PASSED\n"
    assert (folder / "cmm.log").read_text() == "attached to F\n"
    record = json.loads((folder / "result.json").read_text())
    assert record["steps"]["coverage"] == "done" and set(record["inputs"]["hashes"]) == {
        "driver",
        "tester",
        "axf",
    }


def test_a_deleted_run_takes_its_coverage_along(lab, monkeypatch):
    run = lab.record()
    folder, url = Path(run["result"]["folder"]), f"/api/runs/{run['id']}"
    (folder / "notes.txt").write_text("mine")

    def in_use(self, missing_ok=False):
        raise PermissionError(13, "The file is in use", str(self))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", in_use)
        refused = lab.c.delete(url, params={"files": True})
    assert refused.status_code == 409 and "Close TRACE32" in refused.json()["detail"]
    assert lab.summary() and lab.c.get(url).status_code == 200

    assert lab.c.delete(url, params={"files": True}).status_code == 200
    assert lab.summary() is None and lab.c.get("/api/state").json()["runs"] == []
    assert lab.c.get(url).status_code == lab.c.delete(url).status_code == 404
    assert [f.name for f in folder.iterdir()] == ["notes.txt"]  # Only what the run saved is deleted.

    # The same export can be merged again, and the files stay unless their deletion is asked for.
    run = lab.record()
    folder = Path(run["result"]["folder"])
    assert run["status"] == "done" and lab.summary()
    assert lab.c.delete(f"/api/runs/{run['id']}").status_code == 200
    assert (folder / "results.xml").exists() and lab.summary() is None


def test_a_deleted_project_can_take_its_files_along(lab):
    folder = Path(lab.record()["result"]["folder"])
    assert lab.c.delete(f"/api/projects/{lab.c.project}", params={"files": True}).status_code == 200
    assert not folder.parent.exists() and folder.parent.parent.exists()


def test_the_next_run_starts_clean(lab):
    (lab.board / "loaded").touch()
    lab.record()
    run = lab.record(
        "cd . && ./UfsTester -i many",
        settings={"export_format": "json", "keep_trace": False},
        start_delay=0.5,
    )
    assert run["status"] == "done", run["message"]
    assert "0 of them for the first time" in run["message"]
    assert lab.powerviews[0].poll() is not None and lab.powerviews[1].poll() is None
    assert (lab.board / "log").read_text().count("rmmod ufsstor.ko") == 2
    names = {f["name"] for f in run["result"]["files"]}
    assert "results.json" in names and "trace.sad" not in names
    # A chatty test does not flood the page, but its end is shown and the file has all of it.
    shown = [t for t in lab.texts if t.startswith("loop ")]
    assert len(shown) < 150 and shown[-1] == "loop 500"
    assert any("more lines in tester.log" in t for t in lab.texts)
    assert len((Path(run["result"]["folder"]) / "tester.log").read_text().splitlines()) == 500


@pytest.mark.parametrize(
    "broken, step, message",
    [
        ("no_root", "board", "root is broken"),
        ("no_push", "push", "push is broken"),
        ("bad_driver", "driver", "lsmod does not list ufsstor"),
        ("no_init", "tl_init", "did not print PASSED"),
    ],
)
def test_a_board_problem_ends_the_run_before_trace32_starts(lab, broken, step, message):
    (lab.board / broken).touch()
    run = lab.record()
    assert run["status"] == "failed" and message in run["message"], run["message"]
    assert json.loads((Path(run["result"]["folder"]) / "result.json").read_text())["steps"][step] == "failed"
    assert lab.powerviews == []


@pytest.mark.parametrize(
    "scenario, step, message",
    [
        ({"target": "system down"}, "cmm", "not attached to F"),
        ({"refuse": {"Trace.Arm": "no trace port"}}, "arm", "no trace port"),
        ({"records": [12, 0]}, "burst", "12 records, at least 100"),
        ({"flow_errors": [3, 0]}, "burst", "3 flow errors"),
        ({"fifo_overflows": [1, 0]}, "burst", "1 FIFO overflows"),
        ({"source": ""}, "burst", "knows no source"),
        ({"source": r"D:\gone\main.cpp"}, "burst", "in the firmware source folder"),
    ],
)
def test_a_trace_problem_ends_the_run_before_the_test(lab, scenario, step, message):
    run = lab.record(**scenario)
    assert run["status"] == "failed" and message in run["message"], run["message"]
    assert lab.steps[-1] == {"cmm": "trace32", "arm": "cmm", "burst": "arm"}[step]
    assert (lab.board / "ran").read_text().splitlines() == ["-i tl_init"]


def test_the_source_of_the_build_pc_is_found_in_the_project(lab):
    built = r"D:\build\RELEASE\src\main.cpp"
    run = lab.record(source=built)
    assert run["status"] == "done", run["message"]
    assert rf'sYmbol.SourcePATH.Translate "D:\build\RELEASE" "{FIXTURES}"' in lab.commands
    assert run["result"]["burst"]["source_seen"] > 0
    # The coverage does not depend on what TRACE32 can show.
    run = lab.record(source=built, refuse={"sYmbol.SourcePATH": "unknown command"})
    assert run["status"] == "done" and run["result"]["burst"]["source_seen"] == 0, run["message"]
    assert any("The harness finds it" in text for text in lab.texts)


def test_the_fifo_check_can_be_off(lab):
    off = {"check_fifo": False}
    run = lab.record(settings=off, fifo_overflows=[5, 7])
    assert run["status"] == "done" and "7 FIFO overflows" in run["message"], run["message"]
    assert (run["result"]["burst"]["fifo_overflows"], run["result"]["verdict"]) == (5, "hits_only")
    assert (lab.summary()["missed"], lab.summary()["cores"]) == (0, {"F": "partial"})
    assert any("FIFO check is off" in text for text in lab.texts)

    run = lab.record(settings=off, flow_errors=[3, 0], fifo_overflows=[5, 0])
    assert run["status"] == "failed" and "no flow error is allowed" in run["message"], run["message"]


def test_a_script_error_names_the_line(lab):
    lab.cmm.write_text('PRINT "so far"\nSYStem.Upp\n')
    run = lab.record()
    assert run["status"] == "failed"
    assert (
        run["message"]
        == f"The script stopped at an error: syntax error. Command: SYStem.Upp. At: {lab.cmm}, line 2"
    )
    assert "cmm.log" in {f["name"] for f in run["result"]["files"]}


def test_a_script_that_waits_for_the_user_can_go_on(lab):
    lab.cmm.write_text("STOP 1.5\n")
    assert lab.record()["status"] == "done"
    waits = f"The script waits at {lab.cmm}, line 1: STOP 1.5. Look for a dialog in PowerView"
    assert lab.texts.count(waits) == 1


@pytest.fixture
def impatient(monkeypatch):
    """The limits for a PowerView that does not answer, shortened. The returned list is what Windows shows."""
    boxes = []
    for name, seconds in {"PATIENCE": 0.3, "LOOK_EVERY": 0.1, "DIALOG_LIMIT": 1.5, "IDLE_LIMIT": 1.5}.items():
        monkeypatch.setattr(powerview, name, seconds)
    monkeypatch.setattr(powerview, "message_boxes", lambda pids: list(boxes) if pids else [])
    return boxes


def seen(lab, run_id, state) -> dict:
    """What the page shows once PowerView is in this state."""
    end = time.monotonic() + 15
    while time.monotonic() < end:
        now = lab.c.get(f"/api/runs/{run_id}").json()["run"]["result"].get("powerview") or {}
        if now.get("state") == state:
            return now
        time.sleep(0.02)
    raise AssertionError(f"PowerView was never {state}")


def test_a_powerview_that_hangs_in_the_script_ends_the_run(lab, impatient):
    lab.cmm.write_text('PRINT "loading the AXF"\nSTOP 60\n')
    run_id = lab.start(hang=["PRACTICE.CALLER.FILE"])
    shown = seen(lab, run_id, "stuck")
    assert shown["output"] == "loading the AXF" and time.time() - shown["since"] < 10
    run = lab.wait(run_id)
    assert run["status"] == "failed" and "PowerView hangs" in run["message"], run["message"]
    assert "Last output of the script: loading the AXF" in run["message"]
    assert any("does not answer and does no work" in t for t in lab.texts)
    assert run["result"]["powerview"] is None
    assert "powerview" not in json.loads((Path(run["result"]["folder"]) / "result.json").read_text())


@pytest.mark.parametrize("command", ["Trace.RECORDS", "COVerage.ADD"])
def test_a_message_box_ends_even_a_command_without_a_time_limit(lab, impatient, command):
    impatient.append("TRACE32: debug port fail")
    run = lab.record(hang=[command])
    assert run["status"] == "failed", run["message"]
    assert "waits for an answer: “TRACE32: debug port fail”" in run["message"] and command in run["message"]
    assert lab.texts.count("PowerView is blocked by a message: TRACE32: debug port fail") == 1


def test_the_run_goes_on_when_the_message_is_closed(lab, impatient):
    impatient.append("Overwrite?")
    run_id = lab.start(hang=["COVerage.ADD"], hang_seconds=1)
    assert seen(lab, run_id, "dialog")["text"] == "Overwrite?"
    assert lab.wait(run_id)["status"] == "done"
    assert "PowerView goes on" in lab.texts


def test_a_dialog_of_the_script_is_shown_although_powerview_answers(lab, impatient):
    lab.cmm.write_text("STOP 1.5\n")
    impatient.append("Power on the board")
    run_id = lab.start(dialog_open=True)
    shown = seen(lab, run_id, "waiting")
    assert shown["text"] == f"Power on the board · {lab.cmm}, line 1: STOP 1.5"
    assert lab.wait(run_id)["status"] == "done"


def test_a_message_that_blocks_the_start_is_named(lab, impatient, monkeypatch):
    monkeypatch.setattr(trace32, "START_LIMIT", 1)
    impatient.append("FATAL ERROR: no license")
    lab.settings["cores"]["F"]["launch"] = shlex.join([sys.executable, "-c", "import time; time.sleep(9)"])
    assert "PowerView shows: FATAL ERROR: no license" in lab.record()["message"]


def test_trace32_that_does_not_start(lab, monkeypatch):
    monkeypatch.setattr(trace32, "START_LIMIT", 1)
    core = lab.settings["cores"]["F"]
    core["launch"] = shlex.join([sys.executable, "-c", "raise SystemExit(4)"])
    assert "exit code 4" in lab.record()["message"]
    core["launch"] = shlex.join([sys.executable, "-c", "import time; time.sleep(5)"])
    assert "--t32-api-rcl=TCP" in lab.record()["message"]
    core["launch"] = "/no/such/t32marm"
    assert "could not be started" in lab.record()["message"]
    with socket.create_server(("127.0.0.1", lab.port)):
        assert "used by another program" in lab.record()["message"]


@pytest.mark.parametrize(
    "command, scenario, reason",
    [
        ("a", {"fifo_overflows": [0, 7]}, "7 FIFO overflows"),
        ("a", {"target_after": "stopped"}, "the core did not run to the end of the test"),
        ("a", {"target_after": "running (reset)"}, "the core did not run to the end of the test"),
        ("a; sh -c 'kill -SEGV $$'", {}, "the test crashed or was killed"),
        ("a; ./gone", {}, "a command of the test could not be started"),
        ("a", {"mode": 0, "records": [500, 1 << 20]}, "the trace buffer was full"),
        ("second", {"ends_after": 0.5}, "the recording ended before the test"),
        ("second second second", {"ends_after": 0.5}, "the recording ended before the test"),
    ],
)
def test_an_incomplete_recording_only_counts_hits(lab, command, scenario, reason):
    run = lab.record(f"./UfsTester -i {command}", **scenario)
    assert run["message"].count(reason) == 1
    assert run["status"] == "done" and reason in run["message"], run["message"]
    assert run["result"]["verdict"] == "hits_only"
    assert (lab.summary()["missed"], lab.summary()["cores"]) == (0, {"F": "partial"})


def test_a_failed_test_still_counts(lab):
    run = lab.record("./UfsTester -i bad")
    assert (run["status"], run["result"]["test"]["exit_code"], run["result"]["test"]["failed"]) == (
        "done",
        3,
        1,
    )
    assert run["result"]["verdict"] == "accept"


def test_a_test_that_did_not_start_is_not_merged(lab):
    run = lab.record("./gone/run ./UfsTester -i a")
    assert run["status"] == "failed" and "The test did not start (exit code 127)" in run["message"]
    assert lab.summary() is None and lab.commands[-1] == "Trace.OFF"


def test_flow_errors_keep_the_export_out_of_the_store(lab):
    run = lab.record(flow_errors=[0, 2])
    assert run["status"] == "failed" and "2 flow errors" in run["message"]
    assert lab.summary() is None and (Path(run["result"]["folder"]) / "results.xml").exists()


@pytest.mark.parametrize(
    "scenario, message",
    [
        ({"refuse": {"COVerage.ADD": "no code in memory"}}, "no code in memory"),
        ({"fail_silently": {"COVerage.EXPORT.ListLine": "disk full"}}, "disk full"),
        ({"xml": "broken"}, "results.xml is not complete"),
    ],
)
def test_a_failed_export_lets_the_core_run_again(lab, scenario, message):
    if "xml" in scenario:
        scenario = {"xml": str(lab.folder / "broken.xml")}
        Path(scenario["xml"]).write_bytes(export()[:-30])
    run = lab.record(**scenario)
    assert run["status"] == "failed" and message in run["message"], run["message"]
    assert lab.summary() is None and "Go" in lab.commands
    assert lab.commands.index("Trace.AutoArm OFF") < lab.commands.index("Go")


def test_the_raw_trace_is_only_a_backup(lab):
    run = lab.record(refuse={"Trace.STREAMSAVE": "disk full"})
    assert run["status"] == "done" and any("disk full" in t for t in lab.texts)


def test_stop_ends_the_test_and_keeps_the_recording(lab):
    run_id = lab.start("./UfsTester -i slow; ./UfsTester -i never")
    lab.until(run_id, "slow starts")
    assert lab.c.get(f"/api/runs/{run_id}").json()["run"]["result"]["deadline"] > time.time()
    lab.stop(run_id)
    run = lab.wait(run_id)
    assert (
        run["status"] == "stopped" and "Stopped by the user. The recorded part was merged" in run["message"]
    ), run["message"]
    assert not lab.testers()
    assert (lab.board / "ran").read_text().splitlines() == ["-i tl_init", "-i slow"]
    assert (run["result"]["verdict"], run["result"]["test"]["ended"]) == ("hits_only", "stopped")
    assert lab.summary()["cores"] == {"F": "partial"}


def test_a_timeout_is_treated_like_stop(lab, monkeypatch):
    monkeypatch.setattr(recorder, "MINUTE", 0.7)
    run = lab.record("./UfsTester -i slow", settings={"timeout_minutes": 1})
    assert run["status"] == "stopped" and run["message"].startswith("Timed out. The recorded part was merged")
    assert not lab.testers()


def test_stop_during_the_export_gives_it_up(lab):
    run_id = lab.start(hang=["COVerage.ADD"])
    lab.until(run_id, "COVerage.ADD decodes")
    lab.stop(run_id)
    run = lab.wait(run_id)
    assert (run["status"], run["message"]) == ("stopped", "Stopped by the user")
    assert any("may still be halted" in t for t in lab.texts)
    assert lab.summary() is None
    assert lab.record()["status"] == "done"  # The blocked TRACE32 is not in the way.


def test_stop_while_the_raw_trace_is_saved_keeps_the_coverage(lab):
    run_id = lab.start(hang=["Trace.STREAMSAVE"])
    lab.until(run_id, "saving the raw trace")
    lab.stop(run_id)
    assert lab.wait(run_id)["status"] == "done"
    assert lab.summary()["cores"] == {"F": "complete"}


def test_stop_before_the_test(lab):
    lab.cmm.write_text("STOP 60\n")
    run_id = lab.start()
    lab.until(run_id, "The script waits")
    lab.stop(run_id)
    assert lab.wait(run_id)["status"] == "stopped"


@pytest.mark.parametrize(
    "scenario, shown", [({}, "slow starts"), ({"hang": ["COVerage.ADD"]}, "COVerage.ADD decodes")]
)
def test_closing_the_harness_lets_the_board_go(lab, scenario, shown):
    run_id = lab.start("./UfsTester -i slow" if not scenario else "./UfsTester -i a", **scenario)
    lab.until(run_id, shown)
    lab.c.app.state.services.runner.close(15)
    assert lab.wait(run_id)["status"] == "stopped"
    assert not lab.testers()


def test_trace32_that_closes_during_the_test(lab):
    run_id = lab.start("./UfsTester -i slow")
    lab.until(run_id, "slow starts")
    lab.powerviews[0].kill()
    run = lab.wait(run_id)
    assert run["status"] == "failed" and "PowerView may have been closed" in run["message"]
    assert not lab.testers()


def test_the_command_must_start_the_chosen_tester(lab):
    def problems(command):
        return [
            p["text"]
            for p in lab.c.post(
                f"/api/projects/{lab.c.project}/check", json=lab.inputs | {"command": command}
            ).json()
            if p["field"] == "command"
        ]

    assert problems("./UfsTester -i a") == problems("cd /data && /data/UfsTester -i a") == problems("") == []
    assert (
        problems("./UfsTester_old -i a")
        == problems("./old-UfsTester -i a")
        == problems("UfsTester -i a")
        == problems("/data/local/tmp/UfsTester -i a")
        == ["The command does not start UfsTester, the tester you chose. Write ./UfsTester"]
    )
