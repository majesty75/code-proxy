"""How well the recording and triage work goes. Every ratio comes with the counts behind it.

Simulated and unfinished runs never count, and imported ones only where they closed gaps.
A value without a cohort is None, not zero.
"""

from collections.abc import Mapping
from statistics import median

from ..configuration import Rates
from .evidence import EXCLUSIONS
from .summary import checks_passed, eligible
from .usage import cost


def operations(
    runs: list[dict],
    decisions: list[dict],
    repeat: Mapping[str, int],
    usage: dict,
    rates: Rates,
    reviewed: int,
) -> dict:
    """decisions: findings of the triage agent. repeat: from Coverage.repeated(). reviewed: distinct gaps."""
    real = [run for run in runs if not run["simulated"] and run["status"] != "running"]
    ended = [run for run in real if not run["inputs"].get("imported")]
    closing = [
        run for run in real if eligible(run["status"], run["result"]) and run["result"].get("closures")
    ]
    timed = [run for run in ended if run["result"].get("board_seconds")]
    spent = cost(usage, rates)
    return {
        "captures": {
            "clean": sum(
                run["status"] == "done" and run["result"].get("verdict") == "accept" for run in ended
            ),
            "attempts": len(ended),
        },
        "closures": {
            "closed": sum(run["result"]["closures"]["closed"] for run in closing),
            "verified": sum(
                run["result"]["closures"]["closed"] for run in closing if checks_passed(run["result"])
            ),
            "critical": sum(run["result"]["closures"]["critical"] for run in closing),
        },
        "board": {
            "lines": sum((run["result"].get("coverage") or {}).get("new", 0) for run in timed),
            "hours": sum(run["result"]["board_seconds"] for run in timed) / 3600,
            "runs": len(timed),
        },
        "repeat": {"confirmed": repeat.get("confirmed", 0), "reached": repeat.get("reached", 0)},
        "exclusions": {
            "contradicted": sum(run["result"]["closures"]["contradicted"] for run in closing),
            "decided": len({(d["axf"], d["gap"]) for d in decisions if d["category"] in EXCLUSIONS}),
        },
        "diagnosis": _diagnosis(ended, decisions),
        "cost": {
            "currency": rates.currency,
            "total": spent,
            "per_gap": spent / reviewed if spent is not None and reviewed else None,
            "partial": usage["partial"],
        },
    }


def _diagnosis(runs: list[dict], decisions: list[dict]) -> dict:
    """Minutes from the start of a run to its first saved finding, including the recording itself.
    Triage that someone started after the run says nothing about this time."""
    first: dict[int, float] = {}
    for decision in decisions:
        if decision["run_id"] is not None:
            first[decision["run_id"]] = min(decision["created"], first.get(decision["run_id"], float("inf")))
    minutes = [
        (first[run["id"]] - run["created"]) / 60
        for run in runs
        if first.get(run["id"], float("inf")) <= (run["finished"] or 0)
    ]
    return {"median_minutes": median(minutes) if minutes else None, "runs": len(minutes)}
