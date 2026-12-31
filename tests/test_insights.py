"""The figures of a project, each with its cohort."""

import json

import pytest
from test_app import client
from test_coverage import add, export, with_states

from harness.api import system
from harness.configuration import STAGES, Baseline, Rates
from harness.insights.operations import operations
from harness.insights.usage import combine, cost, credit
from harness.telemetry import Samples

USED = {"input": 3_000_000, "output": 500_000, "cached": 1_000_000}
USAGE = USED | {"attempts": 2, "reported": 2, "partial": False}
NOTHING = {"input": 0, "output": 0, "cached": 0, "attempts": 0, "reported": 0, "partial": False}
RATES = Rates(input=2, cached=0.5, output=10)


def run(n=1, **changes):
    result = {
        "verdict": "accept",
        "coverage": {"id": n, "hits": 9, "new": 12},
        "closures": {"closed": 3, "partly": 1, "critical": 2, "contradicted": 1, "rows": []},
        "test": {"ended": "finished", "exit_code": 0, "passed": 4, "failed": 0},
        "board_seconds": 1800,
    } | changes.pop("result", {})
    return {
        "id": n,
        "created": 1000.0,
        "finished": 1500.0,
        "status": "done",
        "simulated": False,
        "inputs": {},
        "result": result,
    } | changes


def decision(n, created, category="DEAD_CODE", run_id=1):
    return {"axf": "a", "gap": f"g{n}", "category": category, "created": created, "run_id": run_id}


def test_every_figure_leaves_out_what_does_not_belong_to_its_cohort():
    failed = {"test": {"ended": "finished", "exit_code": 3, "passed": 4, "failed": 1}, "board_seconds": None}
    runs = [
        run(),
        run(2, result=failed),
        run(3, status="failed", result={"verdict": "quarantine", "board_seconds": 0}),
        run(4, simulated=True),
        run(5, status="running"),
        run(6, inputs={"imported": True}, result={"test": None, "board_seconds": None}),
        run(7, finished=1100.0, status="failed", result={"verdict": "quarantine", "board_seconds": 0}),
    ]
    decisions = [decision(1, 1600.0), decision(2, 1300.0), decision(3, 1200.0, run_id=None)]
    decisions += [decision(4, 9000.0, "GENUINE_TEST_GAP", 7)]  # Asked for long after the run.
    found = operations(runs, decisions, {"confirmed": 2, "reached": 8}, USAGE, RATES, 4)
    assert found["captures"] == {"clean": 2, "attempts": 4}
    assert found["closures"] == {"closed": 9, "verified": 3, "critical": 6}
    assert found["board"] == {"lines": 12, "hours": 0.5, "runs": 1}
    assert found["repeat"] == {"confirmed": 2, "reached": 8}
    assert found["exclusions"] == {"contradicted": 3, "decided": 3}
    assert found["diagnosis"] == {"median_minutes": 5.0, "runs": 1}
    assert found["cost"] == {"currency": "USD", "total": 9.5, "per_gap": 2.375, "partial": False}


def test_an_empty_project_has_unknown_figures_instead_of_zeros():
    found = operations([], [], {}, NOTHING, RATES, 0)
    assert found["diagnosis"]["median_minutes"] is None
    assert found["cost"]["total"] is None and found["cost"]["per_gap"] is None


def test_cost_needs_every_price():
    assert cost(USAGE, RATES) == 9.5
    assert cost(USAGE, Rates(input=2, output=10)) is None
    assert cost(USAGE | {"reported": 0}, RATES) is None


def test_the_tokens_of_a_run_are_the_sum_of_its_agents():
    first = credit({}, "triage", USAGE)
    second = credit(first, "summary", NOTHING | {"input": 5, "attempts": 1, "partial": True})
    assert second["usage"] == combine(second["agents"].values())
    assert (second["usage"]["input"], second["usage"]["partial"]) == (3_000_005, True)


def test_stage_minutes_add_up_only_when_all_are_known():
    stages = {stage: {"manual": 10, "assisted": 2} for stage in STAGES}
    full = Baseline(manual=1, stages=stages)
    assert (full.manual, full.assisted) == (40, 8)
    assert Baseline(stages=stages | {"retry": {"manual": 5}}).assisted is None
    assert Baseline(manual=30, assisted=4).manual == 30  # Saved by an older version.


def test_samples_stay_bounded_and_keep_the_whole_run():
    samples, seconds = Samples(), 0.0
    while seconds < 40_000:
        if samples.due(seconds):
            points = samples.add(seconds, int(seconds) * 10, {"passed": 0, "failed": 0})
        seconds += 2
    assert len(points) <= Samples.LIMIT and points[0]["t"] == 0 and points[-1]["t"] > 39_000
    assert [p["t"] for p in points] == sorted(p["t"] for p in points)


@pytest.fixture
def recorded(tmp_path):
    from test_app import add_project, prepared

    c = client(tmp_path)
    add_project(c, ["F"])
    prepared(c)
    return c


def test_a_recording_is_compared_with_the_ones_before_it(recorded):
    c, coverage = recorded, recorded.app.state.services.coverage
    axf = c.get("/api/projects").json()[0]["axfs"]["F"]["sha256"]
    never = with_states("never", "never", "never", "never", "never", "never")
    first = add(c, export(never), complete=True, name="first").json()["coverage"]
    before = coverage.gap_list(c.project, "F", axf)
    second = add(c, export(), complete=True, name="second").json()["coverage"]
    assert before and coverage.change(c.project, "F", axf, first)["new"] == 0
    change = coverage.change(c.project, "F", axf, second)
    assert change["before"] == 0 and change["after"] == change["new"] == change["hits"] > 0
    reached = coverage.reached_gaps(c.project, "F", axf, second, before)
    assert reached and all(set(g["reached"]) <= set(g["lines"]) for g in reached)
    assert coverage.repeated(c.project, "F", axf)["confirmed"] == 0
    assert coverage.repeated(c.project, "H0", axf) == {"confirmed": 0, "reached": 0}


def test_recorded_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "CHECKS", tmp_path / "checks.json")
    c = client(tmp_path / "data")
    assert c.get("/api/checks").json() is None
    (tmp_path / "checks.json").write_text(json.dumps({"suites": []}))
    assert c.get("/api/checks").json() == {"suites": []}
    (tmp_path / "checks.json").write_text("{")
    assert c.get("/api/checks").status_code == 500
