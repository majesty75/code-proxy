"""Cross-layer contracts for configurable projects, review and run accounting."""

import json

import pytest
from test_app import FIXTURES, add_project, client, prepared, save_settings, start, upload, view, wait_for
from test_coverage import add, export, get, summary
from test_triage import FINDING, choose, gaps, session

from harness.agents.opencode import Receipts
from harness.analysis import analyze
from harness.insights.summary import summarize
from harness.insights.usage import aggregate
from harness.runner import Run

pytest_plugins = ("test_explain", "test_triage")


def insights(c):
    return c.get(f"/api/projects/{c.project}/insights").json()


def test_core_mapping_and_first_hits_are_local_to_the_project(tmp_path):
    c = client(tmp_path)
    save_settings(c, cores={"DSP0": {}, "DSP1": {}}, images={"DSP0": "CTRL", "DSP1": "CTRL"})
    assert view(c)["inputs"]["core"] == "DSP0"
    assert start(c, command="bad", core="F").status_code == 422
    assert add(c, export(), core="F").status_code == 422
    assert c.get(f"/api/projects/{c.project}/coverage/F").status_code == 422
    assert (
        upload(c, "axf", "sample.axf", (FIXTURES / "sample_FCore.axf").read_bytes(), image="CTRL").status_code
        == 201
    )
    prepared(c)
    assert add(c, export(), core="DSP0", complete=True).status_code == 201
    assert summary(c, "CTRL")["missed"] == 0
    assert insights(c)["missing"] == ["DSP1"]
    assert add(c, export(), core="DSP1", complete=True).status_code == 201
    assert summary(c, "CTRL")["missed"] == 1
    data = insights(c)
    assert (data["total"], data["reached"], [r["new"] for r in data["trend"]]) == (6, 3, [3, 0])
    run = wait_for(c, start(c, command="go", core="DSP0").json()["id"])["run"]
    save_settings(c, cores={})
    assert c.get(f"/api/runs/{run['id']}").json()["run"]["inputs"]["image"] == "CTRL"
    assert insights(c)["trend"] == []
    add_project(c)
    assert not insights(c)["trend"] and not insights(c)["quality"]["reviewed"]


@pytest.mark.parametrize(
    "change",
    [
        {"cores": {"../bad": {}}},
        {"cores": {"A": {}, "B": {}}, "images": {"A": "A", "B": "A"}},
        {"triage": {"allowed": ["DEBUG"]}},
        {"triage": {"weights": [50, 20, 20, 20]}},
        {"triage": {"ratings": {"DEBUG": [6, 0, 0, 0]}}},
        {"baseline": {"manual": -1}},
    ],
)
def test_invalid_settings_leave_the_previous_policy_intact(tmp_path, change):
    c = client(tmp_path)
    previous = view(c)["settings"]
    assert c.put(f"/api/projects/{c.project}/settings", json=previous | change).status_code == 422
    assert view(c)["settings"] == previous


def test_the_policy_limits_the_agent_and_orders_the_queue(c):
    policy = view(c)["settings"]["triage"]
    policy["ratings"]["DEBUG"] = [5, 3, 4, 2]
    save_settings(c, triage=policy | {"allowed": ["GENUINE_TEST_GAP"]})
    call = session(c)
    assert call("get_gap").json()["allowed_categories"] == ["GENUINE_TEST_GAP"]
    assert not call("record_finding", finding=FINDING | {"category": "DEBUG"}).json()["saved"]
    gap = gaps(c)[-1]
    choose(c, gap["id"], "DEBUG")
    first = get(c, "F/gaps", priority=True, limit=1)["gaps"][0]
    assert (first["id"], first["importance"]) == (gap["id"], 77)
    assert get(c, "F/gaps", priority=True, offset=1)["gaps"][0]["id"] != first["id"]


def test_usage_stream_handles_split_lines_retries_duplicates_and_missing_values(tmp_path):
    path = tmp_path / "session.jsonl"
    reader = Receipts(path)
    assert not reader.read()["reported"]
    event = {
        "type": "step_finish",
        "part": {
            "id": "1",
            "tokens": {
                "input": 12,
                "output": 4,
                "cache": {"read": 5, "write": 3},
                "reasoning": 1,
                "total": 25,
            },
        },
    }
    line = json.dumps(event) + "\n"
    path.write_text(line[:8])
    assert not reader.read()["reported"]
    path.write_text(line * 2)
    receipt = reader.read()
    assert receipt == {"input": 20, "output": 5, "cached": 5, "reported": True, "partial": False}
    with path.open("a") as stream:
        stream.write('{"type":"step_finish","part":{"id":"2","tokens":{"input":-1,"output":3}}}\n')
    total = aggregate([receipt, reader.read(final=True)])
    assert total["partial"] and total["attempts"] == 2 and total["input"] == 40


def test_automatic_triage_links_usage_and_review_to_the_recording(c, agent):
    store = c.app.state.services.store
    pid = c.project
    project = store.project(pid)
    axf = store.file(project["axfs"]["F"])["sha256"]
    settings = view(c)["settings"]
    settings["triage"].update(automatic=True, model="good", limit=1)
    settings["callback_url"] = str(c.base_url).rstrip("/")
    inputs = {"core": "F", "hashes": {"axf": axf}}
    run = Run(store.create_run(pid, inputs, False), inputs, settings, lambda *args: None, project_id=pid)
    run.report(verdict="accept", coverage={"id": c.first, "hits": 5, "new": 5})
    store._write("UPDATE coverage_runs SET run_id=? WHERE id=?", (run.id, c.first))
    services = c.app.state.services
    analyze(run, store, services.coverage, services.explainer, services.scope)
    assert run.result["triage"]["done"] == 1
    assert run.result["usage"]["input"] == 20
    finding = gaps(c)[0]["finding"]
    assert c.post(f"/api/findings/{finding['id']}/review", json={"accept": True}).status_code == 200
    assert insights(c)["quality"]["by_run"] == {str(run.id): 1}
    assert insights(c)["usage"] == run.result["usage"]


def test_summary_is_conservative_and_deterministic():
    data = {"verdict": "hits_only", "coverage": {"hits": 3, "new": 1}}
    result = summarize("done", "finished", data, False)
    assert "Partial" in result["risk"]
    assert result == summarize("done", "finished", data, False)
    assert "No eligible" in summarize("failed", "bad", data, False)["change"]
    assert "Simulation" in summarize("done", "demo", data, True)["change"]
