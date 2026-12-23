"""The link agent: from what is open to a rule that a person confirms."""

import shutil
import time

import pytest
from test_agents import Direct
from test_app import add_project, client, prepared, save_settings, upload
from test_codebase import FIRMWARE, ask, callers, record
from test_explain import agent  # noqa: F401  A server with the stand-in for OpenCode.

RULE = {"kind": "wrapper", "title": "Task start", "function": "START_TASK", "argument": 1}
BOOT = "// START_TASK queues a function for the scheduler.\nvoid Boot() {\n  START_TASK(3, Forgotten);\n}\n"


@pytest.fixture
def c(tmp_path):
    shutil.copytree(FIRMWARE / "src", tmp_path / "fw")
    (tmp_path / "fw/boot.cpp").write_text(BOOT)
    c = client(tmp_path)
    add_project(c, source_root=tmp_path / "fw")
    upload(c, "axf", "FCore.axf", (FIRMWARE / "calls.axf").read_bytes(), image="F")
    prepared(c)
    record(c)
    return c


class Finder(Direct):
    """Hands in the rules it was given, and keeps what it saw."""

    def __init__(self, does="answer", rules=()):
        super().__init__(does)
        self.rules, self.work, self.answer = list(rules), None, None

    def links(self, tools):
        self.work = tools.call("get_work", {})
        self.answer = tools.call("record_rules", {"rules": self.rules})


def proposal(evidence="boot.cpp:3", reason="The macro starts the function.", **rule):
    return {"rule": RULE | rule, "reason": reason, "evidence": evidence}


def find(c, backend=None):
    if backend:
        c.app.state.services.agents.backend = backend
    answer = c.post(f"/api/projects/{c.project}/code/links")
    assert answer.status_code == 202, answer.text
    return ended(c)


def ended(c):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        job = c.get("/api/state").json()["links"]
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def view(c):
    return c.get(f"/api/projects/{c.project}/code/links").json()


def decide(c, rule_id, accept, status=200):
    answer = c.post(f"/api/projects/{c.project}/code/rules/{rule_id}", json={"accept": accept})
    assert answer.status_code == status, answer.text


def test_only_a_confirmed_rule_is_used(c):
    assert view(c) == {"figures": {"pointer_calls": 2, "with_target": 2}, "rules": [], "job": None}
    backend = Finder(rules=[proposal()])
    job = find(c, backend)
    assert (job["state"], job["message"]) == ("done", "New rules to confirm: 1")
    assert job["usage"]["input"] == 70
    assert [r["function"] for r in backend.work["ran_without_known_way_in"]["F"]] == ["Forgotten"]
    (rule,) = view(c)["rules"]
    detail = rule["detail"]
    assert (rule["state"], detail["links"], detail["built"], detail["explains"]) == (
        "proposed",
        1,
        1,
        ["Forgotten"],
    )
    assert (detail["examples"][0]["function"], detail["evidence"]) == ("Boot", "boot.cpp:3")
    assert detail["backend"] == "Direct"

    assert callers(ask(c, "function", "Forgotten")) == set()  # Not confirmed yet.
    decide(c, rule["id"], True)
    (caller,) = ask(c, "function", "Forgotten")["callers"]
    assert (caller["function"], caller["proof"], caller["how"]) == ("Boot", "rule", "through Task start")
    found = ask(c, "unexplained")
    assert (found["indirect"], found["unexplained"]) == (1, [])

    decide(c, rule["id"], False)
    assert callers(ask(c, "function", "Forgotten")) == set()
    decide(c, 99, True, status=404)


def test_a_known_or_rejected_rule_is_not_proposed_again(c):
    find(c, Finder(rules=[proposal()]))
    decide(c, view(c)["rules"][0]["id"], False)
    backend = Finder(rules=[proposal(title="Another title")])
    job = find(c, backend)
    assert (job["state"], len(view(c)["rules"])) == ("failed", 1)
    assert "a person rejected it" in backend.answer["errors"][0]
    assert backend.work["known_rules"][0]["state"] == "rejected"
    empty = find(c, Finder())
    assert (empty["state"], empty["message"]) == ("done", "No further rule found")


@pytest.mark.parametrize(
    "wrong, says",
    [
        (proposal(evidence="ghost.cpp:1"), "ghost.cpp"),
        (proposal(evidence="boot.cpp:99"), "no code at"),
        (proposal(evidence="somewhere"), "file:line"),
        (proposal(reason=" "), "must not be empty"),
        (proposal(argument=0), "No link follows"),
        (proposal(function="Ghost"), "nothing calls Ghost"),
    ],
)
def test_a_wrong_rule_is_not_saved(c, wrong, says):
    backend = Finder(rules=[wrong])
    assert find(c, backend)["state"] == "failed"
    assert not backend.answer["saved"] and says in " ".join(backend.answer["errors"])
    assert view(c)["rules"] == []


def test_a_rule_for_code_that_is_not_built_is_refused(c, tmp_path):
    (tmp_path / "fw/boot.cpp").write_text(BOOT.replace("Forgotten", "SimulatorOnly"))
    c.post(f"/api/projects/{c.project}/prepare")
    prepared(c)
    backend = Finder(rules=[proposal()])
    find(c, backend)
    assert "No AXF contains SimulatorOnly" in backend.answer["errors"][0]


def test_a_confirmed_message_is_visible_from_both_ends(c, tmp_path):
    """What the triage agent needs: where a message leads, who sends it, and that nobody sends another."""
    (tmp_path / "fw/boot.cpp").write_text(
        "enum Ipc { IPC_READ, IPC_ERASE };\nvoid Post(int id) { Push(id); }\nvoid Boot() { Post(IPC_READ); }\n"
    )
    c.post(f"/api/projects/{c.project}/prepare")
    prepared(c)
    rule = {"kind": "dispatch", "title": "IPC", "sender": "Post", "table": "g_handlers", "enum": "Ipc"}
    find(c, Finder(rules=[{"rule": rule, "reason": "The ID is the index.", "evidence": "boot.cpp:3"}]))
    assert "selected_by" not in ask(c, "function", "HandleErase") and "selects" not in ask(
        c, "symbol", "IPC_READ"
    )
    decide(c, view(c)["rules"][0]["id"], True)

    (call,) = [r for r in ask(c, "function", "Boot")["calls"] if r["proof"] == "rule"]
    assert (call["function"], call["how"], call["state"]) == ("HandleRead", "through IPC IPC_READ", "ran")
    (chosen,) = ask(c, "symbol", "IPC_READ")["selects"]
    assert (chosen["function"], chosen["sent"], chosen["rule"]) == ("HandleRead", ["boot.cpp:3"], "IPC")
    (chosen,) = ask(c, "function", "HandleErase")["selected_by"]
    assert chosen["value"] == "IPC_ERASE" and chosen["sent"].startswith("no place found")


def test_an_agent_that_cannot_work_says_why(c):
    c.app.state.services.agents.backend = Finder("missing")
    answer = c.post(f"/api/projects/{c.project}/code/links")
    assert (answer.status_code, answer.json()["detail"]) == (422, "The API has no key")
    assert (find(c, Finder("login"))["message"]) == "Log in again"
    assert c.post(f"/api/projects/{c.project}/code/links/stop").status_code == 409


def test_through_the_mcp_server(c, agent):  # noqa: F811
    save_settings(c, triage={"model": "good", "minutes": 1})
    assert find(c)["message"] == "New rules to confirm: 1"
    assert find(c)["message"] == "No further rule found"
    usage = c.get(f"/api/projects/{c.project}/insights").json()["agents"]["links"]
    assert (usage["attempts"], usage["reported"]) == (2, 2)

    save_settings(c, triage={"model": "slow", "minutes": 1})
    url = f"/api/projects/{c.project}/code/links"
    assert c.post(url).status_code == 202
    assert c.post(url).status_code == 409 and c.delete(f"/api/projects/{c.project}").status_code == 409
    assert c.post(url + "/stop").status_code == 202
    assert ended(c)["state"] == "stopped"
    assert c.delete(f"/api/projects/{c.project}").status_code == 200
    store = c.app.state.services.store
    assert store.rules(c.project) == [] and c.get("/api/state").json()["links"] is None
