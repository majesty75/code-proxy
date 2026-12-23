"""The summary of one run, calculated from recorded evidence. No model takes part."""

from ..gaps import TITLES

SIMULATED = {
    "change": "Simulation only. No hardware coverage was added.",
    "risk": "Firmware behavior remains unverified.",
    "next": "Repeat on the selected lab device.",
}
REJECTED = {
    "change": "No eligible coverage delta.",
    "risk": "This attempt cannot establish which paths were missed.",
    "next": "Inspect the last console events and retry the capture.",
}


def eligible(status: str, result: dict) -> bool:
    """Did this run add coverage that can be trusted? A quarantined export did not."""
    accepted = result.get("verdict") in ("accept", "hits_only")
    return bool(result.get("coverage")) and accepted and status != "failed"


def checks_passed(result: dict) -> bool:
    """The test ended by itself, and reported at least one pass and no failure."""
    test = result.get("test") or {}
    return (
        test.get("ended") == "finished"
        and test.get("exit_code") == 0
        and test.get("passed", 0) > 0
        and not test.get("failed")
    )


def evidence(result: dict) -> list[dict]:
    """The rows a summary can refer to, each with an ID: R for newly reached, G for a gap that is left."""
    rows = []
    for prefix, key in (("R", "closures"), ("G", "gaps")):
        for n, row in enumerate(result.get(key, {}).get("rows", ()), 1):
            rows.append({"id": f"{prefix}{n}"} | row)
    return rows


def summarize(status: str, message: str, result: dict, simulated: bool) -> dict:
    test = result.get("test")
    outcome = (message or status.capitalize()).rstrip(".") + "."
    if test:
        outcome += f" Test checks passed {test['passed']:,}, failed {test['failed']:,}. Exit code {test['exit_code']}."
    base = {"outcome": outcome, "evidence": evidence(result)}
    if simulated:
        return base | SIMULATED
    if not eligible(status, result):
        return base | REJECTED | {"evidence": []}
    return base | {"change": _change(result), "risk": _risk(result), "next": _next(result)}


def _count(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def _change(result: dict) -> str:
    recording, closed, left = result["coverage"], result.get("closures"), result.get("gaps")
    text = f"{_count(recording['hits'], 'line')} reached on this core, {recording['new']:,} of them for the first time."
    if closed and (closed["closed"] or closed["partly"]):
        text += f" {_count(closed['closed'], 'known gap')} closed and {closed['partly']:,} partly reached."
        if closed["critical"]:
            text += f" High priority among the closed gaps: {closed['critical']:,}."
    if left:
        text += f" Gaps left on this core: {left['total']:,}."
    if triage := result.get("triage"):
        text += f" Triage classified {triage['done']} of {triage['total']} selected gaps."
    return text


def _risk(result: dict) -> str:
    text = "Execution alone cannot confirm a fix."
    if result["verdict"] == "hits_only":
        text = "Partial evidence. Unobserved paths cannot be classified as misses."
    if message := (result.get("triage") or {}).get("message"):
        text += f" {message.rstrip('.')}."
    ranked = [row for row in result.get("gaps", {}).get("rows", ()) if row["importance"]][:3]
    if ranked:
        names = (
            f"{row['function']} ({TITLES[row['category']][0]}, {row['importance']}/100)" for row in ranked
        )
        text += f" Highest-priority remaining paths by category score: {', '.join(names)}."
    return text


def _next(result: dict) -> str:
    test = result.get("test")
    if test and (test["failed"] or test["exit_code"]):
        return "Investigate failing checks before crediting the new coverage."
    if result.get("closures", {}).get("closed"):
        return "Repeat this run to confirm that the closed gaps are reproducible."
    return "Repeat the affected paths with explicit checks on the same build."
