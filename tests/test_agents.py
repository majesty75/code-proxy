"""The agent layer: any backend can do the work, and the harness treats all of them the same."""

import json
import threading

import pytest
from test_app import save_settings
from test_coverage import summary
from test_explain import ended
from test_summary import concluded
from test_triage import FINDING, gaps

from harness.agents import AgentFailed, NeedsLogin, Toolbox
from harness.agents.opencode import OpenCode, Receipts
from harness.linker import LINKS
from harness.narrator import SUMMARY
from harness.testwriter import WRITER
from harness.triage import TRIAGE

pytest_plugins = ("test_triage",)


class Direct:
    """A backend as it would be for the API of a model: in this process, without OpenCode, MCP or a web address."""

    name = "Direct"

    def __init__(self, does="answer"):
        self.does, self.seen = does, []

    def problem(self):
        return "The API has no key" if self.does == "missing" else ""

    def run(self, work):
        self.seen.append(work)
        # Everything that an API needs for its tools.
        described = [
            {"name": t.name, "description": t.description, "schema": t.schema()} for t in work.agent.tools
        ]
        assert work.agent.final in json.dumps(described) and "without a human" in work.instructions
        if self.does == "login":
            raise NeedsLogin("Log in again")
        if self.does == "silent":
            return
        work.used({"input": 70, "output": 9, "cached": 50, "reported": True, "partial": False})
        getattr(self, work.agent.name)(work.tools)

    def triage(self, tools):
        gap = tools.call("get_gap", {})
        evidence = [{"claim": "The gap", "type": "source", "ref": f"{gap['file']}:{gap['first']}"}]
        # A number can come as text, because models do that.
        tools.call("read", {"file": gap["file"], "first": str(gap["first"]), "last": gap["last"]})
        assert tools.call("record_finding", {"finding": FINDING | {"evidence": evidence}})["saved"]

    def summary(self, tools):
        facts = tools.call("get_run", {})
        text = {"headline": "Done.", "risk": "Some paths are open.", "next": "Repeat the test."}
        assert facts["evidence"] and tools.call("record_summary", {"summary": text})["saved"]


@pytest.fixture
def use(c):
    def use(does="answer"):
        c.app.state.services.agents.backend = backend = Direct(does)
        save_settings(c, triage={"model": "m", "minutes": 1})
        return backend

    return use


def explain(c, **body):
    return c.post(f"/api/projects/{c.project}/coverage/F/explain", json=body)


def test_another_backend_explains_gaps(c, use):
    backend = use()
    assert explain(c, limit=2).status_code == 201
    job = ended(c)
    assert (job["state"], [g["state"] for g in job["gaps"]]) == ("done", ["done", "done"])
    assert job["usage"] == {
        "input": 140,
        "output": 18,
        "cached": 100,
        "attempts": 2,
        "reported": 2,
        "partial": False,
    }
    detail = gaps(c)[0]["finding"]["detail"]
    assert (detail["backend"], detail["model"]) == ("Direct", "m")
    assert summary(c)["causes"] == {"GENUINE_TEST_GAP": 3, "OPEN": 2}
    assert not c.app.state.services.agents._open  # No token outlives its session.
    assert backend.seen[0].folder.is_dir()
    assert c.delete(f"/api/projects/{c.project}").status_code == 200
    assert not backend.seen[0].folder.exists()


def test_another_backend_words_a_summary(c, use):
    use()
    run = concluded(c, "m")
    text = run.result["narrative"]
    assert (text["headline"], text["backend"]) == ("Done.", "Direct") and run.result["usage"]["input"] == 70


def test_a_backend_that_cannot_work_says_why(c, use):
    use("missing")
    assert c.get("/api/state").json()["agent_problem"] == "The API has no key"
    answer = explain(c)
    assert answer.status_code == 422 and answer.json()["detail"] == "The API has no key"
    run = concluded(c, "m")
    assert (
        run.result["narrative_note"] == "The API has no key" and "usage" not in run.result
    )  # Nothing started.
    use("login")
    explain(c)
    assert (ended(c)["state"], ended(c)["message"]) == ("login", "Log in again")


def test_a_session_without_an_answer_or_receipt_still_counts(c, use):
    use("silent")
    explain(c, limit=1)
    job = ended(c)
    assert job["gaps"][0]["text"] == "Direct ended without an answer"
    assert (job["usage"]["attempts"], job["usage"]["reported"], job["usage"]["partial"]) == (2, 0, True)


@pytest.mark.parametrize("agent", [TRIAGE, SUMMARY, LINKS, WRITER], ids=lambda agent: agent.name)
def test_every_agent_is_complete(agent):
    names = [tool.name for tool in agent.tools]
    assert agent.final in names and agent.final in agent.message and len(set(names)) == len(names)
    assert agent.calls < agent.steps and agent.message.isascii() and "\n" not in agent.message
    skill, digest = agent.instructions()
    assert agent.final in skill and not skill.startswith("---") and len(digest) == 12
    for tool in agent.tools:
        assert tool.description and tool.schema()["type"] == "object"


def test_opencode_gets_only_what_it_accepts(c, monkeypatch):
    """The options and keys that worked with the real OpenCode 2.3.2."""
    seen = {}

    def wait(self, work, empty, printed, errors, receipts):
        from harness.agents.opencode import arguments

        seen.update(json.loads((empty / "opencode.json").read_text()), arguments=arguments(work))
        printed.touch()
        errors.write_text("Error: stopped here")
        return 1

    monkeypatch.setattr(OpenCode, "command", lambda self: ["opencode"])
    monkeypatch.setattr(OpenCode, "_wait", wait)
    session = c.app.state.services.agents.session(TRIAGE, c.project, None, " provider/model ", "gap")
    with pytest.raises(AgentFailed, match="stopped here"):
        session.run(Toolbox(TRIAGE, type("Nobody", (), {"saved": None})()), 1, threading.Event(), "http://x")
    options = {a for a in seen["arguments"] if a.startswith("--")}
    assert options == {
        "--agent",
        "--format",
        "--thinking",
        "--archived",
        "--standalone",
        "--title",
        "--model",
    }
    assert "provider/model" in seen["arguments"]  # And no --session or --auto.
    deny = {"action": "*", "resource": "*", "effect": "deny"}
    allow = {"action": "harness_*", "resource": "*", "effect": "allow"}
    assert seen["permissions"] == [deny] and seen["agents"]["triage"]["permissions"] == [deny, allow]


def test_the_output_of_the_real_opencode_is_understood(tmp_path):
    """Printed by OpenCode 2.3.2, with the IDs replaced."""
    path = tmp_path / "session.jsonl"
    path.write_text(
        '{"type":"step_start","timestamp":1,"sessionID":"ses_1","part":{"id":"prt_1","type":"step-start"}}\n'
        '{"type":"text","timestamp":2,"sessionID":"ses_1","part":{"id":"prt_2","type":"text","text":"Done"}}\n'
        '{"type":"step_finish","timestamp":3,"sessionID":"ses_1","part":{"id":"prt_3","type":"step-finish",'
        '"reason":"tool-calls","snapshot":"c8","cost":0,"tokens":{"input":230,"output":388,"reasoning":197,'
        '"cache":{"read":3840,"write":0}}}}\n'
        '{"type":"step_finish","timestamp":4,"sessionID":"ses_1","part":{"id":"prt_4","type":"step-finish",'
        '"reason":"stop","snapshot":"c8","cost":0,"tokens":{"input":322,"output":322,"reasoning":66,'
        '"cache":{"read":4352,"write":0}}}}\n'
    )
    assert Receipts(path).read(final=True) == {
        "input": 230 + 3840 + 322 + 4352,
        "output": 388 + 197 + 322 + 66,
        "cached": 3840 + 4352,
        "reported": True,
        "partial": False,
    }
