"""What a run changed about the gaps, taken from the coverage store and the findings.

Only lines that an earlier complete recording had proven missed can close a gap. That is what
separates a newly tested path from a line that nobody had measured before.
"""

from ..configuration import TriageSettings
from ..gaps import OPEN, TITLES

# Categories that say a normal test cannot or need not reach the code.
EXCLUSIONS = frozenset(
    {
        "INIT_BOOT",
        "CONFIG_DISABLED",
        "EMULATOR_ONLY",
        "DEAD_CODE",
        "TEST_HARNESS_ONLY",
        "DEBUG",
        "UNATTRIBUTABLE",
        "UNIT_TEST_COVERED",
    }
)
CRITICAL = 70  # From this importance on, out of 100.
ROWS = 5  # Shown per kind. The counts cover all of them.


def _row(kind: str, gap: dict, policy: TriageSettings, lines: list[int], text: str) -> dict:
    finding = gap["finding"] or {}
    category = finding.get("category", OPEN)
    return {
        "kind": kind,
        "gap": gap["id"],
        "module": gap["module"],
        "function": gap["function"],
        "entry": gap["entry"],
        "file": gap["file"],
        "lines": lines,
        "category": category,
        "importance": policy.importance(category) if finding else None,
        "confidence": finding.get("confidence", ""),
        "to_review": bool(finding.get("to_review")),
        "text": text,
    }


def _priority(row: dict) -> tuple:
    return -(row["importance"] or 0), -len(row["lines"]), row["function"], row["lines"]


def closures(reached: list[dict], policy: TriageSettings) -> dict:
    """reached: gaps from before this recording, each with the lines that it ran."""
    rows, contradicted = [], 0
    for gap in reached:
        finding = gap["finding"]
        done = len(gap["reached"]) == len(gap["lines"])
        text = f"{len(gap['reached'])} of {len(gap['lines'])} missed lines ran for the first time."
        if finding:
            text += f" Earlier reason: {finding['summary'] or TITLES[finding['category']][0]}"
            contradicted += finding["author"] == "agent" and finding["category"] in EXCLUSIONS
        rows.append(_row("reached", gap, policy, gap["reached"], text) | {"closed": done})
    rows.sort(key=lambda row: (not row["closed"], _priority(row)))
    closed = [row for row in rows if row["closed"]]
    return {
        "closed": len(closed),
        "partly": len(rows) - len(closed),
        "critical": sum((row["importance"] or 0) >= CRITICAL for row in closed),
        "contradicted": contradicted,
        "rows": rows[:ROWS],
    }


def remaining(gaps: list[dict], policy: TriageSettings) -> dict:
    """The gaps that are left, per category and with the most important ones."""
    categories: dict[str, dict] = {}
    rows = []
    for gap in gaps:
        finding = gap["finding"]
        category = finding["category"] if finding else OPEN
        entry = categories.setdefault(
            category,
            {
                "category": category,
                "gaps": 0,
                "lines": 0,
                "importance": policy.importance(category) if finding else None,
            },
        )
        entry["gaps"] += 1
        entry["lines"] += len(gap["lines"])
        next_step = (finding or {}).get("detail", {}).get("next_step") or TITLES[category][1]
        text = finding["summary"] if finding else "No reason recorded yet."
        rows.append(_row("open", gap, policy, list(gap["lines"]), text) | {"next": next_step})
    rows.sort(key=_priority)
    return {
        "total": len(gaps),
        "unexplained": categories.get(OPEN, {}).get("gaps", 0),
        "to_review": sum(row["to_review"] for row in rows),
        "categories": sorted(categories.values(), key=lambda c: (-c["gaps"], c["category"])),
        "rows": rows[:ROWS],
    }
