"""The triage agent with a stand-in for OpenCode. The MCP server and the harness behind it are the real ones."""

import socket
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
import uvicorn
from test_app import save_settings
from test_coverage import summary
from test_triage import FINDING, c, gaps, session  # noqa: F401  c is the fixture.

from harness.agents import AgentFailed, Agents, Toolbox
from harness.agents.opencode import OpenCode
from harness.triage import TRIAGE

HERE = Path(__file__).parent


@pytest.fixture
def agent(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(OpenCode, "command", lambda self: [sys.executable, str(HERE / "fake_opencode.py")])
    server = uvicorn.Server(uvicorn.Config(c.app, host="127.0.0.1", port=0, log_level="error"))
    listening = socket.create_server(("127.0.0.1", 0))
    c.base_url = f"http://127.0.0.1:{listening.getsockname()[1]}"  # The harness passes this port on.
    thread = threading.Thread(target=server.run, args=([listening],), daemon=True)
    thread.start()

    def start(does, parallel=1, **body):
        save_settings(c, triage={"model": does, "minutes": 1, "parallel": parallel})
        return c.post(f"/api/projects/{c.project}/coverage/F/explain", json=body)

    yield start
    c.app.state.services.explainer.close()
    server.should_exit = True
    thread.join(5)


def ended(c, seconds=30):  # noqa: F811
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        job = c.get("/api/state").json()["explain"]
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def test_the_agent_explains_gaps_through_the_mcp_server(c, agent, tmp_path):  # noqa: F811
    assert c.get("/api/state").json()["explain"] is None
    assert agent("good", limit=2).status_code == 201
    assert agent("good").status_code == 409  # One job at a time.
    assert c.delete(f"/api/projects/{c.project}").status_code == 409
    job = ended(c)
    assert (job["state"], [(g["function"], g["state"]) for g in job["gaps"]]) == (
        "done",
        [("hot(int)", "done")] * 2,
    )
    assert summary(c)["causes"] == {"GENUINE_TEST_GAP": 3, "OPEN": 2}
    saved = gaps(c)[0]["finding"]["detail"]
    assert (saved["model"], saved["backend"], saved["skill"]) == (
        "good",
        "OpenCode",
        TRIAGE.instructions()[1],
    )
    folder = tmp_path / "data/triage" / str(c.project) / saved["session"]
    assert (folder / "session.jsonl").read_text().count(
        "record_finding"
    ) == 2  # The first answer was refused.
    assert not (folder / "work/opencode.json").exists()  # It held the token.

    # Only the gaps of one function.
    assert agent("good", module="main", function="cold(int)", entry=0x1000).status_code == 201
    assert [g["function"] for g in ended(c)["gaps"]] == ["cold(int)"]
    assert "OPEN" not in summary(c)["causes"] and agent("good").status_code == 422
    # A rejected answer is not asked again, unless the user wants it for that function.
    c.post(f"/api/findings/{gaps(c)[0]['finding']['id']}/review", json={"accept": False})
    assert agent("good").status_code == 422
    assert agent("broken", module="main", function="hot(int)", entry=0x1000).status_code == 201
    ended(c)
    assert c.delete(f"/api/projects/{c.project}").status_code == 200
    assert not folder.exists() and c.get("/api/state").json()["explain"] is None


def doing(c):  # noqa: F811
    return [g["doing"] for g in c.get("/api/state").json()["explain"]["gaps"] if g["doing"]]


def test_the_reasoning_of_a_gap_can_be_followed(c, agent):  # noqa: F811
    agent("good", limit=1)
    (gap,) = ended(c)["gaps"]
    steps = c.get(f"/api/explain/gaps/{gap['id']}").json()
    assert len(steps) == gap["steps"] and gap["doing"] == ""
    assert [(s["kind"], s["text"]) for s in steps[:3]] == [
        ("thought", "Who calls it?"),
        ("tool", "get_gap"),
        ("tool", "get_nearest_hit"),
    ]
    assert steps == sorted(steps, key=lambda s: s["at"])
    gap_call, refused, answer = steps[1], steps[3], steps[-1]
    assert gap_call["arguments"] == "" and '"function": "hot(int)"' in gap_call["answer"]
    assert refused["refused"] and '"file": "../outside.cpp"' in refused["arguments"]
    assert "not a file" in refused["answer"]
    assert (answer["text"], answer["refused"]) == ("record_finding", False)
    assert "GENUINE_TEST_GAP" in answer["arguments"] and '"saved": true' in answer["answer"]
    assert c.get("/api/explain/gaps/none").status_code == 404
    explainer = c.app.state.services.explainer
    assert "steps" in explainer.job["gaps"][0] and "Who calls it?" not in str(
        explainer.job
    )  # It is sent often.


def test_several_gaps_at_the_same_time(c, agent):  # noqa: F811
    agent("slow", parallel=2)
    end = time.monotonic() + 20
    while len(doing(c)) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    assert doing(c) == ["Reading the gap"] * 2
    c.post("/api/explain/stop")
    job = ended(c, 5)
    assert (job["state"], {g["state"] for g in job["gaps"]}) == ("stopped", {"waiting"})
    assert agent("good", parallel=8).status_code == 201  # More than there are gaps.
    job = ended(c)
    assert (job["state"], [g["state"] for g in job["gaps"]]) == ("done", ["done"] * 2)
    assert job["usage"]["input"] == 2 * 20 and summary(c)["causes"] == {"GENUINE_TEST_GAP": 3, "OPEN": 2}


def test_stop_ends_opencode_at_once(c, agent):  # noqa: F811
    agent("slow")
    end = time.monotonic() + 20
    while not doing(c) and time.monotonic() < end:
        time.sleep(0.05)
    assert doing(c) == ["Reading the gap"]
    stopped = time.monotonic()
    assert c.post("/api/explain/stop").status_code == 202
    job = ended(c, 5)
    assert time.monotonic() - stopped < 5
    assert (job["state"], {g["state"] for g in job["gaps"]}, summary(c)["causes"]) == (
        "stopped",
        {"waiting"},
        {"OPEN": 5},
    )
    assert c.post("/api/explain/stop").status_code == 409


def test_a_missing_login_ends_the_job(c, agent):  # noqa: F811
    agent("login")
    job = ended(c)
    assert (job["state"], {g["state"] for g in job["gaps"]}) == ("login", {"waiting"}) and "log in" in job[
        "message"
    ]


def test_gaps_without_an_answer(c, agent, monkeypatch):  # noqa: F811
    monkeypatch.setattr("harness.explain.GIVE_UP", 1)
    agent("broken")
    job = ended(c)
    assert (job["state"], [g["state"] for g in job["gaps"]]) == ("failed", ["failed", "waiting"])
    assert job["gaps"][0]["text"] == "OpenCode ended without an answer: Error: unknown option"


def test_the_time_limit(c, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(
        OpenCode, "command", lambda self: [sys.executable, "-c", "import time; time.sleep(60)"]
    )
    agents: Agents = c.app.state.services.agents
    work = agents.session(TRIAGE, c.project, None, "", "gap")
    with pytest.raises(AgentFailed, match="No answer within"):
        work.run(Toolbox(TRIAGE, Nobody()), 0.3, threading.Event(), "http://127.0.0.1:1")
    folder = tmp_path / "data/triage" / str(c.project) / work.name
    assert not (folder / "work/opencode.json").exists() and not agents._open


class Nobody:
    saved = None


def test_opencode_that_is_not_installed(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr("shutil.which", lambda name: None)
    answer = c.post(f"/api/projects/{c.project}/coverage/F/explain", json={})
    assert answer.status_code == 422 and "not found" in answer.json()["detail"]
    assert "not found" in c.get("/api/state").json()["agent_problem"]


def test_an_endless_session_is_cut_off(c):  # noqa: F811
    call = session(c, replace(TRIAGE, calls=2, steps=4))
    assert [call("get_gap").status_code for _ in range(3)] == [200, 200, 422]
    assert not call("record_finding", finding=FINDING | {"summary": " "}).json()["saved"]
    refused = call("record_finding", finding=FINDING)
    assert refused.status_code == 422 and "All 4 calls" in refused.json()["detail"]
