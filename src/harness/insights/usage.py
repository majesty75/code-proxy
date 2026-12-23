"""Adds up the token receipts of agent sessions. A receipt holds the total of its session, never a difference."""

from collections.abc import Iterable

from ..configuration import Rates


def aggregate(attempts: Iterable[dict]) -> dict:
    rows = list(attempts)
    return {
        **{key: sum(row[key] for row in rows) for key in ("input", "output", "cached")},
        "attempts": len(rows),
        "reported": sum(bool(row["reported"]) for row in rows),
        "partial": any(row["partial"] for row in rows),
    }


def combine(totals: Iterable[dict]) -> dict:
    """Adds up what aggregate() returned for several agents."""
    rows = list(totals)
    return {
        **{
            key: sum(row[key] for row in rows)
            for key in ("input", "output", "cached", "attempts", "reported")
        },
        "partial": any(row["partial"] for row in rows),
    }


def credit(result: dict, agent: str, usage: dict) -> dict:
    """The values of a run result that change when one agent has used more tokens."""
    agents = {**result.get("agents", {}), agent: usage}
    return {"agents": agents, "usage": combine(agents.values())}


def cost(usage: dict, rates: Rates) -> float | None:
    """Unknown without receipts or without all three prices. Cached input is only charged at its own price."""
    if not usage["reported"] or None in (rates.input, rates.cached, rates.output):
        return None
    uncached = usage["input"] - usage["cached"]
    return (
        uncached * rates.input + usage["cached"] * rates.cached + usage["output"] * rates.output
    ) / 1_000_000
