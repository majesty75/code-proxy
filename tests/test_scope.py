"""Which gaps are worth a model, on the real AXF of tests/firmware, and imports as test runs."""

import re
import time

import pytest
from test_app import add_project, client, prepared, save_settings, upload, view
from test_codebase import FIRMWARE, HANDLERS, NONE
from test_coverage import export, get, summary
from test_explain import agent, ended  # noqa: F401  agent is a fixture.

from harness.scope import within

pytest_plugins = ("test_triage",)

BOOT = "Reset_Handler"
# Function, address of the line, line, and whether it ran.
ROWS = [
    ("Forgotten", 0x1040, 14, "never"),
    ("HandleErase(int)", 0x1070, 9, "never"),
    ("Dispatch(int)", 0x1090, 29, "never"),
    ("Forward(int)", 0x10B0, 33, "ok"),
    ("Forward(int)", 0x10B4, 34, "never"),
    (BOOT, 0x10D0, 38, "ok"),
    (BOOT, 0x10D4, 39, "ok"),
    (BOOT, 0x10D8, 40, "never"),
    ("OnTimer(int)", 0x1110, 12, "never"),
]
GC = [("GcManager::Evaluate(int)", 0x1020, 13, "never"), ("GcManager::Recover(int)", 0x1000, 8, "never")]


def image(ran=(), rows=ROWS):
    """An export of two modules. ran: lines of dispatch.cpp, instead of what ROWS says."""

    def module(name, path, found):
        found = [
            (f, at, at + 3, rf"\{line}", state, 4 * (state == "ok"), NONE) for f, at, line, state in found
        ]
        return export(found, program="FCore", module=name, srcpath=path).decode()

    if ran:
        rows = [(f, at, line, "ok" if line in ran else "never") for f, at, line, _ in rows]
    first, second = module("dispatch", HANDLERS, rows), module("gc", HANDLERS.replace("dispatch", "gc"), GC)
    more = re.search(r"<module>.*</module>", second, re.S)[0]
    return first.replace("</module>", "</module>" + more).encode()


@pytest.fixture
def fw(tmp_path):
    c = client(tmp_path / "fw")
    add_project(c, source_root=FIRMWARE / "src")
    upload(c, "axf", "FCore.axf", (FIRMWARE / "calls.axf").read_bytes(), image="F")
    prepared(c)
    return c


def bring(c, data, status=201, **params):
    answer = c.post(
        f"/api/projects/{c.project}/runs/import",
        params={"core": "F", "complete": True} | params,
        content=data,
    )
    assert answer.status_code == status, answer.text
    return answer.json()


def left_out(c, **params):
    return {
        (g["function"].split("(")[0], *g["lines"]): g["left_out"] for g in get(c, "F/gaps", **params)["gaps"]
    }


def test_a_gap_is_viable_where_the_calls_stop(fw):
    bring(fw, image())
    assert left_out(fw) == {
        ("Forward", 34): "",  # The rest of a function that ran.
        (BOOT, 40): "",
        ("OnTimer", 12): "",  # The line that takes its address ran.
        ("HandleErase", 9): "",  # Only a table leads to it, so no caller explains it.
        ("Dispatch", 29): "follows",  # The only call is line 34, which has a gap of its own.
        ("GcManager::Evaluate", 13): "follows",
        ("GcManager::Recover", 8): "follows",
        ("Forgotten", 14): "no_way",
    }
    assert get(fw, "F/scope") == {
        "total": 8,
        "explained": 0,
        "rejected": 0,
        "viable": 4,
        "left_out": {"follows": 3, "no_way": 1},
    }
    assert set(left_out(fw, viable=True).values()) == {""} and get(fw, "F/gaps", viable=True)["total"] == 4


def test_the_call_ran_but_not_the_function(fw):
    bring(fw, image(ran=(33, 34, 38, 39)))
    assert left_out(fw)["Dispatch", 29] == ""


def test_a_run_only_counts_what_is_next_to_its_own_code(fw):
    boot, forward = bring(fw, image(ran=(38, 39)))["id"], bring(fw, image(ran=(33,)))["id"]
    near = lambda run: {k for k, v in left_out(fw, run=run, viable=True).items() if not v}  # noqa: E731
    assert near(forward) == {("Forward", 34)}
    assert near(boot) == {(BOOT, 40), ("OnTimer", 12)}
    found = get(fw, "F/scope", run=forward)
    assert (found["total"], found["viable"], found["left_out"]["elsewhere"]) == (8, 1, 3)
    url = f"/api/projects/{fw.project}/coverage/F"
    assert fw.get(f"{url}/scope", params={"run": 999}).status_code == 404
    add_project(fw, name="Other", source_root=FIRMWARE / "src")
    upload(fw, "axf", "FCore.axf", (FIRMWARE / "calls.axf").read_bytes(), image="F")
    prepared(fw)
    assert (
        fw.get(f"/api/projects/{fw.project}/coverage/F/scope", params={"run": boot}).status_code == 404
    )  # A run of another project.


def test_the_project_can_leave_out_folders_and_small_gaps(fw):
    bring(fw, image())
    policy = view(fw)["settings"]["triage"]
    save_settings(fw, triage=policy | {"skip": ["GC.cpp"]})
    assert left_out(fw)["GcManager::Recover", 8] == "skipped" and left_out(fw)["Forward", 34] == ""
    save_settings(fw, triage=policy | {"smallest": 2})
    assert get(fw, "F/scope")["left_out"] == {"small": 8}


def test_important_areas_are_explained_first(fw):
    bring(fw, image())
    order = lambda: [g["function"].split("(")[0] for g in get(fw, "F/gaps")["gaps"]]  # noqa: E731
    before = order()
    assert not before[0].startswith("GcManager")
    policy = view(fw)["settings"]["triage"]
    areas = [{"place": "gc.cpp", "level": "high"}, {"place": "src", "level": "low"}]
    save_settings(fw, triage=policy | {"areas": areas + [{"place": "gc.cpp", "level": "low"}]})
    found = get(fw, "F/gaps")["gaps"]
    assert {(g["function"].split("::")[0], g["area"]) for g in found[:2]} == {("GcManager", "high")}
    assert order()[2:] == [name for name in before if not name.startswith("GcManager")]
    # The rest of the same policy still decides what is viable.
    assert get(fw, "F/scope")["viable"] == 4


def test_patterns_match_files_and_folders_at_any_depth():
    assert within(["vendor"], "lib/vendor/a/b.cpp") and within(["Vendor/"], "vendor/b.cpp")
    assert within(["lib\\debug*"], "src/lib/debug_print.cpp") and within(["*.h"], "a/b.H")
    assert not within(["vendor", "", " / "], "src/vendors/b.cpp")


def test_code_without_source_is_left_out(fw):
    bring(fw, image().replace(b"build/fw/gc.cpp", b"build/fw/libc.cpp"))
    assert left_out(fw)["GcManager::Recover", 8] == "no_source"


# Imports


def test_an_import_is_a_test_run(fw):
    added = bring(fw, image(), name="Night test", file="C:\\lab\\fcore.xml")
    body = fw.get(f"/api/runs/{added['id']}").json()
    run, result = body["run"], body["run"]["result"]
    assert (run["status"], run["simulated"], run["inputs"]["command"]) == ("done", False, "Night test")
    assert run["inputs"]["imported"] and run["inputs"]["file"] == "fcore.xml"
    assert {e["step"] for e in body["events"]} == {"coverage"} and body["events"][-1]["kind"] == "done"
    assert (result["verdict"], result["coverage"]["id"], result["coverage"]["hits"]) == (
        "accept",
        added["coverage"],
        3,
    )
    assert result["gaps"]["total"] == 8 and "fcore.xml" in result["summary"]["outcome"]
    assert summary(fw)["runs"][0]["run_id"] == added["id"]
    # It is no capture of this harness.
    figures = fw.get(f"/api/projects/{fw.project}/insights").json()["operations"]
    assert figures["captures"] == {"clean": 0, "attempts": 0}
    again = bring(fw, image(), 422)
    assert again["detail"] == f"This export is already imported for core F as run #{added['id']}"
    assert fw.delete(f"/api/runs/{added['id']}").status_code == 200
    assert summary(fw) is None and fw.get("/api/state").json()["runs"] == []


def test_a_second_import_closes_gaps_and_can_be_removed_from_the_coverage(fw):
    bring(fw, image())
    second = bring(fw, image(ran=(34,)), complete=False)
    result = fw.get(f"/api/runs/{second['id']}").json()["run"]["result"]
    assert (result["verdict"], result["closures"]["closed"], result["coverage"]["new"]) == ("hits_only", 1, 1)
    assert result["limits"] == ["the import was not marked as a full capture"]
    fw.delete(f"/api/coverage/{second['coverage']}")
    assert fw.get(f"/api/runs/{second['id']}").status_code == 404


def test_a_refused_export_leaves_no_run(fw):
    bring(fw, b"<TRACE32/>", 422)
    bring(fw, image(), 422, core="M")
    assert fw.get("/api/state").json()["runs"] == []


# Triage of one run


def explain_run(c, start, run):
    assert start("good", run=run, limit=1).status_code == 201
    job = ended(c)
    assert (job["run_id"], job["state"]) == (run, "done")
    end = time.monotonic() + 5
    while time.monotonic() < end:
        found = c.get(f"/api/runs/{run}").json()
        if found["events"][-1]["kind"] != "start" and found["run"]["result"]["triage"]["state"] == "done":
            return found
        time.sleep(0.02)
    raise AssertionError("the run was not updated")


def test_the_gaps_of_one_run_are_explained_and_shown_there(c, agent):  # noqa: F811
    (run,) = c.get("/api/state").json()["runs"]
    found = explain_run(c, agent, run["id"])
    assert [e["kind"] for e in found["events"] if e["step"] == "triage"] == ["start", "log", "done"]
    result = found["run"]["result"]
    assert (result["triage"]["done"], result["triage"]["total"], result["gaps"]["unexplained"]) == (1, 1, 2)
    first = result["usage"]["input"]
    result = explain_run(c, agent, run["id"])["run"]["result"]  # The next gap adds to it.
    assert (result["triage"]["done"], result["triage"]["total"]) == (2, 2)
    assert result["agents"]["triage"]["input"] == result["usage"]["input"] == 2 * first
    assert agent("good", run=999).status_code == 404
    # The function that is left has no known caller. A person can still choose it.
    answer = agent("good", run=run["id"])
    assert answer.status_code == 422 and f"run #{run['id']}" in answer.json()["detail"]
    file = get(c, "F/gaps/places")["files"][0]["file"]
    assert agent("good", file=file).status_code == 201
    assert [g["function"] for g in ended(c)["gaps"]] == ["cold(int)"]


def test_a_run_stays_while_its_gaps_are_explained(c, agent):  # noqa: F811
    (run,) = c.get("/api/state").json()["runs"]
    assert agent("slow", run=run["id"]).status_code == 201
    answer = c.delete(f"/api/runs/{run['id']}")
    assert answer.status_code == 409 and "Stop the triage" in answer.json()["detail"]
    c.post("/api/explain/stop")
    ended(c)
    assert c.delete(f"/api/runs/{run['id']}").status_code == 200
