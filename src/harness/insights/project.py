"""The figures of a whole project."""

from collections import Counter

from ..configuration import Settings
from ..coverage import Coverage
from ..store import Store
from .operations import operations
from .usage import aggregate


def project_summary(store: Store, coverage: Coverage, project: dict) -> dict:
    """Reconstruct the current inventory in import order. Count each shared image once."""
    pid = project["id"]
    settings = Settings(**project["settings"])
    missing, recordings = [], []
    total = reached = review = unexplained = 0
    repeat = Counter()
    for image, members in settings.groups().items():
        file = store.file(project["axfs"].get(image))
        view = image if len(members) > 1 else members[0]
        summary = file and coverage.summary(pid, view, file["sha256"])
        if not summary:
            missing.extend(members)
            continue
        missing.extend(core for core, state in summary["cores"].items() if state == "none")
        total += sum(summary[key] for key in ("hit", "partial", "missed", "unknown"))
        review += summary["to_review"]
        unexplained += summary["open_gaps"]
        recordings.extend(summary["runs"])
        repeat.update(coverage.repeated(pid, view, file["sha256"]))
    trend = []
    for row in sorted(recordings, key=lambda item: item["id"]):
        reached += row["new"]
        trend.append({k: row[k] for k in ("id", "run_id", "core", "new", "name")} | {"reached": reached})
    decisions, attempts = store.agent_decisions(pid), store.attempts(pid)
    runs = [run for run in store.runs() if run["project_id"] == pid]
    # Charge a reviewed build/gap pair to its earliest reviewed prediction only.
    attributed: dict[tuple[str, str], int | None] = {}
    for decision in decisions:
        if decision["review"]:
            attributed.setdefault((decision["axf"], decision["gap"]), decision["run_id"])
    quality = {
        "accepted": sum(d["review"] == "accepted" for d in decisions),
        "rejected": sum(d["review"] == "rejected" for d in decisions),
        "pending": sum(not d["review"] for d in decisions),
        "reviewed": len(attributed),
        "by_run": Counter(run_id for run_id in attributed.values() if run_id is not None),
        "confidence": Counter(d["confidence"] for d in decisions),
    }
    return {
        "total": total,
        "reached": reached,
        "trend": trend,
        "review": review,
        "open": unexplained,
        "missing": missing,
        "quality": quality,
        "usage": aggregate(attempts),
        "agents": {
            agent: aggregate(a for a in attempts if a["agent"] == agent)
            for agent in sorted({a["agent"] for a in attempts})
        },
        "operations": operations(
            runs, decisions, repeat, aggregate(attempts), settings.rates, len(attributed)
        ),
    }
