import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from harness import adb
from harness.app import create_app, listen
from harness.demo import make_demo
from harness.runner import Run
from harness.steps import STEPS
from harness.store import Store

FIXTURES = Path(__file__).parent / "fixtures"


def client(data, speed=1000.0, **kwargs):
    pipeline = make_demo(speed)
    pipeline.simulated = True
    c = TestClient(create_app(data, pipeline, **kwargs), base_url="http://127.0.0.1:8737")
    known = c.get("/api/projects").json()
    c.project = known[0]["id"] if known else add_project(c)
    return c


def add_project(c, images=(), name="RC01", source_root=FIXTURES) -> int:
    """The client keeps the project, so the helpers below use it."""
    c.project = c.post("/api/projects", json={"name": name, "source_root": str(source_root)}).json()["id"]
    for image in images:
        upload(c, "axf", f"{image}Core.axf", (FIXTURES / "sample_FCore.axf").read_bytes(), image=image)
    return c.project


def upload(c, kind, name, data, **params):
    return c.post(
        f"/api/projects/{c.project}/files", params={"kind": kind, "name": name} | params, content=data
    )


def start(c, **inputs):
    return c.post(f"/api/projects/{c.project}/runs", json=inputs)


def view(c) -> dict:
    return next(p for p in c.get("/api/projects").json() if p["id"] == c.project)


def prepared(c, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if view(c)["state"] != "preparing":
            return view(c)
        time.sleep(0.01)
    raise AssertionError("project was not prepared")


def save_settings(c, **changes):
    assert c.put(f"/api/projects/{c.project}/settings", json=view(c)["settings"] | changes).status_code == 200


def wait_for(c, run_id, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        body = c.get(f"/api/runs/{run_id}").json()
        if body["run"]["status"] != "running" and c.get("/api/state").json()["active"] is None:
            return body
        time.sleep(0.01)
    raise AssertionError("run did not finish")


def test_run_goes_through_every_step_in_order(tmp_path):
    c = client(tmp_path)
    run_id = start(c, command="./UfsTester -i a b", core="M").json()["id"]
    body = wait_for(c, run_id)
    assert body["run"]["status"] == "done"
    assert body["run"]["simulated"] is True
    assert [e["step"] for e in body["events"] if e["kind"] == "done"] == [s.id for s in STEPS]


def test_failed_check_ends_the_run_before_recording(tmp_path):
    c = client(tmp_path)
    body = wait_for(c, start(c, command="fail").json()["id"])
    assert body["run"]["status"] == "failed"
    assert body["events"][-1]["kind"] == "failed"
    assert "record" not in {e["step"] for e in body["events"]}


def test_one_run_at_a_time_and_stop(tmp_path):
    c = client(tmp_path, speed=1)
    run_id = start(c, command="x").json()["id"]
    assert start(c, command="y").status_code == 409
    assert c.post(f"/api/runs/{run_id}/stop").status_code == 202
    assert wait_for(c, run_id)["run"]["status"] == "stopped"
    assert c.post(f"/api/runs/{run_id}/stop").status_code == 409


def test_crash_is_reported_and_frees_the_harness(tmp_path):
    def broken(run: Run):
        run.start("board")
        raise ValueError("boom")

    broken.simulated = True
    c = TestClient(create_app(tmp_path, broken), base_url="http://127.0.0.1")
    add_project(c)
    body = wait_for(c, start(c, command="x").json()["id"])
    assert body["run"]["status"] == "failed" and "boom" in body["run"]["message"]
    assert start(c, command="x").status_code == 201


def test_real_mode_lists_everything_that_is_missing(tmp_path, monkeypatch):
    c = TestClient(create_app(tmp_path, lambda run: ""), base_url="http://127.0.0.1")
    add_project(c)
    fields = [p["field"] for p in c.post(f"/api/projects/{c.project}/check", json={}).json()]
    assert fields == ["axf", "driver", "tester", "device", "trace32", "trace32"]
    monkeypatch.setattr(adb, "devices", lambda: {"devices": [], "problem": ""})
    assert start(c, command="x").json()["detail"] == "Add the F AXF file, which core F needs"
    assert start(c, command=" ").json()["detail"] == "Enter a test command"


def test_inputs_and_settings_survive_a_restart(tmp_path):
    c = client(tmp_path)
    c.put(f"/api/projects/{c.project}/inputs", json={"command": "keep me", "core": "H0"})
    cores = view(c)["settings"]["cores"]
    cores["F"]["port"] = 20001
    save_settings(c, cores=cores)
    again = view(client(tmp_path))
    assert (again["inputs"]["command"], again["inputs"]["core"]) == ("keep me", "H0")
    assert again["settings"]["cores"]["F"]["port"] == 20001


def test_projects_are_separate(tmp_path):
    c = client(tmp_path / "data")
    first = c.project
    script = tmp_path / "attach.cmm"
    script.touch()
    cores = view(c)["settings"]["cores"]
    cores["F"] = {"cmm": str(script), "launch": "t32marm", "port": 20005}
    save_settings(c, cores=cores, timeout_minutes=5)
    tester = upload(c, "tester", "UfsTester", b"one").json()["id"]
    wait_for(c, start(c, command="x").json()["id"])

    second = add_project(c, name="Other product")
    new = view(c)
    # The TRACE32 setup is taken over, but not the script, which belongs to the product.
    assert new["settings"]["cores"]["F"] == {"cmm": "", "launch": "t32marm", "port": 20005}
    assert (new["settings"]["timeout_minutes"], new["files"], new["inputs"]["command"]) == (5, [], "")
    assert "Choose a tester" in [
        p["text"] for p in c.post(f"/api/projects/{second}/check", json={"tester": tester}).json()
    ]
    assert upload(c, "tester", "UfsTester", b"one").json()["id"] == tester
    assert [r["project_id"] for r in c.get("/api/state").json()["runs"]] == [first]

    # The file is still used by the second project, so removing the first one keeps it.
    prepared(c)
    assert c.delete(f"/api/projects/{first}").status_code == 200
    state = c.get("/api/state").json()
    assert ([p["id"] for p in state["projects"]], state["runs"]) == ([second], [])
    assert [f["id"] for f in view(c)["files"]] == [tester]
    assert [p.name for p in (tmp_path / "data/files").rglob("*") if p.is_file()] == ["UfsTester"]
    c.delete(f"/api/projects/{second}")
    assert list((tmp_path / "data/files").iterdir()) == list((tmp_path / "data/index").iterdir()) == []


def test_an_active_run_cannot_be_deleted(tmp_path):
    c = client(tmp_path, speed=1)
    run_id = start(c, command="x").json()["id"]
    c.app.state.services.store.save_attempt(c.project, "one", run_id, {"input": 5})
    assert c.delete(f"/api/runs/{run_id}").status_code == 409
    c.post(f"/api/runs/{run_id}/stop")
    wait_for(c, run_id)
    assert c.delete(f"/api/runs/{run_id}").status_code == 200
    store = c.app.state.services.store
    assert (store.run(run_id), store.events(run_id)) == (None, [])
    assert store.attempts(c.project) == [{"input": 5, "agent": "triage"}]  # The tokens were used.
    assert start(c, command="x").json()["id"] == run_id + 1


def test_a_project_needs_a_name_and_a_source_folder(tmp_path):
    c = client(tmp_path)
    for name, root in ((" ", str(FIXTURES)), ("a", ""), ("a", str(tmp_path / "gone"))):
        assert c.post("/api/projects", json={"name": name, "source_root": root}).status_code == 422
        assert (
            c.put(f"/api/projects/{c.project}", json={"name": name, "source_root": root}).status_code == 422
        )
    assert c.get("/api/projects/99/coverage").status_code == start_status(c, 99) == 404


def start_status(c, project: int) -> int:
    return c.post(f"/api/projects/{project}/runs", json={"command": "x"}).status_code


def test_run_cut_off_by_a_restart_is_not_left_running(tmp_path):
    first = Store(tmp_path / "harness.db")
    run_id = first.create_run(first.add_project("a", "", {}), {}, True)
    assert Store(tmp_path / "harness.db").run(run_id)["status"] == "interrupted"


def test_a_project_is_prepared_for_triage(tmp_path):
    c = client(tmp_path)
    add_project(c, ["F"])
    project = prepared(c)
    assert project["state"] == "ready"
    assert project["axfs"]["F"]["stats"]["functions"] == 3
    assert project["matches"]["F"]["found"] == 1
    assert project["sources"]["functions"] == 3
    hits = c.get(f"/api/projects/{c.project}/code/search", params={"q": "overlay erase"}).json()
    assert (hits[0]["name"], hits[0]["file"]) == ("overlay_erase", "src/main.cpp")


def test_the_source_is_only_indexed_when_it_changes(tmp_path):
    c = client(tmp_path / "data")
    prepared(c)

    def indexes():
        return [p for p in (tmp_path / "data/index").iterdir() if not p.name.startswith("axf-")]

    first = indexes()
    upload(c, "axf", "FCore.axf", (FIXTURES / "sample_FCore.axf").read_bytes(), image="F")
    assert prepared(c)["matches"]["F"]["found"] == 1
    c.put(f"/api/projects/{c.project}", json={"name": "New name", "source_root": str(FIXTURES)})
    assert (prepared(c)["name"], indexes()) == ("New name", first)
    c.post(f"/api/projects/{c.project}/prepare")
    assert prepared(c)["state"] == "ready"
    second = indexes()
    assert len(second) == 1 and second != first
    assert prepared(client(tmp_path / "data"))["state"] == "ready"

    # An index of the old folder must not answer for the new one.
    (tmp_path / "empty").mkdir()
    c.put(f"/api/projects/{c.project}", json={"name": "a", "source_root": str(tmp_path / "empty")})
    assert "no C or C++ files" in prepared(c)["problem"]
    assert (
        indexes() == []
        and c.get(f"/api/projects/{c.project}/code/search", params={"q": "a"}).status_code == 422
    )


def test_the_tester_source_is_optional_and_searched_on_its_own(tmp_path):
    c = client(tmp_path / "data")
    tests, index = tmp_path / "tester", tmp_path / "data/index"
    tests.mkdir()
    (tests / "purge.cpp").write_text("int tc_purge_all() { return send_purge(); }\n")

    def save(tester_root, source_root=FIXTURES):
        return c.put(
            f"/api/projects/{c.project}",
            json={"name": "RC01", "source_root": str(source_root), "tester_root": str(tester_root)},
        )

    def search(query, code):
        return c.get(f"/api/projects/{c.project}/code/search", params={"q": query, "code": code})

    before = prepared(c)
    firmware = set(index.iterdir())
    assert (before["tester_root"], before["tester_sources"], before["state"]) == ("", None, "ready")
    assert search("purge", "tester").status_code == 422
    assert save(tmp_path / "nowhere").status_code == 422

    assert save(tests).status_code == 200
    project = prepared(c)
    assert (project["state"], project["tester_sources"]["functions"], project["sources"]) == (
        "ready",
        1,
        before["sources"],
    )
    assert firmware < set(index.iterdir())  # The firmware is not indexed again.
    assert [h["name"] for h in search("purge", "tester").json()] == ["tc_purge_all"]
    assert search("purge", "firmware").json() == []

    # A folder without code is reported and does not touch the firmware index.
    (tmp_path / "empty").mkdir()
    save(tmp_path / "empty")
    project = prepared(c)
    assert (
        "UfsTester source folder contains no" in project["problem"]
        and project["tester_sources"] is None
        and project["sources"]
    )
    assert set(index.iterdir()) == firmware

    save(tests)
    assert prepared(c)["state"] == "ready" and len(list(index.iterdir())) == 2
    save("")
    assert (prepared(c)["state"], view(c)["tester_sources"], set(index.iterdir())) == (
        "ready",
        None,
        firmware,
    )
    save(tests)
    prepared(c)
    c.delete(f"/api/projects/{c.project}")
    assert list(index.iterdir()) == []


def test_a_broken_axf_is_reported_and_the_others_are_read(tmp_path):
    c = client(tmp_path)
    upload(c, "axf", "bad.axf", b"\x7fELF broken", image="H")
    upload(c, "axf", "FCore.axf", (FIXTURES / "sample_FCore.axf").read_bytes(), image="F")
    project = prepared(c)
    assert project["state"] == "failed" and project["problem"].startswith("H AXF: ")
    assert (project["axfs"]["H"]["stats"], project["axfs"]["F"]["stats"]["functions"]) == (None, 3)
    assert upload(c, "axf", "x.axf", b"\x7fELF").status_code == 422  # Which image is it?
    assert "Remove the current H AXF" in upload(c, "axf", "x.axf", b"\x7fELF", image="H").json()["detail"]
    c.delete(f"/api/projects/{c.project}/files/{project['axfs']['H']['id']}")
    assert (prepared(c)["state"], list(view(c)["axfs"])) == ("ready", ["F"])


def test_uploads(tmp_path):
    c = client(tmp_path)
    file = upload(c, "tester", "..\\..\\UfsTester", b"#!/bin/sh").json()
    assert file["name"] == "UfsTester"
    assert upload(c, "tester", "copy", b"#!/bin/sh").json()["id"] == file["id"]  # Same content, same entry.
    for kind, name, data in (
        ("axf", "a.axf", b"text"),
        ("driver", "a.ko", b"text"),
        ("tester", "a", b""),
        ("tester", "..", b"x"),
    ):
        assert upload(c, kind, name, data, image="F").status_code == 422, (kind, name)
    stored = [p.name for p in (tmp_path / "files").rglob("*") if p.is_file()]
    assert stored == ["UfsTester"]
    c.put(f"/api/files/{file['id']}", json={"label": "Nightly tester"})
    assert [f["label"] for f in view(c)["files"]] == ["Nightly tester"]
    assert c.delete(f"/api/projects/{c.project}/files/{file['id']}").status_code == 200
    assert view(c)["files"] == [] and not list((tmp_path / "files").iterdir())


def test_a_run_keeps_what_it_used(tmp_path):
    c = client(tmp_path)
    add_project(c, ["F"])
    tester = upload(c, "tester", "UfsTester", b"one").json()
    save_settings(c, export_format="json")
    body = wait_for(c, start(c, command="x", tester=tester["id"]).json()["id"])
    used = body["run"]["inputs"]
    assert (used["project"], used["axf"], used["tester"], used["export_format"]) == (
        "RC01",
        "FCore.axf",
        "UfsTester",
        "json",
    )
    assert used["hashes"]["tester"] == tester["sha256"] and len(used["hashes"]["axf"]) == 64
    assert any("EXPORT.JSON" in e["text"] for e in body["events"])


OLD = """
CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, finished REAL, status TEXT NOT NULL,
  message TEXT NOT NULL DEFAULT '', simulated INTEGER NOT NULL, inputs TEXT NOT NULL);
CREATE TABLE files (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, label TEXT NOT NULL,
  size INTEGER NOT NULL, sha256 TEXT NOT NULL, added REAL NOT NULL, UNIQUE (kind, sha256));
CREATE TABLE firmware (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, axfs TEXT NOT NULL, source_root TEXT NOT NULL, prepared TEXT);
CREATE TABLE coverage_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, axf TEXT NOT NULL, core TEXT NOT NULL, name TEXT NOT NULL, added REAL NOT NULL,
  recorded INTEGER, complete INTEGER NOT NULL, sha256 TEXT NOT NULL, run_id INTEGER, results BLOB NOT NULL);
INSERT INTO files VALUES (1,'axf','F.axf','F.axf',1,'aa',0), (2,'driver','a.ko','a.ko',1,'bb',0), (3,'tester','UfsTester','x',1,'cc',0), (4,'axf','M.axf','M.axf',1,'dd',0);
INSERT INTO firmware VALUES (2,'RC01','{"F": 1}','/src','{"at": 1}'), (5,'RC02','{"F": 1, "M": 4}','/src2',NULL);
INSERT INTO runs (created, status, simulated, inputs) VALUES (0,'done',0,'{"picked": {"firmware": 5}}'), (0,'done',1,'{"driver": "/a/x.ko"}');
INSERT INTO coverage_runs VALUES (1,'aa','F','import',0,0,1,'e1',NULL,''), (2,'dd','M','import',0,0,1,'e2',NULL,''), (3,'aa','F','recorded',0,0,1,'e3',1,'');
INSERT INTO kv VALUES ('settings','{"timeout_minutes": 7}'), ('selection','{"firmware": 5, "command": "last", "core": "M", "driver": 2}');
"""


def test_older_data_becomes_projects(tmp_path):
    with closing(sqlite3.connect(tmp_path / "harness.db")) as db:
        db.executescript(OLD)
    for _ in range(2):  # The second time there is nothing left to do.
        store = Store(tmp_path / "harness.db")
        new, old = store.projects()
        assert [(p["id"], p["name"], sorted(p["files"]), p["settings"]) for p in (old, new)] == [
            (2, "RC01", [2, 3], {"timeout_minutes": 7}),
            (5, "RC02", [2, 3], {"timeout_minutes": 7}),
        ]
        assert (old["inputs"], new["inputs"]) == ({}, {"command": "last", "core": "M", "driver": 2})
        assert [r["project_id"] for r in store.runs()] == [None, 5]
        assert (store.coverage_ids(2), store.coverage_ids(5)) == ([1], [2, 3])
    with closing(sqlite3.connect(tmp_path / "before-projects.db")) as db:
        assert db.execute("SELECT count(*) FROM firmware").fetchone() == (2,)
    assert client(tmp_path).get("/api/state").status_code == 200


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Host": "evil.example"}])
def test_other_sites_cannot_use_the_server(tmp_path, headers):
    assert (
        client(tmp_path)
        .post("/api/projects", json={"name": "x", "source_root": ""}, headers=headers)
        .status_code
        == 403
    )


def test_the_chosen_adb_device_is_checked(tmp_path, monkeypatch):
    listing = {
        "devices": [
            {"serial": "A1", "model": "", "problem": ""},
            {"serial": "B2", "model": "", "problem": "offline"},
        ],
        "problem": "",
    }
    monkeypatch.setattr(adb, "devices", lambda: listing)
    c = client(tmp_path)

    def problem(serial):
        return [
            p["text"]
            for p in c.post(f"/api/projects/{c.project}/check", json={"device": serial}).json()
            if p["field"] == "device"
        ]

    assert problem("C3") == []  # Nobody has asked ADB yet.
    assert c.get("/api/devices").json() == listing
    assert (problem("A1"), problem("")) == ([], ["Choose an ADB device"])
    assert (problem("B2"), problem("C3")) == (["ADB device B2: offline"], ["ADB device C3 is not connected"])
    body = wait_for(c, start(c, command="x", device="A1").json()["id"])
    assert body["run"]["inputs"]["device"] == body["run"]["inputs"]["picked"]["device"] == "A1"
    assert any(e["text"].startswith("adb -s A1 push") for e in body["events"])
    listing = {"devices": [], "problem": "adb was not found"}
    c.get("/api/devices")
    assert problem("A1") == ["adb was not found"]


def test_cmm_scripts_are_checked_per_core(tmp_path):
    c = client(tmp_path / "data")
    script = tmp_path / "attach.cmm"
    script.touch()
    cores = view(c)["settings"]["cores"]
    for core, path in (("F", script), ("M", tmp_path / "gone.cmm"), ("H0", FIXTURES / "sample_FCore.axf")):
        cores[core]["cmm"] = str(path)
    save_settings(c, cores=cores)
    assert view(c)["cmm_problems"] == {
        "F": "",
        "M": "CMM script not found",
        "H0": "This is not a .cmm file",
        "H1": "Add the CMM script",
    }
    assert "trace32" in [
        p["field"] for p in c.post(f"/api/projects/{c.project}/check", json={"core": "M"}).json()
    ]
    assert wait_for(c, start(c, command="x", core="F").json()["id"])["run"]["inputs"]["cmm"] == str(script)


def test_ui_shows_every_step_and_every_part():
    """The UI maps each step to the parts at work. New steps and parts must be added there too."""
    source = (Path(__file__).parents[1] / "ui/src/lib/harness.ts").read_text()
    split = source.index("export const STEPS")
    parts = set(re.findall(r"^  (\w+): \{ title:", source[:split], re.M))
    working = {
        step: set(re.findall(r"\w+", names))
        for step, names in re.findall(r"^  (\w+): \{ parts: \[(.*?)\]", source[split:], re.M)
    }
    assert list(working) == [s.id for s in STEPS]
    assert set().union(*working.values()) == parts - {"writer"}
    for export_format in ("xml", "json"):
        seen = set()
        inputs = {"core": "F", "command": "x", "export_format": export_format}
        make_demo(1e6)(
            Run(1, inputs, {}, lambda _run, step, _kind, node, _text, seen=seen: seen.add((step, node)))
        )
        assert [x for x in seen if x[1] and x[1] not in working[x[0]]] == []


def test_a_second_harness_does_not_get_the_port():
    with listen(0) as first:
        with pytest.raises(SystemExit, match="is in use"):
            listen(first.getsockname()[1])
