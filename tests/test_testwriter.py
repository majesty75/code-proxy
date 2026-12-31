"""The test writer: from the source of the tester to a command that a recording judges."""

import time

import pytest
from test_agents import Direct
from test_app import client, prepared, save_settings, wait_for
from test_app import start as start_run
from test_coverage import export
from test_explain import agent  # noqa: F401  A server with the stand-in for OpenCode.
from test_triage import STATES, c, choose, gaps, rows  # noqa: F401  c is the fixture.

from harness import sources, testlist
from harness.runner import StepFailed
from harness.testwriter import WRITER, outcome, overall, prefix, risk

TESTS_H = """\
#define ADD_CASE(fn, name, group) { #fn, name, group, fn },
// ADD_CASE(Old, NULL, "{Other}")
ADD_CASE(WriteBig, "WB", "{Writes (big)}")
ADD_CASE(ReadBack, NULL, "{Reads}")
  ADD_CASE(Newer, NULL, "{Reads}")
ADD_CASE(Lost, NULL, "{Other}")
ADD_CASE(KeyTest, "KT", "{Security}")
ADD_CASE(ProgramKey, NULL, "{Security}")
"""
TESTS_CPP = """\
#include "tests.h"
DWORD Common(ArgList Parameters, int unit) { return 0; }
void Shared(int unit, ArgList& p) {
  if (p.Contains("LUN")) { Select(p["LUN"]->Number()); }
}
DWORD WriteBig(ArgList Parameters) {
  int size = 1; // Parameters["COMMENT"]
  if (Parameters.Contains("SIZE")) { size = Parameters["SIZE"]->Number(); }
  Shared(GetUnit(), Parameters);
  Log("Done", size);
  return Send(size);
}
DWORD ReadBack(ArgList Parameters) {
  const char* name = "LBA";
  return Send(Parameters[name]->Number());
}
DWORD Newer(ArgList Parameters) {
  ArgReader reader(Parameters);
  TAKE(reader, "COUNT", count);
  return Send(count);
}
DWORD KeyTest(ArgList Parameters) {
  return RpmbWriteKey(Parameters["VALUE"]->Number());
}
DWORD ProgramKey(ArgList Parameters) { return Send(1); }
"""


@pytest.fixture
def w(c, tmp_path):  # noqa: F811
    """Its first gap is the lines 7 and 8 of hot(), which need x > 3."""
    (tmp_path / "tester/tests.h").write_text(TESTS_H)
    (tmp_path / "tester/tests.cpp").write_text(TESTS_CPP)
    c.with_tester()
    save_settings(c, tests={"macro": "ADD_CASE"})
    c.put(f"/api/projects/{c.project}/inputs", json={"command": "./Tester -v -i ReadBack?LBA=1", "core": "F"})
    c.gap = gaps(c)[0]["id"]
    return c


def proposal(**values):
    return {
        "kind": "command",
        "test": "WB",
        "parameters": [{"name": "SIZE", "value": "4"}],
        "why": "It sends a size above 3.",
        "evidence": [
            {"claim": "The check", "type": "source", "ref": "src/main.cpp:6"},
            {"claim": "It sends SIZE", "type": "test", "ref": "tests.cpp:8"},
        ],
    } | values


class Writer(Direct):
    """Hands in proposals until one is saved, and keeps what it saw."""

    def __init__(self, *proposals, does="answer"):
        super().__init__(does)
        self.proposals, self.answers, self.look = proposals or (proposal(),), [], {}

    def tests(self, tools):
        for tool in ("get_target", "get_nearest_hit", "closest_tests"):
            self.look[tool] = tools.call(tool, {})
        self.look["write"] = tools.call("list_tests", {"text": "write size"})
        for p in self.proposals:
            self.answers.append(tools.call("record_test", {"proposal": p}))


def path(c):  # noqa: F811
    return f"/api/projects/{c.project}/tests"


def propose(c, *proposals, gap=None, status=202, backend=None):  # noqa: F811
    c.app.state.services.agents.backend = backend = backend or Writer(*proposals)
    answer = c.post(path(c), json={"view": "F", "gap": gap or c.gap})
    assert answer.status_code == status, answer.text
    if status != 202:
        return answer.json()["detail"]
    backend.job = ended(c)
    return backend


def ended(c):  # noqa: F811
    end = time.monotonic() + 30
    while time.monotonic() < end:
        job = c.get("/api/state").json()["tests"]
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def saved(c) -> list[dict]:  # noqa: F811
    return c.get(path(c)).json()


def decide(c, state, command="", id=None, status=200):  # noqa: F811
    answer = c.post(f"{path(c)}/{id or saved(c)[0]['id']}", json={"state": state, "command": command})
    assert answer.status_code == status, answer.text


# The tests that exist


def test_registered_tests_are_read_from_the_source(w):
    found = {t["name"]: t for t in w.get(f"{path(w)}/list").json()}
    assert list(found) == ["KeyTest", "Lost", "Newer", "ProgramKey", "ReadBack", "WriteBig"]
    assert found["WriteBig"] == {
        "name": "WriteBig",
        "short": "WB",
        "category": "Writes (big)",
        "registered": "tests.h:3",
        "file": "tests.cpp",
        "line": 6,
        "parameters": ["SIZE", "LUN"],  # LUN is read by a helper. The comment does not count.
        "parameters_complete": True,
    }
    assert (found["Newer"]["parameters"], found["Newer"]["parameters_complete"]) == (["COUNT"], True)
    assert (found["ReadBack"]["parameters"], found["ReadBack"]["parameters_complete"]) == ([], False)
    assert (found["Lost"]["file"], found["Lost"]["parameters_complete"]) == ("", False)


def test_a_project_without_the_macro_or_the_tester(w, c):  # noqa: F811
    choose(w, w.gap, "GENUINE_TEST_GAP")
    save_settings(w, tests={"macro": ""})
    assert w.get(f"{path(w)}/list").json() == []
    assert "Enter the macro" in propose(w, status=422)
    settings = c.get("/api/projects").json()[0]["settings"]
    bad = settings | {"tests": {"macro": "A(B"}}
    assert c.put(f"/api/projects/{c.project}/settings", json=bad).status_code == 422


def test_names_are_read_with_nested_calls_and_long_files(tmp_path):
    (tmp_path / "src").mkdir()
    body = "".join(f"  Step({n});\n" for n in range(400))
    (tmp_path / "src/t.cpp").write_text(
        'CASE(Long, "L", "{A}")\nDWORD Long(ArgList Parameters) {\n' + body + '  Use(Parameters["END"]);\n}\n'
    )
    sources.build(tmp_path / "src", tmp_path / "index.db", lambda done, total: None)
    (test,) = testlist.read(tmp_path / "index.db", "CASE")
    assert (test["parameters"], test["registered"]) == (["END"], "t.cpp:1")


# The proposal


def test_a_proposal_is_reviewed_recorded_and_judged(w):
    choose(w, w.gap, "GENUINE_TEST_GAP", "Needs more than 3")
    backend = propose(w)
    assert (backend.job["state"], backend.job["message"]) == ("done", "New proposal to review")
    target = backend.look["get_target"]
    assert (target["first"], target["reason"]["summary"], target["tests"]) == (7, "Needs more than 3", 6)
    assert target["earlier_proposals"] == [] and "allowed_categories" not in target
    (closest,) = backend.look["closest_tests"]["recordings"]
    assert (closest["command"], closest["lines_of_function"]) == (
        "tc_one (imported, the command is unknown)",
        5,
    )
    assert [t["name"] for t in backend.look["write"]["tests"]] == ["WriteBig"]

    (found,) = saved(w)
    assert (found["kind"], found["state"], found["result"]) == ("command", "proposed", "")
    assert found["command"] == "./Tester -v -i WB?SIZE=4"  # Started like the last command of the project.
    assert (found["target"]["function"], found["target"]["lines"]) == ("hot(int)", [7, 8])
    assert (found["detail"]["reason"]["category"], found["detail"]["backend"]) == (
        "GENUINE_TEST_GAP",
        "Direct",
    )
    assert "open proposal" in propose(w, status=422)

    run = {"core": "F", "proposal": found["id"]}
    assert "not approved" in start_run(w, **run, command=found["command"]).json()["detail"]
    decide(w, "approved", "./Tester -i WB?SIZE=5")
    assert "not the one" in start_run(w, **run, command=found["command"]).json()["detail"]
    assert (
        "Choose a core"
        in start_run(w, **run | {"core": "M"}, command="./Tester -i WB?SIZE=5").json()["detail"]
    )
    run_id = start_run(w, **run, command="./Tester -i WB?SIZE=5").json()["id"]
    assert wait_for(w, run_id)["run"]["inputs"]["proposal"] == found["id"]
    (found,) = saved(w)
    assert (found["result"], found["recordings"][0]["outcome"]) == ("simulated", "simulated")
    decide(w, "approved", "./Tester -i WB?SIZE=6", status=409)  # It would no longer say what was recorded.
    # The proposal is not an input of the project, so the next run does not count for it.
    assert w.get("/api/projects").json()[0]["inputs"].get("proposal") is None


def recorded(c, proposal_id, states, complete=True, **result):  # noqa: F811
    """A finished run of a proposal, with an export that says which lines ran."""
    store = c.app.state.services.store
    run_id = store.create_run(c.project, {"core": "F", "command": "x", "proposal": proposal_id}, False)
    store.set_result(run_id, covered(c, run_id, states, complete, **result))
    store.finish_run(run_id, "done", "")
    return run_id


def covered(c, run_id, states, complete=True, **result) -> dict:  # noqa: F811
    """Merges the coverage of a run, and returns what the run reports."""
    services = c.app.state.services
    name = services.data / f"{run_id}.xml"
    name.write_bytes(export(rows(STATES | states)).replace(b"</", b"\n" * run_id + b"</", 1))
    axf = services.store.file(services.store.project(c.project)["axfs"]["F"])
    added = services.coverage.add(
        c.project, name, services.projects.path(axf), axf["sha256"], "F", "x", complete, run_id
    )
    test = {"passed": 1, "failed": 0, "exit_code": 0, "ended": "finished"} | result
    return {"coverage": added, "test": test, "verdict": "accept" if complete else "hits_only"}


def test_a_recording_says_whether_the_gap_was_reached(w):
    choose(w, w.gap, "GENUINE_TEST_GAP")
    propose(w)
    decide(w, "approved", "x")
    (first,) = saved(w)

    recorded(w, first["id"], {})
    assert saved(w)[0]["result"] == "missed"
    recorded(w, first["id"], {7: "ok"})
    (now,) = saved(w)
    assert (now["result"], now["recordings"][0]["reached"]) == ("partly", [7])

    # What is left of the gap has another ID and no reason, but the earlier try is still known.
    rest = next(g["id"] for g in gaps(w) if g["lines"] == [8])
    assert rest != w.gap and "Accept the reason" in propose(w, gap=rest, status=422)
    choose(w, rest, "LOAD_PERFORMANCE")
    backend = propose(w, proposal(parameters=[{"name": "SIZE", "value": "9"}]), gap=rest)
    (earlier,) = backend.look["get_target"]["earlier_proposals"]
    assert (earlier["command"], earlier["result"]) == ("x", "partly")
    second = saved(w)[0]
    decide(w, "approved", second["command"])
    recorded(w, second["id"], {8: "ok"}, failed=1)
    assert saved(w)[0]["result"] == "test_failed"
    recorded(w, second["id"], {7: "ok", 8: "ok"})
    assert saved(w)[0]["result"] == "reached"
    recorded(w, second["id"], {7: "ok", 8: "ok", 12: "ok"}, complete=False)
    assert saved(w)[0]["result"] == "confirmed"


@pytest.mark.parametrize(
    "changes, says",
    [
        ({"test": "Ghost"}, "no test Ghost"),
        ({"test": "ProgramKey", "parameters": []}, "not allowed"),
        ({"parameters": [{"name": "SIZE", "value": "4; rm x"}]}, "may only have"),
        ({"parameters": [{"name": "SIZE", "value": "4"}] * 2}, "given twice"),
        ({"evidence": proposal()["evidence"][:1]}, "type test"),
        ({"evidence": proposal()["evidence"][1:]}, "type source"),
        ({"evidence": [{"claim": "x", "type": "test", "ref": "tests.cpp:999"}]}, "no code at"),
        ({"why": " "}, "why is empty"),
        ({"kind": "tester_feature"}, "Say what is missing"),
    ],
)
def test_a_wrong_proposal_is_not_saved(w, changes, says):
    choose(w, w.gap, "FAULT_INJECTION")
    backend = propose(w, proposal(**changes))
    assert says in " ".join(backend.answers[0]["errors"])
    assert (backend.job["state"], saved(w)) == ("failed", [])


def test_a_doubtful_proposal_carries_a_warning(w):
    choose(w, w.gap, "GENUINE_TEST_GAP")
    doubtful = proposal(test="KT", parameters=[{"name": "MODE", "value": "2"}])
    backend = propose(w, doubtful, doubtful)
    assert "does not seem to read MODE" in backend.answers[0]["errors"][0] and backend.answers[1]["saved"]
    (found,) = saved(w)
    assert ["for good" in found["detail"]["warnings"][0], "MODE" in found["detail"]["warnings"][1]] == [
        True
    ] * 2
    decide(w, "approved", "./Tester -i Program_Key", status=422)
    decide(w, "approved", " ", status=422)
    decide(w, "rejected")
    decide(w, "rejected", id=99, status=404)
    assert "proposed already" in propose(w, doubtful, doubtful).answers[1]["errors"][0]


def test_what_is_missing_is_a_result_too(w):
    choose(w, w.gap, "FAULT_INJECTION")
    propose(w, proposal(kind="tester_feature", needs="A read error of the NAND"))
    (found,) = saved(w)
    assert (found["kind"], found["command"]) == ("tester_feature", "")
    assert found["detail"]["needs"] == "A read error of the NAND"
    decide(w, "approved", "x", status=422)


def test_only_an_accepted_reason_leads_to_a_test(w):
    assert "Accept the reason" in propose(w, status=422)
    choose(w, w.gap, "DEAD_CODE")
    assert "does not help" in propose(w, status=422)
    choose(w, w.gap, "BACKGROUND_IDLE")
    assert "does not exist" in propose(w, gap="0" * 16, status=422)
    for value in "123":
        propose(w, proposal(parameters=[{"name": "SIZE", "value": value}]))
        decide(w, "rejected")
    assert "A person has to look" in propose(w, status=422)


def test_the_next_targets_are_the_important_gaps_without_a_proposal(w):
    targets = lambda: w.get(f"{path(w)}/targets").json()  # noqa: E731
    first, second, third = (g["id"] for g in gaps(w))
    assert targets() == {"total": 0, "to_review": 0, "rows": []}
    choose(w, first, "BACKGROUND_IDLE", "Needs idle time")
    choose(w, second, "GENUINE_TEST_GAP")
    choose(w, third, "DEBUG")  # A test does not help here.
    found = targets()
    assert [(r["gap"], r["importance"]) for r in found["rows"]] == [(second, 86), (first, 62)]
    row = found["rows"][1]
    assert (row["view"], row["lines"], row["summary"], row["area"]) == ("F", [7, 8], "Needs idle time", "")

    propose(w, gap=second)
    assert [r["gap"] for r in targets()["rows"]] == [first]
    decide(w, "rejected")
    assert targets()["total"] == 2
    store = w.app.state.services.store
    axf = store.file(store.project(w.project)["axfs"]["F"])["sha256"]
    store.add_finding(
        w.project, axf, first, "FAULT_INJECTION", "Newer, and nobody read it", "agent", "medium", True
    )
    assert (targets()["total"], targets()["to_review"]) == (1, 1)
    # What a person chose needs no review.
    url = f"/api/projects/{w.project}/coverage/F/gaps/{first}"
    assert w.post(url, json={"category": "LOAD_PERFORMANCE"}).status_code == 201
    assert (targets()["total"], targets()["to_review"]) == (2, 0)


def test_an_important_area_comes_first(w):
    for gap in gaps(w):
        choose(w, gap["id"], "GENUINE_TEST_GAP")
    rows = w.get(f"{path(w)}/targets").json()["rows"]
    assert [len(r["lines"]) for r in rows] == [2, 2, 1]  # The same importance, so the larger ones first.


def test_proposals_survive_a_restart_and_go_with_the_project(w, tmp_path):
    choose(w, w.gap, "GENUINE_TEST_GAP")
    propose(w)
    again = client(tmp_path / "data")
    again.project = w.project
    prepared(again)
    assert len(saved(again)) == 1
    assert w.delete(f"/api/projects/{w.project}").status_code == 200
    assert w.app.state.services.store.proposals(w.project) == []
    assert w.get("/api/state").json()["tests"] is None


def test_the_agent_works_through_the_mcp_server(w, agent, tmp_path):  # noqa: F811
    """The stand-in for OpenCode, the MCP server and the real tools."""
    choose(w, w.gap, "GENUINE_TEST_GAP")
    save_settings(w, triage={"model": "slow"})
    start = lambda: w.post(path(w), json={"view": "F", "gap": w.gap})  # noqa: E731
    assert start().status_code == 202 and start().status_code == 409
    assert w.delete(f"/api/projects/{w.project}").status_code == 409
    assert w.post(f"{path(w)}/stop").status_code == 202
    assert ended(w)["state"] == "stopped" and w.post(f"{path(w)}/stop").status_code == 409
    save_settings(w, triage={"model": "good"})
    assert start().status_code == 202
    job = ended(w)
    assert (job["state"], job["usage"]["input"]) == ("done", 20), job
    (found,) = saved(w)
    assert (found["detail"]["model"], found["detail"]["skill"]) == ("good", WRITER.instructions()[1])


# The loop


@pytest.fixture
def board(w):
    """Records without a board. Each recording takes the next answer: the lines it runs, or a function."""
    services, w.recordings, w.runs = w.app.state.services, [], []

    def record(run):
        w.runs.append(run)
        answer = w.recordings.pop(0)
        if callable(answer):
            return answer(run)
        states, *more = answer if isinstance(answer, tuple) else (answer,)
        run.report(**covered(w, run.id, states, **(more[0] if more else {})))
        return "Recorded"

    services.demo, services.runner.simulated, services.runner._pipeline = True, False, record
    choose(w, w.gap, "GENUINE_TEST_GAP", "Needs more than 3")
    return w


class Again(Writer):
    """A session for each try: another size each time, so no command is proposed twice."""

    def __init__(self, *proposals):
        super().__init__(*proposals)
        self.targets = []

    def tests(self, tools):
        self.targets.append(tools.call("get_target", {}))
        n = len(self.targets)
        own = self.proposals[min(n, len(self.proposals)) - 1]
        given = own if own["kind"] != "command" else own | {"parameters": [{"name": "SIZE", "value": str(n)}]}
        self.answers.append(tools.call("record_test", {"proposal": given}))


def loop(c, *recordings, proposals=(), status=202, **body):  # noqa: F811
    c.recordings += recordings
    c.app.state.services.agents.backend = backend = Again(*proposals)
    answer = c.post(f"{path(c)}/loop", json={"view": "F", "gap": c.gap, "core": "F"} | body)
    assert answer.status_code == status, answer.text
    if status != 202:
        return answer.json()["detail"]
    backend.job = ended(c)
    return backend


def test_the_loop_goes_on_until_every_line_ran(board):
    save_settings(board, tests={"macro": "ADD_CASE", "tries": 4}, triage={"automatic": True})
    typed = board.get("/api/projects").json()[0]["inputs"]["command"]
    backend = loop(board, {}, ({7: "ok"}, {"exit_code": 0}), {8: "ok"})
    job = backend.job
    assert (job["state"], job["loop"]["filled"], job["loop"]["try"]) == ("done", True, 3), job
    assert "The gap is closed" in job["message"] and job["usage"]["attempts"] == 3
    third, second, first = saved(board)
    assert [p["result"] for p in (first, second, third)] == ["missed", "partly", "reached"]
    assert {(p["state"], p["decided_by"], p["detail"]["loop"]) for p in (first, second, third)} == {
        ("approved", "loop", job["id"])
    }
    # The rest of the gap keeps the reason that a person accepted, and no finding is made up for it.
    assert (third["target"]["lines"], third["detail"]["reason"]["summary"]) == ([8], "Needs more than 3")
    assert [len(t["earlier_proposals"]) for t in backend.targets] == [0, 1, 2]
    newest = backend.targets[2]["earlier_proposals"][0]
    assert (newest["result"], newest["lines_reached"], newest["test_failed"]) == ("partly", [7], False)
    assert backend.targets[0]["unattended"] is True
    # Each command was recorded as proposed, without triage, and what the person typed is still there.
    assert [r.inputs["command"] for r in board.runs] == [f"./Tester -v -i WB?SIZE={n}" for n in (1, 2, 3)]
    assert not any(r.settings["triage"]["automatic"] for r in board.runs)
    assert board.get("/api/projects").json()[0]["inputs"]["command"] == typed
    assert not any(set(g["lines"]) & {7, 8} for g in gaps(board))


def test_the_loop_gives_up_after_the_allowed_tries(board):
    save_settings(board, tests={"macro": "ADD_CASE", "tries": 2})
    job = loop(board, {}, {}).job
    assert (job["state"], job["loop"]["filled"]) == ("done", False)
    assert "Not closed after 2 tries" in job["message"]
    assert "A person has to look" in loop(board, status=422)


def fails(run):
    raise StepFailed("Burst check: no records")


@pytest.mark.parametrize(
    "recording, says",
    [
        (({7: "ok", 8: "ok"}, {"failed": 1}), "its test failed"),
        (({}, {"complete": False}), "not complete"),
        (fails, "Burst check: no records"),
    ],
)
def test_the_loop_leaves_an_unclear_recording_to_a_person(board, recording, says):
    job = loop(board, recording).job
    assert says in job["message"] and not job["loop"]["filled"]
    assert len(saved(board)) == len(board.runs) == 1


@pytest.mark.parametrize(
    "answer, says",
    [
        ({"kind": "new_test", "needs": "A write of 5 blocks"}, "No test that exists"),
        ({"test": "KT"}, "may change the device"),
        ({"needs": "A full device"}, "has to be prepared"),
    ],
)
def test_the_loop_records_nothing_that_a_person_has_to_read(board, answer, says):
    if "test" in answer:
        answer = answer | {"parameters": [{"name": "VALUE", "value": "1"}]}
    board.app.state.services.agents.backend = Writer(proposal(**answer))
    assert board.post(f"{path(board)}/loop", json={"view": "F", "gap": board.gap, "core": "F"}).is_success
    assert says in ended(board)["message"]
    assert board.runs == [] and [p["state"] for p in saved(board)] == ["proposed"]


def test_stop_ends_the_recording_and_the_loop(board):
    def endless(run):
        assert run.stop.wait(20)
        run.report(**covered(board, run.id, {}, complete=False))
        return "Stopped"

    board.recordings.append(endless)
    board.app.state.services.agents.backend = Again()
    url = f"{path(board)}/loop"
    body = {"view": "F", "gap": board.gap, "core": "F"}
    assert board.post(url, json=body).status_code == 202
    end = time.monotonic() + 20
    while not (now := board.get("/api/state").json())["tests"]["loop"]["run"]:
        assert time.monotonic() < end and time.sleep(0.02) is None
    assert now["active"] == now["tests"]["loop"]["run"]
    assert board.post(url, json=body).status_code == 409
    assert board.post(f"{path(board)}/stop").status_code == 202
    assert ended(board)["state"] == "stopped"
    assert board.get("/api/state").json()["active"] is None and len(board.runs) == 1


def test_what_a_loop_needs_before_it_starts(board):
    assert "Choose a core" in loop(board, core="M", status=422)
    services = board.app.state.services
    services.demo = False
    assert loop(board, status=422)  # No board, driver or script.
    services.demo = True
    simulated = services.runner
    simulated.simulated = True
    assert "simulated" in loop(board, {}).job["message"]


# Rules


def test_the_command_starts_like_the_last_one():
    assert prefix("./Tester -v -i Read?A=1,B=2") == "./Tester -v -i "
    assert prefix("/data/t -i Read") == "/data/t -i "
    assert prefix("") == prefix("x; y -i Read") == "./UfsTester -i "


@pytest.mark.parametrize("text", ["RPMB_KeyProgram", "SetPermanentWp", "CFG_LOCK=1", "WriteConfigDescriptor"])
def test_actions_that_cannot_be_undone_are_found(text):
    assert risk(text)


def test_harmless_names_pass():
    assert not any(map(risk, ("RpmbRead", "WriteBooster", "ReadConfigDescriptor", "KeySizes", "Lock_Lba")))


def test_one_recording_and_all_of_them():
    run = {"status": "done", "simulated": False, "result": {"coverage": {"id": 1}, "verdict": "accept"}}
    assert outcome(run | {"status": "running"}, 0, 2) == "recording"
    assert outcome(run | {"result": {}}, 0, 2) == "failed"
    assert outcome(run | {"result": run["result"] | {"verdict": "hits_only"}}, 0, 2) == "unproven"
    assert [outcome(run, n, 2) for n in (0, 1, 2)] == ["missed", "partly", "reached"]
    one = {"outcome": "reached", "test_failed": False}
    assert overall([]) == "" and overall([one, {"outcome": "missed", "test_failed": False}]) == "reached"
    assert overall([one, one]) == "confirmed" and overall([one | {"test_failed": True}]) == "test_failed"
