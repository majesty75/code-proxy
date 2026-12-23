"""The summary of a run: what is calculated, what the agent may add, and what happens when it fails."""

import threading
import time

import pytest
from test_app import client, start, view, wait_for
from test_coverage import summary
from test_triage import gaps

from harness.agents import Toolbox, ToolError
from harness.agents.opencode import OpenCode
from harness.configuration import Settings, TriageSettings
from harness.gaps import CHOSEN
from harness.insights.evidence import closures, remaining
from harness.insights.summary import summarize
from harness.narrator import SUMMARY, Session, facts, problems
from harness.runner import Run

pytest_plugins = ("test_explain", "test_triage")

RATINGS = {key: (0, 0, 0, 0) for key in CHOSEN} | {"ERROR_RECOVERY": (5, 5, 5, 5)}
POLICY = TriageSettings(ratings=RATINGS)


def gap(name, lines, category="", reached=(), author="agent"):
    finding = category and {
        "category": category,
        "confidence": "high",
        "summary": f"Reason of {name}",
        "author": author,
        "to_review": False,
    }
    return {
        "id": name,
        "module": "main",
        "function": name,
        "entry": 1,
        "file": "src/main.cpp",
        "lines": lines,
        "finding": finding or None,
        "reached": list(reached),
    }


def result(**values):
    return {
        "verdict": "accept",
        "coverage": {"id": 1, "hits": 30, "new": 4, "before": 26, "after": 30, "total": 50},
        "test": {"ended": "finished", "exit_code": 0, "passed": 2, "failed": 0},
        "closures": closures([gap("replay", (7, 8), "ERROR_RECOVERY", (7, 8))], POLICY),
        "gaps": remaining([gap("flush", (40, 41, 42)), gap("late", (3,), "HOST_TEST_GAP")], POLICY),
    } | values


def test_closures_tell_closed_from_partly_reached_and_count_wrong_exclusions():
    found = closures(
        [
            gap("partly", (1, 2, 3), "DEAD_CODE_CANDIDATE", (2,)),
            gap("whole", (5, 6), "ERROR_RECOVERY", (5, 6)),
            gap("person", (9,), "DEAD_CODE_CANDIDATE", (9,), author="person"),
        ],
        POLICY,
    )
    assert (found["closed"], found["partly"], found["critical"], found["contradicted"]) == (2, 1, 1, 1)
    assert [row["function"] for row in found["rows"]] == ["whole", "person", "partly"]
    assert found["rows"][2]["lines"] == [2]


def test_remaining_gaps_are_ranked_and_an_unexplained_one_has_no_importance():
    left = remaining([gap("open", (1,)), gap("important", (2,), "ERROR_RECOVERY")], POLICY)
    assert (left["total"], left["unexplained"]) == (2, 1)
    assert [(row["function"], row["importance"]) for row in left["rows"]] == [
        ("important", 100),
        ("open", None),
    ]


def test_the_calculated_summary_names_its_evidence():
    text = summarize("done", "Merged.", result(), False)
    assert [row["id"] for row in text["evidence"]] == ["R1", "G1", "G2"]
    assert "1 known gap closed" in text["change"] and "High priority" in text["change"]
    assert "reproducible" in text["next"]


@pytest.fixture
def known():
    run = Run(4, {"core": "F", "command": "tc_a"}, {}, lambda *args: None)
    run.report(**result())
    return facts(run, summarize("done", "Merged.", run.result, False))


GOOD = {
    "headline": "4 lines ran for the first time.",
    "findings": [{"evidence": "R1", "text": "Power loss replay ran."}],
    "risk": "G1 is still untested.",
    "next": "Repeat the test.",
}


def test_a_summary_within_the_facts_is_accepted(known):
    assert problems(GOOD, known) == []
    assert problems(GOOD | {"findings": []}, known) == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"headline": "This run covered 93 % more."}, "93 is not in the facts"),
        ({"risk": ""}, "risk is empty"),
        ({"next": "x" * 401}, "longer than 400"),
        ({"headline": "The replay bug is fixed."}, "cannot show"),
        ({"risk": "This prevents outages."}, "cannot show"),
        ({"findings": [{"evidence": "R9", "text": "x"}]}, "no evidence R9"),
        ({"findings": [GOOD["findings"][0]] * 2}, "already explained"),
        ({"findings": "none"}, "list of objects"),
    ],
)
def test_a_summary_beyond_the_facts_is_refused(known, change, reason):
    assert any(reason in error for error in problems(GOOD | change, known))


def test_the_facts_hold_no_source_text_and_no_folders(known):
    assert {row["file"] for row in known["evidence"]} == {"main.cpp"}
    assert "folder" not in str(known)


def test_the_agent_only_has_its_own_tools(known):
    tools = Toolbox(SUMMARY, Session(known))
    assert tools.call("get_run", {}) == known
    for name in ("get_gap", "saved", "__init__"):
        with pytest.raises(ToolError, match="Unknown tool"):
            tools.call(name, {})


def recorded_run(c, does, **summary_settings):
    """A finished recording of the real store."""
    services = c.app.state.services
    settings = view(c)["settings"] | {"callback_url": str(c.base_url).rstrip("/")}
    settings["triage"]["model"] = does
    settings["summary"] |= summary_settings
    axf = view(c)["axfs"]["F"]["sha256"]
    inputs = {"core": "F", "command": "tc_a", "hashes": {"axf": axf}}
    run = Run(
        services.store.create_run(c.project, inputs, False),
        inputs,
        settings,
        lambda *args: None,
        project_id=c.project,
    )
    left = remaining(services.coverage.gap_list(c.project, "F", axf), Settings(**settings).triage)
    run.report(
        verdict="accept",
        coverage={"id": c.first} | services.coverage.change(c.project, "F", axf, c.first),
        gaps=left,
    )
    return run


def concluded(c, does, **summary_settings):
    run = recorded_run(c, does, **summary_settings)
    c.app.state.services.narrator(run, "done", "Merged.")
    return run


def test_the_agent_words_the_summary_and_its_tokens_are_counted(c, agent):
    run = concluded(c, "good")
    text = run.result["narrative"]
    assert (text["model"], text["findings"][0]["evidence"]) == ("good", "G1")
    assert run.result["narrative_note"] == "" and run.steps["review"] == "done"
    assert run.result["agents"]["summary"] == run.result["usage"] and run.result["usage"]["input"] == 20
    insights = c.get(f"/api/projects/{c.project}/insights").json()
    assert insights["agents"] == {"summary": run.result["usage"]}
    assert summary(c)["causes"] == {"OPEN": 5} and not gaps(c)[0]["finding"]  # It decides nothing.


@pytest.mark.parametrize(
    ("does", "note"),
    [("broken", "unknown option"), ("login", "log in"), ("wordless", "without an answer")],
)
def test_the_calculated_summary_stays_when_the_agent_fails(c, agent, does, note):
    run = concluded(c, does)
    assert "narrative" not in run.result and note in run.result["narrative_note"]
    assert run.result["summary"]["change"] and run.steps["review"] == "done"


def test_the_agent_can_be_switched_off(c, monkeypatch):
    monkeypatch.setattr(OpenCode, "run", lambda self, work: pytest.fail("no agent may start"))
    run = concluded(c, "good", enabled=False)
    assert "switched off" in run.result["narrative_note"] and "agents" not in run.result


def test_stop_ends_only_the_summary(c, agent):
    run = recorded_run(c, "slow")
    worker = threading.Thread(target=c.app.state.services.narrator, args=(run, "done", "Merged."))
    worker.start()
    time.sleep(1)
    run.stop.set()
    worker.join(10)
    assert not worker.is_alive()
    assert run.result["narrative_note"] == "The model summary was stopped" and run.result["summary"]


def test_a_simulated_run_reports_everything_the_page_shows(tmp_path):
    c = client(tmp_path)
    run = wait_for(c, start(c, command="go").json()["id"])["run"]
    data = run["result"]
    assert data["coverage"]["after"] - data["coverage"]["before"] == data["coverage"]["new"]
    assert set(data["agents"]) == {"triage", "summary"}
    assert data["usage"]["input"] == sum(a["input"] for a in data["agents"].values())
    assert data["narrative"]["headline"].startswith("Simulated text")
    ids = {row["id"] for row in data["summary"]["evidence"]}
    assert {f["evidence"] for f in data["narrative"]["findings"]} <= ids
    assert len(data["samples"]) > 20 and "Simulation only" in data["summary"]["change"]
    # An invented result never becomes a figure of the project.
    figures = c.get(f"/api/projects/{c.project}/insights").json()
    assert figures["operations"]["captures"] == {"clean": 0, "attempts": 0} and figures["agents"] == {}
