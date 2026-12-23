"""What happens after a capture: optional triage, then the list of what is left.

The recording is durable before this begins, so nothing that fails here can cost it.
"""

import logging
from queue import Empty, SimpleQueue

from .agents import AgentFailed
from .configuration import Settings, TriageSettings
from .coverage import Coverage
from .explain import Explainer
from .insights.evidence import remaining
from .insights.summary import eligible
from .insights.usage import credit
from .runner import Busy, Run, Stopped
from .store import Store

log = logging.getLogger(__name__)


def _classify(
    run: Run, project: dict, work: list[dict], explainer: Explainer, policy: TriageSettings
) -> None:
    """Receive only this job's snapshots even if another job starts immediately after it."""
    changes: SimpleQueue[dict] = SimpleQueue()
    run.start("triage")
    run.log("orchestrator", f"Dispatched {len(work)} gaps for triage")
    explainer.start(
        project,
        run.inputs["core"],
        run.inputs["hashes"]["axf"],
        work,
        run.settings["callback_url"],
        policy.model,
        policy.minutes,
        run.id,
        changes.put,
    )
    previous = ""
    while True:
        if run.stop.is_set():
            explainer.stop(run.id)
        try:
            job = changes.get(timeout=0.2)
        except Empty:
            if not explainer.active and changes.empty():
                raise AgentFailed("Triage stopped without a final update") from None
            continue
        done = sum(g["state"] == "done" for g in job["gaps"])
        run.report(
            **credit(run.result, "triage", job["usage"]),
            triage={"state": job["state"], "message": job["message"], "done": done, "total": len(work)},
        )
        if job["doing"] and previous != job["doing"]:
            run.log("triage", job["doing"])
        previous = job["doing"]
        if job["state"] != "running":
            run.check_stop()
            if job["state"] == "done":
                run.done()
            else:
                run.failed(job["message"] or "Triage incomplete")
            return


def analyze(run: Run, store: Store, coverage: Coverage, explainer: Explainer) -> None:
    if not eligible(run.status, run.result):
        return
    policy = Settings.model_validate(run.settings).triage
    axf, core = run.inputs["hashes"]["axf"], run.inputs["core"]
    try:
        # A partial capture proves no miss, so it cannot give the agent new gaps.
        if policy.automatic and run.result["verdict"] == "accept":
            _triage(run, store, coverage, explainer, policy)
    except Stopped:
        raise
    except Exception as error:
        if not isinstance(error, (AgentFailed, Busy)):
            log.exception("Post-capture analysis unavailable for run %s", run.id)
        reason = "Triage is busy" if isinstance(error, Busy) else str(error)
        run.report(triage={"state": "failed", "message": reason, "done": 0, "total": 0})
        if run.steps.get("triage") == "started":
            run.failed(reason)
    run.report(gaps=remaining(coverage.gap_list(run.project_id, core, axf), policy))


def _triage(run: Run, store: Store, coverage: Coverage, explainer: Explainer, policy: TriageSettings) -> None:
    axf, core = run.inputs["hashes"]["axf"], run.inputs["core"]
    rejected = {f["gap"] for f in store.findings(run.project_id, axf) if f["review"] == "rejected"}
    gaps = coverage.gap_list(run.project_id, core, axf)
    work = [g for g in gaps if not g["finding"] and g["id"] not in rejected][: policy.limit]
    if work:
        _classify(run, store.project(run.project_id), work, explainer, policy)
    else:
        run.report(triage={"state": "done", "message": "No eligible gaps", "done": 0, "total": 0})
